"""Launch both monitoring windows locally or on explicit private display interfaces."""
import argparse
from contextlib import ExitStack
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import secrets
import ssl
import threading
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography import x509
from display import make_server
from package import issue, ec, EKU, ser, build

NETWORKS = [IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def private(value):
    ip = IPv4Address(value)
    if not any(ip in network for network in NETWORKS):
        raise argparse.ArgumentTypeError("Use a private interface address")
    return ip


def provision(folder, addresses):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(p.name != "monitor-ca.crt" for p in folder.iterdir()):
        raise FileExistsError("Existing credentials must be preserved")
    ca = ec.generate_private_key(ec.SECP256R1())
    issuer = "ICU display " + secrets.token_hex(6)
    root = issue(issuer, ca, issuer, ca)
    (folder / "monitor-ca.crt").write_bytes(x509.load_pem_x509_certificate(root).public_bytes(ser.Encoding.DER))
    for role, ip in addresses.items():
        key = ec.generate_private_key(ec.SECP256R1())
        (folder / (role + ".crt")).write_bytes(issue(ip, key, issuer, ca, EKU.SERVER_AUTH))
        secret = folder / (role + ".key")
        secret.write_bytes(key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
        secret.chmod(0o600)
        client_ca = ec.generate_private_key(ec.SECP256R1())
        name = issuer + " " + role
        trust = issue(name, client_ca, name, client_ca)
        (folder / (role + "-trust.pem")).write_bytes(trust)
        client = ec.generate_private_key(ec.SECP256R1())
        cert = issue(role + "-screen.mesh", client, name, client_ca, EKU.CLIENT_AUTH)
        password = secrets.token_urlsafe(18)
        (folder / (role + ".p12")).write_bytes(pkcs12.serialize_key_and_certificates(
            role.encode(), client, x509.load_pem_x509_certificate(cert),
            [x509.load_pem_x509_certificate(trust)], ser.BestAvailableEncryption(password.encode())))
        pw = folder / (role + "-password.txt")
        pw.write_text(password, encoding="ascii")
        pw.chmod(0o600)


def context(folder, role):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.verify_flags |= ssl.VERIFY_X509_STRICT
    ctx.load_cert_chain(folder / (role + ".crt"), folder / (role + ".key"))
    ctx.load_verify_locations(folder / (role + "-trust.pem"))
    return ctx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lan", type=private, help="Bedside IPv4 address, also used for nurse unless overridden")
    parser.add_argument("--nurse", type=private, help="Separate nurse interface")
    parser.add_argument("--prepare", action="store_true", help="Create browser credentials only")
    args = parser.parse_args()
    if (args.nurse or args.prepare) and not args.lan:
        parser.error("--lan required")
    addresses = {"bed": args.lan, "nurse": args.nurse or args.lan}
    if args.lan:
        folder = build / "screens" / (str(args.lan) + "_" + str(addresses["nurse"]))
        if not (folder / "nurse-password.txt").exists():
            provision(folder, addresses)
        print("Private enrollment folder:", folder, flush=True)
        if args.prepare:
            return
    with ExitStack() as stack:
        servers = []
        for role, ip in addresses.items():
            viewer = build / "monitor" / (role + "_view")
            if (viewer / "role.txt").read_text().strip() != role:
                raise ValueError("Display bundle role mismatch")
            address = str(ip or "127.0.0.1")
            server = stack.enter_context(make_server(viewer, address=address,
                                                     tls=context(folder, role) if ip else None))
            servers.append(server)
        for server in servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            print(f"{'https' if server.tls else 'http'}://{server.server_address[0]}:{server.server_port}/", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
