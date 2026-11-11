# FollowUp Desk: Design Document

Version 1.0. Replaces the earlier script-and-Task-Scheduler plan. The core concept is unchanged: **Excel data in, the shop's own pre-typed WhatsApp messages out, each customer messaged once.**

---

## 1. What changed and why

| Earlier plan | This design | Reason |
|---|---|---|
| Command-line script run by Task Scheduler | Desktop app with one big ON/OFF toggle | Non-technical user; a visible state is safer than a hidden job |
| WhatsApp Cloud API | WhatsApp Web driven in the PC's own Edge | Your requirement: no extra cost (see section 3 for the trade-off) |
| Messages in code/config | Messages, rules and settings in the client's Excel file | Client edits everything in a tool they already know |
| "First visit + monthly" only | Rule table: first-visit, check-up (adults, parents of children), birthday with voucher | Your new message types, without code changes for new ones |
| Clock trusted | Clock verified against internet time; "today" computed in the shop's time zone | Your date/time-change requirement |

Kept from before, because they were right: dry-run/preview, a ledger that is written **before** sending, a kill switch, masked logs, validate-before-send.

## 2. Requirements and where each is met

| Requirement | Mechanism | Section |
|---|---|---|
| Clickable, toggleable, non-technical | Tkinter window, one TURN ON/OFF button, plain-language status | 4 |
| Reads Excel data | `workbook.py`, read from a temporary copy | 5 |
| Pre-typed messages, easily editable | `Messages` sheet; typos caught at load | 5 |
| Follow-ups, parent check-up reminders, birthday + voucher | `Rules` sheet (6 starter rules) | 5, 6 |
| No extra cost | Free WhatsApp Web route | 3 |
| Each message once; repeats only for missed times | Once-only ledger + grace window + Missed tab | 6, 7 |
| Date/time changes, humans missing dates | Clock verification, shop time zone, grace/missed, first-run baseline | 7 |
| Secure | No stored credentials; least data; masked logs; untrusted-input handling | 8 |
| Maintainable, scalable customer info | Any new Excel column is a usable `{placeholder}`; 20,000 customers measured | 10 |
| Least complexity | 10 small modules, 3 dependencies, no server, no database to administer | 4 |

## 3. The decision you must make with the client: how messages are sent

"Automatic and free" rules out the official WhatsApp Business API, which charges per business-initiated message. The free route is **automating WhatsApp Web**. It is **unofficial**: WhatsApp's terms prohibit automated messaging by unofficial means, so the shop's number **can be restricted or banned**, and WhatsApp can change its page at any time and break sending. I can't give you a probability for a ban. Treat it as real.

| Option | Cost | Fully automatic | Compliant | Fits your brief |
|---|---|---|---|---|
| **A. WhatsApp Web automation (this build)** | Free | Yes | No | Yes |
| B. Official Cloud API | Per-message fees, Meta business verification, approved templates | Yes | Yes | No (cost) |
| C. Click-to-chat queue (app opens each chat, staff presses Send) | Free | No | Yes | No (not automatic) |

