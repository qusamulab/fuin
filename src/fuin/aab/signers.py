"""Signing certificates of an app bundle, verified by the JDK's JAR support."""

import base64
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes

from fuin.apk.tools import run_tool


def bundle_signers(path: str) -> list[tuple[str, str]]:
    source = Path(__file__).with_name("BundleSigners.java")
    result = run_tool(["java", "-Xmx256m", str(source), str(Path(path).resolve())], timeout=90)
    certs = [
        x509.load_der_x509_certificate(base64.b64decode(line, validate=True))
        for line in result.stdout.splitlines()
    ]
    return [
        (cert.subject.rfc4514_string(), cert.fingerprint(hashes.SHA256()).hex()) for cert in certs
    ]
