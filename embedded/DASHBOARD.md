# Local QNX dashboard

From the repository root run

```powershell
python -m embedded.dashboard_server
```

Open http://127.0.0.1:8765 and click Boot QNX & verify. The server boots
the existing diskless image and checks all 216 synthetic rows against the
Python reference before displaying the replay. Play or scrub through 72
hourly observations per encounter. The three encounters are independent
synthetic sequences. All data and model scores come from the verified
test files and QNX output.

The page uses local CSS, JavaScript and SVG with no external assets.
It also links to the existing report screens. Those screens still need
their existing report backend. The dashboard bridge listens only on
127.0.0.1, restricts file serving to named frontend assets and rejects
foreign origins on replay requests. The VM has no network interface.
Stop the server with Ctrl+C after a replay has completed.

The replay runs at an accelerated display speed. Each point represents
an hour and no device is connected. The bridge displays results after
guest validation, so it is not a continuous sensor stream. Missing values
display as dashes. The score is not a validated clinical probability.
ECG samples are not part of the model inputs, so no ECG is shown.

The server requires the existing local QEMU, guest image and synthetic
test files described in MONITOR.md. Only one replay can run at a time.
Avoid launching run_vm.py concurrently because both use the same serial
log. This bridge is for local engineering tests and has no login or
clinical access controls.
