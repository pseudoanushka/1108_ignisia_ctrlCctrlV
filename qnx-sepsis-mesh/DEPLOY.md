# Two-VM development replay

The five programs are sepsis_rm, telemetry_sim, ml_predictor, risk_bridge
and fault_probe. The Windows host exports the model and packages the guests.
All target programs are C11. No training data or credentials go into Git.

## Build on Windows

Use the existing local synthetic monitor fixtures, QEMU, QNX SDP 8.0 and
Python with cryptography installed. In PowerShell from the repository root run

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

Packaging creates **qnx-sepsis-mesh/build/deploy/bed_01** and
**qnx-sepsis-mesh/build/deploy/nurse_station**. Each invocation replaces both
30-day test identities. Deploy the pair together. Protect these local folders
and keep the unencrypted development keys private. The CA signing key is discarded.
The bundled synthetic PSV contains 72 hours and a discarded placeholder label.

## VirtualBox preparation

Use two powered-off copies of a bootable QNX 8 x86-64 development VM.
Each needs a writable /opt/mesh directory, a synchronized clock, entropy,
PCI server, io-sock, mods-pci.so, devs-em.so, ifconfig, ksh as /bin/sh,
on, slay, waitfor, slogger2, plms, libc, libm, libgcc_s, libsecpol, libslog2,
libsocket.so.4, libssl.so.3 and libcrypto.so.3. Use a dedicated development
image with permissions to attach paths, use shared memory and run FIFO 60.
Use a fresh guest without an existing PLMS service. The test IFS produced by
make components is a single-purpose test image.

Copy the **contents** of each role folder to /opt/mesh on its corresponding
guest via your trusted image provisioning channel. Keep each key on its own VM.
Use a single internal adapter on each VM. For existing VMs with these names,
configure adapter 1 in PowerShell using [VBoxManage](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/vboxmanage.html).

```powershell
$vbox = "$env:ProgramFiles\Oracle\VirtualBox\VBoxManage.exe"
foreach ($vm in "bed_01","nurse_station") {
    & $vbox modifyvm $vm --nic1 intnet --intnet1 sepsis-lab --nictype1 82540EM --cableconnected1 on
    if ($LASTEXITCODE) { throw "Adapter setup failed" }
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
chmod 600 key.pem
chmod 700 risk_bridge
io-sock -m pci -d em
ifconfig -a
```

Use the displayed adapter name if it differs from em0. On bed_01 run

```sh
ifconfig em0 inet 10.0.0.1 netmask 255.255.255.0 up
chmod 700 sepsis_rm telemetry_sim ml_predictor fault_probe
sh start_bed01.sh
```

On nurse_station run

```sh
ifconfig em0 inet 10.0.0.2 netmask 255.255.255.0 up
sh start_nurse.sh
```

The nurse polls /net/bed_01/dev/sepsis/risk once per second. This local
proxy requires a full-line read with a 2048-byte buffer. Each open fetches
one fresh line over TCP 8443 with TLS 1.3 and peer name checks. A transport
failure produces REMOTE_UNAVAILABLE. The bridge exports only risk.
Bedside reads also support /dev/sepsis/status and /dev/sepsis/trend.
Writes to ingest and result are local, owner-only, native binary structs.
Processes under that account are trusted. The worker maps history read-only
but shared account privileges do not provide a hostile-process sandbox.

## Acceptance checks for the next session

1. Compare local and remote risk for matching ICU hours. Expect brief fallback
   while each new row awaits scoring. Inspect sample_ms_ago independently of
   worker liveness. After replay ends the worker keeps reporting the final
   hour. Reboot the bedside VM to clear the encounter before another replay.
2. After 12 rows, run `sh /opt/mesh/inject_fault.sh` on the bedside guest
   while the score is fresh. This deliberately kills the single identified
   ml_predictor. Confirm PID change, ring_count 12, continued hour progression
   and resumed scoring. first_fallback_ms of -1 means no fallback was observed.
   Recovery time includes process launch and polling. The QPLMS retry delay
   is 10 ms with five retries. No recovery latency guarantee has been measured.
3. Check stale mode separately during a worker pause longer than two seconds.
   A fresh heartbeat restores AI mode. The manager only advances v02 once per
   scored hour. Deduplicate delivered flags by encounter and ICU hour.
4. Disconnect the internal link and check REMOTE_UNAVAILABLE while bedside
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
