# Jeevan · Sepsis early warning that keeps working when parts of it fail

**QNX Global Hackathon 2026 · Robotics & Medical · QNX 8.0 · x86-64**

> *Jeevan* (जीवन) means "life".

**What happens to an active sepsis warning when the prediction process crashes?** In most monitoring software, the warning disappears with the process. In Jeevan, a **QNX resource manager owns the patient's encounter**, and the model runs as a separate, lower-priority worker that **QNX restarts** (QPLMS) without losing the alert history. A second QNX guest carries the warning to a nurse station, and **the QNX kernel itself verifies which process may read it**.

[▶ Run the demo](submission/README.md) · [System design](docs/design/architecture.md) · [Two-VM lab](qnx-sepsis-mesh/VIRTUALBOX_LAB.md) · [Deployment](qnx-sepsis-mesh/DEPLOY.md) · [Model evidence](docs/analysis/lightgbm_monitor_a_tune_v01.md) · [Video plan](submission/video.md)

> **Research prototype for offline replay.** No live patient connection, clinical validation or certified deadline. Do not use for patient care.

| Bedside monitor | Signed-in nurse station |
|---|---|
| [![Bedside risk curve and available measurements](docs/design/screens/bed.png)](docs/design/screens/bed.png) | [![Nurse history for the same twelve hours](docs/design/screens/nurse.png)](docs/design/screens/nurse.png) |

Both screenshots come from the same synthetic QNX replay, shown in the night palette. Dashes mark missing measurements.

---

## Contents

