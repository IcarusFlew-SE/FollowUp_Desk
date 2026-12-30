# FollowUp Desk: System Review (architecture to daily workflow)

An honest evaluation of the whole system, top to bottom, as of 10 Dec 2026; figures updated 30 Dec.
Scores: **Strong** (keep as is), **Good** (small polish), **Watch** (a known weak spot).
Proposed changes are listed once, in `IMPLEMENTATION_PLAN.md` sections 4-5; this document explains why.

## 1. Summary

The core job is done well: it reads a messy hand-typed Excel log, sends the right message once, and when unsure it stops and asks.
The weak spots are outside the code: the unofficial WhatsApp route (ban risk, unproven live send) and habits the app cannot enforce
(typing STOP replies, correcting typos the same day, backups).

| Layer | Score | One-line reason |
|---|---|---|
| Architecture | Strong | Pure rules, one writer thread, ledger before send; easy to test and reason about |
| Data safety (duplicates, wrong day) | Strong | Every ambiguous case resolves to "do not send"; proven by 646 tests incl. adversarial |
| Input handling (staff typing) | Good | Bad rows skipped and listed; a few judgement calls need owner input (section 6) |
| Sending (WhatsApp Web) | Watch | Unofficial; live page unproven until the pilot |
| Security and privacy | Good | Pseudonymous ledger, masked logs; dependency pinning could be tighter |
| Window (UI) | Good | Clear banner and tabs, empty states, shortcuts; Data check could group by fix |
| Daily workflow | Good | Near-zero clicks; relies on the owner reading the evening summary |
| Docs | Good | Rewritten 10 Dec: one purpose per file, history in git |

## 2. Architecture

```
Excel (read-only copy) -> workbook.py -> Book -> runner (plan / cycle) -> sender (WhatsApp Web | Fake)
                                           domain.py (pure)   store.py (ledger)   clock.py
controller.py (worker thread, scheduling, watchdog)  <-queue->  gui.py (thin Tkinter)
```

**Strengths**
- **Pure core.** `domain.py` takes "today" as a parameter, so any date can be replayed. The whole year was replayed check by check.
- **Ledger first.** `pending` is written before sending, under a unique index. A crash can only lose a message, never duplicate it.
- **One owner of side effects.** One worker thread holds the browser and the database; the window only reads snapshots.
- **One seam for WhatsApp.** Everything page-specific is in `SELECTORS`; the paid API would replace only `Sender`.
- **Four dependencies.** Small attack surface and simple install.

**Weak spots**
- `workbook.py` is ~1,650 lines and reads two formats (R9). Fine today; split it the next time it changes.
- No CI or type check (R8). Tests run by hand (~3-6 min). Risk: a change on Python 3.14 that breaks the 3.11 target.
- The watchdog can only report a stuck browser, not restart it (Playwright objects are thread-bound). Correct trade-off; staff must restart.

## 3. Failsafes, fallbacks and worst cases

What was attacked on 10 Dec (two adversarial test files, 33 runtime tests and ~160 input cases; see `EVALUATION.md`):

| Worst case | Guardrail | Result |
|---|---|---|
| App killed mid-send, restarted 3 times | `pending` becomes `uncertain`, never resent | Holds |
| Two app copies or two runners on one database | Port lock + unique index | No duplicate |
| Database write fails before or after a send | Sender not called / row stays pending, never resent | Holds |
| Clock skew 14:59 / 15:01 min, offline | Exactly at the 15-min line; offline blocks | Holds |
| Daily cap near midnight, restart, UTC vs shop day | Cap counted per shop day | Holds |
| Data file deleted or replaced by junk mid-run | Check skipped, worker survives | Holds |
| **Ledger key lost while history remains** | Before: silently resent everything. Now: app refuses to start, restore backup | **Fixed** |
| **An old draft sitting in the chat box** | Before: Enter would send it. Now: box text must match the message | **Fixed** |
| **A name typed as an Excel formula, then exported** | Before: formula in the export. Now: written as text | **Fixed** |
| **Opt-out sheet heading renamed** | Before: opted-out people still messaged. Now: nobody is messaged until fixed | **Fixed** |
| **Impossible phone, `#N/A` name, blank DOC** | Before: accepted or silently skipped. Now: held and listed on Data check | **Fixed** |
| WhatsApp invalid-number popup on the real page | Assumed to time out as "not sent" | Unproven until pilot |

Accepted residual risks: correcting two of phone/name/DOC at once can repeat one message (W2/W3; one correction is held since 26 Dec); a lost `state.db` without backup can repeat
messages still inside their window (W10).

## 4. UI / UX

**What works:** one big ON/OFF button; a coloured banner that says what to do next; tabs with counts (Due now, Coming up, Missed,
Activity, Data check); empty states that explain themselves; Find box (Ctrl+F); Ctrl+1-5 tab switching; double-click to read a full message;
first-day approval so nothing goes out unseen; "It WAS / was NOT sent" only enabled when it applies.

**Polish worth doing (small):**
- Done 10 Dec: banner shows the last check time (E3); test asks first with the masked number (E2); daily summary on the Activity tab (E1).
- Data check: group identical problems ("5 rows: phone missing") so 1,000+ row files are not a wall of red (E4).
- Done 26 Dec: both buttons that open the customer file are called "Open Customer Info File".

**Not recommended:** an in-app message editor or settings form. Excel is what staff already know, and a second editor doubles the support load.

## 5. The client's daily workflow

| When | Who | What | Clicks |
|---|---|---|---|
| Every day | Staff | Type new rows in `FOLLOW UP.xlsx` as now | 0 in the app |
| Morning (optional) | Staff | Glance at the banner; green = fine | 0 |
| When a customer replies STOP | Staff | Type the number on the Opt-out sheet | Excel only |
| When CHECK THE CHAT appears | Staff | Look in WhatsApp, click "It WAS / was NOT sent" | 1 |
| Evening | Owner | Read the count-only summary on the owner's own WhatsApp (also on the Activity tab); no summary = PC/app down | 0 |
| Weekly | Owner | Back up the three files | Manual |

**Friction points:** the app cannot see STOP replies (by decision), and backups are manual. Both depend on habit;
E7 (weekly backup reminder) would help the second.

## 6. Questions for review

Answered 10 Dec: WhatsApp risk accepted (business number linked on install day); file stays on the shop PC;
summary goes to the owner's own WhatsApp and shows on the Activity tab; E1-E3 done.

1. **Judgement calls:** go ahead with the developer actions for J5, J6 and J7 (J1 and J3 done 23 Dec) (`EVALUATION.md` section 3)?
2. **Dependency hardening (R14):** OK to switch the install to fully pinned, hashed requirements? It slightly complicates updates.
3. **Further polish:** E4 (group Data check problems) and E7 (weekly backup reminder) are the next most useful.
