# FollowUp Desk: Plan and Open Work

What is left to do, and what could come next. Current as of 10 Dec 2026.
History of how the plan got here (phases 1-3, owner answers, add-ons A1-A9, numbers N1-N5): `CHANGELOG.md` and git history.

## 1. Where things stand

- **Built and tested:** reading the shop's file, adult follow-ups F1/F3, children's check-ups K1-K6, Mr./Ms. greeting, scheduled notices,
  safety limits, first-day approval, test message, daily summary, Activity export, watchdog, foreign numbers.
- **Not proven:** a real send through the shop's logged-in WhatsApp Web. Only the pilot (section 2) proves it. If it fails, it fails safe (nothing sent, banner says why).
- **Owner to do (Excel, backup first):** replace `[him/her]` in `followup_1_child` (K1 is held until then); approve `followup_kid_next`; set `start_date` on go-live day; fill `shop_phone` to switch on the daily summary.

## 2. Pilot on the shop PC

| Step | Who | Action | Pass when |
|---|---|---|---|
| P1 | Installer | `install.bat`, then `Try Demo.bat` | Demo window works |
| P2 | Installer | Start the app, choose `FOLLOW UP.xlsx` | Pop-up: `FollowUp Settings.xlsx` was created (or found) |
| P3 | Owner | Messages & Settings: shop name, wording, `start_date`, `shop_phone` | Banner shows no settings error |
| P4 | Owner | Fix or accept the rows on **Data check** | Only expected lines remain |
| P5 | Installer | `--check` for a few dates (see `MAINTAINER.md`) | Due lists match what the shop expects |
| P6 | Installer | Connect the shop's business number (QR). **Send me a test** to the owner's number (`shop_phone`), then one test row with your own number, DOC 14 days ago | Arrives once, emoji intact, nobody clicking |
| P7 | Installer | Restart the PC | App comes back ON; test row not sent again |
| P8 | Shop | Delete test row; watch Activity 1-3 days; check the evening summary on the owner's phone and on the Activity tab | No duplicates; no open CHECK THE CHAT lines |

**Rollback:** Turn OFF. Nothing in the shop's file needs undoing.
**Weekly backup:** `FOLLOW UP.xlsx`, `FollowUp Settings.xlsx`, `%LOCALAPPDATA%\FollowUpDesk\state.db`.

## 3. Daily-workflow risks still in play

Everything else from the old W1-W15 table is handled in code (see `DESIGN.md` section 4).

| # | Situation | What happens | Who closes the gap |
|---|---|---|---|
| W2/W3 | Phone, name or DOC corrected after a send | Seen as a new person; may repeat once inside its window | Staff: correct typos the same day |
| W5 | A child's row lacks `KID` in ITEM TYPE | Adult wording to that number; Data check warns when the same person is child and adult | Staff typing, or the optional `CUSTOMER TYPE` column (ADULT / KID) |
| W6 | Customer replies STOP | Nothing automatic | Staff type the number on the Opt-out sheet the same day |
| W10 | `state.db` lost | Could repeat messages inside their window | Daily copies (7) + weekly backup; app refuses to start if the key is missing |
| W11 | PC off for days | Catches up within the late allowance, then Missed | Power plan "never sleep"; evening summary shows it |
| W15 | WhatsApp restricts the number | Sending stops | Risk accepted by the owner (C8, 10 Dec); the shop's business number is linked on install day |

## 4. Engineering register

