#!/bin/bash
# Starts the demo: staging shop with two real bugs, the stand-in Jira, and Verixa. Ctrl+C or `kill` stops all three.
D="$(cd "$(dirname "$0")" && pwd)"; A="$D/.."; PY="$A/.venv/Scripts/python.exe"
mkdir -p "$D/build/tmp"; export TMP="$(cygpath -w "$D/build/tmp")" TEMP="$(cygpath -w "$D/build/tmp")"
SHOP_BUGS=coupon_twice,checkout_500 SHOP_COMMIT=c41f7be29d03a6e58b7714f0c2ad91e36b5087fa "$PY" -m uvicorn app:app --app-dir "$(cygpath -w "$A/staging/startup")" --port 8040 --log-level error & S=$!
"$PY" "$(cygpath -w "$A/tests/e2e/fake_jira.py")" 8051 & J=$!
trap "kill $S $J 2>/dev/null" EXIT
"$PY" "$(cygpath -w "$D/server.py")" > "$D/build/server.log" 2>&1
