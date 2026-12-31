# Changelog and audit log

Format: newest first. Each entry records **Changed**, **Verified**, **Gaps** and **Questions** so that decisions
and their evidence stay together. Companion documents: `docs/IMPLEMENTATION_PLAN.md` (phases), `docs/DESIGN.md`.

Severity key: **High** = fix before the pilot (P6). **Medium** = fix before or during the pilot. **Low** = backlog.

---

## [Unreleased] - 2026-12-31: Ready to be left alone on the shop PC

### Added
- **The PC no longer goes to sleep by itself while the app is ON.** The screen may still turn off. Turning the app OFF or closing it gives Windows its normal sleep back.
- **Shut down, Restart and Sign out close the app at once**, without the "Close anyway?" question. It is ON again at the next start. A message being sent at that moment shows as CHECK THE CHAT.
- **R32: a message WhatsApp still holds (a clock, not a tick) is now CHECK THE CHAT**, not Sent. If no icon is found, the message counts as Sent and the Activity line says the tick was not seen.
- Getting started asks for the owner's number: without it there is no evening summary, the only alarm for someone away from the PC.
- E4: three or more rows with the same problem are one line on Data check; double-click lists them all. Find still finds each name.
- J5: a setting typed on two rows is listed, with the row that counts. Also when the plain label is copied to a new row, which changes nothing.
- J6: a follow-up rule with a negative `offset_days` is switched off in the shop's file. Birthday rules may still use one.
- J7: a message over 1,000 characters or a name over 60 is listed. Both are still used.

### Changed
- The Getting started line has shorter words and its button comes first, so a narrow window cannot hide the button.

### Verified
- 663 tests pass on Python 3.14 (17 new); the new and changed test files also pass on 3.11. Real-file replay: all 10 lines unchanged.
- The real demo app, normal and minimised, given Windows' own end-of-session message: closed in about 0.2 s. With a message being sent: 3 s (Windows allows about 5), one line to check afterwards.

### Gaps
- The clock and tick were tested on a mock page only. The icon names must be confirmed on the real WhatsApp page in pilot P6.
- Staying awake does not stop a closed lid, a chosen Sleep, or a laptop on battery. If another program cancels a Windows shutdown, the app is already closed and must be opened again.

---

## [Unreleased] - 2026-12-30: Readiness audit before the pilot

### Fixed
- **3 problems in a row now really pause sending** until staff turn the app OFF and ON, as the guide always said. Before, only that round stopped: the app tried again every 5 minutes, and in a test with every send failing it gave up for good on 6 of 7 customers after 6 rounds (about half an hour). The banner is red while paused.
- **Each customer file needs its own first-day approval.** Before, the real test message from the setup guide's test file switched the approval off, so the shop's own list could start without anyone checking it.
- Opening the demo twice said "could not start, restart the PC" and could clear the running demo's files. It now says it is already running.

