# FollowUp Desk: Maintainer Notes

For the developer who installs and supports the app. Current as of 30 Dec 2026.
Why it is built this way: `DESIGN.md`. Readiness and test evidence: `EVALUATION.md`. Open work: `IMPLEMENTATION_PLAN.md`.

## 1. Where everything is

**App folder**

| File | Purpose |
|---|---|
| `install.bat` | Setup in 5 checked steps; asks about Windows Startup; safe to re-run |
| `Start FollowUp Desk.bat` | Opens the app without a console; plain message if setup was not run |
| `Try Demo.bat` | Demo with made-up data and a fake sender |
| `Remove FollowUp Desk.bat` | Removes shortcuts; asks before deleting `%LOCALAPPDATA%\FollowUpDesk` |
| `requirements.txt` | 4 pinned packages: `openpyxl`, `playwright`, `tzdata`, `xlrd` (old .xls POS export only; after an update that adds a package, re-run `install.bat`) |
| `requirements-dev.txt`, `pytest.ini`, `tests/` | Automated tests (developers only) |
| `docs/verification/` | `run_tests.py` (whole suite in parallel), `replay.py` (before/after hashes); data, GUI, Edge, shortcuts |

**Code, `followup_desk/`** (function names are stable; search for them)

| File | What it does | Key names |
|---|---|---|
| `__main__.py` | Starts app, demo or `--check`; blocks a second copy (port 47653) | `main`, `check` |
| `config.py` | Chosen file, ON/OFF, the two logs | `AppConfig`, `data_dir` |
| `workbook.py` | Reads and checks both Excel files, phones, dedup | `load_book`, `_parse_log_rows`, `read_phone`, `_merge_name_typos`, `_use_latest_number`, `_read_details`, `_attach_birthdays` |
| `domain.py` | Pure rules: who is due and when; fills in messages | `evaluate`, `typed_due`, `render` |
| `runner.py` | One sending round, safety checks in fixed order | `Runner.plan`, `Runner.cycle`, `send_summary` |
| `store.py` | Send ledger; once-only guarantee | `claim`, `finish`, `recover_pending`, `resolve` |
| `clock.py` | PC clock vs internet time | `check_clock` |
| `sender.py` | Only code that touches WhatsApp; page selectors in `SELECTORS` | `WhatsAppWebSender`, `FakeSender` |
| `controller.py` | Worker thread, scheduling, watchdog, status text | `Worker`, `Controller` |
| `gui.py` | The window (thin) | `App` |
| `template.py` | Builds settings file, demo, starter | `build_settings_workbook`, `LOG_RULES` |

