"""Message delivery. The rest of the app only knows the `Sender` interface.

WhatsAppWebSender drives WhatsApp Web in the PC's own Microsoft Edge (installed on every
Windows 10/11 machine, so there is nothing extra to download). It costs nothing, but it is an
UNOFFICIAL route: see docs/DESIGN.md section 3 for the risk and how it is contained.
Everything that depends on WhatsApp Web's page structure is in SELECTORS, in one place.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

log = logging.getLogger("followup")

# The only place that knows what WhatsApp Web looks like. If WhatsApp changes its page,
# this is the one thing to update.
SELECTORS = {
    "chat_list": "#pane-side",                          # visible only when logged in
    "compose": 'footer div[contenteditable="true"]',    # the message box of an open chat
    # the small icon beside each message the shop sent, oldest first: clock = still on this PC, tick(s) = gone out
    "status": '#main [data-icon="msg-time"], #main [data-icon="msg-check"], #main [data-icon="msg-dblcheck"]',
    "clock": '[data-icon="msg-time"]',
}

_LAST_STATUS = """([status, clock]) => { const e = [...document.querySelectorAll(status)].pop();
                                         return !e ? '' : e.matches(clock) ? 'clock' : 'tick'; }"""


def _letters(text: str) -> str:
    """Letters and digits only: WhatsApp shows emoji as pictures and may change spaces, so compare the rest."""
    return "".join(ch for ch in text if ch.isalnum())


class Outcome(str, Enum):
    SENT = "sent"
    FAILED = "failed"        # definitely not sent
    UNCERTAIN = "uncertain"  # may or may not have gone out: never retried automatically


@dataclass(frozen=True)
class SendResult:
    outcome: Outcome
    detail: str = ""


class Sender(Protocol):
    def ready(self) -> str | None:
        """None if messages can be sent now, otherwise a plain-language reason why not."""

    def send(self, phone: str, text: str) -> SendResult: ...

    def close(self) -> None: ...


class FakeSender:
    """Used by tests and --demo: records messages and sends nothing."""

    def __init__(self, results: list[SendResult] | None = None, not_ready: str | None = None):
        self.sent: list[tuple[str, str]] = []
        self._results = list(results or [])
        self.not_ready = not_ready

    def ready(self) -> str | None:
        return self.not_ready

    def send(self, phone: str, text: str) -> SendResult:
        result = self._results.pop(0) if self._results else SendResult(Outcome.SENT, "demo")
        if result.outcome is Outcome.SENT:
            self.sent.append((phone, text))
        return result

    def close(self) -> None:
        pass


class WhatsAppWebSender:
    def __init__(self, profile_dir: Path, base_url: str = "https://web.whatsapp.com",
                 channel: str | None = "msedge", executable_path: str | None = None,
                 headless: bool = False, open_timeout_ms: int = 30_000, sent_timeout_ms: int = 15_000):
        self.profile_dir = Path(profile_dir)
        self.base_url = base_url.rstrip("/")
        self.channel = channel
        self.executable_path = executable_path
        self.headless = headless
        self.open_timeout_ms = open_timeout_ms
        self.sent_timeout_ms = sent_timeout_ms
        self._pw = None
        self._ctx = None
        self._page_obj = None

    # -- browser lifecycle (must always be called from the same thread) ---------------------
    def _page(self):
        if self._page_obj is None or self._page_obj.is_closed():
            self._restart()
        return self._page_obj

    def _restart(self) -> None:
        self.close()
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        options: dict = {"user_data_dir": str(self.profile_dir), "headless": self.headless,
                         "viewport": {"width": 1100, "height": 760}}
        if self.executable_path:
            options["executable_path"] = self.executable_path
        elif self.channel:
            options["channel"] = self.channel
        self._ctx = self._pw.chromium.launch_persistent_context(**options)
        self._page_obj = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
        self._page_obj.on("dialog", lambda dialog: dialog.accept())  # e.g. "leave site?" prompts

    def close(self) -> None:
        for closer in (lambda: self._ctx and self._ctx.close(), lambda: self._pw and self._pw.stop()):
            try:
                closer()
            except Exception:
                pass
        self._pw = self._ctx = self._page_obj = None

    # -- Sender interface ---------------------------------------------------------------------
    def connect(self, timeout_s: int = 180) -> bool:
        """Open WhatsApp Web and wait for the client to scan the QR code (first time only)."""
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        try:
            page = self._page()
            page.goto(self.base_url, wait_until="domcontentloaded")
            page.wait_for_selector(SELECTORS["chat_list"], state="visible", timeout=timeout_s * 1000)
            return True
        except PlaywrightTimeout:
            return False
        except Exception:
            # Usually the WhatsApp window was closed before the QR code was scanned, or there is no internet.
            # Not a program fault: start a fresh browser next time.
            log.info("The WhatsApp window was closed (or could not load) before the QR code was scanned.")
            self.close()
            return False

    def ready(self) -> str | None:
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        try:
            page = self._page()
            if not page.locator(SELECTORS["chat_list"]).is_visible():
                page.goto(self.base_url, wait_until="domcontentloaded", timeout=self.open_timeout_ms)
                page.wait_for_selector(SELECTORS["chat_list"], state="visible", timeout=self.open_timeout_ms)
            return None
        except PlaywrightTimeout:
            return "WhatsApp is not connected. Click 'Connect WhatsApp' and scan the QR code with the shop phone."
        except Exception as exc:
            log.warning("Microsoft Edge could not be opened for WhatsApp Web (%s)", type(exc).__name__, exc_info=True)
            return ("Microsoft Edge could not be opened for WhatsApp Web. Make sure Edge is installed and not "
                    "stuck, then turn the app OFF and ON again.")

    def send(self, phone: str, text: str) -> SendResult:
        from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeout
        page = self._page()
        url = f"{self.base_url}/send?phone={phone}&text={quote(text, safe='')}"
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=self.open_timeout_ms)
            box = page.wait_for_selector(SELECTORS["compose"], state="visible", timeout=self.open_timeout_ms)
            loaded = box.inner_text().strip()
        except PlaywrightTimeout:
            return SendResult(Outcome.FAILED, "The chat did not open (invalid number, or WhatsApp not ready)")
        except PlaywrightError as exc:         # e.g. no internet: Enter was never pressed, so nothing was sent
            log.warning("The chat page could not be opened (%s)", type(exc).__name__)  # its text holds the URL: number + message
            return SendResult(Outcome.FAILED, "The chat could not be opened (is the internet working?)")
        if not loaded:
            return SendResult(Outcome.FAILED, "The message text did not load into the chat box")
        if _letters(loaded) != _letters(text):  # e.g. an old draft in the box: never send what we did not write
            return SendResult(Outcome.FAILED, "The chat box held different text than the message")
        box.press("Enter")
        try:                                   # a box that is gone proves nothing: only an empty one means sent
            page.wait_for_function(
                "sel => { const e = document.querySelector(sel); return !!e && e.innerText.trim() === ''; }",
                arg=SELECTORS["compose"], timeout=self.sent_timeout_ms)
        except PlaywrightTimeout:
            self._clear_draft(box)
            return SendResult(Outcome.UNCERTAIN, "WhatsApp did not show that the message left the box. Check the chat.")
        return self._ticked(page)

    def _ticked(self, page) -> SendResult:
        """The message left the box; without internet WhatsApp keeps it on this PC, shown by a clock instead of a tick."""
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        icons = [SELECTORS["status"], SELECTORS["clock"]]
        page.wait_for_timeout(1000)            # the message appears in the chat just after the box empties
        try:
            page.wait_for_function(f"icons => ({_LAST_STATUS})(icons) === 'tick'", arg=icons, timeout=self.sent_timeout_ms)
            return SendResult(Outcome.SENT)
        except PlaywrightTimeout:
            if page.evaluate(_LAST_STATUS, icons) == "clock":
                return SendResult(Outcome.UNCERTAIN, "WhatsApp was still holding the message (a clock, not a tick): is the "
                                                     "internet working? It may go out later. Check the chat.")
            # no icon found: WhatsApp may have renamed it, so this alone must not stop every message
            return SendResult(Outcome.SENT, "The app could not see WhatsApp's tick. Look in the chat to be sure.")

    @staticmethod
    def _clear_draft(box) -> None:
        try:
            box.press("Control+A")
            box.press("Delete")
        except Exception:
            pass
