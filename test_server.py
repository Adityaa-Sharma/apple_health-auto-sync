"""Run: python3 -m unittest -v"""
import importlib
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path

import server


def call(url, data=None):
    """GET, or POST when data is given. Returns (status, body)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.read().decode()


class StepQueueTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pending_file = Path(tmp.name) / "pending.txt"
        self.host = self.start()

    def start(self):
        """Start a server as a fresh process would: no state but the pending file."""
        importlib.reload(server)
        server.PENDING_FILE = self.pending_file
        server.TOKEN_FILE = self.pending_file.with_name(".token")
        server.Handler.token = "secret"
        server.Handler.log_message = lambda *args: None
        httpd = HTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return f"http://127.0.0.1:{httpd.server_port}"

    def test_pushed_steps_add_up_and_are_offered_to_the_phone(self):
        self.assertEqual(call(f"{self.host}/secret/pending"), (200, "0"))
        self.assertEqual(call(f"{self.host}/secret/steps", b"500"), (200, "500"))
        self.assertEqual(call(f"{self.host}/secret/steps", b"250"), (200, "750"))
        self.assertEqual(call(f"{self.host}/secret/pending"), (200, "750"))

    def test_steps_stay_pending_until_the_phone_confirms(self):
        call(f"{self.host}/secret/steps", b"500")
        call(f"{self.host}/secret/pending")
        self.assertEqual(call(f"{self.host}/secret/pending"), (200, "500"))

    def test_done_clears_only_what_the_phone_fetched(self):
        call(f"{self.host}/secret/steps", b"500")
        call(f"{self.host}/secret/pending")
        call(f"{self.host}/secret/steps", b"200")  # pushed while the phone is mid-sync
        self.assertEqual(call(f"{self.host}/secret/done", b""), (200, "200"))
        self.assertEqual(call(f"{self.host}/secret/pending"), (200, "200"))

    def test_repeated_done_clears_nothing_more(self):
        call(f"{self.host}/secret/steps", b"500")
        call(f"{self.host}/secret/pending")
        call(f"{self.host}/secret/steps", b"200")
        call(f"{self.host}/secret/done", b"")
        self.assertEqual(call(f"{self.host}/secret/done", b""), (200, "200"))

    def test_done_ignores_a_request_body(self):
        call(f"{self.host}/secret/steps", b"500")
        call(f"{self.host}/secret/pending")
        self.assertEqual(call(f"{self.host}/secret/done", b"{}"), (200, "0"))

    def test_bad_step_counts_are_rejected_and_change_nothing(self):
        for bad in (b"abc", b"", b"0", b"-5", b"1.5", b"100001", b"9" * 5000):
            with self.subTest(bad=bad[:10]):
                self.assertEqual(call(f"{self.host}/secret/steps", bad)[0], 400)
        self.assertEqual(call(f"{self.host}/secret/pending"), (200, "0"))

    def test_largest_allowed_push_is_accepted(self):
        self.assertEqual(call(f"{self.host}/secret/steps", b"100000"), (200, "100000"))

    def test_wrong_token_gets_404_and_changes_nothing(self):
        call(f"{self.host}/secret/steps", b"500")
        call(f"{self.host}/secret/pending")
        self.assertEqual(call(f"{self.host}/wrong/steps", b"300")[0], 404)
        self.assertEqual(call(f"{self.host}/wrong/pending")[0], 404)
        self.assertEqual(call(f"{self.host}/wrong/done", b"")[0], 404)
        self.assertEqual(call(f"{self.host}/s%C3%A9cret/pending")[0], 404)
        self.assertEqual(call(f"{self.host}/secret/pending"), (200, "500"))

    def test_unknown_paths_get_404(self):
        self.assertEqual(call(f"{self.host}/secret/nope")[0], 404)
        self.assertEqual(call(f"{self.host}/secret/nope", b"1")[0], 404)
        self.assertEqual(call(f"{self.host}/secret/steps")[0], 404)  # GET must not push

    def test_pending_steps_survive_a_restart(self):
        call(f"{self.host}/secret/steps", b"500")
        restarted = self.start()
        self.assertEqual(call(f"{restarted}/secret/pending"), (200, "500"))

    def test_a_stalled_client_does_not_block_the_phone(self):
        port = int(self.host.rsplit(":", 1)[1])
        stalled = socket.create_connection(("127.0.0.1", port))  # connects, sends nothing
        self.addCleanup(stalled.close)
        self.assertEqual(call(f"{self.host}/secret/pending"), (200, "0"))

    def test_token_is_created_once_and_kept_across_restarts(self):
        first = server.load_token()
        self.assertGreaterEqual(len(first), 20)
        self.start()
        self.assertEqual(server.load_token(), first)

    def test_token_file_is_readable_only_by_its_owner(self):
        server.load_token()
        self.assertEqual(server.TOKEN_FILE.stat().st_mode & 0o777, 0o600)
