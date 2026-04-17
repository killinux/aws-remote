#!/bin/sh
# Run on the AWS box. First run generates .env with a fresh TOKEN.
set -eu
cd "$(dirname "$0")"

if [ ! -f .env ]; then
    TOKEN=$(openssl rand -hex 32)
    printf 'TOKEN=%s\n' "$TOKEN" > .env
    chmod 600 .env
    echo "generated .env with new TOKEN:"
    echo "  $TOKEN"
    echo "copy this value to the Tencent box (same .env file)."
fi

. ./.env
export TOKEN

HOST=${HOST:-0.0.0.0}
PORT=${PORT:-8089}
echo "starting aws_server on $HOST:$PORT"

if [ -n "${LOG_FILE:-}" ]; then
    echo "logging to $LOG_FILE (tail -f to follow)"
    exec python3 -u aws_server.py "$HOST" "$PORT" >> "$LOG_FILE" 2>&1
else
    exec python3 aws_server.py "$HOST" "$PORT"
fi
