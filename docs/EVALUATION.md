# FollowUp Desk: Evaluation and Deployment-Readiness Report

Evaluation date: 2026-11-01. Environment: Windows 11, Python 3.14, Microsoft Edge, Playwright 1.56.
Companion documents: `GUIDE.md` (how to set up and use it, in plain language), `DESIGN.md` (decisions and rationale).

---

## 1. Verdict

**Ready for a supervised pilot on the client's PC. Not yet ready for "install and walk away".**

Everything that can be tested without the client's WhatsApp account passed. The one thing that cannot be tested
without it, the logged-in send on the real WhatsApp Web page, is also the thing that matters most. It is
unproven. If it fails, it fails safely (see section 6, risk 1).

| Question | Answer |
|---|---|
| Does it meet the request? (pre-typed message, linked WhatsApp account, sent with nobody clicking) | **Yes, by design and by test.** Sending and scheduling are automatic once the app is ON. |
| Does it survive changes to the Excel data? | **Yes**, within stated limits (section 5). Mistakes are reported and skipped, never guessed. |
| Is it safe against duplicates and wrong-date sends? | **Yes.** Once-only ledger, written before sending; clock verified against the internet. |
| Is it proven on live WhatsApp? | **No.** The logged-out page was checked; the logged-in send was not. |
| Is it compliant with WhatsApp's terms? | **No.** It automates WhatsApp Web, which is unofficial. The number can be restricted. |

---

## 2. The request, and where it is met

> If already connected to a WhatsApp (Business) account, and the message is pre-typed by the client, the system
> automatically sends the message, with no one clicking or sending it. Scheduling must also be automatic.

| Requirement | How it is met | Where |
|---|---|---|
| Client pre-types messages | `Messages` sheet in Excel | `workbook.py:191` `load_book`; `template.py:39` |
| Sends with no click | Window timer calls `tick()` every second; `tick()` starts a cycle when due | `gui.py:170`; `controller.py:207` |
| No click inside WhatsApp | Chat is opened with the text prefilled; the program presses Enter | `sender.py:141` and `149` |
| Scheduling is automatic | `Scheduled` sheet: nothing is sent before `send_date` + `send_time`, then it goes by itself | `domain.py:170` `evaluate_scheduled`; `workbook.py:278` |
| No "Connect WhatsApp" click | Added in this evaluation: WhatsApp Web opens by itself at start-up and when turned ON | `controller.py:105` `_do_warmup`; `:157`; `:181` |
| Starts without anyone opening it | Added: `install.bat` creates the Startup shortcut | `install.bat` |
| Remembers ON across restart or power cut | `AppConfig.enabled` saved to disk | `config.py:21` |
| WhatsApp Business account | Works: Business accounts link to WhatsApp Web by QR in the same way. Not tested with a Business account specifically. | n/a |

**Still done by a person, by design:** the first TURN ON (once); scanning the QR if WhatsApp logs out; resolving
"CHECK THE CHAT" lines; and the **Missed** tab (messages later than `grace_days` wait for a click, because a late
birthday wish is a business decision). Raise `grace_days` to move messages out of Missed and into automatic.

---

## 3. How the system works (plain English)

1. **Excel is the control panel.** Customers, messages, timing rules, scheduled messages and settings live in one file.
2. **Every 5 minutes** (while ON) the app re-reads the file from a copy and works out who is due.
3. **Safety checks run in a fixed order; any failure stops the cycle and the banner says why:**
   file valid, then clock matches internet time (within 15 minutes), then inside sending hours (default 10:00 to 18:00),
   then something due, then WhatsApp connected, then under the daily cap (30) and batch size (5).
   (`runner.py:122` `cycle`: clock 130, hours 135, ready 146, cap 151.)
4. **Each message:** recorded as `pending` in the private ledger first, then sent, then recorded as `sent`,
   `failed` or `uncertain`. A random 30 to 90 second pause separates messages. Three problems in a row stops the batch.
   (`runner.py:171` claim, `:176` send, `:180` record, `:193` stop.)
5. **No duplicates, ever.** A unique database index makes a second claim impossible (`store.py:35`, `:73`).
   If the PC dies mid-send, the message becomes `uncertain` at next start and is never auto-resent (`store.py:109`).
6. **Who is eligible:** consent = Yes, status = Active, valid phone (`domain.py:49`).
7. **Time:** "today" is computed in the shop's time zone from verified UTC, so a wrong PC date, wrong PC time zone or
   daylight-saving change cannot cause a wrong-day send (`clock.py:40`; `runner.py:91`).

Module map and plain-language walkthrough of every Excel sheet and window control: see `GUIDE.md` parts 4, 5, 8.

---

## 4. What was done in this evaluation

### 4.1 Changes made to the code and files

