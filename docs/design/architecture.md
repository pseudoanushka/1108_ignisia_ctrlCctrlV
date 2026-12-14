# How one ICU hour reaches two screens

[Project overview](../../README.md) · [Build and verify](../../submission/README.md) · [Guest configuration](../../qnx-sepsis-mesh/VIRTUALBOX_LAB.md)

## The scheduling decision

A display request may be slow. A model process may restart. Neither operation belongs inside the code that accepts a new observation. The bedside resource manager updates screening and publishes a snapshot without making a network call or waiting for a model response. The worker reads shared memory and returns its score through a QNX device. This separates the work while keeping a single owner for the encounter.

| Process | Where | Responsibility |
|---|---|---|
| [telemetry_sim](../../qnx-sepsis-mesh/qnx_src/telemetry_sim.c) | Bedside QNX | Read one recorded hour, validate 40 fields and discard the outcome label |
| [sepsis_rm](../../qnx-sepsis-mesh/qnx_src/sepsis_rm.c) | Bedside QNX, launched FIFO 60 | Serve five device paths, run deterministic screening, own history and episode state |
| [ml_predictor](../../qnx-sepsis-mesh/qnx_src/ml_predictor.c) | Bedside QNX, round-robin 15 | Read a consistent snapshot, extract 522 features and evaluate 100 compiled LightGBM trees |
| [risk_bridge](../../qnx-sepsis-mesh/qnx_src/risk_bridge.c) | Both QNX guests | Authenticate peers, proxy the bedside read and check the nurse reader's effective UID |
| [Display gateways](../../qnx-sepsis-mesh/demo_scripts/screens.py) | Windows workstation | Fetch each role's snapshot, enforce freshness and serve monitoring pages |
| [Research gateway](../../qnx-sepsis-mesh/demo_scripts/nurse_gateway.py) | Windows workstation | Handle optional literature search and document reading in a separate process |

## QNX interfaces

```mermaid
sequenceDiagram
  participant T as Replay
  participant M as Bedside resource manager
  participant S as Shared ring
  participant W as ML worker
  participant N as Nurse proxy
  participant D as Nurse display reader
  T->>M: write /dev/sepsis/ingest
  M->>M: Check hour and apply rules
  M->>S: Publish snapshot
  M-->>T: Return without waiting for inference
  W->>S: Copy stable snapshot
  W->>M: write /dev/sepsis/result
  M->>M: Check generation and hour, update episode once
  D->>N: Open local risk path
  N->>N: Verify effective UID
  N->>M: Read through bedside TLS bridge
  M-->>N: Snapshot for this open
  N-->>D: Return authorized snapshot
```

**Shared memory stays inside the bedside guest.** The [ring](../../qnx-sepsis-mesh/qnx_src/shared_ring.h) holds 12 display samples and separate prior feature state for up to 24 hours. The manager marks a write with an odd sequence number, stores atomic words and publishes an even number. The read-only worker rejects an odd or changed sequence. It copies the snapshot and updates a private copy of the feature state.

**Device paths carry requests and results.** `resmgr_attach` exposes `ingest`, `result`, `risk`, `trend` and `status` under `/dev/sepsis/`. A mismatched hour or generation returns `ESTALE`. An identical same-hour score refreshes the worker heartbeat without duplicating an episode event.

**Failures have distinct meanings.** The worker polls at roughly 250 ms. If its latest response is older than two seconds or for a different hour, the manager withholds the current score and exposes the [rules](../../qnx-sepsis-mesh/qnx_src/rules.h). [QPLMS](../../qnx-sepsis-mesh/demo_scripts/worker.conf) supervises the worker. The display checks observation age independently against the larger of four seconds and three replay intervals, accounting for transit. A healthy worker cannot keep an old observation on screen. Worker downtime can leave hours unscored. Losing the manager ends this in-memory encounter.

## From score to notification

The [episode policy](../../embedded/monitor.c) starts after two consecutive scores at or above 0.05. While active, a rising, qualifying score must exceed the previous episode peak by at least 0.05 to escalate. Two consecutive scores below 0.03 close the episode. Gaps break streaks and six missing hours time it out. The six-hour cooldown flag has no global veto over new episodes or qualifying escalations.

A visible episode, a delivered model event and an audible critical alarm are three different things. The [nurse UI](../../frontend_stiched/icu.js) sounds on a critical rule state when audio is enabled. Acknowledgement is local to the workstation and leaves model state unchanged. The [workload figures](../analysis/lightgbm_monitor_a_tune_v01.md) count model events. We did not measure audible alarm burden.

## Network and trust boundaries

The nurse proxy `/net/bed_01/dev/sepsis/risk` is a local QNX resource manager. It uses `iofunc_client_info_ext` before fetching a snapshot. The lab assigns the reader UID 2100. The disposable test uses UID 1000. Three TLS 1.3 links use mutual authentication over io-sock, one between guests and one per display role. The local browser uses loopback HTTP. LAN browser access requires separate enrollment.

The nurse research tab has its own sign-in session. Retrieval is local. If generation is enabled, Groq receives the question and selected passages. The OCR worker handles uploads in memory, with no application-level file retention or path into prediction. Use synthetic documents and non-identifying questions. This lab shares one host and does not establish physical isolation, clinical safety, a worst-case response time or regulatory compliance.
