#!/bin/sh
set -eu
cd /opt/mesh
pid=$(slay -p ml_predictor || :)
case "$pid" in ''|*[!0-9]*) echo "Expected one replay worker" >&2; exit 2 ;; esac
exec ./fault_probe "$pid"
