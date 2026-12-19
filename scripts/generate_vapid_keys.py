"""Print a fresh VAPID key pair as .env lines for web push.

    python -m scripts.generate_vapid_keys >> .env

The private key signs every push; keep it in .env only (gitignored). Changing
the pair invalidates every existing browser subscription.
"""

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def generate() -> tuple[str, str]:
    """(public, private): the browser's applicationServerKey, and the raw P-256 scalar pywebpush takes."""
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    private = key.private_numbers().private_value.to_bytes(32, "big")
    return _b64(public), _b64(private)


if __name__ == "__main__":
    public, private = generate()
    print(f"PELAGIS_VAPID_PUBLIC_KEY={public}")
    print(f"PELAGIS_VAPID_PRIVATE_KEY={private}")
