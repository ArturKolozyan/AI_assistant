from __future__ import annotations

from pathlib import Path

_BUNDLES = (
    Path("/etc/ssl/certs/ca-certificates.crt"),
    Path("/etc/ssl/cert.pem"),
)


def tls_verify() -> str | bool:
    for bundle in _BUNDLES:
        if bundle.is_file():
            return str(bundle)
    return True
