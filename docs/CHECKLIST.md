# What to tackle: checklist

Everything open, starting with what to do next. Details stay in their own documents (links in brackets);
tick items here as they close. Last updated 31 Dec 2026.

Legend: **Owner** = done in Excel by the shop owner (always on a backup first). **Dev** = code change. **Both** = needs a
decision first, then work.

## 1. Next actions, in order

This is the only ordered list; other documents point here. One branch, one commit and one CHANGELOG entry per code
step. Ask before starting each step. "Objective" numbers are in [DESIGN](DESIGN.md) section 1.

**Any time, no code needed (do these now, side by side)**
- [ ] **Owner + installer:** test real sending on the shop PC: update the app from the package ([MAINTAINER](MAINTAINER.md) section 2), run `install.bat` again (one new
      component, needs internet), connect the business number, fill in **Owner's WhatsApp number** on the Settings sheet, then
      "Send me a test" ([GUIDE](GUIDE.md)). Leave automatic sending OFF. This is the biggest unknown (objective 1)
- [x] Collections in the shop's file stay as they are (owner, 26 Dec). 14-day follow-ups start with the next ones entered

**Step 5. Owner setup (Excel, on a backup first)**
- [ ] `start_date` = go-live date
- [x] Shop's settings moved to the new layout (22 Dec; old file in `client-data/backup`)
- [ ] Review the new settings file, then copy it to the shop PC together with the updated app
- [ ] Birthday messages stay **Off** for now (owner, 22 Dec). Turn On after the pilot: about 1,100 messages a year, on
      top of about 540 follow-ups
- [x] The 5 names on two numbers are intended: one customer each (owner, 26 Dec)
- [x] The 8 phone numbers with a wrong digit count stay as they are (owner, 26 Dec): the app holds those rows
- [ ] Fill in the owner's WhatsApp number on the Settings sheet
- [ ] Approve the wording of the birthday message before turning birthdays On (the kids' wording is settled)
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
- [x] PC kept awake while ON, clean close at Windows shutdown, clock-or-tick check, owner's number in Getting started, Data check grouped, J5-J7 (31 Dec)
- [x] Readiness audit: sending pauses after 3 problems, approval per customer file, demo opened twice, setup guide corrected (30 Dec)
- [x] Housekeeping and security check: R15 log scrubbing, no temporary copies of the customer files (26 Dec)
- [x] D1 corrections are held, not repeated; D5 promotions to the latest customers (26 Dec)
- [x] Four small fixes: R29a false "Sent", R29b closing time, J1 landlines, J3 hidden sheets (23 Dec)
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
- [x] The kids' wording stays as the shop wrote it (owner, 26 Dec)

## 3. Risks, decisions and open work (reviewed 31 Dec)

No more code is required before the pilot. Do the real test send next: its result could change the sending code.

**Biggest risks**

| Risk | What closes it |
|---|---|
| Real WhatsApp sending never tested | "Send me a test" on the shop PC; if it fails, everything else waits |
| WhatsApp can block the number (unofficial method) | Owner accepted it (C8); get it in writing, use a separate number if possible |
| Message shown as Sent while WhatsApp still holds it (internet drops at that moment, R32) | Built 31 Dec: a clock = CHECK THE CHAT. The icon names are not yet confirmed on the real page: pilot P6 |
| STOP replies are handled by hand | Staff add the number to the Opt-out sheet the same day |
| PC off longer than 10 days (1st follow-up) or 14 (the others) | Messages go to Missed; the daily summary shows the PC was off |

**Decisions (owner, all answered 26 Dec)**

| # | Question | Decision |
|---|---|---|
| D1 | Name, phone or DOC corrected after a send | Never sent again: held and listed on Data check (built) |
| D2 | The 5 names on two numbers, with no birth date to prove it | Intended: one customer each, latest number |
| D3 | Kids' wording | The shop's own wording stays |
| D4 | Consent for under-18s | Yes, a parent or guardian agreed on the form. Kids' check-ups stay On. 18 or over = adult, under 18 = child |
| D5 | Promotions | To a large number of the latest customers, never to all: `latest 300` on the Scheduled sheet (built) |

The shop's files stay as they are: the data in them is intended.

**Can wait**
- After go-live: step 7 above (out-of-date file warning first)
- Nice to have: E7 weekly backup reminder
- Upkeep: R8/E9 CI on Python 3.11, R14 hashed dependencies; low: R4/E8, R5, R6, R9, R16, rest of R29
- Ideas: match POS names on `cname` too; read .csv POS exports
- Only if the number is blocked: E10 official Cloud API

## Decision: same name on two numbers (owner, 22 Dec, built)

Every message goes to the number of the **latest collection**, once. Nothing already sent is repeated, and a STOP on any of
the numbers stops all of them.

- **Different known birth dates = different people:** each keeps their own number. This is why the POS file should be linked.
- **While a linked POS file cannot be read,** numbers are not joined.
- **No birth date to prove it:** joined, and listed under "Please check". If they are two people, make the names different.

**Real file (22 Dec, counts only):** 7 names on two or more numbers: 5 joined, 2 proven different people. No planned message changes.
**Risk accepted:** two customers with exactly the same name and no birth date on file would be treated as one.
