# FollowUp Desk

Desktop app for a small optical shop: reads customers from the shop's Excel file and automatically sends the shop's
pre-typed WhatsApp messages, each at most once per customer. Adults get two follow-ups (DOC + 14 and + 270 days),
children six check-ups every 6 months for 3 years; adults (18 or over) are greeted Mr./Ms. from GENDER.
The shop's file (`FOLLOW UP.xlsx`: DOC, NAME, CONTACT NO, ...) is read as it is and never modified.

## Documents (`docs/`)

| File | For | What |
|---|---|---|
| `GUIDE.md` | Owner, staff, installer | Setup, daily use, messages, settings, troubleshooting, go-live checklist |
| `MAINTAINER.md` | Developer | Code map, support commands, known risks, replay recipe |
| `DESIGN.md` | Developer, owner | Objectives and why it works this way: sending route and its risk, rules the code never breaks, failure handling, privacy |
| `EVALUATION.md` | Everyone | Readiness verdict and test evidence |
| `CHECKLIST.md` | Developer, owner | **Start here:** next actions in order, the 18 rule, and everything else open |
| `IMPLEMENTATION_PLAN.md` | Developer, owner | Pilot steps, open items, enhancements backlog, open questions |
| `SYSTEM_REVIEW.md` | Developer, owner | Evaluation from architecture to UI and daily workflow, with questions for review |

`CHANGELOG.md` (root) is the dated audit log.

## Install (developer, once per shop PC)

Step by step: `docs/GUIDE.md` section 4.
1. Install Python 3.11+ (tick "Add to PATH"). Microsoft Edge must be present (default on Windows 10/11).
2. Double-click `install.bat` (checks Python and Edge, makes a desktop shortcut, asks about starting with Windows).
3. `Try Demo.bat` shows it with made-up data (nothing is sent).
4. Open **FollowUp Desk**, click **Connect WhatsApp**, scan the QR code, send yourself a test, then pick the shop's file.
5. Run the go-live checklist (`docs/GUIDE.md` section 13) before turning it ON.
6. `Remove FollowUp Desk.bat` removes the shortcuts (and, only if you confirm, the app's data on that PC).

## Developer commands

    venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
    venv\Scripts\python.exe docs/verification/run_tests.py              # full suite, ~3-6 min
    venv\Scripts\python.exe -m followup_desk --check "FOLLOW UP.xlsx" [--date 2026-12-25]   # never sends; prints personal data
    venv\Scripts\python.exe -m followup_desk --demo
    venv\Scripts\python.exe -m followup_desk.template --for "FOLLOW UP.xlsx"   # companion settings file