**Containment built in (these lower the risk; they do not remove it):**
- Only customers with `consent = Yes` and `status = Active` are ever messaged.
- Low, gradual volume: daily cap (30), small batches (5), random 30 to 90 second gaps, sending hours only.
- Each message is personal (name, child's name), never a blast.
- Circuit breaker: three problems in a row stops sending and alerts the client.
- No evasion tooling. I deliberately did **not** add browser-fingerprint masking: it would deepen the terms violation and is unnecessary.
- Messages are one-way notifications; customers reply to a normal chat that the client handles.

**What to put in the contract:** a written risk acknowledgement; a recommendation to use a **dedicated number** (not the shop's only line); no uptime guarantee for the WhatsApp side; the Section 12 upgrade path to Option B if a ban or the page changes make this unworkable. Only the `Sender` class changes for that upgrade.

## 4. Architecture

```
            ┌────────────── GUI thread ───────────────┐        ┌───────── Worker thread ─────────┐
 Excel ───> │ gui.py (draws)  <──  controller.py      │ queue  │ load workbook → Runner.cycle()  │
 (client)   │ ON/OFF, tables       state + scheduling │ ─────> │   clock check → plan → claim →  │ ──> WhatsApp Web
            └─────────────────────────────────────────┘ events │   send → record (store.py)      │     (Edge)
                                                               └─────────────────────────────────┘
 Pure core (no I/O, fully unit tested):  domain.py  rule engine, templates
 Edges:  workbook.py (Excel)  store.py (SQLite ledger)  clock.py (internet time)  sender.py (WhatsApp)
```

| Module | Responsibility |
|---|---|
| `domain.py` | Customer, Rule, rule engine, template validation/rendering. No clock, no I/O |
| `workbook.py` | Read and validate the four sheets; never guess at bad data |
| `store.py` | Once-only ledger (SQLite); state machine; recovery |
| `clock.py` | Verify the PC clock against internet time |
| `runner.py` | One cycle: safeguards in a fixed order, then claim, send, record |
| `sender.py` | `Sender` interface; WhatsApp Web implementation; a fake for tests and demo |
| `controller.py` | Everything the window does, without widgets; owns the worker thread |
| `gui.py` | Thin Tkinter layer |
| `config.py`, `template.py`, `__main__.py` | App settings/logging, workbook generator, entry points |

**Principles applied, and where you can see them**
- *Separation of concerns / functional core, imperative shell:* all date and rule logic is pure; I/O is at the edges.
- *Dependency inversion:* `Runner` depends on the `Sender` protocol, so tests and demo use `FakeSender` and the real sender is swappable (the Option B upgrade).
- *Time as a parameter:* nothing calls `now()` inside the logic, so every date scenario is a one-line test.
- *Fail safe, fail loud:* invalid settings stop the app; a bad row is excluded and listed, never silently fixed; an unverifiable clock blocks sending.
- *Idempotency by construction:* a unique index in the ledger makes a duplicate send impossible, not just unlikely.
- *Explicit state machine:* `pending → sent | failed | uncertain`; no implicit states.
- *Single writer:* one worker thread owns the browser and database (Playwright objects are thread-bound).
- *Isolate the volatile:* everything that depends on WhatsApp Web's page is in `SELECTORS`, one place.

**Why these technologies (least complexity):** Python plus Tkinter ships a window with no extra install. `openpyxl` reads Excel. SQLite is built in and needs no administration. Playwright drives the **Edge already on every Windows 10/11 PC**, so no browser download. Three dependencies in total, versions pinned. Rejected: a local web server (security surface, more moving parts), an `.exe` bundle (fragile with Playwright, untestable here), a background Windows service (invisible state is what we are avoiding).

## 5. The Excel file (the client's whole interface)

Six sheets (the Scheduled sheet is optional); the app re-reads the file every few minutes and before every batch.

| Sheet | Contents |
|---|---|
| **Customers** | `customer_id, name, type (Adult/Child), guardian_name, phone, birthday, first_visit_date, last_checkup_date, consent, status`, plus any extra columns |
| **Messages** | `name, text`; placeholders like `{name}`, `{guardian_name}`, `{shop_name}`, `{birthday_voucher}` or any column |
| **Rules** | `id, name, enabled, audience, when, date_column, offset_days, grace_days, message` |
| **Scheduled** | `id, name, enabled, send_date, send_time, audience, customer_ids, grace_days, message`: one-off messages at a chosen date and time |
| **Settings** | shop name, voucher text, time zone, sending hours, limits, country code |
| **Help** | Plain-language instructions |

- **Children:** the `phone` column holds the **guardian's** number; messages are addressed with `{guardian_name}` and mention the child with `{name}`.
- **Adding customer information later:** add a column. It is immediately usable as `{column_name}` in a message. No code change.
- **Dropdowns and date validation** in the template prevent most typing errors. Everything is still re-validated by the app.
- **`consent` blank is an error,** not "Yes". **`status = Opted-out`** stops all messages at the next check.
- Rule `id` and `customer_id` are the **identity keys** for the ledger. If the client changes a `customer_id` for the same person, the app treats them as a new customer. The Help sheet says not to.

### 5.1 The shop's own customer log (added 2026-11-10)

The client keeps customers in their own table (`FOLLOW UP.xlsx`: `DOC, NAME, CONTACT NO, GENDER, OR NO, ITEM TYPE`
plus DOC+14 / DOC+270 formula columns), one row per **collection**. Requirement: the app must adapt to that file, and must not change how it is laid out or saved.

- **Detection:** a file with none of the FollowUp sheets, and either a companion file or a sheet with `DOC`/`NAME`/`CONTACT NO` headings (header row searched in the first 10 rows), is a shop log (`workbook.is_shop_log`).
- **Sheets:** every sheet with those headings is read, each with its own heading row, unless the `customer_sheet` setting names one. Identity (below) is by person, so the same person and DOC on two sheets is still messaged once. Rows without an `OR NO` get the id `ROW<n>` on the first sheet and `<sheet>:ROW<n>` on later sheets, so ids do not clash.
- **Read-only:** the log is read from a temporary copy like any data file. Messages, Rules, Scheduled, Opt-out and Settings live in the companion **`FollowUp Settings.xlsx`** next to it (`template.build_settings_workbook`, created when the file is chosen in the window). Column headings are configurable in Settings (`col_date`, `col_name`, `col_phone`, `col_receipt`, `col_item_type`, `col_status`, `child_item_types`).
- **Timing:** rules count from `DOC` (`when = Every time`, offsets 14 and 270), not from the formula columns. Cached formula values disappear if a non-Excel tool saves the file, and typed-over cells already held years like 2418.
- **Identity:** a ledger key per *person* = salted SHA-256 of normalised phone + name (`Customer.person`). With `Every time` on DOC this gives one message per person per collection. Repeated order rows (one customer had 118 identical rows) collapse to one message. A parent and child sharing a number remain two people. Inserting or sorting rows changes nothing. Correcting a phone or name creates a new key, which can repeat a message still inside its grace window.
- **Consent:** collected on paper in store (`consent_basis` setting records how). Every row counts as consented, and opt-outs are honoured through the Opt-out sheet or an optional `STATUS` column.
- **Data checks:** missing/invalid phone and empty name are errors (row skipped). A DOC that is not a date is a warning. A DOC more than `future_days_allowed` (60) in the future is an error. A DOC in the near future is a warning. Duplicate rows are listed as info.
- **Phones:** `+` means already international (a `+65` number was previously turned into `60 65…`, a different person). Notes in brackets are dropped, and the first of several numbers is used.

## 6. How the rules work

Each rule: **who** (audience) · **which date** (`date_column`) · **how often** (`when`) · **offset** (days after, negative = before) · **grace** (how late is still acceptable).

| `when` | Meaning | Once-only key | Typical use |
|---|---|---|---|
| Once | One message per customer, ever | customer + rule | Follow-up 3 days after first visit |
| Every time | One message per distinct date value | customer + rule + date value | Check-up reminder 12 months after `last_checkup_date`; updating that date after a visit starts the next cycle |
| Yearly | One message per year on the anniversary | customer + rule + year | Birthday; the original date is never its own anniversary; 29 Feb falls back to 28 Feb |

**Window:** a message is *due* from its date until `grace_days` later (sent automatically). After that it is *missed*: listed on the **Missed** tab, sent only if the client clicks "Send these now", and dropped from the list after `missed_visible_days` (30). A birthday wish three weeks late is a decision for the shop, not the software.

**Scheduled messages (fixed date and time):** the Scheduled sheet holds one-off messages such as a closure notice or promotion. A row is sent to everyone in its `audience`, or only to the `customer_ids` listed. Nothing is sent before `send_date` + `send_time` (shop time zone); afterwards the same grace, missed, consent, sending-hours, daily-cap and clock-check rules apply. It reuses the existing ledger with the key (customer, `sched_<id>`, "once"), so each customer receives it at most once; resending the same text later needs a new row with a new `id`. A named list that matches nobody sends to nobody (it never widens to everyone), and a broken row switches off only that row. A large broadcast is spread over several days by `max_per_day`, so give it enough `grace_days`.

**Starter rules:** follow-up after 3 days (adult, child), check-up after 365 days (adult) and 180 days (child, to the guardian), birthday with voucher (adult, child; grace 2 days). All editable.

## 7. Failure and time-handling matrix

| Scenario | Behaviour |
|---|---|
| PC clock wrong (date or time) | Compared with internet time; difference over 15 minutes **blocks all sending** with an instruction to fix Date & Time |
| PC time zone wrong, or daylight saving | "Today" is computed in the **shop's configured time zone** from UTC, so it cannot be wrong |
| No internet | No verified clock, so nothing is sent; sending needs the internet anyway |
| Clock moved backwards or forwards by someone | Same check; additionally the ledger makes re-sending impossible regardless of dates |
| PC off or app closed on the due day | Still sent when the app is back, up to `grace_days` late; otherwise shown on **Missed** |
| Installed on a shop with years of history | **Baseline:** nothing due before the first-run date (or `start_date`) is ever sent or listed, so there is no flood |
| Staff forget to update a date | The message simply is not due; nothing wrong is sent. Blank dates are skipped quietly |
| Staff mistype a date | Invalid dates are reported in **Data check**; that rule is skipped for that customer |
| Staff edit the file while the app reads it | App reads a temporary copy; a half-saved file produces an error for that cycle only |
| Customer opts out | Set `status = Opted-out`; takes effect on the next batch (batches are small) |
| Message has an empty field (e.g. no voucher text) | That message is **not sent** half-empty; listed in Data check |
| Typo in a message such as `{nmae}` | Caught when the file loads; that message and its rules are off |
| Rule renamed in Excel | No effect: history is keyed on the rule `id` |
| App killed or power cut mid-send | The message was recorded `pending` first; on restart it becomes `uncertain` and is **never resent automatically**. The client checks the chat and clicks "It WAS sent" or "It was NOT sent" |
| WhatsApp not logged in | Cycle stops before claiming anything; banner says to click Connect WhatsApp |
| Invalid number | Recorded `failed`; retried up to 3 times, then shown as given up |
| Three problems in a row | Circuit breaker stops the cycle; client must look, then toggle OFF/ON |
| Browser window closed by staff | Reopened automatically on the next send |
| Two copies of the app | Second copy refuses to start (port lock) |
| Daily cap reached | Rest go out the next day, still inside their grace window |

Design stance: **a missed message is recoverable; a duplicate is not.** Every ambiguous case resolves toward "do not send, tell the client".

## 8. Security and privacy

- **No stored secrets.** There is no API token. The WhatsApp session is a browser profile in the Windows user's `%LOCALAPPDATA%` folder: it is effectively the shop's WhatsApp login, so protect the PC (BitLocker, a password, never copy that folder, never sync it to a cloud drive or Git).
- **Least data.** The ledger holds only `customer_id`, rule id, dates and status: no names, numbers or message text. Rows older than 730 days are deleted.
- **Logs** hold customer id and a masked number (`6012****789`), never message text.
- **Untrusted input.** The Excel file is validated cell by cell. Templates are substituted by regex, never `str.format`, so cell text cannot execute anything. Formulas are read as their saved values only.
- **Consent is enforced in code,** not by convention: no consent, no message, and the starter template ships with consent = No. For the shop's own log (5.1), consent is collected on paper. The app then enforces opt-out instead: the Opt-out sheet, a "Reply STOP" line in every starter message, a pseudonymous ledger key (no phone or name stored), and a starter settings file that sends nothing until `shop_name` is filled in.
- **Do not store prescriptions or health results in this file.** Only what the messages need.
- **PDPA (Malaysia).** The shop is the data user; you are a processor. Put a short data-processing clause in the contract (purpose, access limits, no copies after support ends, breach notification). Guardian consent for children's data. I am not a lawyer: have the client confirm current obligations.
- **Supply chain:** three pinned dependencies; run `pip-audit` before each release.

## 9. Testing: what is verified and what is not

**Verified here (136 automated tests, all passing):** rule engine including leap days, year boundaries and grace edges; template validation; workbook validation (35 cases); ledger state machine including a killed-process simulation; clock checks; runner scenarios (exactly-once across cycles and restarts, caps, batches, breaker, retries, uncertain outcomes, PC off for 10 days, time-zone midnight boundary, opt-out, rule rename, empty field); controller with a real worker thread; the browser sender's mechanics against a **local mock chat page** (symbols, emoji, newlines, invalid number, stuck send, closed window). Performance measured: 20,000 customers load in about 2.4 seconds and plan in about 0.2 seconds in the build environment.

**Unattended-operation tests (`tests/test_unattended.py`):** the app is started as it starts after a PC restart (ON remembered), nobody clicks, and only simulated time passes while the window's one-second `tick()` is driven. They show a scheduled message is sent by itself at its time and only once (also through the real browser sender against a mock chat page), survives an app restart, is caught up when the PC was off (within grace) and left for the client when too late, is blocked by a wrong PC clock or a logged-out WhatsApp (then sent when it returns), and a three-day soak sends every message exactly once. Deliberately breaking the code (ignoring scheduled rows, ignoring the time of day, disabling the clock check) makes these tests fail, so they are not vacuous.

**Not verified, and I will not claim otherwise:**
1. **The real WhatsApp Web page.** The selectors (`#pane-side`, the compose box) are my best knowledge and are untested against live WhatsApp. This is the highest-risk item. Test it first with your own number.
2. **The Tkinter window.** *Update 2026-11-01:* now run on Windows. The window opened, TURN ON sent the demo messages and all tables updated (see `docs/EVALUATION.md`). Layout on the client's screen is still unseen.
3. **Windows specifics.** *Update 2026-11-01:* Edge via Playwright's `msedge` channel was run on Windows against the live WhatsApp Web page (QR shown). The Startup-shortcut logic was tested. The `.bat` files as a whole and `os.startfile` have not been run.
4. **Excel's behaviour with the generated template's data validation** (opened only with openpyxl, not Excel).

**Acceptance test sequence on a Windows PC:** `python -m pytest` → `Try Demo.bat` (window opens, six messages "sent" in the demo) → connect WhatsApp with a spare number → send to **your own** number (one consenting row) → only then real data.

## 10. Maintainability and scalability

- **New message type:** add a row to Rules and Messages. No code.
- **New customer field:** add a column; use `{column}`. No code.
- **WhatsApp page changes:** update `SELECTORS` in `sender.py`.
- **Schema changes:** the ledger migrates via `PRAGMA user_version`.
- **Size:** about 20,000 customers is comfortable on Excel. Beyond roughly 50,000 rows, move customers to SQLite; `domain.py` and `runner.py` do not change.
- **Versioning:** tag releases; the client PC runs a tag, never the main branch (see the earlier guide).
- **Diagnostics:** `python -m followup_desk --check file.xlsx --date YYYY-MM-DD` prints what would be sent on any date, with no WhatsApp involved. This is your main support tool.

## 11. Go-live checklist

1. Install (`install.bat`), run `Try Demo.bat`, confirm the window and flow.
2. Create the client's file from the starter; the client rewrites the six messages in their own words and sets the shop name and voucher text.
3. Import customers. Set `consent` honestly; blank or unknown is **No**.
4. **Data check** tab shows no errors; run `--check` with a few future dates.
5. Connect WhatsApp (QR); send to **your own** number first.
6. Confirm the shop's time zone and sending hours.
7. Turn ON during a supervised first day; check **Activity** and the customer's phone.
8. `install.bat` puts a shortcut to `Start FollowUp Desk.bat` in the Startup folder (`shell:startup`); confirm it is there. When the app is ON it also opens WhatsApp Web by itself at start-up and when turned ON (no "Connect WhatsApp" click; only a QR scan if the session expired). Enable BitLocker and automatic Windows updates.
9. Back up the Excel file and `%LOCALAPPDATA%\FollowUpDesk\state.db` weekly.
10. Hand over: one-page guide (open file, edit messages, set Opted-out, read the banner, what CHECK THE CHAT means), the signed risk acknowledgement, and support terms.

## 12. Out of scope now, and the upgrade path

- Reply handling, conversations, appointment booking: the client's, by design.
- Excel export of the log; a Settings editor inside the app; email alerts when the app stops (a heartbeat to a free monitoring service is the natural next step).
- **Option B upgrade:** implement `Sender` with the Cloud API (pre-approved templates, fees, business verification). The ledger, rules, clock, and window logic are unchanged.

## 13. Questions that would change the design

1. **Sending method:** will the client accept the unofficial-route risk in writing, ideally with a dedicated number? If not, Option B (a cost) or C (not automatic) is the only compliant path.
2. **Child check-up cycle:** is 180 days right, and is the check-up interval for adults 365 days? Both are one cell each.
3. **Birthday voucher:** one shared voucher text, or a unique code per customer (a `voucher_code` column works already)? Does it expire?
4. **Customers' language:** English only, or Malay/Chinese variants? (Needs a `language` column and per-language messages.)
5. **Who edits the Excel file, and where is it stored** (local PC, OneDrive)? A synced file can be mid-sync when read; the app tolerates it but it is worth knowing.
6. **Shop opening days:** should sending skip Sundays or public holidays? (A small addition, not built.)
