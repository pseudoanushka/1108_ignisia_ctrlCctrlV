# Run Jeevan on QNX 8

**Robotics & Medical** · [Source overview](../README.md) · [Design](../docs/design/architecture.md) · [Recording plan](video.md) ? [Project description](devpost.md)

## Fastest way to verify the submission

Use Windows x64, Git, Python 3.11 or newer, an activated [QNX SDP 8.0](https://qnx.software/en/developers/get-started/qnx-everywhere) installation under `%USERPROFILE%\qnx800` and x86-64 QEMU with the `share` directory beside the executable. The build uses `qcc -Vgcc_ntox86_64`, `make` and `mkifs`. Please use a Git clone because the verifier exports the committed source at `HEAD`.

```powershell
git clone https://github.com/pseudoanushka/1108_ignisia_ctrlCctrlV.git Jeevan
Set-Location Jeevan
python -m pip install cryptography
python -B submission/verify.py
```

If QEMU is outside `PATH`, supply `--qemu "C:\Program Files\qemu\qemu-system-x86_64.exe"` or set `QNX_MESH_QEMU`. To include browser checks and capture two screenshots in a new directory, run the following instead of the last command.

```powershell
python -m pip install playwright
python -m playwright install chromium
python -B submission/verify.py --browser --screenshots build/demo
```

[verify.py](verify.py) extracts the necessary committed modules into a temporary directory. It never targets the development VMs. Each diskless QEMU guest uses a single emulated CPU and 512 MiB RAM. No external network adapter is attached. The TLS check uses the guest's loopback interface. The temporary deployment, including test certificates, is discarded when the runner exits.

| Check | What to look for |
|---|---|
| [Guest components](../qnx-sepsis-mesh/tests/components.c) | `GUEST QNX 8.0.0`, `COMPONENTS_OK 216`, `PLMS_OK`, `SHELL_OK` and `DEVICE_OK` |
| [Inference](../qnx-sepsis-mesh/tests/capture.py) | Hour 3 score `0.05407699`. All 12 synthetic hours must match the calibrated reference to absolute error below 1e-9 |
| [Transport](../qnx-sepsis-mesh/tests/loopback.py) | Three matching TLS payloads. Reader UID 1000 succeeds while root and UID 1001 receive access denied |
| [Optional display checks](../qnx-sepsis-mesh/tests/display_check.py) | A local TLS test endpoint serves the QNX capture. Sign-in, alarm retry, idle lock, stale clearing and role separation pass |
| [Optional HTTPS checks](../qnx-sepsis-mesh/tests/screens_check.py) | Both views open simultaneously. The wrong role's browser certificate is rejected |

The minimal component image can report missing `slogger2` during the PLMS configuration check. The browser test deliberately exercises login rejection and lockout with temporary identities. Check the final `PASS` and process exit code. A failing stage exits with an error.

## Recreate the two-station lab

The fuller demonstration uses **two QNX 8.0 x86-64 guests** in VirtualBox with separate host-only display networks and an internal guest link. Follow the [build and packaging instructions](../qnx-sepsis-mesh/DEPLOY.md), then the [verified virtio layout](../qnx-sepsis-mesh/VIRTUALBOX_LAB.md). Each guest requires its own role bundle. Keep credentials private.

For a dataset-free lab, build `make components` in a fresh clone and run `python -B qnx-sepsis-mesh/tests/capture.py --synthetic` **before packaging**. This creates `qnx-sepsis-mesh/build/sample.psv` from the first 12 [synthetic hours](../qnx-sepsis-mesh/tests/fixtures/monitor_synthetic.txt). Transfer only this PSV to the bedside guest under `/opt/mesh`. Complete both guest startups and create a local nurse account as described in the deployment guide.

```powershell
python -B qnx-sepsis-mesh/demo_scripts/screens.py
```

Open the [bedside](http://127.0.0.1:8767/) and [nurse](http://127.0.0.1:8768/) screens side by side on the host. Sign in off camera. On a **fresh bedside encounter**, after the resource manager and worker have started, run this in the QNX shell once.

```sh
/opt/mesh/telemetry_sim /opt/mesh/sample.psv 5
```

One ICU hour advances every five seconds. The synthetic hour-three score rounds to **5.4%**. Never append this input to a previous encounter. The [recorded two-VM acceptance](../qnx-sepsis-mesh/tests/live_mesh_acceptance_v02.json) used a different 12-hour Site A replay. The separate `live_mesh_check.py` intentionally pins that input.

## Optional research workstation

Follow [nurse gateway setup](../qnx-sepsis-mesh/DEPLOY.md#nurse-research-gateway) after installing `groq`, `python-dotenv` and `pypdf`. Put authorized research PDFs under `physionet2019/papers/` before indexing. The exact local paper collection and API keys are excluded. Use synthetic documents and public, non-identifying research questions. The QNX inference path works with the research service shut down.

## What changed during the hackathon

The April web prototype handled medical documents. In December the team added the QNX-native resource manager, shared-memory worker, compiled model, episode logic, QPLMS supervision, authenticated two-guest transport, monitoring screens and reproducible guest tests. Review the [QNX source](../qnx-sepsis-mesh/qnx_src), [startup scripts](../qnx-sepsis-mesh/demo_scripts) and [model report](../docs/analysis/lightgbm_training_report_v01.json) for direct evidence.
