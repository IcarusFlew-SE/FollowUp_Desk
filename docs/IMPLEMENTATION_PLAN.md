# FollowUp Desk: Implementation Plan for the Shop's Customer File

Date: 2026-11-10. Scope: make FollowUp Desk work with the client's own `FOLLOW UP.xlsx`, safely, without changing that file.
Companion documents: `GUIDE.md` 4.0 (how staff use it), `DESIGN.md` 5.1 (technical decisions).

**Status at a glance**

| Phase | What | Status |
|---|---|---|
| 1 | Read the shop's file as it is | Done, tested |
| 2 | Safety and PDPA fixes found in the real data | Done, tested |
| 3 | Verify and go live | Automated checks done. **Pilot on the client PC still to do** |
| Review | Engineering review (section 8) | 5 fixes done and verified. **10 items open for review (R1 to R10)** |

Section 6 lists the open questions for the client. None of them blocks Phase 3, but C1, C3 and C4 should be answered before go-live.
Section 8 lists the engineering review of 2026-11-11: what was fixed, and the gaps still open for review (R1 to R10).
Details and evidence for each change are in `CHANGELOG.md`.

---

## 1. Goal and boundaries

**Goal:** staff keep typing customers into `FOLLOW UP.xlsx` exactly as today. The app sends each customer's 1st and 2nd follow-up
on WhatsApp at the right time, once, and nobody has to click anything.

**Decisions already made (from the client review)**

| # | Decision |
|---|---|
| D1 | `DOC` = Date of Collection. Follow-ups count from it |
| D2 | Consent is collected on paper in store. The app does not ask for a consent column, but must follow PDPA |
| D3 | Do not change how the client's file is laid out, shown or saved |
| D4 | One follow-up per collection (the default). A returning customer gets follow-ups for each new DOC |
| D5 | Messages are in English |
| D6 | MAY is a real customer with many order rows. The same customer must not get repeated messages |
| D7 | Staff with no technical background must be able to add customers and maintain the files |

**Out of scope (to avoid scope creep)**
- Writing anything back to `FOLLOW UP.xlsx`, such as colouring follow-up cells or ticking "done".
- Reading replies. The shop handles "STOP" and other replies on the phone (see C4).
- The `KID FOLLOW UP 1/12/13` columns: they are empty and their meaning is unknown (see C2).
- Other languages, birthday messages (there is no birthday data), and the paid WhatsApp API.
- Changing the name capitalisation in messages (optional, see C6).

---

## 2. Phase 1: read the shop's file as it is (done)

| # | Task | How it works | Where |
|---|---|---|---|
| 1.1 | Recognise the shop's file | A file with no FollowUp sheets whose heading row (searched in the first 10 rows) has `DOC`, `NAME` and `CONTACT NO` | `workbook.is_shop_log` |
| 1.2 | Never change it | Read from a temporary copy. Nothing is ever written to it | `workbook._read_sheets` |
| 1.3 | Keep everything else in a separate file | `FollowUp Settings.xlsx` in the same folder has the sheets Messages, Rules, Scheduled, Opt-out, Settings and Help. It is created when the file is picked in the window | `template.build_settings_workbook`, `gui.choose_workbook` |
| 1.4 | Count from DOC, not the formula columns | The formula columns lose their values if a non-Excel tool saves the file, and some cells were typed over (years 2418, 6658) | Rules F1 to F4 |
| 1.5 | Ignore the empty formula-only rows | A row counts only if DOC, NAME or CONTACT NO has something in it | `workbook._parse_log_rows` |
| 1.6 | Tell adults from children | `ITEM TYPE` containing `KID` means a child, and the kids' wording is used | Setting `child_item_types` |
| 1.7 | Allow renamed headings | Settings `col_date`, `col_name`, `col_phone`, `col_receipt`, `col_item_type`, `col_status` | Settings sheet |
| 1.8 | Easy to open | A new button, **Open messages & settings** | `gui.on_open_settings` |
| 1.9 | Read every customer sheet (C5) | Every sheet with the DOC / NAME / CONTACT NO headings is read, unless `customer_sheet` names one. Data check names the sheet when there are several | `workbook._load_shop_log`, `test_customers_on_every_matching_sheet_are_read` |