**On the PC, `%LOCALAPPDATA%\FollowUpDesk\`**

| Item | What it is |
|---|---|
| `app.json` | Chosen customer file, ON or OFF |
| `state.db` | Send ledger + per-install key. Back up weekly |
| `backup\state-YYYY-MM-DD.db` | Automatic daily copies, last 7 (hold the key: keep private) |
| `wa-profile\` | The WhatsApp login. Never copy or sync |
| `logs\app.log` / `logs\technical.log` | Plain diary for the shop / details for support |
| `demo\` | The demo's own copy of all of the above |

## 2. Support commands (from the `followup-desk` folder)

```
venv\Scripts\python.exe -m followup_desk --check "C:\path\FOLLOW UP.xlsx"                     # issues; never sends
venv\Scripts\python.exe -m followup_desk --check "C:\path\FOLLOW UP.xlsx" --date 2027-03-01   # what is due that day
venv\Scripts\python.exe -m pip install -r requirements-dev.txt
venv\Scripts\python.exe docs/verification/run_tests.py                                          # full suite, ~3-6 min
```

`--check` prints names and message text: read it locally, never paste it anywhere.
For GUI runs set `LOCALAPPDATA` to a scratch folder so the real saved settings stay untouched.

**Regression replay** (any change to rules, identity, ledger or parsing): run
`docs/verification/replay.py "..\client-data"` before and after and compare the lines. Counts and hashes only; nothing personal leaves the PC.

**Before each release:** full test suite, `pip-audit -r requirements.txt`, `--check` on the shop's file.

**The package for the shop PC** (only committed files; no tests, customer data or private notes, see `export-ignore` in `.gitattributes`):

```
git archive --format=zip --prefix=followup-desk/ -o dist/FollowUpDesk.zip HEAD
```

Never copy the working folder itself: it holds the development history, tests and private notes.

## 3. Known risks and what to do

| Risk | How you notice | What to do |
|---|---|---|
| WhatsApp changes its page | Every send fails "The chat did not open" | Update `SELECTORS` in `sender.py`, run tests, test with your own number |
| Number restricted | Sends fail; phone shows a warning | Turn OFF; new number or official API (`Sender` only) |
| App or PC down unnoticed | No daily summary on the shop's number that evening (needs `shop_phone`) | Shop opens the app; check `app.log` |
| Port 47653 taken by another program | "Already running", but no window open | Restart the PC; long term: lock file (R4) |
| `state.db` key missing but history present | App says it could not start; `technical.log`: "ledger key is missing" | Restore the newest `backup\state-*.db` as `state.db`. Never delete `state.db` to "fix" it: that resends everything in its window |
| `state.db` missing but `backup\state-*.db` exists | App refuses to start and names the newest copy | Restore it and set `start_date` to tomorrow before opening the app (GUIDE, "The weekly backup"): sends made after the copy are not in it |
| Phone/name/DOC corrected after a send | Message held, listed on Data check (`Runner._corrections`) | None; two details corrected at once can still repeat once |

## 4. Changing things without code

| I want to... | Do this |
|---|---|
| Move one customer's follow-up | Type a date in their `1ST` / `2ND FOLLOW UP` (or `KID FOLLOW UP n`) cell |
| Change default timing | Rules sheet `offset_days` (used when that cell is empty) |
| Change how late it may still go | Rules sheet `grace_days` |
| Use a customer column in a message | `{heading}` in small letters, spaces as `_`, e.g. `{or_no}` |
| Stop messaging someone | Opt-out sheet (phone number), or a `STATUS` column with `Opted-out` / `Stop` (covers the whole person; unknown words also stop, with a warning) |
| One-off notice | Scheduled sheet; keep it small (30-a-day limit applies; Data check warns when it cannot reach everyone in time) |

Rules: adults F1 (DOC+14) and F3 (DOC+270) share series `FU1` / `FU2`; children K1-K6 (DOC+180 to +1080) have **no** series,
so each check-up is its own message. F2 / F4 are retired but stay in the file switched off, so their history still counts.
Never rename a rule id that has sent messages: `Runner._renamed_rule` stops sending (series kept in ledger meta `rule_series`).
One customer, several identities: `Customer.people` lists every ledger key (typo spellings, earlier numbers); one sent counts for all.
Adult or child: `Customer.kind_on(due date)`: CUSTOMER TYPE, else age (18+ = adult) from `Customer.born`, else ITEM TYPE. A linked POS file that cannot be
used sets `age_missing` (follow-ups wait, issue `PAUSED`, banner). Never use `Customer.kind` alone to pick a message.
Birthdays: one rule B1 (audience All, `Birth month` on `birthday`: any day that month, spread by `Runner._spread_months`, offset and grace not used, message `birthday`, series `BDAY`; `Yearly` still means on the day; files from 13-18 Dec 2026 have B1 adults + B2 children) need an IC/DOB column or a details (POS) file: setting
`details_file` (name or full path) or the file linked in the app (`AppConfig.details_file`, `load_book(details_file=)`,
`--check FILE --details POS.xlsx`); the setting wins. The wish is stored under the first of
`Customer.yearly_people` (the earliest collection's key) via `Due.who`, and one sent under any of them counts (`Due.known_as`).

Settings file layout: visible sheets use plain labels; the internal names are in hidden columns (`setting`, `name`). `SHOP_SETTINGS` = Settings sheet,
`LOG_SETTINGS` = hidden Advanced sheet, Rules column `switch` = the On/Off setting that controls the rule. Older layouts still load.
**Older settings files:** `python -m followup_desk.template --upgrade OLD NEW` (`upgrade_settings`) carries everything over. Back up first.
