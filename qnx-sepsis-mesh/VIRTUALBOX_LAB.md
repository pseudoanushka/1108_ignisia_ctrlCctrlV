# QNX 8 VirtualBox lab deployment

Deployment recorded 2026-12-14 (Asia/Calcutta). Both guests use virtio-net.
The model, calibration, policy and evaluation artifacts are unchanged.

| VM | Adapter 1: host-only / vtnet0 | Adapter 2: sepsis-lab / vtnet1 |
|---|---|---|
| bed_01 | VirtualBox Host-Only Ethernet Adapter; 192.168.56.10/24 | 10.0.0.1/24 |
| nurse_station | VirtualBox Host-Only Ethernet Adapter #2; 192.168.57.10/24 | 10.0.0.2/24 |

Windows host-only addresses are 192.168.56.1 and 192.168.57.1.
Both adapters have cable connected. Wi-Fi is not involved in these links.

## Persistent guest setup

Existing role bundles from `build/monitor` were transferred through SSH
without regenerating certificates. Files reside in `/data/opt/mesh`.
The QNX process-manager symlink `ln -sP /data/opt /opt` exposes `/opt/mesh`.
Ordinary `ln -s` cannot create this link at the image's root.
The bedside bundle also contains the installed SDK's x86-64 `plms` executable.
Private keys are mode 600; runtime executables are mode 700.

The generated `/proc/boot/start_net.sh` sources
`/data/var/etc/settings/network` before dropping network privileges.
The original file is preserved as `network.pre-mesh` on each guest.
The following commands were appended, using .1 for bed and .2 for nurse:

```sh
if_up -p -r 20 vtnet1
ifconfig vtnet1 inet 10.0.0.1 netmask 255.255.255.0 up
[ -e /opt ] || ln -sP /data/opt /opt
```

The existing HOSTNAME and IP_ADDR settings are preserved. These files passed
shell syntax checks. Restart persistence was subsequently verified on both
guests: host-only SSH, internal IPs and the `/opt` link returned without
manual reconfiguration. The guests were orderly shut down with `shutdown -b`
(which halts rather than reboots), then restarted through VirtualBox. For
future guest-initiated reboots use `shutdown -S reboot`.
Applications are started manually, not automatically on boot:

```sh
# Bedside, once per fresh guest/encounter:
export PATH=/opt/mesh:$PATH
on -d sh /opt/mesh/start_bed01.sh > /data/opt/mesh/start.log 2>&1

# Nurse:
on -d sh /opt/mesh/start_nurse.sh > /data/opt/mesh/start.log 2>&1
```

Do not start duplicate service instances. PLMS configuration validation requires
the absolute path `/opt/mesh/worker.conf`; the startup script now uses it.

## Verification performed

- Windows ping: both VMs, 2/2 replies each, zero loss.
- Nurse to bedside internal ping: 4/4 replies, zero loss.
- Password-authenticated SSH sessions succeeded on both guests, using
  `-m hmac-sha2-256-etm@openssh.com` for the Windows client workaround.
- Bedside resource manager, PLMS, ML worker and both TLS bridges are running.
- Nurse proxy and display bridge are running.
- `risk_bridge read` on nurse fetched the empty bedside snapshot over TLS.
- The Python `display.Feed` client, with strict certificate verification and
  TLS 1.3, returned `{"state":"waiting"}` from both real VM display endpoints.
- No patient feed, fault injection, model training or external B evaluation
  was run during this deployment. An empty snapshot does not test inference.

## Two-VM replay acceptance

The follow-up test on 2026-12-14 passed after restarting both guests and
manually restarting their services. `tests/live_mesh_acceptance_v01.json`
records the aggregate result; `tests/live_mesh_check.py` reproduces the
read-only acceptance check against running VMs.

The existing `build/sample.psv` was checked against the pinned Site A tune
manifest and original record hash, then transferred to bed_01. Only its first
12 hours were replayed, once, at five seconds per hour. No B records were read.
The first browser harness attempt failed before replay; its cleanup order and
handling of transient reads were corrected. The successful harness attached
during the same replay at hour 6 and observed updates through hour 12.

- Both final 12-hour histories, HR/MAP values and scores matched the saved
  QNX `capture.json` reference exactly; final displayed risk was 24.0%.
- Both roles displayed the expected risk, and nurse history contained 12 rows.
- Desktop and mobile widths had no horizontal overflow; no JavaScript page
  errors or developer controls were present.
- After replay ended, both browser views cleared measurements and history.
- The real QNX transport legs used strict mutual TLS; browser tests used local
  loopback HTTP. This does not verify remote-device browser enrollment.
- Bedside status showed 12 ingested hours, a fresh ML heartbeat and zero
  recorded ML restarts. Stale observations still cleared the UI despite that
  fresh worker heartbeat.

Screenshots and detailed local logs remain in ignored `build/` files.
The local display launcher serves `http://127.0.0.1:8767/` and
`http://127.0.0.1:8768/`; after this finite replay they report paused/stale.
The guest applications require manual startup after reboot. To replay another
encounter, restart the bedside guest first; never append a new encounter to
the old ring. Start the acceptance checker before launching telemetry.

Remaining acceptance work: remote-device HTTPS enrollment on the current
Wi-Fi address and manual fault injection. The development image's existing
password authentication has not been hardened or replaced. This is transport
and runtime acceptance on a bounded replay, not clinical validation.

## Signed-in replay and nurse tools, 2026-12-15

The newly deployed nurse bridge SHA-256 was
`a46661d7a03eb5c1d42fdb33b444849405b92a58bfefc3314167d9065a9ca819`.
The old executable and launcher were preserved on the guest. The lab uses
UID 2100 for both the readiness probe and nurse display reader. Set the
display key owner and permissions as shown in [DEPLOY.md](DEPLOY.md) when
provisioning a new guest. Root and UID 1001 were both denied by the live
proxy. UID 2100 read the snapshot successfully. The separate loopback
test uses a disposable UID 1000.

The repeat acceptance run used a disposable browser account and observed
hours 1–12 on both feeds. Final histories matched the previous QNX reference,
and stale clearing passed. See [the aggregate results](tests/live_mesh_acceptance_v02.json).
The deployed login was then checked separately on the workstation. Research
opened from the nurse screen, returned four cited points on imputation,
and parsed a synthetic scanned PDF in memory. Both sign-outs were checked.
The browser regression suite also exercised the retry after a failed alarm
acknowledgement and the idle lock. No guest fault was injected.

After a host restart, launch `demo_scripts/screens.py` and
`demo_scripts/nurse_gateway.py` in separate processes. The research link
uses port 8769 on the nurse display host. Restart both processes after a
password change. The Windows lab login and guest OS identities are separate.
