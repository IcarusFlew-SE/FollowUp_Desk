# What to tackle: checklist

One list of everything open, sorted by what it needs. Details stay in their own documents (links in brackets);
tick items here as they close. Last updated 22 Dec 2026.

Legend: **Owner** = done in Excel by the shop owner (always on a backup first). **Dev** = code change. **Both** = needs a
decision first, then work.

## 1. Must address before go-live (blockers)

- [ ] **Owner:** add the `shop_phone` row to the Settings sheet (the shop's settings file is older and has none), then
      "Send me a test" ([GUIDE](GUIDE.md))
- [ ] **Owner:** set `start_date` to the go-live date (blank = the first day the app runs)
- [ ] **Owner:** approve or rewrite `followup_kid_next` (kids' check-ups 2-6)
- [ ] **Owner:** for birthdays, add one Rules row B1 (All, Yearly, birthday, 0, grace 0, message `birthday`, series
      BDAY) and check the wording of the existing `birthday` message suits adults and parents ([GUIDE](GUIDE.md) section 9)
- [ ] **Owner:** link the POS export (More > Link the customer details (POS) file, or `details_file`): the .xls
      it exports works as it is, always exported to the same folder and name;
      then read the Data check counts: birth dates read, customers matched, "under a different name"
- [ ] **Both:** pilot on the shop PC, steps P1-P8 ([IMPLEMENTATION_PLAN](IMPLEMENTATION_PLAN.md) section 2). The only
      proof that live WhatsApp sending and emoji work
- [x] **Dev:** commit the 18 Dec work (POS file, two ways to link, single birthday rule): done 22 Dec
- [x] **Dev:** read the POS's own .xls export (dates like 14-Oct-90) where it is saved: done 22 Dec
- [ ] **Owner:** run `install.bat` once more on every PC that already has the app (one new component, needs internet)

## 2. Must implement (Dev, High: before or during the pilot)

- [ ] **R19** STOP in STATUS applies to one row only; a second row of the same person is still messaged
- [ ] **R20** an Opt-out sheet named `Optout` / `OptOuts` is silently ignored
- [ ] **R21** a deleted `state.db` with backups present starts a fresh ledger (repeats inside their window)
- [ ] **Scheduled broadcasts to everyone cannot finish:** about 1,292 people at 30 a day vs `grace_days` 3, so most go to
      Missed. At least a Data check warning when audience × days of grace is less than the people targeted
      (or the owner sets `grace_days` about 50 on such rows)

Medium (register [IMPLEMENTATION_PLAN](IMPLEMENTATION_PLAN.md) section 4): R22 other STATUS words, R23 renamed retired
rule rows, R24 red status after failing cycles, R25 typed follow-up date lower bound, R26 wrong-length mobiles held,
R27 kid name typos on one number, R8 CI on Python 3.11, R14 hashed dependencies.

## 3. Must discuss (owner decides; then Dev)

- [ ] **Child or adult from the POS age** (recommended: report counts first, then hold only clear contradictions:
      typed KID but 18+ at collection, or adult but 12 or under; 13-17 trusts ITEM TYPE; CUSTOMER TYPE clears a hold).
      Owner: are 18 and 12 the right limits?
- [ ] **Same name on two numbers: send to the newest number?** (analysis below). Owner: automatic only with proof, or
      a hand-kept "number changed" list?
- [ ] **POS export facts:** file format; what `ACTIVE` means (skip inactive customers?); is `contact` always empty
- [ ] **Promotions:** only to a chosen `customer_ids` list, never to All (ban risk)
- [ ] **R28** Malay names greeted "Mr. MOHD" / "Ms. NUR": skip common first words, or use the full name
- [ ] **Birthday missed days:** on-the-day only means a day the app cannot send moves the wish to Missed. Keep?
- [ ] **J1, J3, J5-J7** developer actions for the judgement calls ([EVALUATION](EVALUATION.md) section 3); go-ahead on R14

## 4. Nice to have (only when asked)

- [ ] E4 Data check grouped by fix · E7 weekly "back up today" banner · E8/R4 lock file instead of port ·
      E9 CI + ruff · E10 official Cloud API sender (only if the number is banned)
- [ ] R5 require `start_date` · R6 settings beat columns in placeholders · R9 split `workbook.py` · R15 scrub
      `technical.log` · R16 re-key a legacy ledger
- [ ] Match POS names on `cname` (Chinese name) as well as `ename`
- [ ] A "Number changed" sheet (old number → new number) kept by the owner
- [ ] Accept .csv POS exports directly (today: Save As .xlsx; .xls and .xlsx are read directly)

## Analysis: same name on two numbers, use the newest?

**Today:** identity is phone + name, so one name on two numbers is two people, and each collection's follow-ups go
to the number on that collection's row. Data check lists every such name ("The same name has N different numbers").
Birthdays already go once, to the newest number, when the same name also has the same birth date.

**Real file (18 Dec, counts only):** 9 names on more than one number, all adults; 3 are short names (under 8
letters); **0 of them still have a follow-up due on the older number.** A change would alter nothing today.

**Risks of "newest number wins" by name alone:**
1. **Same name is not the same person.** Common names (TAN MEI LING, MUHAMMAD ALI) would send one customer's
   follow-up, with their collection details, to a stranger: a privacy breach that cannot be taken back.
2. **A changed number is not the only cause.** A spouse's or child's phone typed for one visit, or a typo in the new
   number, would move all future messages to the wrong place.
3. **Opt-out:** a STOP on the old number must also stop the new one (as birthdays already do).

**Recommendation:** redirect only with proof, otherwise keep today's behaviour:
- Automatic only when the two numbers share the **same name and the same birth date** (from the POS file or an IC
  column): send to the number on the latest-DOC row, keep the ledger identity unchanged (so nothing repeats), and a
  STOP on either number stops both. Listed in Data check.
- Without a birth date: no change; the existing Data check line asks the owner to look. If wanted, the owner records
  real number changes on a "Number changed" sheet (section 4).
- Children excluded (their number is a parent's; two parents' numbers are not a change).
Effort: small (the birthday code already groups people by name + birth date). Needs tests for: same name and birth
date moves; same name without a birth date does not; STOP on old number stops new; no repeat after the move.
