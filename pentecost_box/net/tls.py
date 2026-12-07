"""Offline HTTPS for the box: a local root CA plus a server certificate for the box's LAN address.

Phones only allow the microphone (getUserMedia) on a secure page, and a Wi-Fi network with no
internet cannot get a public certificate. So on first run the box makes its own small CA, and each
phone that will be a Pulpit microphone installs that CA once (see /setup and docs/FIELD_SETUP.md).

Safety: the CA is name-constrained. It can only vouch for the box's own names (pentecost.box,
localhost) and private-network addresses (10/8, 172.16/12, 192.168/16, 127/8), so a phone that
trusts it cannot be fooled by it for any public website, even if the key were stolen.
Files live under Settings.tls_dir (default <install_dir>/tls, e.g. C:\\ProgramData\\PentecostBox\\tls),
never in the repository. The CA key never leaves the box.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

SERVER_DAYS = 397            # Apple and browsers reject longer-lived TLS server certificates
CA_DAYS = 3650
RENEW_BEFORE_DAYS = 30
PRIVATE_NETS = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8"]


@dataclass
class TlsFiles:
    dir: Path
    ca_cert: Path
    ca_key: Path
    cert: Path
    key: Path

    @property
    def ca_der(self) -> bytes:
        return x509.load_pem_x509_certificate(self.ca_cert.read_bytes()).public_bytes(serialization.Encoding.DER)

    def fingerprint(self) -> str:
        c = x509.load_pem_x509_certificate(self.ca_cert.read_bytes())
        h = c.fingerprint(hashes.SHA256()).hex().upper()
        return ":".join(h[i:i + 2] for i in range(0, len(h), 2))

    def server_names(self) -> dict:
        c = x509.load_pem_x509_certificate(self.cert.read_bytes())
        san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        return {"dns": san.get_values_for_type(x509.DNSName),
                "ips": [str(i) for i in san.get_values_for_type(x509.IPAddress)],
                "not_after": c.not_valid_after_utc.isoformat()}


def _paths(d: Path) -> TlsFiles:
    return TlsFiles(d, d / "ca.crt", d / "ca.key", d / "server.crt", d / "server.key")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _write_private(p: Path, data: bytes) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.replace(tmp, p)


def _key_pem(k) -> bytes:
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                           serialization.NoEncryption())


def _make_ca(f: TlsFiles, hostnames: Iterable[str]) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    tag = secrets.token_hex(3).upper()
    name = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Pentecost Box"),
                      x509.NameAttribute(NameOID.COMMON_NAME, f"Pentecost Box Local CA {tag}")])
    permitted = [x509.DNSName(h) for h in sorted(set(list(hostnames) + ["localhost"]))]
    permitted += [x509.IPAddress(ipaddress.ip_network(n)) for n in PRIVATE_NETS]
    now = _now()
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=CA_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False,
                                         encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.NameConstraints(permitted_subtrees=permitted, excluded_subtrees=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    f.dir.mkdir(parents=True, exist_ok=True)
    _write_private(f.ca_key, _key_pem(key))
    f.ca_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _make_server(f: TlsFiles, ips: List[str], hostnames: List[str]) -> None:
    ca_key = serialization.load_pem_private_key(f.ca_key.read_bytes(), None)
    ca = x509.load_pem_x509_certificate(f.ca_cert.read_bytes())
    key = ec.generate_private_key(ec.SECP256R1())
    dns = sorted(set(hostnames + ["localhost"]))
    addrs = sorted({ipaddress.ip_address(i) for i in ips + ["127.0.0.1"]}, key=lambda a: a.packed)
    now = _now()
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, dns[0])]))
            .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=SERVER_DAYS))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(d) for d in dns] +
                                                       [x509.IPAddress(a) for a in addrs]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=False, key_cert_sign=False,
                                         crl_sign=False, content_commitment=False, data_encipherment=False,
                                         key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    _write_private(f.key, _key_pem(key))
    f.cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + f.ca_cert.read_bytes())
    (f.dir / "meta.json").write_text(json.dumps({"ips": [str(a) for a in addrs], "dns": dns,
                                                 "made": now.isoformat()}, indent=1), "utf-8")


def _server_ok(f: TlsFiles, ips: List[str], hostnames: List[str]) -> bool:
    if not (f.cert.exists() and f.key.exists()):
        return False
    try:
        c = x509.load_pem_x509_certificate(f.cert.read_bytes())
        ca = x509.load_pem_x509_certificate(f.ca_cert.read_bytes())
        if c.issuer != ca.subject:
            return False
        if c.not_valid_after_utc - _now() < dt.timedelta(days=RENEW_BEFORE_DAYS):
            return False
        san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        have_ip = {str(i) for i in san.get_values_for_type(x509.IPAddress)}
        have_dns = set(san.get_values_for_type(x509.DNSName))
        return set(ips) <= have_ip and set(hostnames) <= have_dns
    except Exception:
        return False


def ensure(tls_dir: Path, ips: Iterable[str], hostnames: Iterable[str] = ("pentecost.box",)) -> TlsFiles:
    """Create the CA once, and (re)issue the server certificate when the box's addresses change or
    it is close to expiry. Only private and loopback IPv4 addresses are put in the certificate."""
    f = _paths(Path(tls_dir))
    hosts = [h.strip().lower() for h in hostnames if h and h.strip()]
    addrs = []
    for i in ips:
        try:
            a = ipaddress.ip_address(i)
        except ValueError:
            continue
        if a.version == 4 and (a.is_private or a.is_loopback) and str(a) not in addrs:
            addrs.append(str(a))
    if not (f.ca_cert.exists() and f.ca_key.exists()):
        _make_ca(f, hosts)
        for p in (f.cert, f.key):
            p.unlink(missing_ok=True)
    if not _server_ok(f, addrs, hosts):
        _make_server(f, addrs, hosts)
    return f
