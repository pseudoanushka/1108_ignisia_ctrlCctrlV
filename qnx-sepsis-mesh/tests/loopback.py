"""Exercise the compiled bridge in one diskless guest with temporary credentials."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

mesh = Path(__file__).resolve().parents[1]
build = mesh / "build"
sys.path.insert(0, str(mesh.parent))
sys.path.insert(0, str(mesh / "demo_scripts"))
from embedded.run_vm import run
from package import pair

base = (mesh / "tests/components.build").read_text().split("\nplms\n")[0]
image = base.replace("20m", "48m") + """
libssl.so.3
libcrypto.so.3
libsocket.so.4
libz.so.2
libexpat.so.2
libjail.so.1
libqh.so.1
libqcrypto.so.1.0
qcrypto-openssl-3.so
slogger2
[perms=0444] /etc/qcrypto.conf={
openssl-3 tags=*
}
rtc
random
waitfor
io-sock
ifconfig
risk_bridge=../risk_bridge
read_display=./read_display
cred_check=./cred_check
[perms=0400] /dev/sepsis/risk=./line
[perms=0400] /bed/ca.pem=./bed/ca.pem
[perms=0400] /bed/cert.pem=./bed/cert.pem
[perms=0400] /bed/key.pem=./bed/key.pem
[perms=0400] /nurse/ca.pem=./nurse/ca.pem
[perms=0400] /nurse/cert.pem=./nurse/cert.pem
[perms=0400] /nurse/key.pem=./nurse/key.pem
check={
    rtc hw
    slogger2 &
    waitfor /dev/slog2 2
    random &
    waitfor /dev/random 5
    io-sock &
    waitfor /dev/socket 4
    ifconfig lo0 10.0.0.1 netmask 255.255.255.0 up
    ifconfig lo0 alias 192.168.56.10 netmask 255.255.255.0
    ifconfig lo0 alias 192.168.57.10 netmask 255.255.255.0
    cd /bed
    risk_bridge bed &
    risk_bridge bed-display &
    cd /nurse
    risk_bridge nurse &
    proxy=$!
    waitfor /net/bed_01/dev/sepsis/risk 4
    risk_bridge read && echo BRIDGE_OK
    risk_bridge nurse-display &
    risk_bridge pause
    cd /bed-view
    read_display bed && echo BEDSIDE_OK
    cd /nurse-view
    read_display nurse && echo STATION_OK
    cd /nurse
    kill $proxy
    risk_bridge pause
    risk_bridge nurse 1000 &
    waitfor /net/bed_01/dev/sepsis/risk 4
    cred_check
    echo MONITOR_COMPLETE
}
"""
with tempfile.TemporaryDirectory(dir=build) as d:
    folder = Path(d)
    pair(folder / "bed", folder / "nurse", "bed-01.mesh", "nurse-station.mesh")
    for role in ("bed", "nurse"):
        pair(folder / role / "display", folder / (role + "-view"),
             role + "-display.mesh", role + "-view.mesh")
        for sub in (role + "/display", role + "-view"):
            for key in ("ca", "cert", "key"):
                image += f"[perms=0400] /{sub}/{key}.pem=./{sub}/{key}.pem\n"
    data = json.loads((build / "capture.json").read_bytes())
    (folder / "line").write_bytes(json.dumps(data).encode()+b"\n")
    (folder / "net.build").write_text(image)
    (folder / "net.cmd").write_text(
        '@echo off\ncall "%USERPROFILE%\\qnx800\\qnxsdp-env.bat"\n'
        'qcc -Vgcc_ntox86_64 -std=c11 -D_QNX_SOURCE -Wall -Wextra -Werror '
        '../../tests/read_display.c -lssl -lcrypto -lsocket -o read_display || exit /b 1\n'
        'qcc -Vgcc_ntox86_64 -std=c11 -D_QNX_SOURCE -Wall -Wextra -Werror '
        '../../tests/cred_check.c -o cred_check || exit /b 1\n'
        'mkifs net.build net.ifs\n')
    subprocess.run(["cmd.exe", "/d", "/q", "/c", r".\net.cmd"], cwd=folder, check=True)
    qemu = Path(os.environ.get("QNX_MESH_QEMU", mesh.parent / ".local_data/qemu-local/qemu-system-x86_64.exe"))
    log = run(qemu, folder / "net.ifs")
    if log.count(json.dumps(data)) != 3 or not all(
            k in log for k in ("BRIDGE_OK", "BEDSIDE_OK", "STATION_OK", "GATE_OK",
                               "denied risk read uid 0 ", "denied risk read uid 1001 ")):
        print("\n".join(s for s in log.splitlines() if "icu_hour" not in s))
        raise SystemExit("bridge check failed")
    print("QNX io-sock loopback: nurse proxy and both display TLS payloads matched")
    print("QNX credential gate: root and uid 1001 refused (EACCES), monitoring uid 1000 served")