| Change | File | Reason |
|---|---|---|
| WhatsApp Web now opens automatically at start-up (if remembered ON) and when TURN ON is pressed; a problem such as an expired QR is reported immediately | `controller.py:105` `_do_warmup`, `:157`, `:181` | Removes the "Connect WhatsApp" click; shows a QR problem before a message is due |
| 2 new tests for the above | `tests/test_controller.py` (end of file) | Prove `ready()` runs with no click, both on TURN ON and at start-up |
| Startup-folder shortcut added to the installer | `install.bat` | The app launches with Windows, so scheduled messages need no one to open it |
| Go-live item 8 updated | `docs/DESIGN.md` | Matches the new behaviour |
| New documents | `docs/GUIDE.md`, `docs/EVALUATION.md` | Plain-language guide and this report |
| Verification scripts saved | `docs/verification/` | So every result below can be reproduced |

No other behaviour was changed. Safety rules, ledger and rule engine are untouched.

### 4.2 Tests and checks, with results

| # | Check | Method | Result |
|---|---|---|---|
| 1 | Automated test suite | `python -m pytest` in a clean venv | **129 passed, 9 skipped** (the 9 need Chromium for the mock-WhatsApp page) |
| 2 | Unattended operation (nobody clicks) | `tests/test_unattended.py` | Pass: scheduled message sent at its time, once; survives restart; catches up when PC was off; blocked by wrong clock or logged-out WhatsApp, then sent when it recovers |
| 3 | The real window | `docs/verification/gui_drive.py` drives the real Tkinter window on the demo: press TURN ON, wait 25 s | Pass: banner changed to "ON...", button to "TURN OFF", 5 messages "sent" (batch size), Activity tab showed 5 rows, footer "Messages today: 5 of 30", Data check listed the bad phone number |
| 4 | Demo launches on Windows | `python -m followup_desk --demo` for 12 s | Pass: no crash (it starts OFF, so nothing sends until TURN ON; this is expected) |
| 5 | Edge driven by Playwright on Windows, against live web.whatsapp.com | `docs/verification/edge_check.py`, throwaway profile | Pass: page loaded; QR code (`canvas`) appeared at about 20 s; chat list and compose box absent while logged out. So "logged out" is distinguishable from "logged in" |
| 6 | Startup shortcut logic | `docs/verification/shortcut_check.ps1`, writes to a scratch folder | Pass: target, working folder and minimised style correct. **`install.bat` as a whole was not run**, to avoid creating a real shortcut and a venv on this PC |
| 7 | Excel data changes | `docs/verification/data_check.py` | See section 5 |
| 8 | Scale | 20,000 customers | Loaded and planned in 11.6 s here (the design doc measured about 2.6 s on other hardware). Acceptable for a 5-minute check |
| 9 | Leftover processes | Process listing after tests | None |

Checks 3 to 6 close three of the four items the design doc listed as "not verified" (the Tkinter window, Edge via
Playwright on Windows, and the shortcut logic). The fourth (Excel's own handling of the template's dropdowns) and the
real WhatsApp page remain open.

---

## 5. Resilience to changing Excel data

Results from `docs/verification/data_check.py` (fixed copy: workbooks are saved before loading; cell addresses match the real Settings layout).

| What the client does | What the app does |
|---|---|
| Types a phone without the leading 0 (Excel drops it), or as `+60 12-345 6789` | Normalised to a valid number |
| Types `YES `, `adult `, `active` with stray spaces or odd case | Accepted |
| Types dates as text (`14/06/1990`) or real Excel dates | Accepted |
| Leaves blank rows; uses a numeric-looking id (`102`) | Accepted; blank rows ignored |
| Adds new customers, rules, messages, or a brand-new column used as `{voucher_code}` | Works with no code change. A customer with that value empty is **not** messaged half-empty; it is listed under Data check |
| Child with no guardian name; blank consent; duplicate id | Row skipped with a clear reason in Data check |
| A date that is not a date | That rule is skipped for that customer, with a warning |
| Renames a **date column** a rule depends on | That rule is switched off with a clear error; other rules keep working |
| Leaves a **message empty** | That message and the rules using it are switched off, with an error |
| Deletes the optional Scheduled sheet | Fine: scheduled messages are simply off |
| Renames the **Messages sheet**, or types `6pm` in a time setting | Whole app stops with a plain-language message (fails loud, sends nothing) |
| Opts a customer out | Takes effect on the next cycle |

**Changes the app cannot absorb safely (rules for the client):**
- Do not change a `customer_id` or a rule `id`. The app sees a new person or rule and may message again.
- Do not rename sheets or column headings.
- After correcting a typo in `last_checkup_date`, an "Every time" rule treats it as a new cycle and may send once more.
- Add customers promptly. A message already past `grace_days` when the row is added goes to **Missed**, not to automatic sending.
- Keep a backup of `state.db`. If lost, a message sent recently and still inside its grace window could be sent again.

---

## 6. Risks and open items, ranked

