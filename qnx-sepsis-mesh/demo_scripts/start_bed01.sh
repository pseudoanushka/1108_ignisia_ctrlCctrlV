#!/bin/sh
set -eu
if [ "$#" -gt 2 ]; then exit 2; fi
input=${1:-}
case "$input" in ''|/*) ;; *) input="$PWD/$input" ;; esac
cd /opt/mesh
[ -z "$input" ] || [ -r "$input" ] || exit 2
if [ -e /dev/sepsis/status ] || [ -e /dev/shmem/bed_01_ring ] || [ -e /dev/plms ]; then
    echo "Use a fresh dedicated bedside guest" >&2
    exit 1
fi
plms -d /opt/mesh/worker.conf
on -p 60f /opt/mesh/sepsis_rm &
waitfor /dev/sepsis/status 5
waitfor /dev/shmem/bed_01_ring 5
plms -s ml_predictor /opt/mesh/worker.conf &
waitfor /dev/plms 5
./risk_bridge bed &
bridge=$!
./risk_bridge bed-display &
display=$!
./risk_bridge pause
kill -0 "$bridge"
kill -0 "$display"
pid=$(slay -p ml_predictor || :)
case "$pid" in ''|*[!0-9]*) echo "Expected one replay worker" >&2; exit 1 ;; esac
if [ -n "$input" ]; then
    ./telemetry_sim "$input" "${2:-1}"
    echo "Replay ended. Reboot before another encounter."
fi
wait "$display"
