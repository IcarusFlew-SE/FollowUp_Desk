import queue, time, tkinter as tk
from pathlib import Path
from datetime import datetime, timezone
from followup_desk.config import AppConfig
from followup_desk.controller import Controller, Worker
from followup_desk.sender import FakeSender
from followup_desk.template import build_workbook
from followup_desk.gui import App

folder = Path(__import__("sys").argv[1]); folder.mkdir(parents=True, exist_ok=True)
wbk = build_workbook(folder / "Demo Data.xlsx", demo=True)
cfg = AppConfig(workbook=str(wbk)); cfg.save = lambda: None
events = queue.Queue(); sender = FakeSender()
worker = Worker(folder / "state.db", str(wbk), lambda: sender, lambda: datetime.now(timezone.utc), events)
c = Controller(cfg, worker, events)
root = tk.Tk(); app = App(root, c, demo=True); c.start()

def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        root.update(); app._tick() if False else None; c.tick(); app.render(); time.sleep(0.05)

pump(4)
print("BEFORE  banner:", app.banner.cget("text"), "| toggle:", app.toggle.cget("text"),
      "| due rows:", len(app.t_due.get_children()))
app.toggle.invoke()                      # the one click the client makes
pump(25)
print("AFTER   banner:", app.banner.cget("text"), "| toggle:", app.toggle.cget("text"))
print("        footer:", app.footer.cget("text"))
print("        activity rows:", len(app.t_activity.get_children()), "| due rows:", len(app.t_due.get_children()),
      "| missed rows:", len(app.t_missed.get_children()), "| data-check rows:", len(app.t_check.get_children()))
print("        messages 'sent' by the fake sender:", len(sender.sent))
for iid in app.t_activity.get_children()[:3]: print("        ", app.t_activity.item(iid)["values"])
for iid in app.t_check.get_children()[:4]: print("        check:", app.t_check.item(iid)["values"])
c.shutdown(); root.destroy()