**Starter rules (all editable in the settings file)**

| Rule | Who | When | May still go out late for | Message |
|---|---|---|---|---|
| F1 | Adult | DOC + 14 days | 10 days | `followup_1_adult` |
| F2 | Child | DOC + 14 days | 10 days | `followup_1_child` |
| F3 | Adult | DOC + 270 days | 14 days | `followup_2_adult` |
| F4 | Child | DOC + 270 days | 14 days | `followup_2_child` |

**Done when** (all verified): the real file loads with 1,614 customer rows; the empty formula rows are ignored;
the file is byte-for-byte unchanged after loading and sending; a renamed heading works once its setting is updated.

---

## 3. Phase 2: safety and PDPA (done)

| # | Problem found in the real data | Fix | Verified by |
|---|---|---|---|
| 2.1 | `+65…`, `+44…` and `+1…` numbers were turned into `60…` numbers, which would message a stranger (16 rows) | A number starting with `+` is kept as it is | `test_workbook.test_normalize_phone`, `test_shoplog` |
| 2.2 | Notes after numbers: `012-3720008 (M)`, `(MUM)`, several numbers in one cell | Notes in brackets are dropped and the first number is used | same |
| 2.3 | MAY has 118 identical rows, so 118 messages to one phone | Each customer is identified by phone + name. One message per customer per DOC | `test_repeated_order_rows_are_messaged_once_and_reported` |
| 2.4 | A parent and child share one number | Different names mean different people, so each gets the right message | `test_parent_and_child_sharing_a_number…` |
| 2.5 | DOC typos: 2027 dates, junk text | More than 60 days in the future: error, no messages. A few days ahead: warning only. Not a date: warning | `test_implausible_dates…` |
| 2.6 | No phone, or `-` | The row is skipped and listed on Data check | `test_the_shops_file_is_recognised…` |
| 2.7 | PDPA: no way to stop messages | An **Opt-out** sheet, plus an optional `STATUS` column; every starter message ends with "Reply STOP…" | `test_opt_out_sheet…`, `test_starter_settings_messages_offer_a_way_to_stop` |
| 2.8 | PDPA: data kept by the app | The send history stores a scrambled key, never a name or number. It is still deleted after 2 years | `test_the_send_history_holds_no_names_or_numbers` |
| 2.9 | The starter wording could go out by accident | Nothing is sent until `shop_name` is filled in | `test_without_a_shop_name_nothing_can_be_sent` |

**Deliberately not done:** raising the 365-day limit on `offset_days`. Only the KID FOLLOW UP columns would need it, and they are undefined (C2).

---

## 4. Phase 3: verify and go live

### 4.1 Already done
- The automated tests pass: **155 passed, 9 skipped** (the 9 need a browser).
- `--check` was run on a copy of the real file for 10 Nov 2026, 29 Nov 2026 and 4 Jan 2027. The messages read correctly. MAY is messaged once, overseas numbers are kept, and the 6 bad rows are reported.
- Expected volume: about 355 2nd follow-ups over the next 6 months. The busiest day is about 32 (29 Nov 2026), just over the daily cap of 30; the rest go out the next day, still on time.

### 4.2 Pilot on the client PC (still to do)