| # | Risk | Likelihood / impact | Mitigation | Status |
|---|---|---|---|---|
| 1 | **The logged-in send path is unproven on live WhatsApp Web.** The compose-box selector and Enter keypress were only tested against a mock page. | Medium likelihood of needing a tweak; high impact if untouched (nothing sends) | Failure is safe: recorded as failed or uncertain, banner shows it, circuit breaker stops after 3. One-line fix at `sender.py:21` `SELECTORS`. **Pilot with your own number first.** | **Open, unverifiable without the client's account** |
| 2 | **Unofficial route.** WhatsApp's terms prohibit automated messaging this way; the number can be restricted, and WhatsApp can change the page at any time. | Real; cannot be quantified | Dedicated number; low volume (cap 30, batches of 5, pauses); consent only; written risk acknowledgement; upgrade path is replacing only the `Sender` class with the official Cloud API | **Accepted risk, needs the client's written agreement** |
| 3 | `install.bat` not run end to end | Low | Shortcut logic tested separately; the rest is the original script. Run it once at the pilot | Open |
| 4 | PC asleep, off, or offline during sending hours | Medium | Set the power plan to never sleep; the app catches up within `grace_days` | Client setting |
| 5 | Daily cap of 30 is a deliberate throttle. If more than 30 messages fall due per day, a backlog builds and the late ones move to Missed | Depends on the shop's volume | Check expected daily volume; raise `max_per_day` consciously, accepting more WhatsApp risk | Check at pilot |
| 6 | Waiting only 30 s for WhatsApp to load can time out on a slow PC | Low; harmless (retries in 5 min) | Raise `open_timeout_ms` (`sender.py:72`) to 60 s on slow machines. **Not yet changed** | Recommended |
| 7 | Staff closing or typing in the Edge window | Low | The window is reopened automatically on the next send; tell staff to leave it alone | Training |
| 8 | Logged-out session while a customer is being messaged: each 5-minute retry reloads the page and can reset a QR someone is scanning | Low | Scan promptly after the banner appears | Minor |
| 9 | Excel's handling of the template's dropdowns not opened in real Excel | Low | Open the starter file once in Excel during setup | Open |

---

## 7. Pilot and go-live plan

**Day 0 (setup, about 1 hour)**
1. Install Python 3.11+ ("Add to PATH"). Run `install.bat`. Confirm the shortcut exists (`shell:startup`).
2. Run `Try Demo.bat`; confirm the window and flow. Nothing is sent.
3. Start the real app; create the starter file; rewrite the six messages; set `shop_name`, `birthday_voucher`, time zone, sending hours.
4. Click **Connect WhatsApp**; scan the QR with the shop phone.
5. In Settings, set `start_date` to the intended go-live date.

**Day 0 (the acceptance test, the part that settles risk 1)**
6. Add one customer row with **your own number**, consent = Yes, `first_visit_date` set so a rule is due.
7. Add a Scheduled row (`enabled = Yes`) for 10 minutes from now to your own number.
8. TURN ON. Confirm both messages arrive on your phone with nobody touching anything, and exactly once.
9. Restart the PC. Confirm the app comes back by itself, shows ON, and does not resend.

**Day 1 to 3 (supervised)**
10. Import real customers with `consent` set honestly. Aim for "No problems found" on the Data check tab.
11. TURN ON. Watch Activity and the footer counter. Check a few messages on customers' phones.
12. Confirm expected daily volume against the cap (risk 5).

**Hand-over:** the one-page guide (`GUIDE.md` parts 4, 5, 9), the signed risk acknowledgement, a dedicated number, and a weekly backup of the Excel file and `%LOCALAPPDATA%\FollowUpDesk\state.db`.

**If the acceptance test fails:** copy the Activity tab detail and `%LOCALAPPDATA%\FollowUpDesk\logs\app.log`
and adjust `SELECTORS` in `sender.py`.

---

## 8. What this evaluation does and does not show

**Shown:** the logic is correct and well tested; the window works; Edge automation works on Windows; Excel changes are
handled safely; the automatic path needs no clicks after setup.

**Not shown:** a message actually delivered by this program through a logged-in WhatsApp (Business) account; behaviour
over weeks; WhatsApp's response to this account's volume; `install.bat` end to end.

**Reproducing the checks:** `docs/verification/` contains the four scripts. Run them with the project's Python
environment, from the project folder:

    set PYTHONPATH=%CD%
    python docs\verification\data_check.py                 (Excel-change and scale checks, no arguments)
    set LOCALAPPDATA=C:\some\scratch\folder
    python docs\verification\gui_drive.py C:\some\scratch\folder\guidemo     (opens the demo window for about 30 s)
    python docs\verification\edge_check.py C:\some\scratch\folder\edge-profile   (opens Edge on web.whatsapp.com)
    powershell -File docs\verification\shortcut_check.ps1 C:\some\scratch\folder

Point `LOCALAPPDATA` at a scratch folder for `gui_drive.py` so the real saved settings are untouched.
