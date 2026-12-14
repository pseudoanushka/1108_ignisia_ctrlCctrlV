# Two-VM development replay

The five programs are sepsis_rm, telemetry_sim, ml_predictor, risk_bridge
and fault_probe. The Windows host exports the model and packages the guests.
All target programs are C11. No training data or credentials go into Git.

## Build on Windows

For a disposable build and QEMU demonstration, start with the
[submission guide](../submission/README.md). The following steps create
deployment bundles instead. The synthetic component fixtures ship under
`tests/fixtures/`. Use QNX SDP 8.0, Python with cryptography and QEMU.
Set `$env:QNX_MESH_QEMU` to the full path of `qemu-system-x86_64.exe`
unless it is installed under `.local_data/qemu-local/`. In PowerShell from the repository root run

```powershell
New-Item -ItemType Directory -Force qnx-sepsis-mesh/build | Out-Null
Push-Location qnx-sepsis-mesh/qnx_src
cmd.exe /d /q /c "call %USERPROFILE%\qnx800\qnxsdp-env.bat & make components"
Pop-Location
if ($LASTEXITCODE) { throw "Build failed" }
python -B qnx-sepsis-mesh/tests/check.py
if ($LASTEXITCODE) { throw "Guest checks failed" }
python -B qnx-sepsis-mesh/demo_scripts/package.py
```

The guest checks exercise the device with mock replies, compare 216 synthetic
snapshots with saved probabilities, parse scripts and dry-run the QPLMS config.
The minimal image omits slogger2 and may log a warning during the dry run.
The two-VM replay and actual fault injection are separate acceptance tests.

Packaging creates four private folders under **qnx-sepsis-mesh/build/monitor**.
Deploy bed_01 and nurse_station to QNX, bed_view and nurse_view to their
respective display workstations. Ignore old build/deploy folders from earlier
versions. An existing installation is protected against accidental rotation.
Use `python -B qnx-sepsis-mesh/demo_scripts/package.py --refresh-views`
to update just the monitoring UI and its Python handler while preserving
accounts and certificates. Explicit `--rotate` replaces all three CA pairs. Replace all
four folders together. Test credentials expire after 30 days. Limit access to
the unencrypted keys and use separate OS accounts or machines for the displays.
No observations are bundled. An explicit PSV is required for replay.

| Link | Source | Destination | Peer names |
|---|---|---|---|
| Internal ICU network | nurse_station 10.0.0.2 | 10.0.0.1 port 8443 | nurse-station.mesh / bed-01.mesh |
| Bed display | bed_view 192.168.56.1 | 192.168.56.10 port 9443 | bed-view.mesh / bed-display.mesh |
| Nurse display | nurse_view 192.168.57.1 | 192.168.57.10 port 9443 | nurse-view.mesh / nurse-display.mesh |

All three links use mutual TLS 1.3. Only the internal nurse proxy fetches
the bedside snapshot. The nurse display reads that proxy through its own
network. The signed-in nurse can acknowledge a critical alarm on the
workstation. This does not change QNX episode state. The display API cannot
switch beds, trigger replay or change model parameters.

## VirtualBox preparation

For the deployed QNX 8 `mkqnximage` guests, use the
[verified virtio setup](VIRTUALBOX_LAB.md). Those guests have **Adapter 1
host-only (`vtnet0`) and Adapter 2 internal (`vtnet1`)**. The em-driver
example below describes a different image layout; do not apply it to the
running lab VMs.

Use two powered-off copies of a bootable QNX 8 x86-64 development VM.
Each needs a writable /opt/mesh directory, a synchronized clock, entropy,
PCI server, io-sock, mods-pci.so, devs-em.so, ifconfig, ksh as /bin/sh,
on, slay, waitfor, slogger2, plms, libc, libm, libgcc_s, libsecpol, libslog2,
libsocket.so.4, libssl.so.3 and libcrypto.so.3. Use a dedicated development
image with permissions to attach paths, use shared memory and run FIFO 60.
Start slogger2 and random before the network stack. Verify /dev/random is
ready. Minimal images need libqcrypto, qcrypto-openssl-3.so and the SDK's
/etc/qcrypto.conf with `openssl-3 tags=*`. See tests/loopback.py.
Use a fresh guest without an existing PLMS service. The test IFS produced by
make components is a single-purpose test image.

