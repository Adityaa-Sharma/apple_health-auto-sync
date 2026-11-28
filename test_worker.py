"""Run: python3 -m unittest -v   (needs `npm install` in worker/ once)

These run the Worker locally in Cloudflare's own runtime; nothing is deployed.
"""
import contextlib
import io
import itertools
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import cloud
import push

WORKER = Path(__file__).parent / "worker"
ADMIN = "test-admin-token"
NAMES = itertools.count()


def call(url, data=None, token=None, host=None):
    """GET, or POST when data is given. Returns (status, body)."""
    request = urllib.request.Request(url, data=data)
    if token is not None:
        request.add_header("Authorization", f"Bearer {token}")
    if host is not None:
        request.add_header("Host", host)
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.read().decode()


def start_worker(test_class, *options):
    """Start `wrangler dev` with its own empty storage and return its address."""
    storage = tempfile.TemporaryDirectory()
    test_class.addClassCleanup(storage.cleanup)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    process = subprocess.Popen(
        [WORKER / "node_modules/.bin/wrangler", "dev", "--ip", "127.0.0.1", "--port", str(port),
         "--persist-to", storage.name, *options],
        cwd=WORKER,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "WRANGLER_SEND_METRICS": "false", "CI": "true"},
        start_new_session=True,  # wrangler starts the runtime as a child; stop both together
    )
    test_class.addClassCleanup(process.wait)
    test_class.addClassCleanup(os.killpg, process.pid, signal.SIGTERM)
    host = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 60
    while True:
        try:
            call(f"{host}/")
            return host
        except OSError:
            if process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("wrangler dev did not start") from None
            time.sleep(0.2)


class WorkerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.host = start_worker(cls, "--var", f"ADMIN_TOKEN:{ADMIN}")

    def setUp(self):
        self.name = f"phone-{next(NAMES)}"
        self.phone = self.phone_url(self.name)

    def phone_url(self, name):
        return f"{self.host}/phones/{name}/{cloud.phone_token(name, ADMIN)}"

    def push(self, body, token=ADMIN, name=None, host=None):
        return call(f"{self.host}/phones/{name or self.name}/steps", body, token, host)

    def test_pushed_steps_add_up_and_are_offered_to_the_phone(self):
        self.assertEqual(call(f"{self.phone}/pending"), (200, "0"))
        self.assertEqual(self.push(b"500"), (200, "500"))
        self.assertEqual(self.push(b"250"), (200, "750"))
        self.assertEqual(call(f"{self.phone}/pending"), (200, "750"))

    def test_steps_stay_pending_until_the_phone_confirms(self):
        self.push(b"500")
        call(f"{self.phone}/pending")
        self.assertEqual(call(f"{self.phone}/pending"), (200, "500"))

    def test_done_clears_only_what_the_phone_fetched(self):
        self.push(b"500")
        call(f"{self.phone}/pending")
        self.push(b"200")  # pushed while the phone is mid-sync
        self.assertEqual(call(f"{self.phone}/done", b""), (200, "200"))
        self.assertEqual(call(f"{self.phone}/pending"), (200, "200"))

    def test_repeated_done_clears_nothing_more(self):
        self.push(b"500")
        call(f"{self.phone}/pending")
        self.push(b"200")
        call(f"{self.phone}/done", b"")
        self.assertEqual(call(f"{self.phone}/done", b"{}"), (200, "200"))

    def test_each_phone_has_its_own_total(self):
        other = self.phone_url(f"{self.name}-other")
        self.push(b"500")
        self.assertEqual(call(f"{other}/pending"), (200, "0"))
        call(f"{other}/done", b"")
        self.assertEqual(call(f"{self.phone}/pending"), (200, "500"))

    def test_pushing_needs_the_admin_token(self):
        phone_token = cloud.phone_token(self.name, ADMIN)
        for token in (None, "", "wrong", ADMIN + "x", ADMIN[:-1], phone_token):
            with self.subTest(token=token):
                self.assertEqual(self.push(b"500", token)[0], 401)
        self.assertEqual(call(f"{self.phone}/pending"), (200, "0"))

    def test_a_phone_needs_its_own_token(self):
        self.push(b"500")
        call(f"{self.phone}/pending")
        base = f"{self.host}/phones/{self.name}"
        for token in ("wrong", ADMIN, cloud.phone_token(f"{self.name}-other", ADMIN)):
            with self.subTest(token=token):
                self.assertEqual(call(f"{base}/{token}/pending")[0], 401)
                self.assertEqual(call(f"{base}/{token}/done", b"")[0], 401)
        self.assertEqual(call(f"{self.phone}/pending"), (200, "500"))

    def test_bad_step_counts_are_rejected_and_change_nothing(self):
        for bad in (b"abc", b"", b"0", b"-5", b"1.5", b"100001", b"9" * 5000):
            with self.subTest(bad=bad[:10]):
                self.assertEqual(self.push(bad)[0], 400)
        self.assertEqual(call(f"{self.phone}/pending"), (200, "0"))

    def test_largest_allowed_push_is_accepted(self):
        self.assertEqual(self.push(b"100000"), (200, "100000"))

    def test_phone_names_outside_lowercase_letters_digits_and_dashes_are_refused(self):
        for name in ("Alice", "a_b", "a.b", "a" * 33, "a%20b"):
            with self.subTest(name=name):
                self.assertEqual(self.push(b"500", name=name)[0], 404)
                self.assertEqual(call(f"{self.phone_url(name)}/pending")[0], 404)

    def test_unknown_paths_and_wrong_methods_get_404(self):
        self.assertEqual(call(f"{self.host}/")[0], 404)
        self.assertEqual(call(f"{self.host}/other/{self.name}/steps", b"1", ADMIN)[0], 404)
        self.assertEqual(call(f"{self.host}/phones/{self.name}/steps", token=ADMIN)[0], 404)  # GET must not push
        self.assertEqual(call(f"{self.phone}/pending", b"")[0], 404)  # the phone fetches with GET
        self.assertEqual(call(f"{self.phone}/done")[0], 404)  # and confirms with POST
        self.assertEqual(call(f"{self.phone}/nope")[0], 404)

    def test_unencrypted_requests_to_the_public_address_are_refused(self):
        # The local Worker is only reachable over http, so the public address is stood in for by the Host header.
        self.push(b"500")
        public = "health-steps.example.workers.dev"
        self.assertEqual(call(f"{self.phone}/pending", host=public)[0], 400)
        self.assertEqual(call(f"{self.phone}/done", b"", host=public)[0], 400)
        self.assertEqual(self.push(b"300", host=public)[0], 400)
        self.assertEqual(call(f"{self.phone}/pending"), (200, "500"))

    def test_push_command_adds_steps_for_the_named_phone(self):
        with tempfile.TemporaryDirectory() as tmp:
            token_file = Path(tmp) / ".admin_token"
            token_file.write_text(ADMIN)
            output = io.StringIO()
            with (mock.patch.object(cloud, "WORKER_URL", self.host),
                  mock.patch.object(cloud, "ADMIN_TOKEN_FILE", token_file),
                  mock.patch.object(sys, "argv", ["push.py", self.name, "500"]),
                  contextlib.redirect_stdout(output)):
                push.main()
        self.assertIn("500", output.getvalue())
        self.assertEqual(call(f"{self.phone}/pending"), (200, "500"))


class WorkerWithoutSecretTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.host = start_worker(cls)

    def test_nothing_is_allowed_until_the_admin_token_is_set(self):
        self.assertEqual(call(f"{self.host}/phones/alice/steps", b"500", "")[0], 500)
        self.assertEqual(call(f"{self.host}/phones/alice/steps", b"500", "undefined")[0], 500)
        for key in ("", "undefined"):
            token = cloud.phone_token("alice", key)
            self.assertEqual(call(f"{self.host}/phones/alice/{token}/pending")[0], 500)
            self.assertEqual(call(f"{self.host}/phones/alice/{token}/done", b"")[0], 500)


class TokenTest(unittest.TestCase):
    def test_phone_token_matches_an_openssl_computed_hmac(self):
        # printf 'phone:alice' | openssl dgst -sha256 -hmac test-admin-token -binary | openssl base64, made URL-safe
        self.assertEqual(cloud.phone_token("alice", ADMIN), "m8oQfXg-04KOk4FMEpNq_9SH2Cgoa82WGGJGC80D0ko")

    def test_no_address_is_made_until_the_worker_url_is_set(self):
        for url in ("", "http://health-steps.example.workers.dev"):
            with self.subTest(url=url), mock.patch.object(cloud, "WORKER_URL", url), self.assertRaises(ValueError):
                cloud.phone_url("alice")

    def test_admin_token_is_created_once_private_and_reused(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cloud, "ADMIN_TOKEN_FILE", Path(tmp) / ".admin_token"):
            first = cloud.admin_token()
            self.assertGreaterEqual(len(first), 40)
            self.assertEqual(cloud.ADMIN_TOKEN_FILE.stat().st_mode & 0o777, 0o600)
            self.assertEqual(cloud.admin_token(), first)

    def test_phone_address_is_refused_for_a_name_the_worker_would_reject(self):
        with (tempfile.TemporaryDirectory() as tmp,
              mock.patch.object(cloud, "ADMIN_TOKEN_FILE", Path(tmp) / ".admin_token"),
              mock.patch.object(cloud, "WORKER_URL", "https://health-steps.example.workers.dev")):
            self.assertRegex(cloud.phone_url("alice"), r"^https://health-steps\.example\.workers\.dev/phones/alice/[\w-]{43}$")
            for name in ("Alice", "a b", "", "a" * 33):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    cloud.phone_url(name)
