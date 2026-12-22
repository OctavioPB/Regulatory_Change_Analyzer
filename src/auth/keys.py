"""Personal API keys: generation and the digest stored in place of the key.

Keys carry 256 bits of randomness, so a plain SHA-256 digest is enough to make a leaked
`users` table useless (no salt or slow hash is needed for random, non-human secrets), and it
keeps lookups to one indexed equality match.
"""
import hashlib
import secrets

KEY_PREFIX = "rca_"
_VISIBLE = 12  # characters shown to admins, e.g. "rca_x7Kq2LmP"


def new_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def key_digest(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def visible_prefix(key: str) -> str:
    return key[:_VISIBLE]
