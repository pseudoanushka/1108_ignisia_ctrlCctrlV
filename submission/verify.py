"""Build the committed QNX demo in isolation. No deployed VM or dataset needed."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
MESH = "qnx-sepsis-mesh"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qemu", type=Path, help="Path to qemu-system-x86_64.exe")
    parser.add_argument("--browser", action="store_true", help="Also check the two display roles with Chromium")
    parser.add_argument("--screenshots", type=Path, help="New folder for the synthetic browser screenshots")
    args = parser.parse_args()
    if args.screenshots and (not args.browser or args.screenshots.exists()):
        parser.error("--screenshots requires --browser and a new output directory")
    qemu = args.qemu or Path(os.environ.get("QNX_MESH_QEMU") or
                             shutil.which("qemu-system-x86_64") or
                             ROOT / ".local_data/qemu-local/qemu-system-x86_64.exe")
    qemu = qemu.resolve()
    if not qemu.is_file():
        parser.error("Install x86-64 QEMU and pass --qemu with the executable path")
    if not (Path(os.environ["USERPROFILE"]) / "qnx800/qnxsdp-env.bat").is_file():
        parser.error("Expected the Windows QNX SDP 8.0 environment in %USERPROFILE%\\qnx800")
    env = dict(os.environ, QNX_MESH_QEMU=str(qemu))
    env.pop("PYTHONOPTIMIZE", None)  # The guest harnesses use Python assertions.
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    print("Verifying committed sources at", commit, flush=True)
    with TemporaryDirectory(prefix="jeevan-") as temp:
        work = Path(temp)
        archive = work / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", archive, commit, "--",
                        MESH, "embedded", "validation", "frontend_stiched/icu*",
                        "frontend_stiched/login.js"], cwd=ROOT, check=True)
        with ZipFile(archive) as source:
            source.extractall(work)
        mesh = work / MESH
        (mesh / "build").mkdir()
        # Keep the SDP environment local to the native build.
        (mesh / "qnx_src/verify.cmd").write_text(
            '@echo off\ncall "%USERPROFILE%\\qnx800\\qnxsdp-env.bat" || exit /b 1\n'
            'make components || exit /b 1\n', encoding="ascii")
        subprocess.run(["cmd.exe", "/d", "/q", "/c", r".\verify.cmd"], cwd=mesh / "qnx_src", check=True)

        def run(script, *options):
            print("\nRunning", script, flush=True)
            subprocess.run([sys.executable, "-B", mesh / script, *options],
                           cwd=work, env=env, check=True)

        run("tests/check.py")
        run("tests/capture.py", "--synthetic")
        run("tests/loopback.py")
        if args.browser:
            run("demo_scripts/package.py")
            run("tests/display_check.py")
            run("tests/screens_check.py")
            if args.screenshots:
                args.screenshots.mkdir(parents=True)
                # Normal views, the nurse sign-in, and the critical alarm state
                # that the browser test injects on the synthetic replay.
                for shot in sorted((mesh / "build").glob("*.png")):
                    shutil.copyfile(shot, args.screenshots / shot.name)
    print("PASS | QNX 8 components, inference, TLS and reader permissions" +
          (" plus browser checks" if args.browser else ""))


if __name__ == "__main__":
    main()
