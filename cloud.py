"""Settings and secrets for the hosted step queue (the Cloudflare Worker in worker/)."""
import base64
import hashlib
import hmac
import re
import secrets
from pathlib import Path

HERE = Path(__file__).parent
WORKER_URL = "https://health-steps.adityaa.workers.dev"
ADMIN_TOKEN_FILE = HERE / ".admin_token"
NAME = re.compile(r"[a-z0-9-]{1,32}")  # same rule as worker/src/index.js


def admin_token():
    """The secret that allows pushing. Created once; the Worker is given the same value."""
    if not ADMIN_TOKEN_FILE.exists():
        ADMIN_TOKEN_FILE.touch(mode=0o600)
        ADMIN_TOKEN_FILE.write_text(secrets.token_urlsafe(32))
    return ADMIN_TOKEN_FILE.read_text().strip()


def phone_token(name, admin):
    """One phone's secret. Derived from the admin secret, so the Worker needs no list of phones."""
    mac = hmac.new(admin.encode(), f"phone:{name}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def phone_url(name):
    """The address a phone's shortcut uses, up to and including its token."""
    if not NAME.fullmatch(name):
        raise ValueError(f"phone name {name!r} must be 1-32 lowercase letters, digits or dashes")
    return f"{WORKER_URL}/phones/{name}/{phone_token(name, admin_token())}"
