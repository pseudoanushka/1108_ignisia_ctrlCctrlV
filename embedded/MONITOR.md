# LightGBM and v02 offline monitor

## Local QNX 8 VM

From the repository root on the prepared Windows host run

```powershell
python embedded/run_vm.py
```

This boots a diskless, headless test guest with one emulated CPU, 512 MiB
RAM and no network adapter. It runs unit tests, compares all 216 synthetic
rows with the Python reference and measures 20 replay batches after one
warm-up. The launcher stops its own QEMU process after completion or a
60-second timeout. Inspect `.local_data/qnx8-vm/serial.log` for diagnostics.
The QNX image is a dedicated test appliance with no interactive desktop.

To rebuild, initialize QNX SDP 8 in cmd.exe and run

```bat
embedded\build-vm.cmd "%CD%\.local_data\verified_lgb_e23dcf28"
```

The argument is the directory containing the verified trees.inc for model
`e23dcf28`. The local test package supplies monitor_synthetic.txt and
expected.txt. Place them in .local_data as monitor_synthetic.txt and
monitor_expected.txt. Provide a Windows QEMU installation via
`--qemu path/to/qemu-system-x86_64.exe` with its adjacent share directory.
The SDK, model files, QEMU, guest image and vectors stay local.
See the [first guest results](../docs/analysis/qnx8_monitor_vm_v01.md).

This is a replay component for integration tests. It does not connect to
devices or send notifications. Use synthetic data on the QNX test target.
The library contains the model and the episode state machine.

## Build

In a Windows command prompt initialized with QNX SDP 8, from the repository
root, pass an absolute directory containing the verified LightGBM trees.inc.

```bat
embedded\build-monitor.cmd "%CD%\.local_data\verified_lgb_e23dcf28"
```

The artifacts in embedded/build target QNX 8 x86-64. Link libmonitor.a
with libm and include monitor.h and risk.h. The library already contains
risk_step. Never combine it with another implementation of risk_step.

## Test on the QNX target

After unpacking the monitor ZIP on the target, run

```sh
chmod +x test_monitor replay_monitor
./test_monitor && ./replay_monitor < monitor_synthetic.txt > results.txt
wc -l results.txt
```

Expect a successful test message, zero exit status and 216 output lines.
A row count alone does not establish numerical parity. Compare results.txt
with expected.txt on the development host. Check the two probabilities to
absolute error below 1e-9 and the six remaining columns exactly.

## Interface

Zero-initialize a monitor_state per encounter. Call monitor_step once per
consecutive hour with the 40 fields in README.md order. Serialize calls
per encounter. On a nonzero return code discard the output and reconcile
the rejected input before advancing. Never reuse an old risk value. A missing
measurement is NAN. A row with missing measurements still generates a score.
A missing entire hour cannot be silently inserted into the feature history.

The separate episode_step API accepts a score or NAN at increasing positive
hours. A gap counts as missing scores. Both persistence streaks reset on a
missing score, and six missing hours end an episode. The timeout bit also
reports a timeout inside an implicit gap. Do not advance the episode field
of a live monitor_state independently of its feature history.

The replay executable reads a reset flag (1 for the first observation of
each encounter, otherwise 0) then 40 whitespace-separated numbers or NA.
Its eight output fields in order are raw probability, calibrated probability,
delivered, active, re-entry, escalation, score recovery and timeout.
Re-entry includes any subsequent onset following a reset.

The fixed evaluation uses two scores at or above 0.05 for onset, two below
0.03 for recovery, and a rise of at least 0.05 above the prior episode peak
for a qualified escalation. The six-hour episode cooldown is informational.
It cannot block a peak escalation, and recovery clears it. There are no
periodic reminders and no relapse override. These are development settings.

## Reproduce A-tune checks

Use the original local input and output ZIPs and the repository's Site A files.
Install LightGBM 4.6.0 and the validation dependencies. Run from the root
with a host GCC toolchain. The following example uses Windows x86 SSE2.
Temporary record data is kept under the ignored .local_data folder.

```powershell
gcc -std=c99 -O2 -msse2 -mfpmath=sse -DRISK_LIGHTGBM -I.local_data/verified_lgb_e23dcf28 embedded/risk.c embedded/monitor.c embedded/replay_monitor.c -lm -o .local_data/monitor.exe
python -m embedded.verify_monitor .local_data/monitor.exe
```

The reference recomputes predictions from the model, verifies the manifest
and raw records, then compares native output to the Python sweep policy at
every hour. The comparator uses the same calibrated scores and P2 with a
six-hour cooldown. Active utility counts silent active hours. A positive
record with any notification may have been alerted too late or too early.
