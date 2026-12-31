# FollowUp Desk: Readiness and Test Evidence

Current as of 30 Dec 2026; sections 2 and 3 say when each check was run. Earlier reports: git history.

## 1. Verdict

**Ready for a supervised pilot on the shop PC. Not yet "install and walk away".**
Everything that can be tested without the shop's WhatsApp account passes. The one thing that cannot, a real send through the
logged-in WhatsApp Web page, matters most and is unproven. If it fails, it fails safe: nothing is sent and the banner says why.

| Question | Answer |
|---|---|
| Sends the right pre-typed message with nobody clicking? | **Yes**, by design and by test |
| Survives messy Excel typing? | **Yes**: bad rows are skipped and listed, never guessed |
| Safe against duplicates and wrong-day sends? | **Yes**: ledger before send; internet-checked clock |
| Proven on live WhatsApp? | **No**: pilot steps P6-P8 (`IMPLEMENTATION_PLAN.md`) |
| Stops by itself when WhatsApp breaks? | **Yes**, since 30 Dec: pauses after 3 problems in a row until staff act |
| Nobody on the real list is messaged unseen? | **Yes**, since 30 Dec: each customer file needs its own first-day approval |
| Allowed by WhatsApp's terms? | **No**: unofficial route; the number can be restricted (`DESIGN.md` section 2) |

## 2. Test evidence

| Check | Result |
|---|---|
| Automated tests (`docs/verification/run_tests.py`, ~3-6 min) | 663 pass on Python 3.14 (31 Dec); 646 on 3.11 (30 Dec), and the changed parts again on 31 Dec |
| Adversarial runtime tests (`tests/test_adversarial_runtime.py`) | 33: crashes, races, DB faults, clock edges, cap at midnight, file swaps |
| Adversarial input tests (`tests/test_adversarial_input.py`) | ~160 cases: phones, dates, names, templates, layouts, settings, opt-out, invariant 1 |
| Sender mechanics against a local mock page | Pass, including "old draft in the box is never sent" |
| Real customer file, `--check` replay on 4 dates (counts and hashes only) | Byte-identical before and after the 10 Dec fixes |
| Full-year replay of the real file (14 Nov) | Each due message sent exactly once; a second replay sends 0 |
| `FOLLOW UP.xlsx` after every load | SHA-256 unchanged |

**Bugs found and fixed on 10 Dec** (each now guarded by a test that failed before the fix):

| Area | Bug | Fix |
|---|---|---|
| Ledger | Ledger key lost while history remains: everything resent | App refuses to start; restore the daily backup |
| Sender | An old draft in the chat box would be sent | Box text must match the message (letters and digits) |
| Export | A name typed as `=HYPERLINK(...)` became a live formula | Export writes text cells |
| Consent | Opt-out sheet with a renamed `phone` heading: opted-out people still messaged | Nobody is messaged until the heading is fixed |
| Phones | `+60 012...`, `ext 12`, two numbers with a space: impossible numbers accepted | Local 0 after the code dropped; impossible lengths held; `ext` ignored |
| Names | `#N/A` / `#REF!` or invisible characters used as a name | Treated as empty: row listed, not messaged |
| DOC | Blank or uncalculated DOC: silently never messaged | Listed on Data check |

## 3. Judgement calls: analysis and recommended developer actions

Real-file facts (10 Dec, counts only): 0 landline numbers, 1 visible sheet (none hidden), 2-3 unreadable text dates.
"Dev" = done in code by the developer; nothing here needs the shop to change how it types.

| # | Behaviour today | Real risk | Recommendation | Size |
|---|---|---|---|---|
| J1 | Landline (`03-1234 5678`) accepted; the send fails and retries 3 times | Not today (0 in file). A future landline row fails 3 times and, if failures fall in a row, trips the 3-failure stop and delays other messages | **Dev:** Data check warning "looks like a landline; WhatsApp will probably fail", and a failure on a landline-like number does not count toward the 3-in-a-row stop | S |
| J2 | `03/04/2026` read day-first; `12/25/2026` refused | Low: Excel stores real dates; only typed text dates are affected, and day-first is the Malaysian habit | **Keep.** No action | - |
| J3 | Every sheet with the headings is read, including hidden or "old copy" sheets | Not today (1 sheet). A hidden copy with an old phone number becomes a second person and could get a repeat message | **Dev:** skip hidden sheets; Data check note "Read: sheet X (N rows); skipped hidden sheet Y" so the owner sees exactly what is read | S |
| J4 | Near-identical names on one phone + DOC merge into one person | Low: a Data check warning already names both rows and says how to separate them | **Keep.** No action | - |
| J5 | Settings key typed twice: the last row wins silently | Low, but a confusing silent override (e.g. two `send_end` rows) | **Dev:** Data check warning "setting X appears twice; row N is used" | XS |
| J6 | `offset_days` below 0 accepted | No use in the shop file (a message before the collection date makes no sense) | **Dev:** for the shop file, a negative offset switches that rule off with a plain error; the starter workbook keeps allowing it | XS |
| J7 | No length limit on a message or a name | Low: WhatsApp accepts ~65,000 characters; very long texts read badly | **Dev:** Data check warning when a message is over 1,000 characters or a name over 60 | XS |

**J1 and J3 (23 Dec) and J5, J6, J7 (31 Dec) are done**; the table shows the behaviour before. J6 leaves birthday rules alone.
Each one: a test that fails before the change, the full suite, and the real-file replay (only Data check lines may change).

## 4. What this does not show

A message delivered through the shop's logged-in WhatsApp; WhatsApp's invalid-number popup on the real page;
weeks of unattended running; WhatsApp's reaction to this account's volume.

**Reproducing:** `docs/verification/` scripts (see `MAINTAINER.md` section 2), the test suite, and the replay recipe.
