# FollowUp Desk: Plain-Language Guide

For shop owners, staff and anyone new to the project. No technical background needed for Parts 1 to 7.
Parts 8 to 10 are for the person who installs and maintains it. Line numbers refer to the code as it is today and
will drift as the code changes; the names next to them stay valid.

---

## Part 1. What is this, in one minute?

FollowUp Desk is a small program that lives on the shop PC. It does one job:

> **It reads your customer list from an Excel file and sends your own pre-written WhatsApp messages at the right
> time, by itself, to each customer only once.**

Examples of messages it can send:
- "Thank you for visiting" 3 days after a first visit
- "Time for your eye check-up" 12 months after the last one (6 months for children, sent to the parent)
- "Happy birthday, here is your voucher" on the birthday
- A one-off notice you choose a date and time for, such as "We are closed on Friday"

**Nobody has to click "Send".** After a one-time setup, you only keep the Excel file up to date.

---

## Part 2. The picture in your head

```
  YOU edit Excel  --->  FollowUp Desk reads it every 5 min  --->  opens WhatsApp Web  --->  message sent
  (customers,           (works out who is due today,              (on this PC, using        (customer gets it
   messages, dates)      checks all safety rules)                   the shop's number)        on their phone)
```

Three things to understand:

1. **Excel is your control panel.** Messages, timing rules and settings all live in one Excel file. Nothing is
   typed into the program itself.
2. **WhatsApp Web does the sending.** It is the same WhatsApp you use in a browser by scanning a QR code. The
   program drives it automatically in Microsoft Edge. A WhatsApp Business account linked this way works the same.
3. **A memory prevents double sends.** The program keeps a private log (a small database file) of every message
   it has sent, so a customer can never receive the same message twice, even after a restart.

---

## Part 3. Setup (once, on the shop PC)

You will need: a Windows 10/11 PC, Microsoft Edge (already installed), an internet connection, and the shop phone
with WhatsApp or WhatsApp Business.

| Step | What to do | What happens |
|---|---|---|
| 1 | Install **Python 3.11 or newer** from python.org. Tick **"Add to PATH"** during install. | Python is the engine the program runs on. |
| 2 | Double-click **`install.bat`** (in the app folder). | Downloads the 3 small components the app needs, and **adds a shortcut to Windows Startup** so the app opens by itself whenever the PC starts. |
| 3 | Double-click **`Try Demo.bat`**. | A window opens with made-up customers. **Nothing is really sent.** Use it to see how everything looks. Close it when done. |
| 4 | Double-click **`Start FollowUp Desk.bat`**. A box asks if you have a customer file. Choose **No** to create a starter file, or **Yes** to pick yours. | Creates/opens your Excel file. |
| 5 | Open the Excel file. Replace the sample messages with yours and set the shop name (see Part 4). | This is your content. |
| 6 | In the app, click **Connect WhatsApp**. Edge opens WhatsApp Web. On the shop phone: WhatsApp > Linked devices > Link a device, and scan the QR code. | The PC is now logged in as the shop. This is remembered; you will not need to scan again unless WhatsApp logs you out. |
| 7 | Add **one customer row with your own number** and consent = Yes. Click **TURN ON**. Check that you receive the message. | A safe real test before real customers. |
| 8 | Add real customers. Click **TURN ON** (if not already on). | From now on it runs by itself. |

**Tip:** the safest test is always your own number first. The WhatsApp Web page is the one part that could not be
tested here, so this step matters.

### What is already automatic after setup
- The app starts when Windows starts.
- The ON state is remembered, so it carries on after a restart or power cut.
- When ON, it opens WhatsApp Web by itself at start-up. You do not need to click Connect again.
- Messages send on their own at the right time.

### What you will still do by hand
- Click **TURN ON** the first time (a deliberate safety switch).
- Scan the QR code if WhatsApp ever logs the PC out (the banner will tell you).
- Keep the Excel file up to date.

---

## Part 4. Your daily job: the Excel file

