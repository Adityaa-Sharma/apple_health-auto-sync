#!/usr/bin/env python3
"""Step queue for Apple Health.

Push step counts here from anything that can make an HTTP request; an iPhone
shortcut fetches the total, logs it into Health, then confirms.

    POST /<token>/steps    body: a whole number. Adds to the pending total.
    GET  /<token>/pending  the pending total.
    POST /<token>/done     clears what the last GET handed out.
"""
import hmac
import os
import secrets
import socket
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).parent
PENDING_FILE = HERE / "pending.txt"
TOKEN_FILE = HERE / ".token"
PORT = 8787
MAX_STEPS = 100_000  # per push; catches typos
MAX_BODY = 65536


def read_pending():
    try:
        return int(PENDING_FILE.read_text())
    except FileNotFoundError:
        return 0


def write_pending(steps):
    # Replace in one move so a crash mid-write can't leave a half-written total.
    tmp = PENDING_FILE.with_suffix(".tmp")
    tmp.write_text(str(steps))
    os.replace(tmp, PENDING_FILE)


def load_token():
    """The secret in the URL. Created once so the address saved on the phone keeps working."""
    if not TOKEN_FILE.exists():
        TOKEN_FILE.touch(mode=0o600)
        TOKEN_FILE.write_text(secrets.token_urlsafe(16))
    return TOKEN_FILE.read_text().strip()


def phone_url(token):
    """The address the phone reaches this Mac at, up to and including the token."""
    return f"http://{socket.gethostname().split('.')[0]}.local:{PORT}/{token}"


# ponytail: one request at a time, so no locking. Switch to ThreadingHTTPServer
# plus a lock if more than one phone ever syncs.
class Handler(BaseHTTPRequestHandler):
    timeout = 2  # a client that connects and goes quiet must not block everyone else
    token = None
    offered = 0  # steps handed to the phone, waiting for /done

    def reply(self, code, body=""):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def action(self):
        """The part of the path after the token, or None if the token is wrong."""
        token, _, action = self.path.strip("/").partition("/")
        if hmac.compare_digest(token.encode(), self.token.encode()):
            return action
        return None

    def do_GET(self):
        if self.action() != "pending":
            return self.reply(404)
        Handler.offered = read_pending()
        self.reply(200, str(Handler.offered))

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            return self.reply(400, "bad Content-Length")
        # Read the body before any reply; closing with unread data resets the connection.
        body = self.rfile.read(length)

        action = self.action()
        if action == "steps":
            try:
                steps = int(body)
            except ValueError:
                steps = 0
            if not 1 <= steps <= MAX_STEPS:
                return self.reply(400, f"send a whole number from 1 to {MAX_STEPS}")
            write_pending(read_pending() + steps)
        elif action == "done":
            # Subtract only what was handed out, so steps pushed mid-sync survive.
            write_pending(max(0, read_pending() - Handler.offered))
            Handler.offered = 0
        else:
            return self.reply(404)
        self.reply(200, str(read_pending()))


def main():
    Handler.token = load_token()
    phone = phone_url(Handler.token)
    print(f"Shortcut fetches:  GET  {phone}/pending")
    print(f"Shortcut confirms: POST {phone}/done")
    print(f"Push steps:        curl -d 500 localhost:{PORT}/{Handler.token}/steps")
    HTTPServer(("", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
