# Jeevan · Sepsis monitoring on QNX 8

**QNX Global Hackathon 2026 · Robotics & Medical · x86-64**

An ICU monitor has two different jobs. It must keep accepting measurements, and it must decide when a changing risk score warrants another notification. Jeevan gives these jobs different execution priorities and keeps the state of each alert episode at the bedside.

[Run the demo](submission/README.md) · [System design](docs/design/architecture.md) · [Two-VM deployment](qnx-sepsis-mesh/VIRTUALBOX_LAB.md) · [Model evidence](docs/analysis/lightgbm_monitor_a_tune_v01.md) · [Video plan](submission/video.md)

> **Research prototype for offline replay.** No live patient connection, clinical validation or certified deadline. Do not use for patient care.

| Bedside monitor | Signed-in nurse station |
|---|---|
| [![Bedside risk curve and available measurements](docs/design/screens/bed.png)](docs/design/screens/bed.png) | [![Nurse history for the same twelve hours](docs/design/screens/nurse.png)](docs/design/screens/nurse.png) |

Both screenshots use the same synthetic QNX replay. Dashes mark missing measurements.

## Follow one observation

```mermaid
flowchart LR
  subgraph Bed["QNX 8 · bedside"]
    T["Hourly replay"] -->|ingest| M["Resource manager<br/>screening + episode state"]
    M -->|single writer| S["Shared memory"]
    S -->|read only| W["C LightGBM worker"]
    W -->|hour + generation + score| M
    M --> R["Risk snapshot"]
  end
  subgraph Nurse["QNX 8 · nurse station"]
    P["Local risk proxy"] -->|UID check| D["Display reader"]
  end
  R -->|mutual TLS| P
  R -->|mutual TLS| B["Bedside gateway"]
  D -->|mutual TLS| N["Nurse gateway"]
  N -. separate tab .-> A["Research and local OCR"]
```

The resource manager runs at FIFO priority 60. The model worker runs at round-robin priority 15 and reads a consistent snapshot. A late response cannot overwrite a newer hour. If the score goes stale, the deterministic screening path remains available. If observations stop, the displays clear the values. Research and document processing run separately on the workstation.

## Run a QNX prediction

Use a Windows Git clone, Python 3.11+, QNX SDP 8.0 at `%USERPROFILE%\qnx800` and x86-64 QEMU on `PATH`. The [verification runner](submission/verify.py) builds committed sources with `qcc -Vgcc_ntox86_64` and boots diskless QNX guests in a temporary directory.

```powershell
python -m pip install cryptography
python -B submission/verify.py
```

Look for `GUEST QNX 8.0.0`, `COMPONENTS_OK 216` and a synthetic hour-three score of `0.05407699`. The runner also exercises the QNX TLS bridges and credential gate. No patient files, cloud key, training archive or live VM is needed. [Browser tests and setup](submission/README.md) cover both displays.

## What we measured

| Question | Evidence | Scope |
|---|---|---|
| Does the export match Python? | [7,797 inference vectors](qnx-sepsis-mesh/README.md) passed on QNX 8 and Windows | Numerical agreement |
| How well did the model rank hours? | [AUROC 0.8203, average precision 0.1666](docs/analysis/lightgbm_training_report_v01.json) | Record-balanced Site A development split, 3,100 records and 118,851 hours |
| How did episode tracking affect workload? | [4,672 → 2,408 notifications, 3,185 → 921 repeats](docs/analysis/lightgbm_monitor_a_tune_v01.md) | Same LightGBM scores and same 1,487 records alerted |
| Did the displays agree? | [Both observed all 12 hours](qnx-sepsis-mesh/tests/live_mesh_acceptance_v02.json) | Signed-in two-VM replay, stale values cleared |

**Why LightGBM?** On the same Site A inventory and feature configuration, our [first logistic fit](research/08_first_model_diagnostics.md) scored 0.6824 AUROC before calibration and 0.5118 afterwards. Severe saturation caused ties. The calibrated LightGBM model exceeded both and could be compiled into static C tables. This comparison is specific to those development runs.

**Trade-off.** Delivered-hour utility fell from 0.076338 to 0.028507. Counting every active hour gives a different metric. Among 282 positive records, 244 received an alert at some point. Of all alerted records, 1,243 had no positive label. A score on one screen cannot establish accuracy, lead time or clinical benefit.

## Modules

| Directory | Responsibility |
|---|---|
| [qnx_src](qnx-sepsis-mesh/qnx_src) | Resource manager, shared ring, compiled trees, worker and TLS bridge |
| [embedded](embedded) | C feature extraction, calibration interface, episode policy and offline training tools |
| [ml_pipeline](qnx-sepsis-mesh/ml_pipeline) | Model export and parity verification |
| [demo_scripts](qnx-sepsis-mesh/demo_scripts) | QNX startup, QPLMS, packaging, display gateways and research service |
| [frontend_stiched](frontend_stiched) | Bedside, nurse sign-in, monitoring and research UI |
| [tests](qnx-sepsis-mesh/tests) | Synthetic inputs, QNX images, transport, browser and two-VM checks |
| [validation](validation) · [research](research) · [analysis](docs/analysis) | Benchmark methodology and development history |
| [submission](submission) | Reproduction guide, verification command and recording plan |

The project began as a [web application](docs/legacy/README.md). During the hackathon we built the QNX 8 runtime, native model export, two-guest transport and separate monitoring displays. The earlier `backend/` and `frontend_stiched/legacy/` applications are outside the monitoring path.

## Use and attribution

[MIT](LICENSE) covers the contributors' original software. The QNX SDK, third-party packages, research publications and [PhysioNet Challenge 2019](https://physionet.org/content/challenge-2019/1.0.0/) data retain their own terms. The repository includes synthetic tests and the compiled model source. Obtain SDK access and any optional datasets separately.
