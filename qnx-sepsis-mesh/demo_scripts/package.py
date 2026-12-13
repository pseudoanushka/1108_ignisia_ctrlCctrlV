"""Stage private, per-VM development bundles. Run on the Windows host only."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID as EKU

scripts = Path(__file__).resolve().parent
build = scripts.parent / "build"
root = scripts.parents[1]
sys.path.insert(0, str(root))
from validation.physionet2019 import HEADER

def name(host):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])


def issue(host, key, issuer, signer, usage=None):
    now = datetime.now(timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(name(host)).issuer_name(name(issuer))
               .public_key(key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(now - timedelta(minutes=10)).not_valid_after(now + timedelta(days=30))
               .add_extension(x509.BasicConstraints(ca=usage is None, path_length=None), True))
    if usage:
        builder = (builder.add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), False)
                   .add_extension(x509.ExtendedKeyUsage([usage]), False))
    return builder.sign(signer, hashes.SHA256()).public_bytes(ser.Encoding.PEM)


def fixture():
    lines = ["|".join(HEADER)]
    for row in (root / ".local_data/monitor_synthetic.txt").read_text().splitlines():
        reset, *data = row.split()
        if reset == "1" and len(lines) > 1:
            break
        if len(data) != 40:
            raise ValueError("invalid synthetic row")
        lines.append("|".join(["NaN" if x == "NA" else x for x in data] + ["0"]))
    if len(lines) <= 13:
        raise ValueError("need at least 13 synthetic hours")
    return "\n".join(lines) + "\n"


def main():
    dest = build / "deploy"
    ca = ec.generate_private_key(ec.SECP256R1())
    ca_name = "Mesh replay test CA"
    cert = issue(ca_name, ca, ca_name, ca)
    for role, host, usage in [("bed_01", "bed-01.mesh", EKU.SERVER_AUTH),
                              ("nurse_station", "nurse-station.mesh", EKU.CLIENT_AUTH)]:
        folder = dest / role
        folder.mkdir(parents=True, exist_ok=True)
        key = ec.generate_private_key(ec.SECP256R1())
        (folder / "ca.pem").write_bytes(cert)
        (folder / "cert.pem").write_bytes(issue(host, key, ca_name, ca, usage))
        (folder / "key.pem").write_bytes(key.private_bytes(
            ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
        files = ["risk_bridge"]
        if role == "bed_01":
            files += ["telemetry_sim", "sepsis_rm", "ml_predictor", "fault_probe",
                      "start_bed01.sh", "inject_fault.sh", "worker.conf"]
            (folder / "synthetic.psv").write_text(fixture(), encoding="ascii", newline="\n")
        else:
            files.append("start_nurse.sh")
        for file in files:
            shutil.copyfile((scripts if "." in file else build) / file, folder / file)
        print(folder)


if __name__ == "__main__":
    main()
