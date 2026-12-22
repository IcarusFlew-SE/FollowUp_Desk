# What to tackle: checklist

Everything open, starting with what to do next. Details stay in their own documents (links in brackets);
tick items here as they close. Last updated 22 Dec 2026.

Legend: **Owner** = done in Excel by the shop owner (always on a backup first). **Dev** = code change. **Both** = needs a
decision first, then work.

## 1. Next actions, in order

This is the only ordered list; other documents point here. One branch, one commit and one CHANGELOG entry per code
step. Ask before starting each step. "Objective" numbers are in [DESIGN](DESIGN.md) section 1.

**Any time, no code needed (do these now, side by side)**
- [ ] **Owner + installer:** test real sending on the shop PC: update the app, run `install.bat` again (one new
      component, needs internet), connect the business number, fill in **Owner's WhatsApp number** on the Settings sheet, then
      "Send me a test" ([GUIDE](GUIDE.md)). Leave automatic sending OFF. This is the biggest unknown (objective 1)
- [ ] **Owner:** enter the missing October to December collections (Oct 11, Nov 0, Dec 1 in the shop's file, while the
      POS gained 127 customers). Until then no 14-day follow-up is due after go-live. It only reaches collections from
      14 days before `start_date`, or later

**Step 5. Owner setup (Excel, on a backup first)**
- [ ] `start_date` = go-live date
- [x] Shop's settings moved to the new layout (22 Dec; old file in `client-data/backup`)
- [ ] Review the new settings file, then copy it to the shop PC together with the updated app
- [ ] Birthday messages stay **Off** for now (owner, 22 Dec). Turn On after the pilot: about 1,100 messages a year, on
      top of about 540 follow-ups
- [ ] Check the 5 names listed as being on two numbers: same customer? If not, make the names different
- [ ] Correct the 8 phone numbers with a digit too many or too few (Data check, Must fix): they are held now
- [ ] Fill in the owner's WhatsApp number on the Settings sheet
- [ ] Approve the wording of the birthday message and both kids' messages (they may now reach a teenager directly; the
      shop's own wording is kept by the upgrade, the new default wording suits both)
- [ ] Link the POS export (More > Link the customer details (POS) file); always export to the same folder and name.
      Read the Data check counts

**Step 6. Pilot, then go live**
- [ ] Pilot P1-P8 on the shop PC ([IMPLEMENTATION_PLAN](IMPLEMENTATION_PLAN.md) section 2)
- [ ] Look at Missed and Data check every day in week one

**Step 7. After go-live (Dev; objective 6)**
- [ ] One line in the window: newest collection date and when each file was last saved; amber after 7 days without a
      collection, or when the POS file is over 35 days old; count of recent POS customers missing from the shop's file
- [ ] "Start from row..." for follow-ups only (`start_date` already keeps old messages out)

**Done**
- [x] Latest number per customer; R23 renamed rules, R25 dates typed too early, R27 kids' name typos (22 Dec)
- [x] Step 4 simple settings file and shorter Data check; R24, R26, R28 (22 Dec)
- [x] Step 1 safety fixes R19-R22 and the announcement warning (22 Dec)
- [x] Step 2 adult or child at 18, and Step 3 birthday month (22 Dec)
- [x] POS file, two ways to link, one birthday rule; the POS's own .xls read as it is (merged to `main` 22 Dec)

## 2. Adult or child: the 18 rule (built 22 Dec)

**Decision (owner):** under 18 is a child, 18 or over is an adult.

**Real files (22 Dec, counts only):** 1,177 collections by people 18 or over and 135 by people under 18. Of those 135,
121 are typed as adults (77 aged 13-17, 44 aged 12 or under). That is about 110 people; 30 of them still have an adult
follow-up to come. Nobody typed KID is 18 or over. About 270 people have no birth date to check.

**How it decides, first match wins**
1. The shop typed ADULT or KID in CUSTOMER TYPE: use that (a manual correction).
2. A birth date is known (same phone and same name): age **on the day the message is due**. 18 or over = adult, under 18 = kid.
3. No birth date: ITEM TYPE, as today.

**What follows from it**
- Kids' check-ups stop at the 18th birthday and adult follow-ups take over. No separate rule is needed.
- The due date is fixed, so a message never changes group while it waits.
- **A linked POS file that cannot be read pauses follow-ups**, with a plain message, because ages are unknown and children
  would get the adult message. The 10-14 days of grace cover a short outage; after that they go to Missed. Nothing about
  age is stored.
- Typed KID but 18 or over: age wins, and Data check lists it (none today).
- Mr./Ms. is for adults only.
- Kids have no 14-day message, so a customer who moves to the kids' group first hears from the shop at 180 days.

**Effect on the real file, 22 Dec 2026 to 31 Dec 2027 (counts only):** 400 messages before, 550 after. 27 adult messages to
under-18s and 1 check-up after an 18th birthday are gone; 178 kids' check-ups are added. Busiest day: 19.

**To confirm**
- [ ] The owner approves the kids' wording for a teenager or a parent (step 5)

## 3. Also open (Dev)

Medium (register [IMPLEMENTATION_PLAN](IMPLEMENTATION_PLAN.md) section 4): R8 CI on Python 3.11, R14 hashed dependencies.

## 4. Must discuss (owner decides; then Dev)

- [ ] **Promotions:** only to a chosen `customer_ids` list, never to All (ban risk)
- [ ] **J1, J3, J5-J7** developer actions for the judgement calls ([EVALUATION](EVALUATION.md) section 3); go-ahead on R14

## 5. Nice to have (only when asked)

- [ ] E4 Data check grouped by fix · E7 weekly "back up today" banner · E8/R4 lock file instead of port ·
      E9 CI + ruff · E10 official Cloud API sender (only if the number is banned)
- [ ] R5 require `start_date` · R6 settings beat columns in placeholders · R9 split `workbook.py` · R15 scrub
      `technical.log` · R16 re-key a legacy ledger
- [ ] Match POS names on `cname` (Chinese name) as well as `ename`
- [ ] Accept .csv POS exports directly (today: Save As .xlsx; .xls and .xlsx are read directly)

## Decision: same name on two numbers (owner, 22 Dec, built)

Every message goes to the number of the **latest collection**, once. Nothing already sent is repeated, and a STOP on any of
the numbers stops all of them.

- **Different known birth dates = different people:** each keeps their own number. This is why the POS file should be linked.
- **While a linked POS file cannot be read,** numbers are not joined.
- **No birth date to prove it:** joined, and listed under "Please check". If they are two people, make the names different.

**Real file (22 Dec, counts only):** 7 names on two or more numbers: 5 joined, 2 proven different people. No planned message changes.
**Risk accepted:** two customers with exactly the same name and no birth date on file would be treated as one.