| Step | Who | Action | Pass when |
|---|---|---|---|
| P1 | Installer | Run `install.bat`, then `Try Demo.bat` | The demo window works |
| P2 | Installer | Start the app, choose `FOLLOW UP.xlsx` | A pop-up says `FollowUp Settings.xlsx` was created |
| P3 | Shop | Open messages & settings: type the shop name, approve the wording (C6), set `start_date` to the go-live date | The banner shows no data-file error |
| P4 | Shop | Fix the rows listed on **Data check** (the 5 missing phones, the 2027 DOC typos), or accept them as skipped | Only expected lines remain |
| P5 | Installer | Run `python -m followup_desk --check "FOLLOW UP.xlsx" --date <a few dates>` | The due lists match what the shop expects |
| P6 | Installer | Connect WhatsApp (QR). Add **one test row with your own number** and a DOC 14 days ago | The message arrives once, with nobody clicking |
| P7 | Installer | Restart the PC | The app comes back ON and does not send it again |
| P8 | Shop | Delete the test row. Turn ON. Watch the Activity tab for 1 to 3 days | Messages arrive. There are no duplicates and no "CHECK THE CHAT" lines left open |

**Rollback:** click **TURN OFF**. Nothing in the shop's file needs undoing, because it was never changed.

**Weekly backup:** `FOLLOW UP.xlsx`, `FollowUp Settings.xlsx` and `%LOCALAPPDATA%\FollowUpDesk\state.db`.

---

## 5. Workflow risks and how they are handled

How to read this table: "app" is what the software does by itself. "People" is the habit that closes the remaining gap.

| # | Situation | What happens | Mitigation | What is left |
|---|---|---|---|---|
| W1 | A row is typed in late | 1st follow-up still goes out up to DOC + 24 days. After that it moves to **Missed** | People: type rows within a week. App: Missed tab, send by click | Low |
| W2 | A phone or name is corrected after a message went out | The app sees a new person and may send that message again if it is still in its window | People: correct typos on the same day; check Activity first | Low, documented |
| W3 | A DOC is corrected after a message went out | Same as W2 for the corrected date | Same as W2 | Low |
| W4 | A DOC is typed far in the future (typo) | Error on Data check, no messages until fixed | App | None |
| W5 | A child's row has no `KID` in ITEM TYPE | The adult wording is used ("Hi BEN…"), sent to the number on the row | Needs C3 | **Open** |
| W6 | A customer replies STOP | Nothing is automatic. Someone must type the number into **Opt-out** | Needs a named person (C4) | **Open** |
| W7 | The shop starts a new sheet or file for a new year | Every matching sheet is read (C5, task 1.9). A new **file** is not: it must be picked in the window | People: keep new years as sheets in the same file | Low |
| W8 | The file is open in Excel or half-saved | That check is skipped and retried in 5 minutes | App | None |
| W9 | `FollowUp Settings.xlsx` is deleted or moved | The app stops with an instruction to re-pick the file. Custom wording is lost unless backed up | Weekly backup | Low |
| W10 | `state.db` (the send history) is lost | Messages still inside their window could be sent again | Weekly backup | Low |
| W11 | PC off or offline | Catches up within the late window. Older ones go to Missed | Power plan "never sleep" | Low |
| W12 | More than 30 due in one day | The rest go out the next day, still within their window | App | None |
| W13 | Rows sorted, filtered, inserted or deleted | No effect: customers are identified by phone + name, not by row number | App | None |
| W14 | The same customer collects twice a week apart | Two 1st follow-ups a week apart (per-collection default, D4) | Accepted | By design |
| W15 | WhatsApp ban risk (unofficial route) | Low volume and limits are built in | Dedicated number and written acceptance (C8) | **Open** |

---

## 6. Open questions for review

Each one is a single decision. "Default" is what happens if nobody answers.

**Answered 2026-11-10:** C2 not used (stays out of scope). C5 read all matching sheets (done, task 1.9).
C6 names as typed. Letting the shop change the wording freely comes after the core work. C7 send every day, 10:00 to 18:00.
Still open: C1, C3, C4, C8, C9, and where the file is kept (the second part of C5).

