"""Create a localhost-only TLS certificate. Does not modify the OS trust store."""
from datetime import datetime, timedelta, timezone
import ipaddress
import os
from pathlib import Path
import argparse

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID

parser = argparse.ArgumentParser()
parser.add_argument('--force', action='store_true', help='Replace the generated development certificate/key')
args = parser.parse_args()
directory = Path(__file__).resolve().parents[2] / 'certificates'
directory.mkdir(exist_ok=True)
cert_path = directory / 'localhost.pem'
key_path = directory / 'localhost-key.pem'
if cert_path.exists() and key_path.exists() and not args.force:
    certificate = x509.load_pem_x509_certificate(cert_path.read_bytes())
    if certificate.not_valid_after_utc <= datetime.now(timezone.utc):
        raise SystemExit('Development certificate expired. Run this command with --force and trust the renewed certificate.')
    print('Reusing localhost certificate:', cert_path)
else:
    if (cert_path.exists() or key_path.exists()) and not args.force:
        raise SystemExit('Partial certificate files exist. Inspect them, then use --force to regenerate.')
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Interview Coach localhost development')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5))
            .not_valid_after(now+timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'), x509.IPAddress(ipaddress.ip_address('127.0.0.1')), x509.IPAddress(ipaddress.ip_address('::1'))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256()))
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    descriptor = os.open(key_path, flags, 0o600)
    with os.fdopen(descriptor, 'wb') as output:
        output.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    print('Created localhost certificate:', cert_path)
(directory / 'localhost.cer').write_bytes(x509.load_pem_x509_certificate(cert_path.read_bytes()).public_bytes(serialization.Encoding.DER))
print('Development only. Trust this certificate explicitly in your local browser/OS; it has not been installed in a trust store.')
