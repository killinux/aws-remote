"""
Runs on the Tencent Cloud VM (unknown / dynamic IP).
Short-polls the AWS server for commands, runs them, posts results back.
No persistent connection — each poll is a normal HTTP request that returns
within ~25s whether or not work is available.

Start:
    AWS_URL=https://aws.example.com:8443 \
    TOKEN=your-long-random-token \
    python3 tencent_agent.py
"""
import json, os, subprocess, sys, time, urllib.request, urllib.error

AWS_URL = os.environ["AWS_URL"].rstrip("/")
TOKEN = os.environ["TOKEN"]
POLL_BACKOFF = 2          # seconds to wait after an error before retrying
CMD_TIMEOUT = 300         # kill any single command after this many seconds


def _req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        AWS_URL + path, data=data, method=method,
        headers={"X-Token": TOKEN, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        if r.status == 204:
            return None
        return json.loads(r.read() or b"{}")


def run(cmd):
    try:
        p = subprocess.run(
            cmd, shell=True, capture_output=True, text=True,
            timeout=CMD_TIMEOUT,
        )
        return {"stdout": p.stdout, "stderr": p.stderr, "rc": p.returncode}
    except subprocess.TimeoutExpired as e:
        return {"stdout": e.stdout or "", "stderr": (e.stderr or "") +
                f"\n[timeout after {CMD_TIMEOUT}s]", "rc": 124}
    except Exception as e:
        return {"stdout": "", "stderr": f"agent error: {e}", "rc": 1}


def main():
    print(f"agent polling {AWS_URL}")
    while True:
        try:
            task = _req("GET", "/tasks/next")
        except urllib.error.URLError as e:
            print(f"poll failed: {e}", file=sys.stderr)
            time.sleep(POLL_BACKOFF)
            continue
        except Exception as e:
            print(f"poll error: {e}", file=sys.stderr)
            time.sleep(POLL_BACKOFF)
            continue

        if not task:                       # 204 / no work
            continue

        tid, cmd = task["id"], task["cmd"]
        print(f"task {tid}: {cmd}")
        result = run(cmd)
        try:
            _req("POST", f"/tasks/{tid}/result", result)
        except Exception as e:
            print(f"failed to post result for {tid}: {e}", file=sys.stderr)
            time.sleep(POLL_BACKOFF)


if __name__ == "__main__":
    main()