| # | Question | Why it matters | Default | Effort if changed |
|---|---|---|---|---|
| C1 | What is the 2nd follow-up (DOC + 270 days) for: a check-up reminder, a re-purchase offer, something else? | The starter wording assumes a check-up reminder | Check-up reminder wording | Edit the text only |
| C2 | What do `KID FOLLOW UP 1 / 12 / 13` mean (months after DOC?), and should they be sent? | Undefined. 13 months would also need the 365-day limit raised | Not used | Small: rules plus one limit |
| C3 | Is `ITEM TYPE = KID` on **every** child's row? | Otherwise children get the adult wording (W5) | Trust ITEM TYPE | None, or a list of child item types |
| C4 | Who adds STOP replies to the Opt-out sheet, and how quickly? | PDPA: opt-outs must be honoured (W6) | No owner yet | Process only |
| C5 | Will customers always stay on one sheet in one file? Where is the file kept (this PC or OneDrive)? | A second sheet is ignored without warning (W7). A syncing file can be caught mid-save | One sheet, on this PC | Small: read all matching sheets |
| C6 | Approve the message wording. Use names as typed ("Hi TAN MEI LING") or in normal case ("Hi Tan Mei Ling")? | First impression on customers | As typed | Small: one extra placeholder |
| C7 | Are sending hours 10:00 to 18:00 right? Skip Sundays or public holidays? | Messages on closed days may get no answer | 10:00 to 18:00 every day | Hours: setting. Days: small change |
| C8 | Has the shop accepted the WhatsApp Web risk in writing, with a dedicated number? | The number can be restricted (`DESIGN.md` 3) | Not yet | Contract |
| C9 | Go-live date to put in `start_date` | Nothing due before it is ever sent | The first day the app runs | Setting |

---

## 7. Staff workflow (one page)

1. **New collection:** type the row in `FOLLOW UP.xlsx` as usual (DOC, NAME, CONTACT NO, GENDER, OR NO, ITEM TYPE) and save.
   - Overseas numbers start with `+`.
   - Use `KID` in ITEM TYPE for children.
   - Do not rename the DOC, NAME and CONTACT NO headings.
2. **Each morning:** look at the app banner. Green means fine. Orange or red: read the sentence and do what it says.
3. **Weekly:** open the **Data check** tab and fix the listed rows. Glance at **Missed** and send any that are still worth sending.
4. **Customer says STOP:** type their number in the **Opt-out** sheet of `FollowUp Settings.xlsx` and save.
5. **"CHECK THE CHAT"** in Activity: look at that customer's WhatsApp chat, then click **It WAS sent** or **It was NOT sent**.
6. **Change wording or timing:** use **Open messages & settings**. Edit the text, `offset_days` or `grace_days`. Never change a rule `id`.
7. **Every Friday:** back up the three files listed in 4.2.

---

## 8. Engineering review (2026-11-11)

Scope: check the code against Phases 1 and 2, then audit scalability, availability, maintainability and security.
Result: Phases 1 and 2 match the plan. Tests: 167 passed, 9 skipped (browser). Evidence: `CHANGELOG.md`.

### 8.1 Fixed during the review (verified)