Copy the **contents** of each role folder to /opt/mesh on its corresponding
guest via your trusted image provisioning channel. Keep each key on its own VM.
For the Windows lab use two distinct [host-only networks](https://docs.oracle.com/en/virtualization/virtualbox/7.1/user/networkingdetails.html).
In VirtualBox Network Manager create one with host address 192.168.56.1/24
and another with 192.168.57.1/24. Disable DHCP, bridging, forwarding and
Internet sharing for both. Check the adapter names using the first command
below and substitute the actual names. Keep NIC 1 on a separate internal
network shared only between these two guests. Disable additional adapters.
A single Windows host can access both networks in this lab. Physical
segmentation requires separately isolated workstations and network enforcement.

```powershell
$vbox = "$env:ProgramFiles\Oracle\VirtualBox\VBoxManage.exe"
& $vbox list hostonlyifs
$net = @{bed_01="VirtualBox Host-Only Ethernet Adapter"; nurse_station="VirtualBox Host-Only Ethernet Adapter #2"}
foreach ($vm in "bed_01","nurse_station") {
    & $vbox modifyvm $vm --nic1 intnet --intnet1 sepsis-lab --nictype1 82540EM --cableconnected1 on
    if ($LASTEXITCODE) { throw "Adapter setup failed" }
    & $vbox modifyvm $vm --nic2 hostonly --hostonlyadapter2 $net[$vm] --nictype2 82540EM --cableconnected2 on
    if ($LASTEXITCODE) { throw "Display adapter setup failed" }
    & $vbox startvm $vm
}
```

With pci-server already running, run the following on both guest consoles
as the replay owner. Skip io-sock startup when em0 is already configured.
For a running stack lacking these modules use `mount -T io-sock pci` then
`mount -T io-sock em` for missing modules only. See the
[QNX driver guide](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.io_sock/topic/start_io-sock.html).

```sh
cd /opt/mesh
chmod 600 key.pem display/key.pem
chmod 700 risk_bridge
io-sock -m pci -d em
ifconfig -a
```

Use the displayed adapter name if it differs from em0. On bed_01 run

```sh
ifconfig em0 inet 10.0.0.1 netmask 255.255.255.0 up
ifconfig em1 inet 192.168.56.10 netmask 255.255.255.0 up
chmod 700 sepsis_rm telemetry_sim ml_predictor fault_probe
sh start_bed01.sh
```

On nurse_station run

```sh
ifconfig em0 inet 10.0.0.2 netmask 255.255.255.0 up
ifconfig em1 inet 192.168.57.10 netmask 255.255.255.0 up
chmod 755 risk_bridge
chown 2100:2100 display/key.pem
chmod 600 display/key.pem key.pem
chmod 644 ca.pem cert.pem display/ca.pem display/cert.pem
sh start_nurse.sh
```

The nurse gateway reads /net/bed_01/dev/sepsis/risk on demand. This local
proxy requires a full-line read with a 4096-byte buffer. Each open fetches
one fresh line over TCP 8443 with TLS 1.3 and peer name checks. A transport
failure clears the display. The bridge exports the read-only risk snapshot.
Bedside reads also support /dev/sepsis/status and /dev/sepsis/trend.
Writes to ingest and result are local, owner-only, native binary structs.
Processes under that account are trusted. The worker maps history read-only
but shared account privileges do not provide a hostile-process sandbox.

### Kernel credential gate on the nurse risk channel

The nurse proxy admits exactly one monitoring account to the patient risk
channel. On every open, the resource manager asks the QNX microkernel for the
caller's credentials (`iofunc_client_info_ext`) and compares the effective uid
with that account. The kernel attaches these credentials to the message, so a
client cannot supply or forge them. Any other caller gets EACCES before a
byte is fetched, and that includes root unless root is the monitoring account.
Each denial is logged with the caller's uid and pid. The channel's POSIX mode
stays 0400, owned by the same account.

`start_nurse.sh` selects the dedicated numeric lab UID 2100. Both the
readiness probe and display reader run with that UID. Reserve it for this
purpose on the guest. Keep the internal key root-only, and allow UID 2100
to read the display key. Restrict any copied archives containing keys to
mode 600. Verify the path with `on -u 2100:2100 ./risk_bridge read`.
The proxy launched directly with `./risk_bridge nurse` defaults to its own uid. To dedicate an account, start
the proxy as `./risk_bridge nurse <uid>` and run the nurse-display reader
under that uid. Interactive shells and other local accounts are then refused
at the kernel boundary, whatever the web gateway does. The loopback check
boots a guest and verifies that root and uid 1001 are refused while uid 1000
is served. The gate controls access to one path. It is not a full security
policy: a compromised monitoring account can still read the channel.

## Open the monitoring displays

### Nurse station sign-in

The bedside screen is device-trusted and shows only its own bed. The nurse
station aggregates the hourly bed history, so it shows no patient data until a
monitoring account signs in. It refuses to start without at least one account.
Create accounts on the nurse display workstation itself:

```powershell
python -B qnx-sepsis-mesh/build/monitor/nurse_view/display.py --add-user nurse.a
```

The command prompts twice for a password of at least 10 characters. It
writes users.json next to display.py, storing only a per-account salt and an
scrypt hash. Packaging never includes users.json, and Git ignores it. Run the
same command to reset a password. Restart both Windows gateways to reload
the accounts. The research tab uses the same account list with independent
sessions and a separate sign-out. Sign out on both tabs at shift change.

- Without a session, the screen shows the sign-in page and the observation
  API returns 401. Polling never extends a session.
- A session cookie is HttpOnly and SameSite=Strict, plus Secure over the
  HTTPS screens. The server keeps only a hash of each session token.
- Sign-in, sign-out, activity and alarm-acknowledgement requests must carry this display's own
  Origin and a JSON body.
- Touch, pointer, wheel or keyboard input counts as activity. After 9 idle
  minutes the screen warns; at 10 it locks back to the sign-in page.
  Sessions also end after 12 hours.
- Five failed attempts for one user ID lock that ID for 15 minutes. All
  sign-ins are limited to 20 per minute. Unknown IDs take the same hashing
  time as real ones, and errors don't reveal which part was wrong.
- Each sign-in, failure, lockout, sign-out and idle lock is written to the
  gateway's stderr with a timestamp and user ID. Passwords are never logged.

This sits above the kernel credential gate below. The gate decides which QNX
process may read the risk channel; sign-in decides which person may view it.
Accounts are local to one workstation. There is no central directory, no
password recovery and no second factor.

### Display colour and alarm design

The screens follow five colour-psychology rules, documented at the top of
frontend_stiched/icu.css:

1. **Calm baseline.** The header and panels are neutral, and colour is kept
   for meaning. A stable patient looks quiet, so an alert stands out.
2. **Arousal gradient.** Each level raises several channels at once:
   - NORMAL: thin steady edge and an outlined ✓ circle.
   - WARNING: amber tint, heavier edge, bold type and a filled ! triangle.
   - CRITICAL: saturated red fill, largest type, a !! octagon that pulses
     three times, and a red frame around the screen.
3. **Never colour alone.** Every level and state has its own glyph, shape and
   wording, so it reads in greyscale and for colour-blind staff. Every text
   pair meets WCAG AA in all four phases.
4. **Circadian phases.** The palette follows the clock: morning
   06:00–09:00, day 09:00–18:00, evening 18:00–22:00, and night. Evening and
   night cut brightness and blue light, but the red alert stays the brightest
   area on a dark screen. Pages load in the night palette, so the screen
   never flashes bright at 3 a.m.
5. **Meaning beyond danger.** Normal reads as trust (steady green-teal),
   UNKNOWN as uncertainty (dashed violet), and missing, paused or unreachable
   data as absence (grey, hatched, desaturated readings).

The operating system's reduced-motion setting turns off all animation.

**Critical alarm (nurse station only).** When Bed 01 enters CRITICAL, the
nurse station shows a notification and plays one 1.3-second burst of five
tones in the 3 + 2 rhythm used for high-priority medical alarms. It never
rings continuously:

- While nobody acknowledges it, the burst repeats once every two minutes.
- Tapping the notification sends an acknowledgement. Once the gateway
  confirms it, the screen silences the episode and shows the time. A failed
  request leaves the reminder active and offers a retry.
- A new episode, after the patient has left CRITICAL, raises the alarm again.
- Paused or unreachable data neither raises nor clears an alarm.
- Each acknowledgement is posted to /api/ack and written to the audit log
  with the nurse's user ID and the ICU hour, for example
  `AUTH acknowledged-critical user=nurse.a icu_hour=12`.

Warnings never sound. The bedside screen escalates visually only, which
keeps the patient's room quiet and the bedside page free of controls.
Browsers allow sound only after a tap on the page, so the header shows
"Alarm sound off · tap to enable" until the first touch after sign-in.

### Two simultaneous screens

From the repo root run `python -B qnx-sepsis-mesh/demo_scripts/screens.py`
for two local monitors. Open both printed loopback URLs in separate windows.
For separate devices run the following on the gateway with Python and
cryptography installed. Substitute its current private IPv4 address.

```powershell
python -B qnx-sepsis-mesh/demo_scripts/screens.py --lan 10.120.69.76
```

This binds both HTTPS listeners to one interface. Append
`--nurse 192.168.57.1` to bind the nurse listener to a second configured
private interface. Neither mode changes firewall or routing rules.
Keep inbound access limited to authorized viewing devices on trusted networks.
The host must still reach the QNX guest interfaces listed above.

1. The launcher prints a private enrollment directory under build/screens.
   Verify its monitor-ca.crt through a trusted channel and trust it for server
   authentication in the dedicated viewing profile. Use managed test devices.
2. Import bed.p12 on the bedside device and nurse.p12 on the nurse device.
   Use the corresponding password from the local role-password.txt file,
   communicated separately. Never share the whole folder or server keys.
3. Open the printed HTTPS URLs on ports 8767 and 8768 respectively. Select
   the matching identity if prompted. Never bypass browser trust errors.
   A browser with client certificate support is required.
4. Stop the foreground launcher with Ctrl+C. Credentials last 30 days.
   For rotation, stop the launcher, securely archive the enrollment directory
   outside the active path and restart. Re-enroll both screens and remove old
   trust. Changing host IP also requires new enrollment.

Run `python -B qnx-sepsis-mesh/tests/screens_check.py` for simultaneous
browser and cross-role rejection checks with disposable certificates.

### Nurse research gateway

A separate reference service for the nurse workstation: paper retrieval and
local document OCR only. It is a research novelty, deliberately isolated from
the sepsis path. It never reads the telemetry, the QNX bridge or the patient
ring, runs as its own process on its own port, and shares no server with the
monitoring displays. Retrieval and OCR are local; only the question and the
already-retrieved paper excerpts leave for Groq. Build the page-bound index
once with `python -B qnx-sepsis-mesh/demo_scripts/nurse_index.py`. With the
repository Python dependencies, the local OCR deps and a GROQ_API_KEY in .env,
from the repository root run

```powershell
$env:NURSE_PROJECT_ROOT = (Get-Location).Path
python -B qnx-sepsis-mesh/demo_scripts/nurse_gateway.py
```

Open **Research & OCR** from the signed-in nurse screen or visit the printed
loopback URL on port 8769. Use the same nurse credentials to sign in again.
The monitor continues polling in its own tab. The research service uses
the local users.json from the nurse display folder. Its separate session
is required for research questions and document uploads. The page serves
frontend_stiched/nurse_assistant.html with its own CSS and JavaScript. The
server enforces same-origin requests, a strict content security policy,
no-store responses, an 8-request-per-minute limit and the upload size and
page caps. Answers are grounded citations with the exact evidence sentence;
OCR returns lines, confidences and conservative candidate values, stores
nothing and adds nothing to monitoring. For a private nurse interface append
`--lan <private IPv4> --tls-folder <screens.py enrollment folder>` to bind
with the enrolled nurse identity over mutual TLS. Without generation the
gateway still returns retrieved source excerpts. For a fresh install, run
`python -m pip install --target .local_data/nurse_deps -r qnx-sepsis-mesh/nurse-requirements.txt`
from the repository root. The worker loads those local ONNX files explicitly.
OCR results are transient. Clear the document after review. No OCR files or
results are sent to the RAG provider. Only enter non-identifying research
questions. The chatbot checks citation indices and displays the original
passage, but the user still needs to verify that the passage supports the claim.

### Single local workstation per role

Use Python 3.11+ on the display computers. Run one role per workstation.
For a local two-window lab demonstration, run these in separate PowerShell
terminals from the repository root.

```powershell
python -B qnx-sepsis-mesh/build/monitor/bed_view/display.py
python -B qnx-sepsis-mesh/build/monitor/nurse_view/display.py
```

Open [bedside](http://127.0.0.1:8767/) and [nurse station](http://127.0.0.1:8768/)
on their respective workstations. Create a nurse account first and sign in
on the nurse station; see [Nurse station sign-in](#nurse-station-sign-in). HTML files require their gateway. The
browser uses loopback HTTP only. The gateway authenticates the QNX guest via
TLS. Local OS access is trusted. Do not expose or reverse-proxy the loopback
ports. The bedside is device-trusted and nurse sign-in uses local demo accounts.

The guest launchers start without a dataset. To replay one authorized Site A
record from a separate bedside console after startup, run
`/opt/mesh/telemetry_sim /absolute/path/to/record.psv 1`. The simulator
discards the label and substitutes a local ID. The display gateway drops
the ID, execution time and ring metadata. The page clears readings on
failure or after the larger of four seconds and three replay intervals
without a new row. A model heartbeat does not extend the observation age.

## Repeatable local checks

With the build and all four bundles in place, the private A manifest kit,
Site A data and Playwright Chromium installed, run

```powershell
python -B qnx-sepsis-mesh/tests/capture.py
python -B qnx-sepsis-mesh/tests/loopback.py
python -B qnx-sepsis-mesh/tests/display_check.py
```

The first script processes 12 hours from a hash-checked Site A tune record
in a diskless QNX guest. The second checks that the compiled bedside bridge,
nurse proxy and both display listeners reproduce the snapshot over io-sock
and mutual TLS, with temporary keys and alias addresses on one QNX guest.
It does not exercise physical adapters. The third uses the captured payload
on temporary local TLS endpoints and checks both browser layouts, credential isolation, HTTP
restrictions and data expiry. Files in build including the capture, serial
logs, IFS images and screenshots are private. Never distribute that directory.

## Security review scope

Local regression tests confirm strict certificate verification, rejection
of swapped display credentials, cross-origin requests, unexpected hosts,
POST requests and unlisted routes. Responses disable storage and framing.
The gateway validates the history sequence, missing-score state and current
values before releasing a fixed set of fields. No display accepts HTML from
the transport. A missing measurement is separate from an unavailable feed.

These checks cover the isolated development setup. Anyone with access to
the local display account can read its data, and anyone with its private
key can impersonate that workstation. The QNX bridge handles one connection
at a time. Concurrent load, availability under sustained traffic, certificate
revocation and isolation between real network interfaces remain unverified.

## Manual two-VM acceptance checks

1. Compare local and remote risk for matching ICU hours. Expect brief fallback
   while each new row awaits scoring. After replay ends confirm both pages
   clear. Reboot the bedside VM before another encounter.
2. After 12 rows, run `sh /opt/mesh/inject_fault.sh` on the bedside guest
   while the score is fresh. This deliberately kills the single identified
   ml_predictor. Confirm PID change, ring_count 12, continued hour progression
   and resumed scoring. first_fallback_ms of -1 means no fallback was observed.
   Recovery time includes process launch and polling. The QPLMS retry delay
   is 10 ms with five retries. No recovery latency guarantee has been measured.
3. Check stale mode separately during a worker pause longer than two seconds.
   A fresh heartbeat restores AI mode. The manager only advances v02 once per
   scored hour. Deduplicate delivered flags by encounter and ICU hour.
4. Disconnect the internal link and check the nurse view clears while bedside
   processing continues. Restore the link and verify fresh remote reads.
5. For an authorized single historical Site A replay, use
   `sh start_bed01.sh /absolute/path/to/record.psv 1` on a fresh guest.
   The second argument is seconds per hour. Very short intervals can skip
   scoring because the worker polls every 250 ms. The simulator replaces
   the record identifier with 1, preserves NaNs and discards SepsisLabel.

## Interpretation limits

Alarm levels are project-specific demonstration rules. SIRS and qSOFA
are counts of observed positive criteria with separate known counts.
Missing GCS remains unknown. Incomplete negative screens show UNKNOWN.
The shock flag is a heuristic. The ML score and episode event are separate
from the rule level. wcet_us is the observed maximum ingest processing time
including publication, excluding dispatch and inference. It is not a proven
worst-case bound. This prototype has no clinical deployment validation.
