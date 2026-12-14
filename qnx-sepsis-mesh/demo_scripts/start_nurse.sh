#!/bin/sh
set -eu
cd /opt/mesh
# Dedicated lab UID. Both readiness and display must open the gated device.
./risk_bridge nurse 2100 &
proxy=$!
trap 'kill "$proxy" 2>/dev/null || true; if [ -n "${display:-}" ]; then kill "$display" 2>/dev/null || true; fi' EXIT
trap 'exit 0' INT TERM
on -u 2100:2100 waitfor /net/bed_01/dev/sepsis/risk 5
on -u 2100:2100 ./risk_bridge nurse-display &
display=$!
wait "$display"
