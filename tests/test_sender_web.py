"""Exercises the browser mechanics of WhatsAppWebSender against a local MOCK page.

This proves URL building, text quoting, waiting, sending, failure and uncertainty handling.
It does NOT prove anything about the real WhatsApp Web page structure (see SELECTORS).
"""
import glob
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import pytest

from followup_desk.sender import Outcome, WhatsAppWebSender

CHROMIUM = next(iter(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux/chrome")), None)
pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="no Chromium available")

CHAT = """<html><body><div id="pane-side">chats</div>
<footer><div id="box" contenteditable="true"></div></footer>
<script>
const p = new URLSearchParams(location.search), box = document.getElementById('box');
if (p.get('phone') !== '000') { box.innerText = p.get('text') || ''; } else { document.querySelector('footer').remove(); }
box.addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  e.preventDefault();
  if (p.get('phone') === '111') return;                       // simulates a send that never completes
  fetch('/log', {method: 'POST', body: JSON.stringify({phone: p.get('phone'), text: box.innerText})})
    .then(() => { box.innerText = ''; });
});
</script></body></html>"""


class MockWhatsApp(BaseHTTPRequestHandler):
    log: list = []
    logged_in = True

    def do_GET(self):
        path = urlparse(self.path).path
        body = (CHAT if path == "/send" else
                ("<html><body><div id='pane-side'>chats</div></body></html>" if self.logged_in
                 else "<html><body>Scan the QR code</body></html>"))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_POST(self):
        MockWhatsApp.log.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    MockWhatsApp.log, MockWhatsApp.logged_in = [], True
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), MockWhatsApp)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture
def sender(server, tmp_path):
    s = WhatsAppWebSender(tmp_path / "profile", base_url=server, executable_path=CHROMIUM, headless=True,
                          open_timeout_ms=3000, sent_timeout_ms=1500)
    yield s
    s.close()


def test_ready_when_logged_in(sender):
    assert sender.ready() is None


def test_not_ready_when_the_qr_code_is_showing(sender):
    MockWhatsApp.logged_in = False
    assert "not connected" in sender.ready()


def test_message_arrives_intact_including_symbols_emoji_and_newlines(sender):
    text = "Hi Aisha & Co! 100% off #1 + more 🎂\nSecond line: a=b?c"
    assert sender.send("60123456789", text).outcome is Outcome.SENT
    assert MockWhatsApp.log == [{"phone": "60123456789", "text": text}]


def test_two_messages_in_a_row_each_arrive_once(sender):
    assert sender.send("60111111111", "one").outcome is Outcome.SENT
    assert sender.send("60122222222", "two").outcome is Outcome.SENT
    assert [m["text"] for m in MockWhatsApp.log] == ["one", "two"]


def test_invalid_number_is_a_definite_failure_and_nothing_is_sent(sender):
    result = sender.send("000", "hello")
    assert result.outcome is Outcome.FAILED and MockWhatsApp.log == []


def test_a_send_that_never_completes_is_uncertain_and_the_draft_is_cleared(sender):
    result = sender.send("111", "hello")
    assert result.outcome is Outcome.UNCERTAIN and MockWhatsApp.log == []
    page = sender._page_obj
    assert page.inner_text('footer div[contenteditable="true"]').strip() == ""


def test_closed_browser_window_is_reopened_automatically(sender):
    assert sender.ready() is None
    sender._page_obj.close()
    assert sender.send("60133333333", "after close").outcome is Outcome.SENT
