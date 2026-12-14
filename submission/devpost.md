# Jeevan | Sepsis monitoring on QNX 8

**Robotics & Medical**

## Elevator pitch

A QNX bedside monitor tracks how sepsis risk changes, keeps an active warning visible and gives nurses a reason for each repeat notification.

## Inspiration

If an ICU risk score stays high for six hours, should a monitor interrupt the nurse again just because a timer expired? We wanted the system to remember what it had already reported and distinguish a plateau from a new rise in risk.

## What we built

Jeevan replays hourly ICU observations across two QNX 8.0 x86-64 guests. The bedside shows trends, available measurements, rule-based screening and the current model estimate. An authenticated nurse station adds a 12-hour history. When observations stop, both views clear stale values. A separate workstation service supports paper retrieval and in-memory document reading.

## Why QNX

A QNX resource manager accepts observations, owns the episode state and publishes snapshots in shared memory. The manager starts at FIFO priority 60. A lower-priority round-robin worker reads the snapshot and computes 522 features for a calibrated, 100-tree LightGBM model compiled into C. The manager rejects results for the wrong encounter or hour. QPLMS supervises the worker. Screening can continue while an estimate is unavailable.

On the second guest, a resource manager checks the caller's effective UID through QNX before the proxy fetches the bedside snapshot. Three mutually authenticated TLS links separate guest communication from each display connection. The browser and research services run on the host. Cloud generation is optional and has no role in scoring.

## What we learned

On 3,100 Site A development records, record-balanced AUROC reached 0.8203 and average precision reached 0.1666. With the same scores, episode tracking reduced repeat model notifications from 3,185 to 921 compared with six-hour reminders. Both policies alerted the same 1,487 records. Delivered-hour utility fell from 0.0763 to 0.0285. Whether the reduced workload helps clinicians requires prospective evaluation.

## What changed during the event

We began with an earlier web application. During the hackathon we built the QNX runtime, native model export, shared-memory worker, episode handling, supervised recovery, authenticated transport, two monitoring views and guest verification suite.

## Try it

The [verification guide](https://github.com/pseudoanushka/1108_ignisia_ctrlCctrlV/blob/main/submission/README.md) builds the committed sources with QNX SDP 8.0 and boots QEMU without patient data. The full demonstration uses two VirtualBox guests. Direct QNX evidence includes `sepsis_rm.c`, `shared_ring.h`, `ml_predictor.c`, `risk_bridge.c` and `worker.conf` under `qnx-sepsis-mesh/`.

Jeevan is an offline research prototype. Next steps include independent-site evaluation of LightGBM, clinician review of alert timing and worst-case timing tests on target hardware.