There are two ways to keep customers. **If you already have your own customer file** (like the shop's
`FOLLOW UP.xlsx`), read **4.0** and keep working exactly as you do now. Otherwise the app's starter file
(4.1 to 4.6) holds everything in one file.

### 4.0 Using your own customer file (e.g. FOLLOW UP.xlsx)

**Nothing about your file changes.** The app only *reads* it: it never adds columns, sheets, colours or
formulas, and never saves it.

| Your file | What the app does with it |
|---|---|
| One row per collection: `DOC`, `NAME`, `CONTACT NO`, `GENDER`, `OR NO`, `ITEM TYPE` | Each row is one collection by one customer |
| `DOC` (Date of Collection) | **1st follow-up 14 days after**, **2nd follow-up 270 days after**. Counted from DOC itself, so the `1ST/2ND FOLLOW UP` columns are not needed (and a typed-over date there does no harm) |
| `ITEM TYPE` = `KID` | The kids' wording is used, sent to the number in `CONTACT NO` |
| `CONTACT NO` like `012-3720008 (M)` | The note in brackets is ignored. Overseas numbers must start with `+` (e.g. `+65 9123 4567`) |
| `OR NO` | Shown in the app; use it in Scheduled `customer_ids` to pick customers |
| The same customer on several rows with the **same DOC** (e.g. several orders) | Messaged **once** (shown as INFO on Data check) |
| The same customer with a **new DOC** (came back) | Gets that collection's own follow-ups |
| The empty rows that only hold formulas | Ignored |
| A **new sheet** in the same file (e.g. for a new year) with the same `DOC`, `NAME`, `CONTACT NO` headings | Read as well. Data check names the sheet, e.g. `Customer file sheet '2027' row 5`. To read only one sheet, put its name in `customer_sheet` in the settings file |

**Adding customers:** type a new row in your file as usual and save. The app picks it up within 5 minutes.
Inserting, sorting or filtering rows is safe. **Do not rename** the `DOC`, `NAME` and `CONTACT NO`
headings. If you ever must, change `col_date` / `col_name` / `col_phone` in the settings file to match.

**Everything else** (messages, timing, settings, the opt-out list) is in **`FollowUp Settings.xlsx`**, in
the same folder. The app creates it the first time you pick your customer file. Open it with **Open messages &
settings**. Its sheets are Messages, Rules, Scheduled, **Opt-out**, Settings and Help (they work as in 4.2
to 4.6). Before anything is sent, type your **shop name** in Settings. Until you do, the app shows an error
and sends nothing.

**Stopping messages to someone (PDPA):** type their phone number in the **Opt-out** sheet. Every starter
message ends with "Reply STOP if you would rather not receive these messages", so customers can always ask.

**Data check will list** rows with no phone, a DOC that is not a date, or a DOC more than 60 days in the
future (a likely typo, e.g. 2027 for 2025). Those rows get no messages until corrected.

The FollowUp starter file has six sheets (tabs at the bottom). **Do not rename the sheets or the column headings.**

### 4.1 Customers (one row per customer)

| Column | What to put | Notes |
|---|---|---|
| `customer_id` | A unique code, e.g. C001 | **Never change it** for the same person, or the app thinks they are new. |
| `name` | Customer name | |
| `type` | Adult or Child | Pick from the dropdown. |
| `guardian_name` | Parent's name | Required for Child. |
| `phone` | Phone number | For a Child, put the **parent's** number. A leading 0 becomes the country code (60 = Malaysia). |
| `birthday` | Date | Used for birthday messages. |
| `first_visit_date` | Date | Used for the follow-up. |
| `last_checkup_date` | Date | **Update this after every check-up**; that starts the next reminder cycle. |
| `consent` | Yes or No | **Must be Yes** to receive anything. Blank is an error, never "Yes". |
| `status` | Active or Opted-out | Set **Opted-out** to stop all messages to that person. |

You can add extra columns (for example `voucher_code`). Any column can be used inside a message as `{voucher_code}`.