### Changed
- Guide: the setup steps match the window and the new settings file (button names, plain setting names, the Approve click, using a prepared settings file, updating the app, the uninstaller's DELETE question).
- `MAINTAINER.md` has one command that builds the package for the shop PC, without tests, history or private notes.

### Verified
- 646 tests pass on Python 3.14 and, for the first time, on 3.11; the 4 new ones failed before the fixes. Real-file replay: all 10 lines unchanged.
- Window checked on made-up data: due, data check, activity, and paused.

### Gaps
- R32: "Sent" means the message left WhatsApp's box. If the internet drops at that moment WhatsApp may still be holding it. Check in pilot P6.
- While paused, nothing is sent until someone looks. The missing evening summary is the owner's alarm, so fill in the owner's number.
- Turning OFF and ON while WhatsApp is still broken uses up one of the 3 tries for the first three customers.

---

## [Unreleased] - 2026-12-26 (b): Housekeeping and security check

### Fixed
- Customer files are read into memory. Before, each load made a temporary copy (with IC numbers, for the POS file) that a power cut could leave in `%TEMP%`.
- R15: `technical.log` no longer keeps phone numbers, IC numbers or the WhatsApp address (number and message text) from error details. A name inside an error can still appear.

### Changed
- A made-up test name that happened to match a customer was replaced. It remains in the history of the private repo.
- The staff guide uses the labels shown in the window (Must fix, Please check, Notes; button names), and both buttons that open the customer file have the same name.
- Outdated figures and dates in the documents corrected.

### Verified
- 642 tests pass; the tests for both fixes failed before them. Real-file replay: all 10 lines unchanged.
- No known vulnerability in any installed package (OSV database, 26 Dec). No customer phone, name or shop name in the files to be committed (count-only scan).

### Gaps
- R14 (hashed dependencies) is still open.

---

## [Unreleased] - 2026-12-26: Corrections never repeat a message; promotions to the latest customers

### Changed
- **D1 (owner's decision):** when a name, number or DOC is corrected after a message was sent, the message is not sent again. It is held and listed on Data check. It applies only when the old row is gone from the file and the other two details match (a DOC may move by up to 60 days), so relatives on one number and real second collections are not held. A message that failed still goes to the corrected number.
- Send history version 2: two keyed hashes per message (name, number), added by itself at the next start. No readable name or number is stored.
- **D5 (owner's decision):** a Scheduled message can go to the latest customers: type `latest 300` under `customer_ids`. The group is fixed on the send date.
- D2, D3 and D4 answered: see `docs/CHECKLIST.md` section 3. The shop's files were not changed.

### Verified
- 640 tests pass; the new ones failed before the change. Real-file replay (5 dates, with and without the POS file): all 10 hashes unchanged.
- The 18 rule on the real file, a year ahead: every follow-up for a customer with a known birth date has the right audience (none wrong). Without a birth date, ITEM TYPE decides, as before.

### Gaps
- Two details corrected at the same time still look like a new customer. If a sheet is hidden, a customer with another collection within 60 days on a visible sheet can be held; it is listed.
- For the 5 customers joined over two numbers, a corrected name on the row with the older number is not recognised.

---

## [Unreleased] - 2026-12-23: Four small fixes before the pilot

### Fixed
- R29a: if WhatsApp's message box disappears right after sending, the message is now CHECK THE CHAT instead of Sent.
- R29b: the sending hours and the date are checked before every message, not only when a round starts. A round no longer runs a few minutes past closing, or carries on the next day after the PC slept.
- J3: hidden sheets in the customer file are skipped, so an old copy cannot message a customer again. Data check lists every sheet read and every one skipped. A STOP on a hidden sheet still counts; a hidden sheet named in `customer_sheet` is still read; if every customer sheet is hidden, the app stops and says how to unhide it. **Last year's sheet must stay visible** until its follow-ups are done.
- J1: Data check warns about landlines (WhatsApp will probably not reach them). They are still tried, but their failures no longer count toward the stop after 3 problems in a row.

### Verified
- 617 tests pass. The tests for each fix failed before it.
- Real-file replay (5 dates, with and without the POS file): all 10 hashes and counts are the same as before.

### Gaps
- Still not tried on the live WhatsApp page. If the PC sleeps during a round and wakes the same day inside sending hours, the round finishes with the list it loaded before.

---

## [Unreleased] - 2026-12-22 (f): One customer, latest number; fewer ways to send twice

### Changed
- **Same name on several numbers (owner's decision):** one customer; every message goes to the number of the latest collection, once. A STOP on any number stops all. Different known birth dates keep people apart, and nothing is joined while a linked POS file cannot be read. Data check asks to check the unproven ones.
- The shop's settings file was moved to the new layout, Birthday messages Off (owner's decision); old file in `client-data/backup`.
- `docs/verification/run_tests.py` and `replay.py` added. `CLAUDE.md` rewritten shorter.

### Fixed
- R23: a renamed rule id stops sending instead of repeating; the ledger keeps each rule's series. R25: a follow-up date typed too soon after DOC is not used. R27: a typo in a child's name no longer doubles the check-ups; names with different birth dates are never merged.
- A typo row added after a message was sent could change the customer's ledger key and repeat the message.

### Verified
- Real file, a year ahead: the latest-number rule moves no planned message today. With the POS file, 544 messages become 547: two under-18s with nearly the same name on one number were merged into one adult; their birth dates now keep them apart, so one adult follow-up is replaced by four kids' check-ups. Without the POS file nothing changes.
- 599 tests pass; each new safeguard was switched off in turn and the tests noticed.

### Gaps
- Two customers with exactly the same name and no birth date are treated as one (accepted). Two siblings with nearly the same name and no birth dates get one check-up message (listed).

---

## [Unreleased] - 2026-12-22 (e): A settings file and Data check for non-technical staff

### Changed
- **New settings file layout.** It opens on Settings with ten yellow cells: shop name, owner's number, go-live date, four On/Off switches, sending hours, daily limit. Messages has plain labels. Rules and the technical settings (Advanced) are hidden. Help is one page. Older files still work as they are.
- `python -m followup_desk.template --upgrade OLD NEW` moves an older file to this layout with the shop's values, wording, timing, notices and opt-outs. The old file is only read.
- Data check says "Must fix" and "Please check", lists only those, and folds the notes into one line (double-click to read).
- Default kids' messages suit a parent or a teenager.

### Fixed
- R24: the banner stays red while checks keep failing. R26: a Malaysian mobile with a digit too many or too few is held (before: tried). R28: "Mr. MOHD" / "Ms. NUR" become the full name.

### Verified
- The shop's real settings, upgraded into a scratch folder: same follow-ups, same wording; birthdays come on (about 1,100 a year). 8 customer rows are held for their digit count.

---

## [Unreleased] - 2026-12-22 (d): Adult or child by age; birthday month

### Changed
- **Adult or child (owner's decision):** 18 or over on the day a message is due = adult, under 18 = child. Order: CUSTOMER TYPE, birth date, ITEM TYPE. POS entries marked inactive still give the age. Mr./Ms. only from 18. Data check counts under-18s not marked KID and names customers marked KID who are 18 or over.
- **A linked POS file that cannot be used now pauses follow-ups too** (before: birthdays only), because children would get the adult message. The window says so. CUSTOMER TYPE rows, rows with their own IC number and notices to everyone go on.
- **Birthdays go by month (owner's decision):** new `when` value `Birth month`. Sent during that month after the day's follow-ups, spread over the days left (at least 5 a day); not reached by month end = Missed. Going live mid-month covers that month. Default text "Happy birthday month, {name}!". `Yearly` still means on the day.
- One wish a year is now checked under every name and number the person has, so correcting a birth date afterwards does not repeat it.

### Verified
- Real file, 22 Dec 2026 to 31 Dec 2027 (counts only): 400 messages become 550; 27 adult messages to under-18s and 1 late check-up removed, 178 check-ups added; none has the wrong audience for the age. Without the POS file, due and missed messages are identical to before.

---

## [Unreleased] - 2026-12-22 (c): Opt-out and send-history safety fixes

### Fixed
- **R19 (High):** STOP in STATUS on one row now stops every row of that person, everyone on that number, and the same name on another number (listed on Data check). It counts even when that row is skipped for another problem.
- **R20 (High):** an opt-out sheet named `Optout`, `OptOuts`, `Opted out`, `Opt-out (2)` or `STOP list` is recognised. With no opt-out sheet at all, nobody is messaged and Data check says why.
- **R21 (High):** when `state.db` is missing or empty but daily copies exist, the app refuses to start and names the copy to restore. `Remove FollowUp Desk.bat` deletes the history only when DELETE is typed.
- **R22:** an unknown STATUS word (`DNC`, `Do not contact`) stops messages, with a warning. Blank, `-`, `Active`, `Aktif` and `OK` do not.

### Added
- Data check warns when a Scheduled message is for more people than can be sent within its grace days.

### Changed
- The 18 rule (not built yet) is simplified: age on the day the message is due (`docs/CHECKLIST.md` section 2).
- Restoring a copy of `state.db`: set `start_date` to tomorrow first, because sends made after the copy are not in it (GUIDE).

---

## [Unreleased] - 2026-12-22 (b): Decisions and next steps written down (documents only)

### Changed
- **Decision (owner):** the line between child and adult is 18 years. Under 18 on the collection date = child. Not built yet; rules, guardrails and two points to confirm are in `docs/CHECKLIST.md` section 2.
- `docs/CHECKLIST.md` section 1 is now the only ordered list of next actions. Safety fixes come first; the birthday-month rule, simple settings and pilot follow; reading freshness and "Start from row..." wait until after go-live.
- `docs/DESIGN.md` section 1 lists eight objectives, how each is measured and what is missing.
- Outdated lines removed (on-the-day birthday question, POS format questions, the fixed `[him/her]` text); the register no longer uses R19 for two items.

### Verified
- Counts from the real files (read only): 135 collections by people under 18, 121 of them typed as adults. No code changed.

---

## [Unreleased] - 2026-12-22: The POS's own .xls export is read as it is

### Changed
- The customer details file may be an old-format `.xls` (the shop's POS writes Excel 2 format). It is read into memory in one go and never changed. The format is told from the content, so an .xlsx named .xls works. New pinned dependency `xlrd==2.0.2` (`openpyxl` cannot read .xls): **re-run `install.bat` on PCs that already have the app**. The shop's customer file is still .xlsx only.
- Birth dates such as `14-Oct-90` and `14-Oct-1990` are read; a two-digit year that would be in the future means 19xx.
- Missing component, unreachable drive and half-exported file each pause birthdays only, with their own plain message. Before this, a lost network drive could stop the whole load on Python 3.11.
- The link window shows .xls files; Data check shows the linked file's name, not its full path. `*.xls` is git-ignored.

### Verified
- `tests/test_birthdays.py`: 64 pass (made-up Excel 2 file, file cut off at many points, dates, unreachable file, missing component). Full suite 519 pass. 9 mutants of the new logic all killed.
- The real export: every cell equals an independent reader's; 1,592 birth dates read, 1,023 customers matched, 8 adults with a blank GENDER gain Mr./Ms.; about 2 s more per load. File hashes unchanged.
- Real-file replay without a linked POS file (5 Dec, 18 Dec, 1 Mar 2027, 14 Oct 2027): identical before and after.

### Gaps
- Password-protected .xls files are not read (listed as "could not be opened"). .csv still needs Save As.
- Not yet tried on the shop PC, where the POS saves the file.

---

## [Unreleased] - 2026-12-18: Customer details (POS) file, two ways to link it

### Changed
- The customer details file can be linked two ways: (1) the setting `details_file` now takes a file name in the shop's folder **or a full path** (quotes from Windows 'Copy as path' are removed); (2) **More > Link / Unlink the customer details (POS) file** in the app, kept on this PC (`app.json`, `AppConfig.details_file`), and asked for when the app creates a new settings file. The setting wins when both are set; Data check names the file used and where it came from. `load_book(..., details_file=)`, `Worker.details_file`, `--check --details FILE`.
- The shop's POS export layout is read with default settings: name `ENAME`, phones `HANDPHONE, CONTACT` (a comma list; every number is used, so two phone columns no longer switch birthdays off), IC `NIDENTITY`, `DOB`, optional `GENDER` (Mr./Ms. when there is no usable IC; the IC wins) and `ACTIVE` (rows marked N/No/0/False/Inactive are skipped and counted). New settings files carry these headings (`details_col_gender`, `details_col_active` added). Other POS columns are never used.
- A non-.xlsx details file (.csv, .xls) gets a plain "Save As Excel Workbook" message instead of "damaged".
- Birthdays are one general rule for adults and children (owner's decision 18 Dec): B1, audience All, sent on the birthday itself only (grace_days 0; a day the app could not send goes to Missed), message `birthday` (one wording). Replaces B1 adults + B2 children (grace 2) in new settings files. Older files with B1/B2 keep working; series BDAY keeps one wish a year either way.
- Data check counts customers whose number is in the details file under a different name (the exact-name gap, counts only), so the match rate can be judged on the shop PC without sharing the export.

### Verified
- `tests/test_birthdays.py`: 44 pass (POS layout with blank columns, both phone columns, inactive row, gender fallback, linked file, full path with quotes, setting beats link, .csv message, other-name count). 7 mutants of the new logic all killed.
- Real-file replay (5 Dec, 18 Dec, 1 Mar 2027, 14 Oct 2027): DUE/MISSED/PROBLEM hashes and issue counts identical before and after (the client's `details_file` is blank).

### Gaps
- No real POS export was seen (client privacy). Unknown: its true format (.xlsx?), how `ACTIVE`, `GENDER` and `DOB` are written, and the exact-name match rate. Check Data check on the shop PC after linking.
- `cname` (Chinese name) is not used for matching.

---

## [Unreleased] - 2026-12-15: Housekeeping; USB-drive install fix

### Changed
- `install.bat`: a `venv` folder copied from another PC (for example on a USB drive) is now detected (its Python does not start) and rebuilt, instead of being kept and breaking step 4.
- Developer handoff notes refreshed (K1 released by the owner; birthday work committed).

### Verified
- Code scan: no unreferenced functions or unused imports in `followup_desk/`.
- Real file, read-only, counts only, for 2026-12-05 / 2026-12-20 / 2027-06-01 / 2027-12-01: loads, 8 active rules (F1, F3, K1-K6), no fatal errors, 7 errors / 13 warnings in Data check as before.
- The new `install.bat` line tested against a broken, a missing and a healthy `venv`.
- Full suite: 493 passed (15 Dec).

### Gaps
- `start_date` in the client's settings file is still blank (= the day the app first runs). Set it on go-live day.

---

## [Unreleased] - 2026-12-13 (d): Birthdays from an IC NO column in the customer file

### Changed
- FOLLOW UP.xlsx may have its own IC NO (or NRIC, MYKAD, DOB, DATE OF BIRTH...) column: the birth date and sex are read from the MyKad number on each row, exactly like the details file's (same heading settings `details_col_ic`/`details_col_dob`, same date-order and DOB-vs-IC checks), so birthdays work without a details file. Both sources together: their dates are pooled per phone + same name; a disagreement means no wish (listed).
- A BIRTHDAY heading in the customer file is no longer read row by row as a date; birth dates only reach the Yearly rules through the once-a-year grouping (before, it would have skipped it).
- Data check wording names both places (customer file or details file); the gender count is under "Birthday messages".
- The real customer file has no IC column today (headings counted only), so nothing changes until the shop adds one.

### Verified
- 3 new tests (38 in `tests/test_birthdays.py`): IC column only, IC column vs details file disagreeing, BIRTHDAY heading wished once on the latest number. Mutation checks 2 of 2 killed. Real-file replay byte-identical on 3 dates.

## [Unreleased] - 2026-12-13 (c): Details file: common headings, date order, gender from IC

### Changed
- Details file: common headings are found without typing settings (name: CUSTOMER NAME, customer_name, nama...; phone: MOBILE, H/P NO, TEL...; IC: NRIC, MYKAD...; DOB: DATE OF BIRTH, BIRTH_DATE...). The configured heading wins when present. If two synonyms of one role are in the heading row, birthdays are off with an error naming them and the setting to type.
- Text dates in the DOB column (a/b/yyyy): a part above 12 settles the order, and the column's order is used for the rest. If the order is unproven or conflicting, a date with both parts 12 or less (and different) is not used; the IC number is used or no birthday is sent, and the count is in the birth dates read issue.
- Gender from the IC: for a 12-digit MyKad number, the last digit gives M (odd) or F (even). An adult with a blank GENDER whose matched details entries all agree on a sex gets Mr./Ms. on every row (not only the birthday row). A typed GENDER is never changed; children are not titled. One info issue gives the count.
- `template.py` and `docs/GUIDE.md`: the details_col_ settings say common headings are found automatically.

### Verified
- 18 new tests in `tests/test_birthdays.py` (35 in the file; 7 from the review fixes, 5 of 5 of those mutation-killed): synonyms, configured-wins, ambiguity, date order, ambiguous dates, gender from IC, typed gender kept (M/F and other), child not titled.
- Mutation checks: 8 of 8 new guards killed (synonyms off, ambiguity ignored, configured not first, no order evidence, ambiguous date used, gender off, typed gender overwritten, child titled).

### Changed after review (sub-agent deep review, worst-case and speed runs)
- Birthday and gender matching need the SAME name (spaces, case, punctuation ignored), not a similar one: a mother and
  daughter on one phone can be one letter apart. A typo now means no wish (recoverable) instead of a wrong one.
- The yearly key uses the number of the person's EARLIEST collection: a new number (even one sorting lower) never
  re-sends a wish already sent (was: lowest number, a real duplicate in the worst-case run).
- Opt-out on ANY of a person's numbers stops their wish (the Opt-out sheet is read before birthdays are attached).
- A future typed date of birth falls back to the IC; a details_file that is a folder says so; unreadable details-file
  phones are counted; plain wording instead of 'details_col_ settings'; infinite/NaN IC cells cannot crash.
- Shop log: full-width digits in phones (０１２) are read (reverses the 10 Dec adversarial test that held them; Arabic-Indic digits are still held); rows of Excel errors only (#N/A) are counted in one warning
  instead of dropped silently; a line break inside a name becomes a space; the gender count is per person.
- `domain.evaluate` filters eligible customers once, not once per rule (Coming up runs it 14 times per refresh).

### Gaps
- Speed at 20,000 rows: a refresh is ~19 s (openpyxl reading ~10 s, Coming up ~8 s). The real file (~1,600 rows) takes
  about 1 s. Not done: caching the Book by file mtime/size, and computing Coming up only when its tab is open.
- A person whose older collection (earlier DOC) is typed in after the wish, on another number, could get it again
  within the 2-day window (same class as W2/W3). Twins or two people with one number and one birth date get one wish.
- The IC place-of-birth code is not checked (a mislabelled phone column could read as dates).
- Clash rows (DOB and IC disagree) still give no gender, as they give no birthday: the IC is not trusted for them.

## [Unreleased] - 2026-12-13 (b): Birthday messages from a customer details file; look-alike customers listed

### Changed
- Optional second file (`details_file`, e.g. a POS export) read like the shop's file: a copy, read-only. Headings are
  settings (`details_col_name/phone/ic/dob`). Birth date = DOB column, else the MyKad IC's YYMMDD; IC never stored.
- Each shop-log person is matched by phone + similar name (changed to the same name in (c)). Unclear (DOB/IC disagree, two birth
  dates for one name and number) = no wish, listed in Data check. A missing or unreadable details file only stops birthdays.
- Once a year per person: people with the same birth date and the same phone or the same name are one person. The date
  sits on their latest row only, and the wish is keyed on phone + birth date (`Customer.yearly_person`, `Due.who`), so a
  newer row spelled differently never repeats it. STOP on any of their rows = no wish.
- Starter settings: rules B1 (adults) and B2 (children, to the parent), series BDAY, Yearly, grace 2 days; two messages.
- Data check lists the same name on several numbers (look-alike customers).

### Verified
- 17 new tests (`tests/test_birthdays.py`), mutation-checked (5 of 5 guards killed). Full suite: 472 pass.
- Real-file replay (5 Dec 2026, 1 Mar 2027, 20 Nov 2027): DUE/MISSED/PROBLEM output byte-identical; 8 new
  "same name, different numbers" notes in Data check.

### Gaps
- The client's settings file has no B1/B2 rows or `details_file`: added by hand (GUIDE section 9). The real POS export's
  headings are not known yet; defaults are NAME, CONTACT NO, IC NO, DOB.
- Twins on one parent's number with the same birth date get one wish between them. Customers aged 100+ read as born this
  century (only day and month are used, so harmless). A person on two numbers, one of them on the Opt-out sheet, is still
  wished on the other number.

---

## [Unreleased] - 2026-12-13: Repository cleanup and worst-case audit

### Changed
- Real customer phone numbers and names in test fixtures, `workbook.py` docstrings, CHANGELOG and old plan text replaced
  with made-up ones of the same shape (the three earlier commits were rewritten the same way).
- `docs/archive/` removed (git history keeps old versions); `CLAUDE.md`, `CLAUDE.local.md`, `wa-profile/` git-ignored.
- Dead `Due.ident` and an unused import removed; `template --for` without a file prints usage instead of creating a file
  named `--for`; GUIDE's Data check example uses made-up counts; test counts unified.

### Verified
- 455 tests pass; no client phone number or name left in tracked files or history (local, count-only scan).

### Gaps
- Audit findings recorded as R19-R29 in `docs/IMPLEMENTATION_PLAN.md` section 4. Three are **High** (STATUS opt-out
  covers one row only, opt-out sheet name variants ignored, lost `state.db` re-arms sends). None fixed yet.

---

## [Unreleased] - 2026-12-10 (c): Mr./Ms. greets with the first word of the name

### Changed
- With a title (GENDER M/F, adults), `{name}` is now the first word of NAME: "Mr. TAN", not "Mr. TAN AH KOW"
  (`domain.short_name`, used by `titled_name` and by texts that place `{title}` themselves). An initial as first
  word ("A. RAHMAN") keeps the full name. Blank/unknown gender, children, `title_names` = No and names that already
  start with a title (DR, MRS, PN...) keep the full name with no added title.
- Fixed: a text with `{title} {name}` and a name already starting with a title gave "Ms. DR. WONG"; `{title}` is now dropped.
- Help text (`template.py`), `docs/GUIDE.md` updated. Ledger identity unchanged (message text only).

### Gaps
- First word is the family name only for surname-first names (Chinese). Malay names give the given name
  ("Mr. MUHAMMAD", "Mr. ABDUL"), Indian/Western-order names the first name. Owner to confirm this is wanted.

---

## [Unreleased] - 2026-12-10 (b): Owner answers, E1-E3, summary on the desktop

Owner answers: C8 WhatsApp risk accepted (business number linked by QR on install day); C10 file stays on the shop PC;
summary number = the owner's own WhatsApp (`shop_phone`), also visible in the window; do E1-E3 now.

### Changed
- **E1** `Runner.send_summary`: a summary that definitely failed (FAILED) is tried once more at the next check; UNCERTAIN or an exception is never retried (no double summary). The count-only text is kept in `state.db` meta `summary_text` even without `shop_phone`.
- **Desktop summary** (`Snapshot.summary`, `gui`): the latest daily summary is shown at the top of the Activity tab.
- **E2** `gui`: "Send me a test" asks first, showing the masked `shop_phone`; without one it says how to set it.
- **E3** `Controller.status`: green banner reads "ON. Last check 14:05. Next check in about 4 min." (shop time zone).
- Docs: GUIDE (banner, test, `shop_phone`), plan (answers, pilot P6/P8, register R19, E1-E3 done, E6 dropped), EVALUATION section 3 (J1-J7 analysis with real-file counts and recommended developer actions), SYSTEM_REVIEW questions.

### Verified
- New tests in `tests/test_owner_tools.py`: retry exactly once on FAILED, never on UNCERTAIN, summary kept without `shop_phone`, banner last-check time. Full suite: 448. Demo window driven by `docs/verification/gui_drive.py`: no errors.

### Questions
- Go ahead with the J3, J1, J5, J6, J7 developer actions? R14 hashed dependencies?

---

## [Unreleased] - 2026-12-10: Adversarial review, 7 safety fixes, docs rewrite

Review by role: tester (runtime and input, two new adversarial test files), security reviewer (read-only), docs inventory.

### Changed
- **Ledger** (`store._ledger_secret`): hashed history without its key now stops the app ("restore it from backup") instead of silently starting fresh ids, which would have resent every message in its window.
- **Sender** (`sender.send`): Enter is pressed only when the chat box holds the message (letters and digits compared; emoji and spacing ignored). An old draft is reported as not sent.
- **Export** (`gui.on_export`): cells that look like formulas are written as text.
- **Consent** (`workbook._apply_opt_out`): an Opt-out sheet without its `phone` heading makes every customer inactive, with a Data check error, until it is fixed.
- **Phones** (`read_phone`): `+60 012...` drops the local 0; a local-country number of impossible length is held with a note; `ext 12` notes are ignored.
- **Cells** (`cell_text`): Excel error values (`#N/A`, `#REF!` ...) and zero-width characters count as empty (row listed, not greeted).
- **DOC**: a blank or uncalculated DOC is a Data check warning instead of silent.
- `domain.render`: an empty name is never turned into "Mr. " (latent).
- **Docs**: DESIGN, EVALUATION, IMPLEMENTATION_PLAN, README rewritten to current state; new `MAINTAINER.md` (from GUIDE section 13) and `SYSTEM_REVIEW.md`; GUIDE facts fixed (message names, Mr./Ms., example, glossary); previous versions in `docs/archive/`.

### Verified
- New `tests/test_adversarial_runtime.py` (33) and `tests/test_adversarial_input.py` (164); each fix's test failed before it (strict xfail). Full suite: 444.
- Real file `--check` replay for 4 dates (DUE, MISSED, PROBLEM and all Data check lines; counts and SHA-256 only): byte-identical before and after.

### Gaps
- Live WhatsApp send still unproven (pilot P6-P8). Judgement calls J1-J7 in `EVALUATION.md` section 3 await the owner.
- Open from the security review: R14 hash-pinned dependencies, R15 traceback scrubbing, R16 legacy ledger re-key.

---

## [Unreleased] - 2026-11-28 (b): Owner tools (approve first day, test, summary, export) and window polish

### Changed
- **N1 Approve the first day** (`Runner.approval_needed/approve`, `Store.has_sent/meta/set_meta`, setting `approve_first_day`, default Yes): in the real app (`Worker(first_day_approval=True)`; demo and tests off), until the first message has really been sent each day's sending waits for **Approve today's N message(s)** on Due now. Stored as `approved_day` in `state.db` meta; no schema change.
- **N2 Send me a test** (`Worker._do_test`, setting `shop_phone`): from the message pop-up, sends that text to the shop's own number with a "TEST" first line. Not in the ledger, not counted in the daily limit; footer shows the result; without `shop_phone` it says what to set.
- **N3 Save the Activity list to Excel** (More menu): what the Activity tab shows (latest 300), with a reminder that it holds customer names.
- **N4 Daily summary (R1)** (`Runner.send_summary`, `summary_text`): once a day in the last hour of sending hours, counts only (sent, not sent, to check, missed, rows to fix) to `shop_phone`, after the clock check and WhatsApp ready; marked done before sending so it never repeats. Its absence one evening is the alarm. Off while `shop_phone` is blank (the client's file has no such row yet: add it).
- **Window**: Turn ON/OFF is a normal button at the start of the toolbar (was a full-width bar); slimmer banner that opens the tab needing attention when clicked; **Getting started** line (file, files read, go-live date for the shop file, WhatsApp, ON) with one "Next:" button, hidden once done; sharp text at 125%/150% scaling (DPI-aware, sizes scaled); click a column heading to sort (dates by date, summary line kept first); Failed and CHECK THE CHAT lines coloured; one date format everywhere ("Fri 05 Dec 2026"); approve button on Due now.
- Template Settings rows `shop_phone`, `approve_first_day` (starter and shop file). GUIDE section 6, 8 (test), 9 (settings).

### Verified
- New `tests/test_owner_tools.py` (6): first day waits then sends and never asks again (mutation-checked); switch-off; summary only in the last hour, once a day (mutation-checked), counts only, no customer names; no `shop_phone` = no summary; test send goes only to the shop and is not in the history; missing `shop_phone` explains itself.
- Window driven on demo data at 125% scaling: checklist shows and hides; first day 0 sent until Approve, then 5 (batch); sort by When ascending; export file written; test send to the shop number; banner click opens Missed; at the minimum size the toolbar needs 916 of 996 px. Screenshot checked.

### Gaps
- The client's settings file needs two rows typed by the owner: `shop_phone` (for N2/N4) and optionally `approve_first_day` (default Yes applies without it).
- Window changes have no automated test (Tk); checked by driving the demo.
- The summary needs the app ON and inside sending hours; a PC that is off sends nothing, which is the intended signal.

---

## [Unreleased] - 2026-11-28: Review fixes, other countries' numbers (R7 closed), easier navigation

### Changed
- **Window never stops checking** (`gui.py` `_tick`): the next one-second tick is scheduled in a `finally`, so an error while drawing can no longer stop all checks while the banner still says ON.
- **No internet is "not sent", not "check the chat"** (`sender.py` `send`): any browser error before Enter is pressed (e.g. `net::ERR_...` when opening the chat) is now FAILED and retried later, instead of UNCERTAIN (which needed a manual check and tripped the breaker). Errors after Enter stay UNCERTAIN. Only the error type is logged: Playwright's error text contains the URL, i.e. the number and the message.
- **Name typos on one number** (`workbook._merge_name_typos`): adults with the same number and DOC whose names are near-identical (similarity >= 0.85, e.g. `ALI B ABU` / `ALI BIN ABU`) are one person and messaged once; Data check warns so staff can correct the name. Clearly different names on one number (a couple sharing a phone) stay two people. The merged identity is the smaller key, so row order never changes it. Not applied to children (twins on a guardian's number can have similar names).
- `--check` no longer crashes with `UnicodeEncodeError` on emoji when its output is redirected (stdout set to UTF-8).
- **Other countries' numbers** (plan 9.11 N1-N4, owner approved 28 Nov; N5 COUNTRY column declined): `workbook.read_phone` + `COUNTRIES` table (MY, SG, BN, ID, TH, PH, VN, **China, Hong Kong, Macau**, TW, IN, AU, UK, US/CA). `+`/`00` numbers kept as before, with an "unusual length" warning for a known foreign country. Without `0`/`+`: a Malaysian mobile that lost its 0 is read silently; an **11-digit China mobile** (13x-19x) is read as +86 with a "type +86 to confirm" warning (checked before US/Canada `1`); a number starting with a known code and that country's length is read with a confirm warning; **anything else is held** (error, not sent). Data check note: numbers per country. Opt-out sheet uses the same reader. R7 closed.
- **Window** (`gui.py`): Ctrl+1 to 5 (and Ctrl+Tab) switch tabs; Due now and Data check have a one-line "what this is / what to do"; Data check has Open Settings File / Open Customer File buttons; "Send these now..." is greyed out when nothing is missed; the selected line stays selected when the tables refresh (Activity keeps it across new data, so a CHECK THE CHAT line is not lost mid-decision); a repeating window error shows one dialog per 10 minutes instead of one per second.

### Verified
- Real file (counts only): 16 groups share a number + DOC + kind under different names; 13 are clearly two people (mostly Mr. + Ms., similarity 0.21-0.67), so a "one message per number and DOC" rule was rejected. 1 pair scored 0.91 and is merged.
- Replay 2026-12-05, 2027-03-01, 2027-11-30 (counts and hashes only), merge off vs on: **due/missed/problem lines byte-identical**; Data check +1 warning (that pair).
- New tests, each mutation-checked (fails with the fix removed): offline browser is FAILED; typo pair is messaged once while a couple on one number gets two. Phone: 7 new parser cases and one shop-log test (SG/China without +, unclear held and never sent, length warning, country note).
- Real file phones (counts only): 1,598 local, 16 with `+` (SG 13, UK 2, US/CA 1), none without `0`/`+`. Replay after the phone change: due/missed/problem/warning/error **identical**; +1 note (numbers per country).
- Window driven on demo data: Ctrl+3 opens Missed; Send-missed enabled only with missed lines; selection kept across a redraw; 5 repeated errors gave 1 dialog and the tick kept running; at 820 px every bar fits (find 699, toolbar 642, Data check 610 of 796 px).

### Gaps
- The `_tick` fix and the window changes have no automated test (Tk); checked by driving the demo (script in the session scratchpad, not kept).
- A US/Canada number typed without `+1` that looks like a China mobile is read as China (warned on Data check). Skipped: click-to-sort columns (date columns are shown as text, so a string sort would mislead), tooltips.
- Review findings not fixed (accepted or later): a "sent" result if the page disappears right after Enter (a miss, never a duplicate); no timeouts on some browser calls; a batch can run up to ~7 minutes past `send_end`; `finish()` failure aborts the batch (row stays pending, no duplicate); `ROW n` ids in Scheduled are positional; STATUS=STOP is per row (the shop uses the Opt-out sheet by number); a lost `state.db` with `start_date` set resends within windows (daily copy mitigates).
- Question for the owner: does a typed `1ST/2ND FOLLOW UP` date mean "send on this date" (as built) or "we already contacted them"?

---

## [Unreleased] - 2026-11-26 (c): Optional add-ons A1-A4, stuck-check watchdog (R2)

Owner answers (plan 9.6, second table): every add-on stays optional; C1 timing/wording stay owner-edited rows; C3 aids welcome; C4 opt-outs typed by hand; C9 go-live set on deployment day.

### Changed
- **A4 Daily ledger copy** (`Store.backup`, `Worker._backup`): one consistent SQLite online-backup copy of `state.db` per day in `%LOCALAPPDATA%\FollowUpDesk\backup`, newest 7 kept, written to `.tmp` then renamed. Made at start-up and before each check (a file-exists test when today's copy is there). A failed copy is logged and never stops sending. Restore steps in `GUIDE.md` section 12.
- **A1** Data check note: every ITEM TYPE value with its row count, `(child)` on those matching `child_item_types`.
- **A2** Data check warning: the same name + number is a child on one row and an adult on another (still messaged both ways; nothing is blocked).
- **A3** Optional `CUSTOMER TYPE` column (setting `col_customer_type`): ADULT/DEWASA or KID/CHILD/ANAK (or a `child_item_types` word) decides the row; any other word is a warning and ITEM TYPE is used. Column absent = no change. The client's settings file needs no edit (the default applies).
- **R2 watchdog (report only)**: a check running longer than `batch_size x (gap_max_seconds + 120 s) + 10 min` turns the banner red ("seems stuck ... close and open again; nothing is sent twice") and logs once; it clears when the check finishes. Not a forced restart: Playwright objects belong to the worker thread and cannot be safely killed from outside; every page call already has a timeout.
- **GUI** (`gui.py`): A5 "(child)" after a child's name in Due/Coming up/Missed/Data check (not on Activity: one person can be both, and the rule name already says who it is for); A6 *Find* box (Ctrl+F, Esc/Clear) filters every table by what is shown; A7 larger table text and rows (Segoe UI 10, row height 26); Data check *Action* column says Fix / Check / Note (red / amber); empty and no-match messages are drawn over the table, so a narrow first column no longer cuts them off (Coming up was cut before); the footer is packed before the tabs, so at the 820x520 minimum it is no longer pushed off-screen.
- CUSTOMER TYPE matches whole words only ("NOT KID" is a warning, not a child), after review.
- Docs: `GUIDE.md` (settings table, daily copies and restore, stuck message), template Settings row and Help line, plan 9.6/9.10.

### Verified
- Independent read-only review (subagent, no client data): no high findings; identity is phone + name only, so a kind change never alters a ledger id and cannot repeat a message. Two fixes applied (above).
- GUI driven on demo data at 820x520 with screenshots: nothing clipped (toolbar, More, Find, Activity buttons), footer visible, Find filters and clears, 5 demo sends.
- Tests: 231 passed (full suite, final code).
- New tests (mutation-checked: each fails when its logic is removed): backup copy/once-a-day/keep-7/stale tmp; worker copy at start; stuck reported and cleared; item-type note; child/adult mix flagged (and a parent+child on one number not flagged); CUSTOMER TYPE override, fallback, absent column.
- Real file replay (11 Nov method, counts and hashes only) for 2026-12-05, 2027-03-01, 2027-11-30: **due/missed messages byte-identical** before and after; Data check +2 warnings (A2: two real people who are a child on one row and an adult on another) and +1 note (A1). `FOLLOW UP.xlsx` SHA-256 unchanged.

### Gaps
- **R3 not done (decided)**: a crash of the Python code is already caught (worker and window keep running, banner says so); a Task Scheduler logon task with restart-on-failure may need admin rights, and a restart loop in the `.bat` leaves a console window staff could close. Revisit only if a real crash is seen in the pilot.
- A8 daily summary (R1) waits for the number to send it to.
- Review notes accepted (low): the daily copy is made at the first check of the day, so restoring it loses that day's later sends (documented); the copy's file name uses the UTC date; the stuck banner can show once after the PC wakes from sleep and clears itself; a new 5-minute snapshot clears a table selection (as before).

---

## [Unreleased] - 2026-11-26 (b): Kids' six check-ups, automatic Mr./Ms., hours, guards, GUI polish

Owner decisions applied: adults keep exactly two follow-ups; children get six 6-monthly check-ups (no 14-day or 2nd follow-up);
extra messages use the Scheduled sheet; default hours 09:00-22:00; STOP-line enforcement and promotion/consent checks declined (out of scope); opt-out by phone number on the Opt-out sheet.

### Changed
- **Automatic Mr./Ms.** (`domain.title_for`, `titled_name`, `render(auto_title)`; `workbook` sets `title` for adults from the GENDER column, `col_gender` setting): wherever a message says `{name}` an adult with M/F is greeted "Mr. NAME" / "Ms. NAME". Blank gender, a name already starting with a title (MRS, DR...), or a child: name only, never blocks a message. `title_names = No` turns it off. `{title}` still works to place it by hand. **This changes the wording of every adult message with a known gender** (the 11 Nov byte-identical replay no longer applies).
- **Kids' rules**: starter `LOG_RULES` are F1, F3 (adults) and K1-K6 (children, `due_column` = `KID FOLLOW UP n`, 180-day steps, no series). F2/F4 retired. Messages: `followup_1_child` (first), `followup_kid_next` (2-6, draft wording), `followup_2_child` removed.
- Limits raised for the kids' last visit (1,080 days): `offset_days` +/-1,200 (`workbook`), typed-date window 1,200 days (`domain.DUE_WINDOW`).
- Loader hygiene: an empty message is one info line (was two errors); a message with `[text in square brackets]` is held back with a warning (so `[him/her]` never reaches a customer); the `series` map is built from every Rules row including switched-off ones (`Book.series`); the starter announcement no longer contains brackets.
- Planning: follow-ups are planned before scheduled messages (a big broadcast cannot push them into Missed). New read-only `Runner.upcoming` (next 14 days).
- Default sending hours 09:00-22:00 (`DEFAULT_SETTINGS`, template rows); scheduled examples at 09:00. A blank scheduled time already meant "when sending opens".
- **GUI** (`gui.py`): new *Coming up* tab (next 14 days, busiest day vs daily limit); counts in tab labels; double-click or Enter shows the full message/problem; empty tables say why; striped rows; toolbar that fits small windows (extra items under *More*); banner wraps with the window; F5 checks the files; *It WAS/NOT sent* enabled only for a CHECK THE CHAT row; Data check has a *Fix it in* column (settings file first), clearer summary ("N to fix", children count); footer shows sending hours.
- **Client settings file migrated** (backup in `client-data\backup\`): F2/F4 off, K1-K6 added, `followup_kid_next` draft message, `send_start` 09:00, `col_gender`, `title_names`. K1 stays off until the owner replaces `[him/her]` in `followup_1_child`.
- Docs: `GUIDE.md` (kids, Mr./Ms., hours, rules, STOP wording), `IMPLEMENTATION_PLAN.md` section 9 status.

### Verified
- Tests: 224 passed (full suite, 26 Nov, after the review fixes). New tests: Mr./Ms. by gender (adult, blank, child, existing title, off), `title_for` cases, K1-K6 due dates, typed date 1,085 days out, switched-off rule keeps its series, empty/bracket messages, Coming up. Four existing tests were changed because children are no longer messaged at 14 days.
- Loader on the real files after migration: no fatal error; rules F1, F3, K2-K6 active; K1 held (bracket text); same customer data issues as before.
- GUI driven on the demo (`docs/verification/gui_drive.py`): turns on, sends, all tabs fill. Layout at 820x520 not visually inspected.

### Review (26 Nov, two review agents: code correctness and docs/system coherence)
- Fixed: a blank `{title}` no longer swallows a line break; existing titles in names are detected by pattern (`Mr.Tan`, PN, EN, HJ, TAN SRI, TUN, IR...); a typed follow-up date is judged per rule (on or after DOC and at most 180 days after DOC + offset_days, `domain.TYPED_SLACK`; replaces the global 1,200-day window, so a mistyped year is reported, not believed); Data check sorts by importance before capping at 500 lines and counts every line; one-file layout says "Your file", empty settings values point to the settings file; stale "2 years" texts.
- Tests added: switched-off rule history still blocks its series (mutation-checked: removing `Book.series` from `Runner._blocked` makes it fail); Coming up leaves out a claimed message; title edge cases.
- Not changed (accepted): `upcoming` costs 14 rule passes per refresh (fine at 1,600 rows, review at 20,000); Coming up may list an item that today's send will block (only for `Once` rules with two rows of one person; shop rules are `Every time`); STOP line stays in the starter wording (owner declined only enforcement).
- Docs: README overview, DESIGN pointer to current shop rules, EVALUATION hours note, CLAUDE.md overview.

### Gaps
- Child message wording: the same six-month text would repeat if the owner points K2-K6 at it; K2-K6 use the draft `followup_kid_next`. Owner to approve wording and fix `[him/her]`.
- A returning child's new collection starts its own six dates (overlap accepted, no supersede logic).
- Real WhatsApp send path and emoji still unproven (pilot P6).

---

## [Unreleased] - 2026-11-26: Re-analysis of the client's changed files, plan only

### Changed
- **New placeholder `{title}`** (Mr./Ms.) from the GENDER column: `domain.title_for`, optional handling in `domain.render`, `col_gender` setting (default `GENDER`), adults only (a child's message goes to the guardian). M/Male/Lelaki = Mr.; F/Female/Perempuan = Ms.; anything else drops the title and its space, and never blocks a message. Files: `domain.py`, `workbook.py`, `template.py` (Settings row and Help), `GUIDE.md`; 2 tests added. Real file: GENDER is F 921, M 660, blank 38 rows.
- `docs/IMPLEMENTATION_PLAN.md` section 9 rewritten after the owner's answers and the new customer file: the shop's `KID FOLLOW UP 1-6` columns (DOC+180 to 1080 days) are the kids' 6-monthly cadence, so the design is six kid rules reading those columns instead of a new repeat engine. C2 answered.
- `CLAUDE.md` added; `.claude/settings.local.json` excludes an unrelated parent-folder `CLAUDE.md` (gitignored). Personal path and shop brand name removed from docs.
- No code changed. `FOLLOW UP.xlsx` not edited.

### Verified
- Loader on the new files: no fatal error, 1,614 rows read, rules F1-F3 active, same issue counts as 11 Nov. Customer file: 1,619 populated rows, 18 child rows, KID columns are formulas with offsets 180, 360, 540, 720, 900, 1080 days.
- Found limits that block KID 3-6: `offset_days` max 365 (`workbook.py:784`) and typed-date window 730 days (`domain.DUE_WINDOW`).

### Gaps
- Question Q-A (adult cadence) open. Test suite: 201 passed on 26 Nov (pytest installed into the venv). Emoji in texts untested on live WhatsApp.

---

## 2026-11-11 (c): Open review items added to the Implementation Plan

### Changed
- `docs/IMPLEMENTATION_PLAN.md`: new **section 8, Engineering review**. It covers 8.1 fixed and verified (V1 to V5), 8.2 open for review
  (R1 to R10, each with severity, effort and the decision needed) and 8.3 suggested order. The status table has a
  Review row, and the intro now says C2 is answered.
- Mapping from this log's review ids to the plan: A1 = V1, A2 = V2, A3 = V5, A4 = R1 + R2 + R3, A5 = R4, A6 = R5, A7 = R6.
  Low items: phone hold-back = R7, CI/lint = R8, `workbook.py` split = R9, doc drift and parent `CLAUDE.md` = R10.

---

## 2026-11-11 (b): Ledger identity fixes before the pilot (A1, A2) and "contains KID"

Decisions taken (answers to Q-A to Q-D below): fix A1 and A2 now, **on condition that nothing changes for the data
in the real file**. Match a child by "contains KID". Phone guess: warn only. Version control: `git init` and move the client file out.

### Changed
- **A1 fixed: rule `series`.** New optional Rules column `series`. Rules in the same series are one message in
  different wordings: F1/F2 = `FU1` and F3/F4 = `FU2` in the shop starter, and the demo workbook gets `first_visit`, `checkup` and `birthday`.
  A customer gets at most one message per series per DOC, so correcting ITEM TYPE after a send no longer repeats
  the follow-up. The ledger format is unchanged (still one row per rule id). The series check happens when planning
  (`Runner.plan`), so existing history keeps working. A blank or missing `series` behaves exactly as before.
  Files: `domain.Rule.series`/`ledger_series`, `Due.ident`, `workbook._parse_rule`, `runner.Runner.plan`, `template`.
- **A2 fixed: per-install ledger secret.** `Store` creates a random 256-bit key once (`meta.ledger_secret`), and every
  customer id written to `state.db` is now `HMAC-SHA256(secret, person key)`. The key lives in `state.db`, so the
  weekly backup covers it. **Migration-safe:** a database that already has send history and no key keeps
  its ids unchanged (empty key), so nothing already sent can be sent again. Files: `store.py`, `runner.py`,
  `controller._publish` (Activity names).
- **Child match is now "contains KID"** (`KID`, `KIDS`, `KID SV`, `SV/KID`), as plan task 1.6 says. The Help sheet text is updated.
- **Repo:** `git init` (branch `main`), initial commit `2ad0353`, and `.gitattributes` (LF; CRLF for `.bat`/`.ps1`;
  `.xlsx` binary). The client file moved from `docs/FOLLOW UP.xlsx` to `..\client-data\FOLLOW UP.xlsx`, outside the
  repo. Its SHA-256 is unchanged.

### Verified
- Tests: **167 passed, 9 skipped**. New tests: ITEM TYPE corrected after send (no repeat), 8 item-type cases,
  ledger ids keyed, stable across restart and unlinkable across installs, legacy database keeps its ids. Two existing tests were
  adjusted to build ledger ids the way the runner does. One assertion in
  `test_unknown_outcome_is_never_resent_until_the_client_decides` was vacuous after A2, so it now also asserts that
  its comparison set is non-empty.
- **"Nothing changes" on the real data:** a replay of every 5-minute cycle from 2026-11-11 to 2027-09-30
  (start_date = 2026-11-11, real caps) was recorded before and after the change. The output is **byte-identical**:
  1,614 customers, all Data check lines, every daily due, missed and problem list with message text, and all
  **454 messages sent** (peak 30 on 2026-11-29, as the cap allows). This was checked with both the existing settings file
  (no `series` column) and a newly generated one (with `series`). No person and DOC in the real file has both an
  adult and a child row, which is why the series cannot change today's output.
- `--check` and `python -m followup_desk.template` both run without errors.

### Still open from the review
A3 is done (version control). A4 (silent failures and the watchdog), A5 (port lock), A6 (baseline), A7 (placeholder precedence)
and the Low items are unchanged. Client questions C1, C3, C4, C8 and C9, and where the file is kept, are still open.

---

## 2026-11-11 (a): Senior review against the Implementation Plan

### Verdict
**Phase 1 is complete and matches the plan.** All 9 tasks (1.1 to 1.9) are in the code, have tests, and reproduce on
the real `FOLLOW UP.xlsx`. One wording mismatch is listed under 1.6. Phase 2 also holds. Phase 3 is correctly marked as
waiting for the pilot. Before P6, two ledger-identity issues (A1, A2) should be fixed, because fixing them after go-live
means migrating send history. Fixing them now costs nothing.

### Verified (evidence, reproduced 2026-11-11)
| Check | Result |
|---|---|
| Test suite (`python -m pytest`, Python 3.14.2, fresh venv from `requirements*.txt`) | 155 passed, 9 skipped (browser). 156 passed after this change |
| Real file loads (copy only) | 1 sheet, 1,614 customer rows, 1,292 distinct people, 18 children (`KID`) |
| Formula-only rows ignored (1.5) | 6,739 sheet rows reduce to 1,614 |
| Overseas numbers kept (2.1) | 16 `+` numbers (13 SG, 2 UK, 1 US/CA). None became `60...` |
| Bad rows reported (2.6) | 7 errors (5 phones, plus future-DOC typos), 3 warnings, 5 info (repeated rows) |
| Never modified (1.2) | SHA-256 of `docs/FOLLOW UP.xlsx` identical before and after load + `--check` |
| `--check --date 2026-11-29` | Runs clean: 44 due, 59 missed. The support view ignores `start_date`, so these are not go-live volumes, and the plan's ~32/day peak was not re-derived here |

### Phase 1 conformance
| Task | Status | Note |
|---|---|---|
| 1.1 Recognise the shop's file | Done | `is_shop_log`, header searched in the first 10 rows |
| 1.2 Never change it | Done | Read from a temp copy, `read_only=True`, hash confirmed |
| 1.3 Separate settings file | Done | Created only on pick in the window (`gui.choose_workbook`) or `template --for` |
| 1.4 Count from DOC | Done | Rules F1 to F4 use `doc`, formula columns unused |
| 1.5 Ignore formula-only rows | Done | |
| 1.6 Adults vs children | Done, **wording differs** | The plan says ITEM TYPE "containing KID". The code matches whole tokens split on `/ , ;`, so `KIDS` or `KID SV` count as **adult**. All 18 child rows today are exactly `KID`. See C3 / Q-B |
| 1.7 Renamed headings | Done | `col_*` settings |
| 1.8 Open settings button | Done | |
| 1.9 Every matching sheet | Done | Dedupe works across sheets (same person key) |

### Changed
- **Safety: numbers typed without `0` or `+` are now flagged on Data check** (`workbook.phone_country_guessed`,
  warning in `_parse_log_rows`, test `test_a_number_without_0_or_plus_is_flagged_because_its_country_is_a_guess`).
  Before this change, `6593870011` (a Singapore number typed without `+`) was silently sent to `606593870011`, which is a stranger
  or a non-existent number. Plan task 2.1 only covered numbers typed with `+`. Messages still go out (behaviour unchanged).
  Whether to block them instead is Q-D. Real file today: 0 rows affected, so no new noise.
- Added this `CHANGELOG.md`.

### Audit findings (scalability, availability, maintainability, security)

**A1 - High - ITEM TYPE corrected after a message went out leads to a duplicate follow-up.** *Confirmed by script.*
The ledger key is `(person, rule id, DOC)`. F1 (adult) and F2 (child) are different rules, so correcting `SV` to `KID`
after F1 went out makes F2 send the 1st follow-up again. The same applies to F3 and F4. W5 and C3 make this edit likely
during the pilot. Fix: add an optional `series` column to Rules (F1/F2 = `FU1`, F3/F4 = `FU2`) and key the ledger on the
series instead of the rule id. This is a small change if made before the ledger holds data.

**A2 - Medium - The "scrambled key" uses a fixed public salt** (`PERSON_SALT` in source). Anyone with `state.db` and a
candidate name and number can confirm a match, so this is pseudonymous rather than anonymous data under PDPA. Fix: a random
per-install secret in `state.db` `meta` (backed up with it) used as an HMAC key. Free before go-live, a migration after.

**A3 - Medium - No version control.** The folder is not a git repository, and build artefacts (`__pycache__`,
`.pytest_cache`) are present. The real customer file (personal data) sits in `docs/`, and `.gitignore` already excludes `*.xlsx`.
Fix: `git init`, commit, and keep `FOLLOW UP.xlsx` outside the source tree so it is never zipped or copied to another PC.

**A4 - Medium - Availability: failures are silent.** The app runs unattended, but a crash, a logged-out WhatsApp or a PC
that is off shows only on the banner, and only if someone looks. Also, `Controller.busy` is cleared only by `cycle_done`,
so a hung browser call stops all sending with no timeout or watchdog. Options: (a) a daily summary message to the
shop's own number ("12 sent, 0 need checking"), (b) start via Task Scheduler with "restart on failure" instead of the Startup
shortcut, (c) a cycle watchdog that restarts the worker after N minutes.

**A5 - Low - The single-instance lock is a fixed TCP port (47653).** If another program uses that port, the app shows
"already running" and never starts at boot. A named mutex or a lock file is more robust.

**A6 - Low - The first-run baseline is recorded on the first successful refresh, even while the app is OFF and before
the clock is verified** (`Store.baseline` is called from `Runner.plan`). P3 sets `start_date` explicitly, which
covers it. Consider making `start_date` required for the shop-log layout.

**A7 - Low - Placeholder precedence.** `render` merges `{**settings, **customer columns}`, so a customer heading such as
`SHOP NAME` would override `{shop_name}`. Settings should win.

**Scalability: adequate, no action.** Each check is O(rules x rows) over a temp copy every 5 minutes. 1,614 rows load in
well under a second, and the earlier 20,000-row synthetic check passes. The real limit is WhatsApp volume (30 per day by
design). The 6-month forecast averages about 2 per day with a peak of 32. Revisit only if sustained volume goes over 30 per day.

**Maintainability, Low:**
- `workbook.py` (780 lines) holds two file formats. Split the shop-log loader into `shoplog.py` the next time it changes.
- There is no `pyproject.toml`, lint, type check or CI. The README says Python 3.11+, but development and tests ran on 3.14.
  Add a CI matrix of 3.11 and the current version, plus `ruff` and `mypy`.
- Doc drift: README still describes birthday and voucher messages and says "100+ tests". In plan section 6, the C5 row still
  says "One sheet" and "a second sheet is ignored without warning" (superseded by 1.9). The status line says "C1 to C4", but C2 is answered.
- The parent-folder `CLAUDE.md` describes an unrelated .NET "Travel Dashboard" project and is
  loaded for this folder by AI tooling. Add a project-level `CLAUDE.md` here, or move that file.

### Gaps (not done, by decision or pending)
- Pilot P1 to P8 on the client PC (Phase 3).
- Client questions still open: C1 (purpose of the 2nd follow-up), C3 (is KID always typed?), C4 (who owns STOP replies),
  C8 (written acceptance of the WhatsApp Web risk), C9 (go-live date), and where the file is kept (OneDrive or local).
- A1 to A7 above, pending answers to the questions below.

### Questions (engineering, for the developer/owner). Answered 2026-11-11, see (b) above
- **Q-A**: Fix A1 (shared follow-up series) and A2 (per-install secret) now, before the pilot? *Recommended: yes.*
- **Q-B**: ITEM TYPE child match: whole token (current) or "contains KID" (as the plan says)?
- **Q-C**: `git init` the project and move `FOLLOW UP.xlsx` out of `docs/`?
- **Q-D**: Numbers without `0` or `+`: warn only (current) or skip until corrected?