[Inspiration](#inspiration) · [What it does](#what-it-does) · [Novelties](#ten-things-jeevan-does-differently) · [Why QNX](#why-qnx) · [Architecture](#architecture) · [Failure handling](#what-happens-when-something-stops) · [Security](#four-security-layers) · [Display and alarm design](#display-and-alarm-design) · [Results](#what-we-measured) · [Try it](#try-it) · [How we built it](#how-we-built-it) · [Challenges](#challenges-we-ran-into) · [What's next](#whats-next) · [Repository](#repository-map)

## Inspiration

Sepsis is the body's dysregulated response to infection. It kills quickly, and every hour of delayed treatment matters. ICU teams already work under **alarm fatigue**: most alarms are not actionable, so staff learn to tune them out. A sepsis predictor that re-alerts every few hours on a timer makes that worse.

We asked two questions:

1. **If a patient's risk stays high for six hours, should the monitor interrupt the nurse again just because a timer expired?** We wanted the system to remember what it had already reported and tell a plateau from a new rise.
2. **What if the software computing that risk crashes?** A safety-relevant warning should not depend on the health of a single process.

The second question is why we built on QNX.

## What it does

- **Bedside guest (QNX 8).** Replays hourly ICU observations, runs rule-based screening (SIRS, qSOFA, shock heuristic) and scores sepsis risk with a **LightGBM model compiled to C**. It tracks alert *episodes*, not just scores.
- **Nurse station guest (QNX 8).** Reads the bedside risk over mutually authenticated TLS. Access is gated by the QNX kernel's view of the caller's user ID.
- **Workstation screens.** The bedside view is display-only. The nurse view requires sign-in and shows a 12-hour history. **A critical alarm sounds once, and one tap silences it.**
- **Isolated research assistant (optional).** Searches local research papers, answers questions with citations, and reads lab reports by OCR on the workstation, entirely outside the prediction path.

## Ten things Jeevan does differently

| # | Novelty | How it works | Evidence |
|---|---|---|---|
| 1 | **Episodes, not timers** | The manager opens an episode after two consecutive high scores. It re-notifies only when risk rises past the episode's previous peak, and closes after two low scores. A plateau stays *visible* without *interrupting*. | [3,185 → 921 repeat notifications](docs/analysis/lightgbm_monitor_a_tune_v01.md) (−71%) on the same scores |
| 2 | **The model can crash; the warning can't** | The encounter lives in the resource manager, not in the model process. QPLMS restarts the worker, and the replacement resumes from shared memory. | [QPLMS config](qnx-sepsis-mesh/demo_scripts/worker.conf) · [fault procedure](qnx-sepsis-mesh/README.md#what-to-film-during-worker-recovery) |
| 3 | **Idempotent results** | A restarted worker may score the same hour twice. The manager treats an identical same-hour result as a heartbeat and never counts the hour twice toward an episode. It rejects older hours and stale generations with `ESTALE`. | [`result()` in sepsis_rm.c](qnx-sepsis-mesh/qnx_src/sepsis_rm.c) · [device test](qnx-sepsis-mesh/tests/device.c) |
| 4 | **Ingest never waits for AI** | The manager runs at FIFO priority 60 and the worker at round-robin priority 15. A sequence-locked, single-writer shared ring means a new observation is accepted while inference is still running. | [shared_ring.h](qnx-sepsis-mesh/qnx_src/shared_ring.h) |
| 5 | **The kernel decides who reads risk** | The nurse proxy calls `iofunc_client_info_ext` and checks the caller's *effective UID*, which the caller cannot forge. Even root gets `EACCES`, before any network fetch. | [`gated_open()`](qnx-sepsis-mesh/qnx_src/risk_bridge.c) · [cred_check.c](qnx-sepsis-mesh/tests/cred_check.c) |
| 6 | **A healthy worker can't hide a dead feed** | Observation age is checked separately from worker heartbeat. If the replay stops, both screens clear, even while the model keeps answering. | [Two-VM replay](qnx-sepsis-mesh/VIRTUALBOX_LAB.md) |
| 7 | **Missing data stays visibly missing** | Screening counts *known* criteria separately from *positive* ones ("1 positive · 2 of 3 observed"). An incomplete negative screen shows UNKNOWN, never "normal". | [rules.h](qnx-sepsis-mesh/qnx_src/rules.h) |
| 8 | **Colour-psychology display with a tap-to-silence alarm** | A calm baseline, escalation across several visual channels, colour-blind-safe symbols and day/night palettes. A critical alarm sounds once (3 + 2 tone burst) and one tap silences it. The acknowledgement is audited. | [Display design](#display-and-alarm-design) · [icu.css](frontend_stiched/icu.css) |
| 9 | **No Python, heap or cloud at the bedside** | 100 LightGBM trees and calibration are exported to static C tables. QNX results match Python to within 2.2 × 10⁻¹⁶ across 7,797 test vectors. | [Parity report](qnx-sepsis-mesh/README.md#model-export) |
| 10 | **AI research assistant, quarantined** | Paper search and lab-report OCR run in a separate workstation process with their own session. Neither can write to the prediction system, and the QNX path works with the assistant shut down. | [nurse_gateway.py](qnx-sepsis-mesh/demo_scripts/nurse_gateway.py) |

## Why QNX

Every QNX feature below solves a specific clinical-safety problem. None is there for decoration.

| QNX 8 capability | Where we use it | Why it matters here |
|---|---|---|
| **Resource managers** (`resmgr_attach`, `iofunc_*`) | `sepsis_rm` serves `/dev/sepsis/{ingest,result,risk,trend,status}` | The patient state is a device with one owner. Readers and writers use plain `open/read/write`, and every path is policy-checked in one place. |
| **Priority scheduling** (`on -p 60f`, FIFO vs RR) | Manager at FIFO 60, worker at RR 15 | A new vital sign is never queued behind a model calculation. |
| **Shared memory** (`shm_open`, `mmap` with `PROT_READ`) | One-writer sequence-locked ring | The worker reads a consistent snapshot without locks and *cannot* write patient state. |
| **QPLMS** (process lifecycle management) | Supervises `ml_predictor`, five restart attempts | Automatic recovery of the fragile component, while the durable state lives elsewhere. |
| **Kernel credentials** (`iofunc_client_info_ext`) | `gated_open()` in the nurse proxy | Authorisation by an identity the kernel guarantees, not one claimed in a request. |
| **io-sock + OpenSSL** | Three TLS 1.3 links with mutual authentication | QNX 8 [discontinued Qnet](https://www.qnx.com/developers/docs/relnotes8.0/com.qnx.doc.discontinuation_notice/topic/networking.html), so we built an authenticated proxy that keeps the `/net/bed_01/dev/sepsis/risk` path on the nurse guest. |
| **mkifs diskless images + qcc** | Every guest test boots from an image built from Git `HEAD` | A judge can reproduce the guest from source in QEMU. |

## Architecture

```mermaid
flowchart TB
  classDef qnx fill:#0b5fa5,stroke:#06345c,color:#fff
  classDef shm fill:#e8f1fb,stroke:#0b5fa5,color:#0b2b4a
  classDef ws fill:#f3f5f7,stroke:#66727d,color:#12263a
  classDef sec fill:#fff1d4,stroke:#c27a00,color:#4a2a00
  classDef ext fill:#fafafa,stroke:#999,color:#333,stroke-dasharray:4 3

  subgraph BED["QNX 8 guest · Bed 01"]
    SIM["telemetry_sim<br/>hourly replay"]:::qnx
    RM["sepsis_rm · resource manager<br/>FIFO 60 · screening + episode owner<br/>/dev/sepsis/*"]:::qnx
    RING[("Shared ring<br/>single writer · seqlock")]:::shm
    ML["ml_predictor · RR 15<br/>522 features → 100 C trees"]:::qnx
    PLMS{{"QPLMS<br/>restarts worker"}}:::qnx
    BR1["risk_bridge<br/>mTLS server"]:::qnx
    SIM -->|"write ingest"| RM
    RM -->|"publish"| RING
    RING -->|"PROT_READ"| ML
    ML -->|"write result · hour + generation checked"| RM
    PLMS -.->|"supervises"| ML
    RM -->|"risk / trend"| BR1
  end

  subgraph BWS["Bedside workstation"]
    BG["Bedside screen<br/>display-only, no controls"]:::ws
  end

  subgraph NUR["QNX 8 guest · Nurse station"]
    PX["risk_bridge nurse<br/>local /net/bed_01/dev/sepsis/risk"]:::qnx
    GATE{"Kernel UID gate<br/>iofunc_client_info_ext<br/>wrong UID → EACCES"}:::sec
    DR["risk_bridge nurse-display<br/>runs as UID 2100"]:::qnx
    DR -->|"open()"| GATE --> PX
  end

  subgraph NWS["Nurse workstation · Windows / Linux"]
    NG["Nurse gateway<br/>sign-in · idle lock · audit"]:::sec
    UI["Nurse screen<br/>tap-to-silence critical alarm"]:::ws
    RG["Research gateway<br/>BM25 paper search + local OCR<br/>separate session"]:::ws
    NG --> UI
    UI -. "link only" .-> RG
  end

  subgraph CLOUD["Internet · optional"]
    GROQ["Groq LLM<br/>question + cited excerpts only"]:::ext
  end

  BR1 ==>|"mTLS 1.3 · bedside display link"| BG
  PX ==>|"mTLS 1.3 · internal VM link"| BR1
  DR ==>|"mTLS 1.3 · nurse display link"| NG
  RG -.->|"optional, HTTPS"| GROQ
```

Arrows show the direction of data. Thick arrows are mutually authenticated TLS 1.3 links, each with its **own certificate authority**, so a credential for one link cannot open another. Amber nodes are security checkpoints. Nothing on the dotted research path can reach the QNX guests.

| Process | Runs on | Responsibility |
|---|---|---|
| [telemetry_sim](qnx-sepsis-mesh/qnx_src/telemetry_sim.c) | Bedside QNX | Reads one recorded hour, validates 40 fields and discards the outcome label |
| [sepsis_rm](qnx-sepsis-mesh/qnx_src/sepsis_rm.c) | Bedside QNX, FIFO 60 | Serves five device paths, runs deterministic screening, owns history and episode state |
| [ml_predictor](qnx-sepsis-mesh/qnx_src/ml_predictor.c) | Bedside QNX, RR 15 | Copies a stable snapshot, extracts 522 features and evaluates the compiled model |
| [risk_bridge](qnx-sepsis-mesh/qnx_src/risk_bridge.c) | Both QNX guests | Authenticates peers, proxies the bedside read and gates the nurse reader by UID |
| [fault_probe](qnx-sepsis-mesh/qnx_src/fault_probe.c) | Bedside QNX | Kills the worker on demand and measures recovery |
| [display.py](qnx-sepsis-mesh/demo_scripts/display.py) | Workstation | Fetches each role's snapshot, enforces freshness and serves the screens |
| [nurse_gateway.py](qnx-sepsis-mesh/demo_scripts/nurse_gateway.py) | Workstation | Optional literature search and document reading in a separate process |

### Follow one observation

1. **Accept.** `telemetry_sim` writes an hour to `/dev/sepsis/ingest`. The manager, at FIFO 60, validates the hour, updates the 12-hour history and the 24-hour feature window, and applies SIRS and qSOFA rules. It counts known criteria separately, so missing data stays visible.
2. **Publish.** The manager is the only writer to the [shared ring](qnx-sepsis-mesh/qnx_src/shared_ring.h). It marks the sequence odd, writes atomic words and publishes an even sequence. It returns to the simulator **without waiting for inference**.
3. **Score.** The worker, at RR 15, maps the ring read-only, retries if the sequence changed mid-copy, then evaluates the [compiled model](qnx-sepsis-mesh/qnx_src/lgbm_model.c) on [522 ordered features](qnx-sepsis-mesh/qnx_src/features.json). It writes the score to `/dev/sepsis/result`.
4. **Decide.** The manager accepts the score only for the current hour and generation, then advances the [episode policy](embedded/monitor.c) exactly once.
5. **Deliver.** Readers open `/dev/sepsis/risk`, `trend` or `status`. On the nurse guest, the open passes the kernel UID gate before the proxy fetches the snapshot over mutual TLS.

```mermaid
sequenceDiagram
  participant T as Replay
  participant M as sepsis_rm (FIFO 60)
  participant S as Shared ring
  participant W as ml_predictor (RR 15)
  participant N as Nurse proxy
  participant D as Nurse reader (UID 2100)
  T->>M: write /dev/sepsis/ingest
  M->>M: Validate hour, apply rules
  M->>S: Publish snapshot (seqlock)
  M-->>T: Return without waiting for inference
  W->>S: Copy stable snapshot
  W->>M: write /dev/sepsis/result
  M->>M: Check generation + hour, update episode once
  D->>N: open /net/bed_01/dev/sepsis/risk
  N->>N: Kernel-verified effective UID
  N->>M: Read through mutual TLS bridge
  M-->>N: Snapshot
  N-->>D: Authorised snapshot
```

## What happens when something stops

| Failure | What you see |
|---|---|
| The model's answer is over two seconds old, or for an earlier hour | The manager reports `DETERMINISTIC_FALLBACK` and withholds the ML score. Rule-based screening continues. |
| The worker crashes | QPLMS restarts it (up to five attempts). The replacement reads the latest snapshot. The episode history is intact. Hours missed during downtime stay unscored. |
| The replay stops but the worker keeps answering | Observation age keeps rising. Both screens clear stale values and show "Observations paused". |
| The network link to the nurse station drops | The nurse screen shows "Observations unavailable". Bedside processing continues. |
| The resource manager exits or the guest reboots | The encounter ends. Recovery is designed for the worker only. |

## Four security layers

An ICU is a restricted area, but a screen in it must not show patient data to whoever walks up to it. Each layer answers a different question:

| Layer | Question | Mechanism |
|---|---|---|
| **1 · Network** | Which *machine* is talking? | Mutual TLS 1.3 on all three links. Each link has its own CA from the [packager](qnx-sepsis-mesh/demo_scripts/package.py), so a swapped credential is rejected ([test](qnx-sepsis-mesh/tests/screens_check.py)). |
| **2 · QNX kernel** | Which *process* may read the risk channel? | `gated_open()` checks the kernel-verified effective UID. The lab assigns UID 2100 to the reader. Root and every other UID get `EACCES`, and each refusal logs UID and PID. |
| **3 · Nurse sign-in** | Which *person* is viewing? | scrypt-hashed local accounts, constant-time checks and decoy hashing for unknown IDs. Five failures lock an ID for 15 minutes. HttpOnly, SameSite=Strict session cookies. **The screen locks after 10 idle minutes**; background polling never extends a session. |
| **4 · Accountability** | Who *acted* on an alarm? | Sign-in, sign-out, failures, idle locks and every critical-alarm acknowledgement go to the audit log with user ID and ICU hour. Passwords are never logged. |

The bedside screen is deliberately display-only, with no buttons, links or forms. The research assistant has its own separate session. The [deployment guide](qnx-sepsis-mesh/DEPLOY.md#nurse-station-sign-in) lists the lab's limits: unencrypted service keys on disk, 30-day test certificates, and no second factor.

## Display and alarm design

The screens follow five colour-psychology rules, aimed at **reducing alarm fatigue rather than adding to it**.

| Rule | What it looks like |
|---|---|
| **Calm baseline** | Neutral header and panels. Colour is kept for meaning, so a stable patient looks quiet and an alert stands out. |
| **Escalation across several channels** | NORMAL: thin green-teal edge and an outlined ✓. WARNING: amber tint, heavier edge, bold type, a filled ! triangle. CRITICAL: solid red band, largest type, a !! octagon that pulses three times and stops, and a red frame around the screen. |
| **Never colour alone** | Each level has its own symbol, shape and wording, so it reads in greyscale and for colour-blind staff. Every text pair meets **WCAG AA** in all four palettes. |
| **Day/night palettes** | Morning, day, evening and night palettes follow the clock. Night cuts brightness and blue light, but the red alert stays the brightest thing on the screen. Pages load dark, so the screen never flashes bright at 3 a.m. |
| **Meaning beyond danger** | Normal reads as trust (steady green-teal), UNKNOWN as uncertainty (dashed violet), and paused or missing data as absence (grey, hatched). |

**The critical alarm is a notification, not a siren.** When Bed 01 enters CRITICAL, the nurse station plays **one** 1.3-second burst in the 3 + 2 rhythm used for high-priority medical alarms. It shows a banner that **one tap silences for the whole episode**. If nobody acknowledges it, one reminder plays every two minutes. Warnings never sound, and the bedside stays visual-only so the patient's room stays quiet. Each acknowledgement is audited (`AUTH acknowledged-critical user=… icu_hour=…`).

## What we measured

| Question | Result | Scope |
|---|---|---|
| Does the C export match Python? | [7,797 vectors](qnx-sepsis-mesh/README.md#model-export), max error 2.2 × 10⁻¹⁶, on QNX 8 and Windows | Numerical agreement |
| How well does the model rank hours? | [AUROC 0.8203 · average precision 0.1666](docs/analysis/lightgbm_training_report_v01.json) | Record-balanced Site A development split, 3,100 records, 118,851 hours |
| Do episodes reduce interruptions? | [4,672 → 2,408 notifications · 3,185 → 921 repeats](docs/analysis/lightgbm_monitor_a_tune_v01.md) | Same scores; the same 1,487 records alerted |
| Do both screens agree on two real QNX guests? | [All 12 hours on both displays](qnx-sepsis-mesh/tests/live_mesh_acceptance_v02.json) | Signed-in two-VM replay; stale values cleared |
| Is the kernel gate enforced? | Root and UID 1001 refused, monitoring UID served | [QNX loopback test](qnx-sepsis-mesh/tests/loopback.py) in QEMU |

**Why LightGBM?** On the same Site A data, our [first logistic model](research/08_first_model_diagnostics.md) scored 0.6824 AUROC before calibration and 0.5118 after it, because saturated scores tied. The calibrated LightGBM beat both and compiles to static C tables.

**The trade-off.** Delivered-hour utility fell from 0.0763 to 0.0285, because fewer notifications means fewer of them land in positive hours. Of 282 positive records, 244 were alerted at some point, and 1,243 alerted records had no positive label. A score on one screen cannot establish accuracy, lead time or clinical benefit.

## Try it

Everything below builds the **committed source** with QNX SDP 8.0 and boots diskless QNX guests in QEMU. You need no patient data, cloud key or VM.

```powershell
git clone https://github.com/pseudoanushka/1108_ignisia_ctrlCctrlV.git Jeevan
Set-Location Jeevan
python -m pip install cryptography
python -B submission/verify.py
```

Look for `GUEST QNX 8.0.0`, `COMPONENTS_OK 216`, `PLMS_OK`, `DEVICE_OK` and a synthetic hour-three score of `0.05407699`. To also run the browser checks (sign-in, lockout, alarm, idle lock, stale clearing and certificate separation):

```powershell
python -m pip install playwright
python -m playwright install chromium
python -B submission/verify.py --browser
```

The [verification guide](submission/README.md) covers prerequisites and the full two-VM VirtualBox demonstration.

## How we built it

- **Model.** We trained LightGBM on the [PhysioNet Challenge 2019](https://physionet.org/content/challenge-2019/1.0.0/) Site A development split, calibrated it, and [exported](qnx-sepsis-mesh/ml_pipeline) 100 trees to C11 with no heap allocation. We then [verified parity](qnx-sepsis-mesh/ml_pipeline) on Windows GCC and inside a QNX guest.
- **Runtime.** Five C11 programs, built with `qcc -Vgcc_ntox86_64` and packed into diskless `mkifs` images.
- **Transport.** OpenSSL over io-sock, with a separate CA per link generated by the packager.
- **Screens.** A dependency-free Python gateway with a strict CSP, served from the workstation. The JavaScript builds every element with `textContent`, so no HTML from the network is ever rendered.
- **Tests.** Diskless QEMU guests for components, inference, devices and transport; Playwright for both browser views; and a recorded two-VM VirtualBox acceptance run.

## Challenges we ran into

- **Qnet is gone in QNX 8.** We wanted the nurse guest to read `/net/bed_01/dev/sepsis/risk` as if it were local. We rebuilt that path as a local resource manager that proxies over mutual TLS.
- **A restarted worker must not double-count.** A new worker recomputes the newest hour on startup, so we made result handling idempotent (same hour + same score = heartbeat).
- **"Healthy" is not "fresh".** A worker can keep answering for an hour whose data has stopped arriving. We separated observation age from worker heartbeat.
- **Logistic regression saturated** and produced tied scores after calibration, which pushed us to LightGBM compiled to C.
- **Browsers block sound until someone taps the page.** The nurse screen shows "Alarm sound off · tap to enable" until the first touch, so an alarm is never silently muted.

## What's next

- Several beds per nurse station, and escalation to a second station when an alarm goes unacknowledged
- Independent-site evaluation of the model, and clinician review of alert timing
- Worst-case timing measurements on target hardware, and boot-time launch of every guest service
- Hardware-backed key storage and a second sign-in factor

## Repository map

| Directory | Contents |
|---|---|
| [qnx-sepsis-mesh/qnx_src](qnx-sepsis-mesh/qnx_src) | Resource manager, shared ring, compiled trees, worker, TLS bridge, fault probe |
| [qnx-sepsis-mesh/demo_scripts](qnx-sepsis-mesh/demo_scripts) | QNX startup, QPLMS config, packaging, display and research gateways |
| [qnx-sepsis-mesh/tests](qnx-sepsis-mesh/tests) | Synthetic inputs, QNX images, credential, transport, browser and two-VM checks |
| [qnx-sepsis-mesh/ml_pipeline](qnx-sepsis-mesh/ml_pipeline) | Model export and parity verification |
| [embedded](embedded) | C feature extraction, calibration interface, episode policy, training tools |
| [frontend_stiched](frontend_stiched) | Bedside, nurse sign-in, monitoring and research screens |
| [docs](docs) · [research](research) · [validation](validation) | Design notes, analysis reports, methodology |
| [submission](submission) | Verification runner, judge guide, video plan, Devpost text |

The project began as a [web application](docs/legacy/README.md). During the hackathon we built the QNX 8 runtime, native model export, two-guest transport, security layers and monitoring screens. The earlier `backend/` service is outside the monitoring path.

## Use and attribution

[MIT](LICENSE) covers the contributors' original software. The QNX SDK, third-party packages, research publications and [PhysioNet Challenge 2019](https://physionet.org/content/challenge-2019/1.0.0/) data keep their own terms. The repository includes synthetic tests and the compiled model source. Obtain SDK access and any optional datasets separately.
