# FollowUp Desk

Desktop app for a small optical shop: reads customers from an Excel file and automatically sends the shop's
pre-typed WhatsApp messages (first-visit follow-up, check-up reminders to adults and to parents of children,
birthday wishes with a voucher), each at most once per customer.

Documents (in `docs/`):
- `GUIDE.md`: plain-language setup, daily use, troubleshooting and a map of the code. Start here if you are not technical.
- `EVALUATION.md`: tested results, deployment-readiness verdict, ranked risks and the pilot plan.
- `DESIGN.md`: the decisions, the risk of the free sending method, and the failure handling.
- `verification/`: scripts that reproduce the checks in `EVALUATION.md`.

## Install (developer, once per client PC)
1. Install Python 3.11+ (tick "Add to PATH"). Microsoft Edge must be present (default on Windows 10/11).
2. Double-click `install.bat`.
3. Double-click `Try Demo.bat` to see it working with made-up data (nothing is sent).
4. Double-click `Start FollowUp Desk.bat`, create or pick the Excel file, click **Connect WhatsApp**, scan the QR code.
5. Run the go-live checklist in `docs/DESIGN.md` section 11 before turning it ON.

## Developer commands
    pip install -r requirements.txt -r requirements-dev.txt
    python -m pytest                              # 100+ tests
    python -m followup_desk --check "file.xlsx"   # validate a file, print what the rules produce
    python -m followup_desk --check "file.xlsx" --date 2026-12-25
    python -m followup_desk.template "FollowUp Data.xlsx"   # blank starter workbook
    python -m followup_desk.template --for "FOLLOW UP.xlsx" # companion settings for the shop's own file

The shop's own customer file (`FOLLOW UP.xlsx` layout: DOC, NAME, CONTACT NO, ...) is supported directly
and is never modified; see `docs/GUIDE.md` 4.0 and `docs/DESIGN.md` 5.1.