| # | Item | Status |
|---|---|---|
| R1 | Silent failures | **Done** (daily summary to `shop_phone`); active once the owner fills the number |
| R2 | Stuck browser call | **Done** (watchdog, red banner) |
| R3 | Task Scheduler restart-on-failure | Declined |
| R4 | Port lock can be squatted | Open, Low: lock file in `data_dir()` |
| R5 | Require `start_date` for the shop's file | Open, Low (pilot P3 sets it) |
| R6 | Settings should beat customer columns in `{placeholders}` | Open, Low |
| R7 | Guessed-country numbers | **Done** (held until typed with `0`/`+`) |
| R8 | CI, ruff, mypy, run tests on Python 3.11 | Open, Medium |
| R9 | Split shop-log reader out of `workbook.py` (~990 lines) | Open, Low |
| R10 | Doc drift | **Done** 10 Dec (this rewrite) |
| R11 | Stale draft in chat box could be sent | **Done** 10 Dec (box text must match) |
| R12 | Lost ledger key silently resent everything | **Done** 10 Dec (app refuses to start; restore backup) |
| R13 | Formula injection in Activity export | **Done** 10 Dec (cells written as text) |
| R19 | Daily summary lost on a transient failure (E1) | **Done** 10 Dec: one retry when definitely not sent |
| R17 | Unreadable Opt-out sheet still let opted-out people be messaged | **Done** 10 Dec (nobody is messaged until fixed) |
| R18 | Impossible phone lengths, `#N/A` / invisible names, blank DOC passed silently | **Done** 10 Dec (held or listed on Data check) |
| R14 | Transitive dependencies not pinned or hashed | Open, Medium: `pip-compile --generate-hashes`, install with `--require-hashes` |
| R15 | Tracebacks in `technical.log` may quote a cell value or URL | Open, Low: scrub long digit runs |
| R16 | Legacy ledger (no key) stores an unsalted-hash person id | Open, Low: only for databases from before the key existed; re-key once if any exist |
| R19 | STATUS opt-out applies to one row, not the person: a second row of the same person (other DOC) is still messaged | Open, **High** (audit 13 Dec): after reading, mark every row of an opted-out person (and phone) inactive |
| R20 | Opt-out sheet named `Optout`/`OptOuts` is silently ignored (only `Opt-out`/`Opt out` match) | Open, **High**: accept any sheet name starting `opt`/`stop`, else block with a plain message |
| R21 | `state.db` deleted (uninstaller "delete memory", cleanup, reinstall) starts a fresh ledger; messages still inside their window go out again | Open, **High**: if `state.db` is missing but `backup\state-*.db` exists, refuse to start and say which backup to restore; uninstaller asks to type DELETE |
| R22 | STATUS words other than opted_out/stop/inactive (e.g. `DNC`, `Do not contact`, `Blocked`) leave the customer active | Open, Medium: any non-blank STATUS outside an "active" list blocks the row with a warning |
| R23 | Deleting or renaming a retired rule row (F2/F4) in Rules drops its series link; those people can be messaged again | Open, Medium: refuse to start when a ledger rule id is missing from Rules, or store the series in the ledger (migration) |
| R24 | A cycle that keeps raising still shows green "ON. Next check in N min" | Open, Medium: controller keeps `last_error`; status turns red until a clean cycle |
| R25 | Typed follow-up date accepted from DOC onwards, so DOC+1 makes F1/K1 due at once | Open, Medium: lower bound `DOC + offset - 14` days, else use DOC+offset with a note |
| R26 | Malaysian mobile with the wrong digit count (e.g. a note with a digit after the number) is still sent; landlines accepted | Open, Medium: hold (not send) when `malaysian_mobile_length_wrong`; failures otherwise feed the circuit breaker |
| R27 | Kids on the same number and DOC with a name typo are not merged, so K1-K6 go twice | Open, Medium: apply `_merge_name_typos` within each kind |
| R28 | Greeting uses the first word: Malay names give "Mr. MOHD", "Ms. NUR" | Open, Medium (owner call): skip common prefixes (MOHD, MUHAMMAD, NUR, SITI...) or use the full name |
| R29 | Smaller audit items: cycle crossing 22:00 or midnight keeps sending under the old hours/day cap; compose box vanishing counts as SENT; non-atomic V1 migration; a stray cell in the last Excel row makes every load ~25 s; customer-file temp copy left in `%TEMP%` after a hard kill; port 47653 held by another program reads as "already running" | Open, Low |

## 5. Enhancements backlog (none started; each is optional, owner picks)

| # | Enhancement | Why | Size |
|---|---|---|---|
| E1 | **Done** 10 Dec: daily summary retried once if definitely not sent; also shown on the Activity tab | Keeps R1 reliable; visible on the desktop | XS |
| E2 | **Done** 10 Dec: "Send me a test" asks first, showing the masked `shop_phone` | A typo in the number is caught before sending | XS |
| E3 | **Done** 10 Dec: banner "ON. Last check 14:05. Next check in about 4 min." | Staff see at a glance it is alive | XS |
| E4 | Data check groups errors by fix ("5 rows: phone missing") with one example each | Faster fixing for 1,000+ rows | S |
| E7 | Weekly reminder on the banner: "Back up today" with the three file paths | W10 | XS |
| E8 | Lock file instead of port (R4) | One less unexplained "already running" | S |
| E9 | CI on 3.11 + ruff (R8) | Catches regressions before a release | S |
| E10 | Official Cloud API sender (Option B) | Only if the number is banned or the shop wants compliance | M |

Not proposed (scope creep or against the design): in-app message editor, reply inbox, birthday messages, themes, evasion features.

## 6. Questions still open

| # | Question | Default if nobody answers |
|---|---|---|
| J1-J7 | Developer-side actions for the judgement calls (`EVALUATION.md` section 3)? | Not started |
| E4, E7-E10 | Any further enhancements? | None |

Answered 10 Dec: **C8** risk accepted; the shop's business number is linked by QR on install day. **C10** the file stays on the shop PC (no OneDrive). **Summary number:** the owner's own WhatsApp (`shop_phone`), also shown in the window. **C11** E1-E3 done.