### 4.2 Messages (your pre-typed text)

Two columns: `name` and `text`. Write the message and use `{name}`, `{guardian_name}`, `{shop_name}`,
`{birthday_voucher}` or any customer column where you want the details filled in.

> Hi {name}, thank you for visiting {shop_name}!

- A typo such as `{nmae}` is caught when the file loads, and that message is switched off (it appears in **Data check**).
- If a customer has an empty value for something the message needs, that message is **not sent half-empty**.

### 4.3 Rules (automatic timing based on a customer's date)

| Column | Meaning |
|---|---|
| `id` | Stable code (R1, R2...). **Do not change.** |
| `enabled` | Yes/No. |
| `audience` | Adult, Child or All. |
| `when` | **Once** = one message ever. **Every time** = again each time the date changes (check-ups). **Yearly** = every year (birthdays). |
| `date_column` | Which customer date to count from. |
| `offset_days` | Days after that date (negative = before). |
| `grace_days` | How many days late is still OK to send automatically. |
| `message` | Which message to use. |

Six starter rules are included: follow-ups, check-up reminders (adults 365 days, children 180 days), birthday with voucher.

### 4.4 Scheduled (a message at a date and time you choose)

For one-off messages like a closure notice or promotion.

| Column | Meaning |
|---|---|
| `id` | Unique (S1, S2...). To send the same text again later, add a **new row with a new id**. |
| `enabled` | Yes/No. The starter example is **No** until you change it. |
| `send_date`, `send_time` | When it should go (e.g. 2026-12-24, 10:00). Nothing is sent before this. Blank time = when sending hours open. |
| `audience` | Adult, Child or All. |
| `customer_ids` | Blank = everyone in the audience. Or list ids: `C001, C007`. If the list matches nobody, **nobody** gets it (it never widens to everyone). |
| `grace_days` | Days late still sent automatically (default 3). |
| `message` | Which message to use. |

Because the app checks every 5 minutes, a message set for 10:00 goes out at about 10:00 to 10:05.

### 4.5 Settings

| Setting | Default | Plain meaning |
|---|---|---|
| `shop_name` | (you fill in) | Used as `{shop_name}`. Required. |
| `birthday_voucher` | sample text | Used as `{birthday_voucher}`. |
| `timezone` | Asia/Kuala_Lumpur | The shop's time zone. Keeps dates right even if the PC's is wrong. |
| `send_start` / `send_end` | 10:00 / 18:00 | Messages only go out between these times. |
| `max_per_day` | 30 | Most messages in a day. The rest wait until tomorrow. |
| `batch_size` | 5 | Most messages per check. Keeps sending gradual. |
| `gap_min_seconds` / `gap_max_seconds` | 30 / 90 | Random pause between two messages. |
| `check_every_minutes` | 5 | How often the app looks for due messages. |
| `country_code` | 60 | Added to numbers starting with 0. |
| `missed_visible_days` | 30 | How long a missed message stays visible. |
| `start_date` | blank | Nothing due before this is sent. Blank = the day the app first ran. |

### 4.6 Help
Short instructions inside the file itself.

**Saving:** close the file or save it in Excel. The app reads a copy, so having Excel open will not break anything,
and changes are picked up within a few minutes.

---

## Part 5. The window: what you see

```
+--------------------------------------------------------------+
|  BANNER: colour + one sentence saying what the app is doing  |   green = fine, orange = waiting,
+--------------------------------------------------------------+   grey = off, red = problem
|  [ TURN ON / TURN OFF ]                                      |
|  [Connect WhatsApp] [Open customer file] [Check the file now]|
|  [Choose a different file]                                   |
|  Tabs:  Due now | Missed | Activity | Data check              |
|  Footer: Messages today: 5 of 30  |  latest notice           |
+--------------------------------------------------------------+
```

