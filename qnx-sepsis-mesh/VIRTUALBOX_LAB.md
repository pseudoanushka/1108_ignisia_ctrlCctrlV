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
shell syntax checks. Reboot persistence has **not yet been exercised**.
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

Next acceptance steps: verify persistence through a controlled reboot, restart
services, run an explicitly selected replay, and check both browser dashboards.
Fault injection remains a separate manual developer test. The development
image's existing password authentication has not been hardened or replaced.
