"""Isolated QNX component tests. Run from the repo root after make components."""
import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
from embedded.run_vm import run

log = run(Path(os.environ.get("QNX_MESH_QEMU", root / ".local_data/qemu-local/qemu-system-x86_64.exe")),
          root / "qnx-sepsis-mesh/build/components.ifs")
print(log)
if not all(marker in log for marker in ("GUEST QNX 8.", "COMPONENTS_OK 216", "PLMS_OK", "DEVICE_OK", "SHELL_OK")):
    raise SystemExit("component check failed")
