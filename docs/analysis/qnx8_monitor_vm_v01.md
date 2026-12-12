# First QNX 8 LightGBM monitor VM check

QNX 8.0.0 x86pc booted under Windows QEMU 11.1.93, TCG, CPU max, one
virtual CPU, 512 MiB RAM, no disk and no network. The guest ran the native
monitor tests and replayed synthetic observations with model `e23dcf28`.

| Guest check | Result |
|---|---:|
| Unit tests | Passed |
| Synthetic rows compared | 216 |
| Event mismatches across six flags | 0 |
| Maximum absolute raw probability error | 2.78e-17 |
| Maximum absolute calibrated error | 1.11e-16 |
| State bytes per encounter | 6,992 |
| Warm-up rows | 216 |
| Timed rows | 4,320 |
| Guest elapsed time | 2,691,641,594 ns |
| Guest mean per row | 623.065 microseconds |

The guest monotonic clock covered 20 batches, including encounter resets,
feature extraction, inference, calibration and episode updates. The timer
excluded input parsing and serial output. The measured state size excludes
the shared model, code, process overhead and stack. Boot diagnostics included
a PCID performance warning. This single emulated mean cannot establish a
worst-case deadline or hardware latency. No patient records entered the VM.

The scripted rebuild passed the same checks with identical errors and
state size. Its 4,320 timed rows took 1,696,453,828 ns (392.698 microseconds
per row). The variation reinforces the limits of emulated timing.

Rebuilt image SHA-256
`40fae89f306178a3553e7c5c2a33524c84e73e94960150d4095fbbaf57558c59`.
First measured image SHA-256
`82dacd48d38283df5745c8684872646a9d83c7d6038927c09d2c47dcd63b1019`.
Rebuilds can change the digest. See [VM instructions](../../embedded/MONITOR.md)
and the separate [A-tune evaluation](lightgbm_monitor_a_tune_v01.md).
