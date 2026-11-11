import random, time, tempfile, shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from openpyxl import load_workbook
from followup_desk.template import build_workbook
from followup_desk.workbook import load_book
from followup_desk.runner import Runner
from followup_desk.sender import FakeSender
from followup_desk.store import Store

NOW = datetime(2026, 10, 14, 6, 30, tzinfo=timezone.utc)   # 14:30 Kuala Lumpur
TODAY = date(2026, 10, 14)
tmp = Path(tempfile.mkdtemp())

WBS = {}
def plan_for(path, label):
    if path in WBS: WBS[path].save(path)
    book = load_book(path)
    if not book.ok:
        print(f"[{label}] FATAL: {book.fatal}"); return None
    plan = Runner(Store(":memory:"), FakeSender(), net_time=lambda: NOW).plan(book, NOW)
    errs = [f"{i.level}:{i.where}: {i.text}" for i in book.issues]
    print(f"[{label}] customers={len(book.customers)} rules={len(book.rules)} sched={len(book.scheduled)} "
          f"due={len(plan.due)} missed={len(plan.missed)} problems={len(plan.problems)} issues={len(errs)}")
    for e in errs[:6]: print("      ", e)
    return plan, book

def base(name):
    p = tmp / name
    build_workbook(p, today=TODAY)
    wb = load_workbook(p)
    ws = wb["Customers"]
    ws["I2"] = "Yes"; ws["I3"] = "Yes"
    wb["Settings"]["B14"] = date(2026, 1, 1)
    WBS[p] = wb
    return p, wb

# 1. messy but realistic Excel entry
p, wb = base("messy.xlsx"); ws = wb["Customers"]
ws.delete_rows(2, 2)
rows = [
 ["C100", "  Siti  ", "adult ", "", 123456789,        "14/06/1990", "11/10/2026", None, "YES ", "active"],      # int phone (Excel dropped 0), text dates, odd case
 ["C101", "Tan", "Adult", "", "+60 12-345 6789",       datetime(1985,10,14), datetime(2026,10,11), None, "yes", "Active"],
 [None]*10,                                                                                                  # blank row
 ["102", "Lee", "Adult", "", "012 987 6543",           date(1980,1,1), date(2026,10,11), None, "Yes", "Active"], # numeric-looking id
 ["C103", "Kid", "Child", "Mum", "0123334444",         date(2015,10,14), date(2026,10,11), None, "Yes", "Active"],
 ["C104", "NoGuard", "Child", "", "0123334445",        date(2015,1,1), date(2026,10,11), None, "Yes", "Active"],  # error: child needs guardian
 ["C105", "BadDate", "Adult", "", "0123334446",        "not a date", date(2026,10,11), None, "Yes", "Active"],
 ["C106", "NoConsentBlank", "Adult", "", "0123334447", date(1980,1,1), date(2026,10,11), None, None, "Active"],
 ["C100", "Duplicate", "Adult", "", "0123334448",      date(1980,1,1), date(2026,10,11), None, "Yes", "Active"],
]
for r in rows: ws.append(r)
plan_for(p, "messy entry")

# 2. client adds a new column and uses it in a message
p, wb = base("newcol.xlsx"); ws = wb["Customers"]
ws["K1"] = "Voucher Code"; ws["K2"] = "VIP10"; ws["K3"] = None
wb["Messages"].append(["vip", "Hi {name}, your code is {voucher_code}"])
wb["Rules"].append(["R7", "VIP follow-up", "Yes", "All", "Once", "first_visit_date", 0, 5, "vip"])
r = plan_for(p, "new column used in a message")
if r:
    for pl in r[0].due:
        if pl.due.rule.id == "R7": print("       R7 ->", pl.due.customer.id, repr(pl.text))
    for pl in r[0].problems: print("       PROBLEM", pl.due.customer.id, pl.due.rule.id, pl.problem)

# 3. client renames/deletes things
p, wb = base("nosched.xlsx"); del wb["Scheduled"]; plan_for(p, "Scheduled sheet deleted")
p, wb = base("renamedcol.xlsx"); wb["Customers"]["G1"] = "First Visit"; plan_for(p, "date column header renamed")
p, wb = base("renamedsheet.xlsx"); wb["Messages"].title = "Texts"; plan_for(p, "Messages sheet renamed")
p, wb = base("badsetting.xlsx"); wb["Settings"]["B6"] = "6pm"; plan_for(p, "send_end typed as '6pm'")
p, wb = base("emptymsg.xlsx"); wb["Messages"]["B2"] = None; plan_for(p, "a message text left empty")
p, wb = base("optout.xlsx"); wb["Customers"]["J2"] = "Opted-out"; plan_for(p, "one customer opted out")

# 4. scale
p, wb = base("big.xlsx"); ws = wb["Customers"]; ws.delete_rows(2, 2)
random.seed(1)
for i in range(20000):
    d = TODAY - timedelta(days=random.randint(0, 800))
    ws.append([f"B{i}", f"Cust {i}", random.choice(["Adult","Child"]), "Parent", f"01{random.randint(10000000,99999999)}",
               date(1980,1,1)+timedelta(days=random.randint(0,12000)), d, d, "Yes", "Active"])

t = time.time(); plan_for(p, "20,000 customers"); print(f"       load+plan: {time.time()-t:.1f}s")
shutil.rmtree(tmp, ignore_errors=True)
