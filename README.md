# aws-remote

让 AWS 上的 Claude 控制一台腾讯云 VM，且：

- 腾讯云 VM 的公网 IP **不需要知道**（甚至可以没有公网 IP）
- **不使用长连接**（没有 WebSocket / SSE / 反向 SSH 隧道）
- 只需要腾讯云 VM 能出站 HTTPS 到 AWS

## 工作原理

方向是反的：不是 AWS 连腾讯云，而是腾讯云 agent **短轮询** AWS 上的任务队列。

```
Claude  ──POST /tasks──▶  AWS server  ◀──GET  /tasks/next──────  Tencent agent
                              │                                        │
        ◀─GET /tasks/{id}──   │         ──POST /tasks/{id}/result──────
```

- `aws_server.py`：跑在 AWS 上，内存任务队列 + HTTP API
- `tencent_agent.py`：跑在腾讯云 VM 上，循环 `GET /tasks/next` 拉命令、执行、回传结果

每次 `GET /tasks/next` 最多挂 25 秒（比常见的 30s idle 超时短）就返回，然后立刻发下一次请求。这是短轮询，不是长连接。

## 文件

| 文件 | 跑在哪 | 作用 |
|---|---|---|
| `aws_server.py` | AWS VM | 任务队列 HTTP 服务 |
| `tencent_agent.py` | 腾讯云 VM | 拉任务 + 执行 + 回传 |

两份都是纯 Python 3 标准库，无需 `pip install`。

## 部署步骤

### 1. AWS 端

```bash
# 生成一个强 token（记下来，两边都要用）
export TOKEN=$(openssl rand -hex 32)
echo $TOKEN

# 启动服务（监听本地 8443）
TOKEN=$TOKEN python3 aws_server.py 0.0.0.0 8443
```

**生产环境务必加 TLS**，推荐前面挂一个 caddy：

```caddy
aws.example.com {
    reverse_proxy localhost:8443
}
```

安全组只开 443，并且**最好只对腾讯云 VM 的出口 IP 段放行**（如果能确定）。

### 2. 腾讯云端

```bash
export AWS_URL=https://aws.example.com
export TOKEN=<和 AWS 端一样的 token>

python3 tencent_agent.py
```

想后台跑就写个 systemd unit，或者直接 `nohup python3 tencent_agent.py &`。

### 3. Claude 下命令

Claude 在 AWS 本机上用 `curl` 访问 `localhost:8443` 即可：

```bash
# 投任务，拿到 id
ID=$(curl -s -H "X-Token: $TOKEN" -H "Content-Type: application/json" \
     -d '{"cmd":"uname -a && hostname && whoami"}' \
     http://localhost:8443/tasks | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')

# 轮询结果（agent 通常 1–2 秒内就会回传）
curl -s -H "X-Token: $TOKEN" http://localhost:8443/tasks/$ID
```

返回示例：

```json
{
  "status": "done",
  "result": {
    "stdout": "Linux tencent-vm ...\ntencent-vm\nroot\n",
    "stderr": "",
    "rc": 0
  }
}
```

## HTTP API

所有请求都要带 header `X-Token: <TOKEN>`。

| 方法 | 路径 | 谁调 | 说明 |
|---|---|---|---|
| `POST` | `/tasks` | Claude | body `{"cmd": "..."}`，返回 `{"id": "..."}` |
| `GET`  | `/tasks/next` | agent | 最多挂 25s，有任务返回 `{"id","cmd"}`，否则 204 |
| `POST` | `/tasks/{id}/result` | agent | body `{"stdout","stderr","rc"}` |
| `GET`  | `/tasks/{id}` | Claude | 返回 `{"status","result"}` |

## 配置项

**`aws_server.py`**（环境变量）

- `TOKEN` — 共享密钥，必须设置
- 命令行第 1、2 个参数：监听地址和端口，默认 `0.0.0.0 8443`
- 源码里 `TASK_TTL = 3600`：完成的任务保留 1 小时后 GC

**`tencent_agent.py`**（环境变量）

- `AWS_URL` — AWS 服务地址，比如 `https://aws.example.com`
- `TOKEN` — 同上
- 源码里 `CMD_TIMEOUT = 300`：单条命令最多跑 5 分钟，超时 `rc=124`
- 源码里 `POLL_BACKOFF = 2`：网络错误后的重试间隔

## 安全注意事项

这是一个**远程命令执行通道**，和 C2 的骨架是一样的，请谨慎使用：

1. **TLS 不是可选项**。明文裸跑 = token 裸奔 = 腾讯云 VM 被接管。
2. **TOKEN 要强**。`openssl rand -hex 32` 起步，不要用可猜的字符串。
3. **agent 以哪个用户跑，Claude 就拿到哪个用户的 shell**。默认 `shell=True` 直接执行，不要用 root 跑 agent，除非你确实需要。
4. **AWS 服务不要直接暴露公网**。至少用安全组把 `/tasks/next` 和 `/tasks` 的访问分开：`/tasks*`（Claude 用）绑 localhost，`/tasks/next` 和 `/tasks/*/result`（agent 用）走公网。当前代码没做这个拆分，想做得加个 nginx location 规则或者改代码分两个端口。
5. **任务是内存存的**，AWS 服务重启会丢。要持久化把 `_tasks` / `_pending` 换成 SQLite 即可。

## 故障排查

- agent 起来但没动静 → 看 AWS 侧日志有没有 `GET /tasks/next` 进来；没有就是网络/TLS/token 问题
- `401 unauthorized` → 两边 `TOKEN` 不一致
- 命令卡住 → 被 `CMD_TIMEOUT` 截断了，调大或者把命令拆小
- 结果一直 `pending` → agent 没在跑，或者 agent 那边 `POST result` 失败（看 agent 日志）