| Item | What it means / what to do |
|---|---|
| **Banner** | Read this first. Examples: "ON. Next check in about 4 min." / "ON, but waiting: WhatsApp is not connected..." / "OFF. Nothing will be sent." |
| **TURN ON / OFF** | The master switch. OFF means nothing is sent. The setting is remembered. |
| **Connect WhatsApp** | Opens WhatsApp Web to scan the QR code. Normally only needed the first time or after a logout. |
| **Due now tab** | Messages that will be sent automatically (with a preview of the text). You do not click anything here. |
| **Missed tab** | Messages that were due but too late (past `grace_days`, for example the PC was off for a week). They are **not** sent automatically. **Send these now...** sends them if *you* decide a late message is still worthwhile. |
| **Activity tab** | A history: Sent, Failed, or **CHECK THE CHAT**. |
| **CHECK THE CHAT** | The app could not tell whether a message went out (for example, the PC lost power mid-send). It **never resends these automatically** to avoid duplicates. Open WhatsApp, look at that customer's chat, then select the line and click **It WAS sent** or **It was NOT sent**. |
| **Data check tab** | Lists any mistakes in your Excel file (bad date, missing phone, typo in a message). Rows with mistakes are skipped, never guessed. Aim for "No problems found". |

---

## Part 6. What happens behind the scenes (every 5 minutes)

The app goes through these checks **in order**. If any check fails, it stops and nothing is sent. The banner says why.

1. **Is the Excel file readable and correct?**
2. **Is the PC clock right?** It compares with internet time. More than 15 minutes off, or no internet: stop.
3. **Are we inside sending hours?** (default 10:00 to 18:00 shop time)
4. **Is anything due?** It works out who is due today (see Part 4.3 and 4.4).
5. **Is WhatsApp connected?**
6. **Is there room today?** Daily limit (default 30) and batch size (default 5).
7. **For each message:** write it in the log as "pending" **first**, send it, then record the result as sent, failed or uncertain. Wait a random 30 to 90 seconds before the next one.
8. **Safety stop:** 3 problems in a row stops the batch. Turn OFF and ON again after checking WhatsApp.

Who is eligible: only customers with **consent = Yes**, **status = Active** and a valid phone number.

---

## Part 7. "Why is it built this way?" (the reasons)

| Design choice | Why |
|---|---|
| **Excel as the control panel** | Staff already know Excel; changing a message or rule never needs a programmer. |
| **WhatsApp Web instead of the official paid API** | It is free. **Trade-off:** it is unofficial. WhatsApp's terms prohibit automated messaging this way, so the number could be restricted. Use a **dedicated number**, keep volume low, and have the shop accept this risk in writing. |
| **Low volume, pauses, sending hours** | Looks like a person, and lowers the chance of the number being flagged. |
| **Consent required, opt-out honoured** | Legal and ethical (Malaysia PDPA). It is enforced in code, not left to habit. |
| **Log written before sending** | If the power fails mid-send, the app knows something was in flight and will not repeat it. A missed message can be fixed; a duplicate cannot be un-sent. |
| **"Uncertain" never auto-resends** | Same reason: when unsure, do nothing and ask a human. |
| **Internet clock check** | A wrong PC date could fire birthday messages on the wrong day. |
| **Missed messages need a click** | A birthday wish 3 weeks late is a business decision, not an automatic one. To avoid this, raise `grace_days`. |
| **First-run baseline** | Installing on a shop with years of history does not send years of old messages. Nothing before the first-run date (or `start_date`) is sent. |
| **Only one copy can run** | Two copies would double-send. The second refuses to start. |
| **Log holds no names, numbers or text** | Privacy: only the customer id, rule id, dates and status. Logs show masked numbers (`6012****789`). |
| **Starter file has consent = No** | The sample rows can never message a made-up number by accident. |

---

## Part 8. Where everything is (for the maintainer)

Folder: `followup-desk/`. All code is in `followup_desk/`. The names are stable; line numbers are approximate.

