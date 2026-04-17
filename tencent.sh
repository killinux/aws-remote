#!/bin/sh
# Run on the Tencent VM. Needs .env with TOKEN (same as AWS) and AWS_URL.
set -eu
cd "$(dirname "$0")"

if [ ! -f .env ]; then
    echo "missing .env — create one with:" >&2
    echo "  TOKEN=<same token as AWS>" >&2
    echo "  AWS_URL=http://<AWS public IP>:8089" >&2
    exit 1
fi

. ./.env
: "${TOKEN:?TOKEN not set in .env}"
: "${AWS_URL:?AWS_URL not set in .env}"
export TOKEN AWS_URL

echo "starting tencent_agent, polling $AWS_URL"
exec python3 tencent_agent.py
