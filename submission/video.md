# Jeevan · Three-minute demo

**Target cut 2:50** · English narration · Show the actual QNX guest and both displays. Keep the replay label visible. The [official rules](https://qnx.devpost.com/rules) call for a public YouTube video under three minutes. Use original footage and audio. Omit third-party marks and copyrighted material unless cleared.

## 0:00–0:17 · The first question

**Shot** Open on the bedside risk curve. Let two successive hourly points appear. Pause on the second. Bring up the title *Jeevan | QNX 8*.

> Sepsis is life-threatening. The body's response to infection can damage its own organs. Now imagine this ICU bed. Risk rises. The monitor alerts. An hour later, risk is still high. Should it interrupt you again?

## 0:17–0:40 · Why QNX

**Shot** Show `uname -a` on the bedside guest, then `cat /dev/sepsis/status`. Cut to the two priority values alongside their actual process names.

> Jeevan runs on QNX 8. A new observation needs immediate attention. A prediction takes computation. A research question may wait on the internet. We give bedside processing higher priority and keep research requests off the bedside machine.

## 0:40–1:06 · Follow one hour

**Shot** Walk the [architecture diagram](../README.md#follow-one-observation) from ingest to shared memory and back. Show `pidin ar` filtered to `sepsis_rm` and `ml_predictor`. Highlight the generation and hour checks in `result()`.

> Our QNX resource manager checks each hour, runs screening rules and publishes a snapshot in shared memory. A lower-priority worker reads it and runs LightGBM in C. The manager rejects late scores. If the worker stalls, screening continues. QNX supervises the worker while the manager remembers the episode.

## 1:06–1:36 · The difference between risk and an interruption

**Shot** Use two successive cards, each held long enough to read. First show *Site A development · 3,100 records · AUROC 0.820 · average precision 0.167*. Then show *4,672 → 2,408 notifications · 3,185 → 921 repeats · delivered utility 0.076 → 0.029*.

> On the same development hours, our first logistic model scored point six eight AUROC before calibration. LightGBM reached point eight two. We then separated a visible warning from an interruption. A plateau stays visible. A sharp rise can trigger another notification. Compared with six-hour reminders, repeat notifications fell by 71 percent. The same records received alerts, though delivered utility fell.

## 1:36–1:59 · Show one prediction

**Shot** Show the real QEMU output from `python -B submission/verify.py`. Hold on `GUEST QNX 8.0.0` and the synthetic hour-three comparison. Then clearly cut to *Separate Site A replay · accelerated · two QNX guests*. On that replay the bedside display reaches **24.0% at hour 12**.

> Watch hour three. QNX and the reference both give five point four percent on synthetic input. That checks the implementation. Now, a separate recorded ICU stay on two QNX machines. At hour twelve, the estimated risk is twenty-four percent. This is a research prototype.

## 1:59–2:26 · Show the other side

**Shot** Put the two screens side by side at the same hour. Move to the nurse history. Cut to the credential-gate test result and then the stale screen, with the wait trimmed.

> The nurse station runs a second QNX guest. Its proxy checks the reader's identity with the kernel before fetching data over mutually authenticated TLS. The nurse sees twelve hours of history. When observations stop, both screens clear stale values, even while the worker keeps running.

## 2:26–2:43 · Research on a separate path

**Shot** Open Research & OCR. Use a public question about missing values, expand one citation and read a synthetic document. Clear it. Keep any sign-in and credentials off camera.

> On the nurse workstation, the research tool cites its sources. The document reader extracts text locally in memory. Neither writes to the prediction system.

## 2:43–2:50 · Close

**Shot** Return to the two guests and title. End on *Offline research prototype · QNX 8 · Robotics & Medical*.

> With QNX, Jeevan keeps risk visible and gives each interruption a reason.

## Recording notes

- Capture the screens before recording voice-over. Record the minute-long two-VM replay once, then edit it into the indicated shots. Never append a second encounter to a populated bedside ring.
- Keep the two examples distinct. The synthetic test ends at 5.2% in hour 12. Only the pinned Site A example ends at 24.0%. If filming synthetic input alone, replace the Site A sentence with “On both displays, the same synthetic hour-three score rounds to five point four percent.”
- A single prediction cannot establish accuracy. AUROC describes ranking on the development split. Numerical parity checks the export. The alarm sound is triggered by a critical screening rule, independently of model notifications.
- The aggregate development figures refer to [LightGBM on Site A](../docs/analysis/lightgbm_training_report_v01.json), [our first logistic fit](../research/08_first_model_diagnostics.md) and [the episode comparison](../docs/analysis/lightgbm_monitor_a_tune_v01.md). Do not substitute another model's external results.
- Medical context follows the [WHO sepsis overview](https://www.who.int/news-room/fact-sheets/detail/sepsis). Include the [benchmark attribution](https://physionet.org/content/challenge-2019/1.0.0/) and the repository link in the video description.
