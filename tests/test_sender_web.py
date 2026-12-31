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

# Any Chromium-based browser will do: the Linux build-box path, or Microsoft Edge on the Windows PCs the app runs on.
CHROMIUM = next(iter(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux/chrome")
                     + glob.glob(r"C:\Program Files*\Microsoft\Edge\Application\msedge.exe")), None)
pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="no Chromium available")

CHAT = """<html><body><div id="pane-side">chats <span data-icon="msg-time"></span></div><div id="main"></div>
<footer><div id="box" contenteditable="true"></div></footer>
<script>
const p = new URLSearchParams(location.search), box = document.getElementById('box');
if (p.get('phone') === '222') { box.innerText = 'an old draft'; }
else if (p.get('phone') !== '000') { box.innerText = p.get('text') || ''; } else { document.querySelector('footer').remove(); }
box.addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  e.preventDefault();
  if (p.get('phone') === '111') return;                       // simulates a send that never completes
  if (p.get('phone') === '333') { document.querySelector('footer').remove(); return; }   // the box vanishes, nothing is sent
  if (p.get('phone') === '444') {                              // the page redraws the box while sending
    const f = document.querySelector('footer'); f.remove(); box.innerText = '';
    setTimeout(() => document.body.appendChild(f), 300);
    return;
  }
  const icon = document.createElement('span'), to = p.get('phone');     // clock first, then a tick, as WhatsApp does
  icon.dataset.icon = 'msg-time';
  if (to !== '777') document.getElementById('main').append(icon);       // 777: WhatsApp renamed its icons
  if (to !== '555') setTimeout(() => { icon.dataset.icon = 'msg-check'; }, 1300);     // 555: no internet, the clock stays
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


def test_different_text_in_the_box_is_never_sent(sender):
    result = sender.send("222", "hello")
    assert result.outcome is Outcome.FAILED and MockWhatsApp.log == []


def test_a_send_that_never_completes_is_uncertain_and_the_draft_is_cleared(sender):
    result = sender.send("111", "hello")
    assert result.outcome is Outcome.UNCERTAIN and MockWhatsApp.log == []
    page = sender._page_obj
    assert page.inner_text('footer div[contenteditable="true"]').strip() == ""


def test_a_box_that_vanishes_after_enter_is_uncertain_not_sent(sender):
    """R29a: the box being gone proves nothing (logged out, page replaced); it used to count as sent."""
    result = sender.send("333", "hello")
    assert result.outcome is Outcome.UNCERTAIN and MockWhatsApp.log == []


def test_a_box_that_is_redrawn_empty_counts_as_sent(sender):
    assert sender.send("444", "hello").outcome is Outcome.SENT


def test_a_message_whatsapp_still_holds_is_uncertain_not_sent(sender):
    """R32: the box is empty but the message shows a clock, so it is still on this PC."""
    result = sender.send("555", "hello")
    assert result.outcome is Outcome.UNCERTAIN and "clock" in result.detail


def test_a_tick_that_comes_late_still_counts_as_sent(sender):
    result = sender.send("60123456789", "hello")
    assert result.outcome is Outcome.SENT and result.detail == ""


def test_no_icon_at_all_is_sent_but_says_the_tick_was_not_seen(sender):
    result = sender.send("777", "hello")
    assert result.outcome is Outcome.SENT and "tick" in result.detail


def test_no_internet_before_enter_is_a_definite_failure_not_uncertain(tmp_path):
    s = WhatsAppWebSender(tmp_path / "profile", base_url="http://127.0.0.1:9", executable_path=CHROMIUM,
                          headless=True, open_timeout_ms=3000, sent_timeout_ms=1500)   # port 9: nothing listens
    try:
        result = s.send("60133333333", "hello")
    finally:
        s.close()
    assert result.outcome is Outcome.FAILED and "internet" in result.detail


def test_closed_browser_window_is_reopened_automatically(sender):
    assert sender.ready() is None
    sender._page_obj.close()
    assert sender.send("60133333333", "after close").outcome is Outcome.SENT