| # | Problem | Fix | Verified by |
|---|---|---|---|
| V1 | Correcting ITEM TYPE (e.g. `SV` to `KID`) after a follow-up went out sent it again in the other wording | Optional Rules column `series`: F1/F2 = `FU1`, F3/F4 = `FU2`. One message per series per DOC | `test_correcting_item_type_after_a_follow_up_went_out_does_not_send_it_again` |
| V2 | The send history key used a fixed salt written in the source code, so it could be linked back to a phone and name | A random key per install, kept in `state.db` (covered by the weekly backup). Existing history keeps its ids | `test_ledger_ids_are_keyed_hashes…`, `test_a_database_with_history…` |
| V3 | Task 1.6 says ITEM TYPE "containing KID", but the code needed exactly `KID` | `KIDS`, `KID SV`, `SV/KID` now mean a child | `test_an_item_type_containing_kid_means_a_child` |
| V4 | A number typed without `0` or `+` (e.g. `6593870011`) was silently read as Malaysian | Data check warning. It is still sent (decision: warn only). 0 rows in the real file today | `test_a_number_without_0_or_plus_is_flagged…` |
| V5 | No version control. The real customer file was inside the project folder | git repository started. `FOLLOW UP.xlsx` moved to `..\client-data\` and is never committed | `git log` |

**No change to what is sent:** every 5-minute check from 11 Nov 2026 to 30 Sep 2027 was replayed on the real file
before and after the fixes. The output is byte-identical: the same 454 messages, dates, numbers and wording.

### 8.2 Open for review

Severity: **High** = before the pilot (P6). **Medium** = before go-live. **Low** = backlog.

| # | Area | Problem | Suggested fix | Severity | Effort | Decision needed |
|---|---|---|---|---|---|---|
| R1 | Availability | Failures are silent. A crash, a logged-out WhatsApp or a PC that is off only shows on the banner, and only if someone looks | A daily summary to the shop's own WhatsApp number ("12 sent, 0 need checking"), and a warning if no check has run for a day | **High** | Small to medium | Which number gets the summary? |
| R2 | Availability | A stuck browser call keeps the app "busy" forever, so nothing more is sent and nothing says so | A watchdog: if a check runs longer than N minutes, restart the browser and report it | Medium | Small | None |
| R3 | Availability | The app starts through a Startup-folder shortcut, so it is not restarted if it crashes | Start through Windows Task Scheduler with "restart on failure" | Medium | Small | None |
| R4 | Availability | The "already running" lock is a fixed network port (47653). If another program uses it, the app never starts | A lock file or a named Windows mutex | Low | Small | None |
| R5 | Correctness | The first-run date is recorded the first time the settings load, even while the app is OFF and before the clock is verified | Require `start_date` for the shop's file (pilot step P3 already sets it) | Low | Small | Make `start_date` required? |
| R6 | Correctness | A customer-file heading with the same name as a setting (e.g. `SHOP NAME`) replaces that setting in messages | Settings take priority over customer columns in `{placeholders}` | Low | Small | None |
| R7 | Safety | Numbers without `0` or `+` are only warned about, not held back (V4) | Optionally skip them until corrected | Low | Small | Revisit if any appear on Data check |
| R8 | Maintainability | No automatic test run, lint or type check. The README says Python 3.11+, but the code was only run on 3.14 | `pyproject.toml`, `ruff`, `mypy`, and a CI run on Python 3.11 and current | Medium | Small | Where will the repository be hosted? |
| R9 | Maintainability | `workbook.py` (about 790 lines) reads two different file formats | Move the shop-file reader into its own module the next time it changes | Low | Small | None |
| R10 | Documentation | The documents no longer match the code: the README still describes birthday and voucher messages and "100+ tests"; row C5 in section 6 still says "one sheet" and "a second sheet is ignored without warning" (replaced by task 1.9); `GUIDE.md` does not mention the `series` column (only the Help sheet does); `C:\Users\samal\Downloads\CLAUDE.md` describes an unrelated project and is picked up by AI tools for this folder | Update README, section 6 and `GUIDE.md`. Add a `CLAUDE.md` for this project | Medium | Small | None |

**Scalability: no action needed.** Each check re-reads the file (1,614 rows in well under a second; 20,000 rows tested).
The real limit is the WhatsApp daily cap of 30, chosen on purpose. Forecast: about 2 a day on average, peak 32 on 29 Nov 2026.
Revisit only if more than 30 a day become due regularly.

### 8.3 Suggested order
1. Before the pilot: **R1**, then R2 and R3 (the app runs unattended, so a failure must not go unnoticed).
2. During the pilot: R10 (documents staff will read), R8.
3. Backlog: R4, R5, R6, R7, R9.
