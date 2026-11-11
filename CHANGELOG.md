# Changelog and audit log

Format: newest first. Each entry records **Changed**, **Verified**, **Gaps** and **Questions** so that decisions
and their evidence stay together. Companion documents: `docs/IMPLEMENTATION_PLAN.md` (phases), `docs/DESIGN.md`.

Severity key: **High** = fix before the pilot (P6). **Medium** = fix before or during the pilot. **Low** = backlog.

---

## [Unreleased] - 2026-11-11: Senior review against the Implementation Plan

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
| Overseas numbers kept (2.1) | 16 `+` numbers (13 SG, 2 UK, 1 US/CA). None became `60…` |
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
- `C:\Users\samal\Downloads\CLAUDE.md` (parent folder) describes an unrelated .NET "Travel Dashboard" project and is
  loaded for this folder by AI tooling. Add a project-level `CLAUDE.md` here, or move that file.

### Gaps (not done, by decision or pending)
- Pilot P1 to P8 on the client PC (Phase 3).
- Client questions still open: C1 (purpose of the 2nd follow-up), C3 (is KID always typed?), C4 (who owns STOP replies),
  C8 (written acceptance of the WhatsApp Web risk), C9 (go-live date), and where the file is kept (OneDrive or local).
- A1 to A7 above, pending answers to the questions below.

### Questions (engineering, for the developer/owner)
- **Q-A**: Fix A1 (shared follow-up series) and A2 (per-install secret) now, before the pilot? *Recommended: yes.*
- **Q-B**: ITEM TYPE child match: whole token (current) or "contains KID" (as the plan says)?
- **Q-C**: `git init` the project and move `FOLLOW UP.xlsx` out of `docs/`?
- **Q-D**: Numbers without `0` or `+`: warn only (current) or skip until corrected?
