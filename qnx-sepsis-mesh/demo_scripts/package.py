"""Stage private, per-VM development bundles. Run on the Windows host only."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
from ipaddress import IPv4Address

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID as EKU

scripts = Path(__file__).resolve().parent
build = scripts.parent / "build"
root = scripts.parents[1]

def name(host):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, str(host))])


def issue(host, key, issuer, signer, usage=None):
    now = datetime.now(timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(name(host)).issuer_name(name(issuer))
               .public_key(key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(now - timedelta(minutes=10)).not_valid_after(now + timedelta(days=30))
               .add_extension(x509.BasicConstraints(ca=usage is None, path_length=0 if usage is None else None), True)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(signer.public_key()), False)
               .add_extension(x509.KeyUsage(digital_signature=usage is not None,
                   content_commitment=False, key_encipherment=False, data_encipherment=False,
                   key_agreement=False, key_cert_sign=usage is None, crl_sign=usage is None,
                   encipher_only=False, decipher_only=False), True))
    if usage:
        san = x509.IPAddress(host) if isinstance(host, IPv4Address) else x509.DNSName(host)
        builder = (builder.add_extension(x509.SubjectAlternativeName([san]), False)
                   .add_extension(x509.ExtendedKeyUsage([usage]), False))
    return builder.sign(signer, hashes.SHA256()).public_bytes(ser.Encoding.PEM)


def pair(server, client, server_host, client_host):
    ca = ec.generate_private_key(ec.SECP256R1())
    ca_name = server_host + " replay CA"
    cert = issue(ca_name, ca, ca_name, ca)
    for folder, host, usage in [(server, server_host, EKU.SERVER_AUTH),
                                (client, client_host, EKU.CLIENT_AUTH)]:
        folder.mkdir(parents=True, exist_ok=True)
        key = ec.generate_private_key(ec.SECP256R1())
        (folder / "ca.pem").write_bytes(cert)
        (folder / "cert.pem").write_bytes(issue(host, key, ca_name, ca, usage))
        (folder / "key.pem").write_bytes(key.private_bytes(
            ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
        (folder / "key.pem").chmod(0o600)


def refresh_view(role, viewer):
    assets = ["icu_bedside_and_nurse.html", "icu.css", "icu.js"]
    if role == "nurse":
        assets += ["icu_login.html", "login.js"]
    for file in assets:
        shutil.copyfile(root / "frontend_stiched" / file, viewer / file)
    shutil.copyfile(scripts / "display.py", viewer / "display.py")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-views", action="store_true",
                        help="Update only the display code, preserving credentials and guest files")
    parser.add_argument("--rotate", action="store_true", help="Replace all existing development certificates")
    args = parser.parse_args()
    dest = build / "monitor"
    if args.refresh_views:
        if args.rotate:
            parser.error("Choose either refresh or rotation")
        for role in ("bed", "nurse"):
            viewer = dest / (role + "_view")
            if (viewer / "role.txt").read_text().strip() != role:
                parser.error("Unexpected display role")
            refresh_view(role, viewer)
        return
    if dest.exists() and any(dest.iterdir()) and not args.rotate:
        parser.error("Existing installation. Use --refresh-views for UI updates or --rotate for new keys.")
    bed, nurse = dest / "bed_01", dest / "nurse_station"
    pair(bed, nurse, "bed-01.mesh", "nurse-station.mesh")
    for role, folder in [("bed", bed), ("nurse", nurse)]:
        viewer = dest / (role + "_view")
        pair(folder / "display", viewer, role + "-display.mesh", role + "-view.mesh")
        (viewer / "role.txt").write_text(role, encoding="ascii")
        refresh_view(role, viewer)
        files = ["risk_bridge"]
        if role == "bed":
            files += ["telemetry_sim", "sepsis_rm", "ml_predictor", "fault_probe",
                      "start_bed01.sh", "inject_fault.sh", "worker.conf"]
        else:
            files.append("start_nurse.sh")
        for file in files:
            shutil.copyfile((scripts if "." in file else build) / file, folder / file)
        print(folder, viewer)


if __name__ == "__main__":
    main()
