#!/bin/sh
set -eu
cd /opt/mesh
./risk_bridge nurse &
proxy=$!
trap 'kill "$proxy" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM
waitfor /net/bed_01/dev/sepsis/risk 5
while kill -0 "$proxy" 2>/dev/null; do
    ./risk_bridge read || echo '{"mode":"REMOTE_UNAVAILABLE"}'
    ./risk_bridge pause
done
exit 1