### 8.1 Files at the top level
| File | Purpose |
|---|---|
| `install.bat` | One-time setup: creates a private Python environment, installs components, **adds the Windows Startup shortcut**. |
| `Start FollowUp Desk.bat` | Starts the app with no console window. The Startup shortcut points here. |
| `Try Demo.bat` | Starts the demo (fake sender, sample data). |
| `requirements.txt` | The 3 pinned components: `openpyxl` (Excel), `playwright` (drives Edge), `tzdata` (time zones). |
| `requirements-dev.txt`, `pytest.ini` | Test tools (developers only). |
| `README.md`, `docs/DESIGN.md`, `docs/GUIDE.md` | Overview, design decisions, and this guide. |

### 8.2 Code files: what each does and where to look

| File | Plain description | Key places |
|---|---|---|
| `__main__.py` | Entry point. Starts the app, `--demo`, or `--check`. Blocks a second copy. | `LOCK_PORT` line 31; `check()` line 34; `run()` line 61 |
| `config.py` | Remembers the Excel path and the ON/OFF state in `app.json`; sets up logging. | `AppConfig` line 21 |
| `workbook.py` | Reads and validates the Excel file. Bad rows are reported, never guessed. | `DEFAULT_SETTINGS` line 27; `normalize_phone` line 150; `load_book` line 191; `_parse_scheduled` line 278; `parse_settings` line 328 |
| `domain.py` | The rules brain: who is due, when, and message filling. No file or internet access, so it is easy to test. | `cycle_due` line 112; `classify` line 130 (due vs missed); `evaluate` line 141; `evaluate_scheduled` line 170; `render` line 229 |
| `runner.py` | One sending cycle with all safety checks in order. | `MAX_ATTEMPTS` line 26; `BREAKER` line 27; `plan` line 88; `cycle` line 122 (clock check 130, hours 135, WhatsApp ready 146, daily cap 151, claim 171, send 176, record 180, safety stop 193) |
| `store.py` | The sent-history database; the once-only guarantee. | `claim` line 73; `recover_pending` line 109; `resolve` line 118 |
| `clock.py` | Compares the PC clock with internet time. | `TOLERANCE` (15 min) line 16; `check_clock` line 40 |
| `sender.py` | The one place that touches WhatsApp. | `SELECTORS` line 21; `FakeSender` line 48; `WhatsAppWebSender` line 69; `connect` line 113; `ready` line 124; `send` line 138 (presses Enter at line 149) |
| `controller.py` | The "manager": runs the background worker, decides when to start a cycle, reports status. | `Worker` line 43; `_do_cycle` line 98; **`_do_warmup` line 105** (opens WhatsApp automatically); `Controller` line 144; `start` line 157; `toggle` line 181; `tick` line 207; `_interval_seconds` line 236; `status` line 242 |
| `gui.py` | The window itself. Deliberately thin: draws, forwards clicks. | buttons lines 59-67; tabs 72-99; `on_toggle` 108; `on_send_missed` 118; `on_resolve` 129; 1-second timer `_tick` 170 |
| `template.py` | Builds the starter and demo Excel files, including sample messages, rules, settings, help text. | `RULES` line 19; `MESSAGES` line 39; `SETTINGS` line 55; `build_workbook` line 114 |

