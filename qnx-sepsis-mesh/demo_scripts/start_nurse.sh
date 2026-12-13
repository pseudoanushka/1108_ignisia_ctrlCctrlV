#!/bin/sh
set -eu
cd /opt/mesh
./risk_bridge nurse &
proxy=$!
trap 'kill "$proxy" 2>/dev/null || true; if [ -n "${display:-}" ]; then kill "$display" 2>/dev/null || true; fi' EXIT
trap 'exit 0' INT TERM
waitfor /net/bed_01/dev/sepsis/risk 5
./risk_bridge nurse-display &
display=$!
wait "$display"
