"""Run EVAS FastAPI app simultaneously on HTTP (:8000) and HTTPS (:8443)
in ONE process and ONE asyncio event loop.

- HTTP  (0.0.0.0:8000): preserves ESP32 ws:// and local browser access.
- HTTPS (0.0.0.0:8443): enables phone getUserMedia() camera & geolocation on LAN.
- Both servers share the exact same FastAPI `app` instance and in-memory state.
- Auto-generates a self-signed certificate in backend/certs/ via `cryptography`,
  regenerating automatically if the machine's LAN IP changes.
"""

from __future__ import annotations

import asyncio
import datetime
import ipaddress
import os
import pathlib
import signal
import socket
import sys
from typing import Tuple

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

BACKEND_DIR = pathlib.Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from main import app  # noqa: E402


def detect_lan_ip() -> str:
    """Return the active LAN IPv4 address (best-effort, no packets sent)."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.5)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def _cert_matches_san(cert_path: pathlib.Path, lan_ip: str) -> bool:
    """Return True if cert exists, is not near expiry, and SAN includes localhost, 127.0.0.1, and lan_ip."""
    if not cert_path.exists():
        return False
    try:
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        now = datetime.datetime.now(datetime.timezone.utc)
        expires = getattr(cert, "not_valid_after_utc", None)
        if expires is None:
            expires = cert.not_valid_after.replace(tzinfo=datetime.timezone.utc)
        if expires <= now + datetime.timedelta(days=1):
            return False

        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        dns_names = set(san.get_values_for_type(x509.DNSName))
        ip_addrs = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
        return "localhost" in dns_names and "127.0.0.1" in ip_addrs and lan_ip in ip_addrs
    except Exception:
        return False


def ensure_self_signed_cert(certs_dir: pathlib.Path, lan_ip: str) -> Tuple[pathlib.Path, pathlib.Path, bool]:
    """Ensure backend/certs/cert.pem and key.pem exist with current SANs.

    Returns (cert_path, key_path, regenerated).
    """
    certs_dir.mkdir(parents=True, exist_ok=True)
    cert_path = certs_dir / "cert.pem"
    key_path = certs_dir / "key.pem"

    if key_path.exists() and _cert_matches_san(cert_path, lan_ip):
        return cert_path, key_path, False

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, lan_ip),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "AMBULANE EVAS Local Dev"),
        ]
    )

    san_entries: list[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    try:
        lan_addr = ipaddress.ip_address(lan_ip)
        if lan_ip != "127.0.0.1":
            san_entries.append(x509.IPAddress(lan_addr))
    except ValueError:
        san_entries.append(x509.DNSName(lan_ip))

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )

    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path, True


async def serve_dual(
    host: str = "0.0.0.0",
    http_port: int = 8000,
    https_port: int = 8443,
    log_level: str = "info",
) -> None:
    """Serve the single FastAPI `app` on HTTP and HTTPS in one asyncio loop."""
    lan_ip = detect_lan_ip()
    certs_dir = BACKEND_DIR / "certs"
    cert_path, key_path, regenerated = ensure_self_signed_cert(certs_dir, lan_ip)

    print("=" * 72, flush=True)
    print("  AMBULANE / EVAS — Dual HTTP + HTTPS Server (Single Process)", flush=True)
    print("=" * 72, flush=True)
    print(f"  Cert status : {'GENERATED' if regenerated else 'REUSED'} ({cert_path})", flush=True)
    print(f"  HTTP  (ESP32 / Local): http://{host}:{http_port}", flush=True)
    print(f"  HTTPS (Phone UI)     : https://{lan_ip}:{https_port}/frontend/index.html", flush=True)
    print("  Note: On first phone visit, accept the self-signed certificate warning.", flush=True)
    print("  Press Ctrl+C to stop both servers cleanly.", flush=True)
    print("=" * 72, flush=True)

    http_config = uvicorn.Config(
        app,
        host=host,
        port=http_port,
        log_level=log_level.lower(),
        lifespan="off",
    )
    https_config = uvicorn.Config(
        app,
        host=host,
        port=https_port,
        ssl_certfile=str(cert_path),
        ssl_keyfile=str(key_path),
        log_level=log_level.lower(),
        lifespan="off",
    )

    http_server = uvicorn.Server(http_config)
    https_server = uvicorn.Server(https_config)

    # Prevent uvicorn from overwriting signal handlers per-server; manage once below.
    http_server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    https_server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

    def _request_shutdown(*_args: object) -> None:
        http_server.should_exit = True
        https_server.should_exit = True

    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, _request_shutdown)
        except NotImplementedError:
            signal.signal(sig, _request_shutdown)

    # Run FastAPI lifespan ONCE around both servers.
    async with app.router.lifespan_context(app):
        await asyncio.gather(http_server.serve(), https_server.serve())


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    http_port = int(os.environ.get("PORT", "8000"))
    https_port = int(os.environ.get("HTTPS_PORT", "8443"))
    log_level = os.environ.get("LOG_LEVEL", "info")
    try:
        asyncio.run(serve_dual(host=host, http_port=http_port, https_port=https_port, log_level=log_level))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