### 8.3 Where files live on the PC (not in the app folder)
`%LOCALAPPDATA%\FollowUpDesk\` (paste into File Explorer):
- `app.json`: the chosen Excel path and ON/OFF
- `state.db`: the sent-history log. **Back this up weekly with the Excel file.**
- `wa-profile\`: the saved WhatsApp login. **Treat as a password: never copy, sync or share it.**
- `logs\app.log`: activity log (masked numbers, no message text)

### 8.4 If WhatsApp changes its page and sending stops
Edit `SELECTORS` in `sender.py` line 21. Nothing else depends on the page layout.

### 8.5 Changing things without code
| I want to... | Do this |
|---|---|
| New kind of message | Add a row to **Messages** and one to **Rules** (or **Scheduled**) |
| Use a new customer detail | Add a column to **Customers**; use `{column_name}` in a message |
| Change timing or limits | Edit **Settings** or the rule's `offset_days` / `grace_days` |
| Stop messaging someone | Set their `status` to **Opted-out** |

---

## Part 9. Troubleshooting (read the banner first)

| Banner says... | Meaning | Do this |
|---|---|---|
| "Choose your customer file to begin." | No Excel file set. | Click **Choose a different file**. |
| "WhatsApp is not connected..." | Logged out or QR expired. | Click **Connect WhatsApp**, scan the QR with the shop phone. |
| "The PC clock differs from internet time..." | Windows date/time wrong. | Fix Date & Time in Windows settings. |
| "Cannot verify the PC clock (no internet)..." | No internet. | Restore the connection. Sending resumes by itself. |
| "Outside sending hours..." | Normal. | Nothing; it waits until the hours start. |
| "Daily limit of 30 messages reached..." | Normal. | The rest go out tomorrow. |
| "Stopped after 3 problems in a row..." | Something is wrong with WhatsApp or the numbers. | Check WhatsApp and the **Activity** tab, then TURN OFF and ON. |
| "The data file cannot be read right now." | File locked or half-saved. | Close it in Excel; the app retries. |
| "The browser could not be started..." | Edge missing or blocked. | Make sure Microsoft Edge is installed. |
| "FollowUp Desk is already running" | A copy is already open. | Look for it in the taskbar. |

| Situation | What to check |
|---|---|
| A customer did not get a message | **Data check** tab (an error on their row?), consent = Yes, status = Active, valid phone, the date column filled, **Activity** tab. |
| A message did not send at the scheduled time | Is the app ON? Inside sending hours? Clock OK? WhatsApp connected? `enabled = Yes` on that row? `send_date` correct? |
| A message appears under **Missed** | It was later than `grace_days`. Send it from the tab if still useful, or ignore it (it disappears after `missed_visible_days`). |
| "CHECK THE CHAT" lines | See Part 5. |
| Want to preview what would be sent on a date | Developer command: `python -m followup_desk --check "file.xlsx" --date 2026-12-25` (no WhatsApp involved). |

---

## Part 10. Honest limits

- **Unofficial WhatsApp route.** The number may be restricted or banned, and a WhatsApp page change may break sending until `SELECTORS` is updated.
- **Not tested while logged in to live WhatsApp Web.** Tests used a mock chat page; the browser tests are skipped on machines without Chromium. Edge was confirmed to open WhatsApp Web and show the QR code, but a real send was not. Test with your own number first.
- **Checked on Windows on 2026-11-01:** the window opens and works (TURN ON sent the demo messages and the tables updated), and the Startup-shortcut logic works. `install.bat` as a whole was not run. Full results and the deployment verdict are in `docs/EVALUATION.md`.
- **The PC must be on, logged in and online** for messages to go out. If it was off, messages within `grace_days` catch up; later ones appear on **Missed**.
- **Timing precision:** up to about 5 minutes after the chosen time (`check_every_minutes`).
- **Size:** comfortable up to about 20,000 customers in Excel.
- **Not a chat tool.** Customers reply into the normal WhatsApp chat, which staff read on the phone.

---

## Part 11. Glossary

| Word | Meaning |
|---|---|
| **Consent** | The customer agreed to be messaged. Without Yes, nothing is ever sent. |
| **Opted-out** | A customer who asked to stop. |
| **Grace days** | How many days late a message may still be sent automatically. |
| **Missed** | Due earlier but too late for automatic sending; waits for your decision. |
| **Ledger / log** | The private memory of what has been sent (`state.db`). |
| **Pending / Sent / Failed / Uncertain** | The four states a message goes through. Uncertain means "check the chat". |
| **Placeholder** | A `{name}`-style gap in a message that is filled in per customer. |
| **Baseline** | The day the app first ran; nothing older is ever sent. |
| **Batch** | The small group of messages sent per check. |
| **Circuit breaker** | The automatic stop after 3 problems in a row. |
| **QR code** | The square code on WhatsApp Web that you scan with the shop phone to log in. |
