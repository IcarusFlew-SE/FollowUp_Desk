# FollowUp Desk: Design

Why the app is built the way it is. Current as of 10 Dec 2026. Older design notes: git history.
For the code map see `docs/MAINTAINER.md`; for daily use see `docs/GUIDE.md`.

## 1. The core promise

Read the shop's Excel customer log, and send each pre-typed WhatsApp follow-up **once**, on time, with nobody clicking Send.

One rule decides every unclear case: **a missed message can be fixed later; a duplicate cannot.**
So whenever the app is unsure, it does not send, and it tells the shop.

## 2. How messages are sent (decision for the contract)

"Automatic and free" rules out the official WhatsApp API (paid per message). The app drives **WhatsApp Web** in the PC's own Edge.
This is **unofficial**: WhatsApp's terms forbid it, the number **can be restricted or banned**, and a WhatsApp page change can stop sending.

| Option | Cost | Automatic | Allowed by WhatsApp |
|---|---|---|---|
| **A. WhatsApp Web (this build)** | Free | Yes | No |
| B. Official Cloud API | Per-message fees, business verification | Yes | Yes |
| C. Click-to-chat (app opens the chat, staff press Send) | Free | No | Yes |

Risk is lowered, not removed: at most 30 a day, batches of 5, 30-90 s gaps, sending hours only, personal messages only,
stop after 3 problems in a row. **No evasion tooling** (no fingerprint masking) by decision.
Contract: written acceptance of the ban risk, a **dedicated number**, no uptime promise for the WhatsApp side.
Moving to B later changes only the `Sender` class.

## 3. Rules the code never breaks

| # | Rule | Why |
|---|---|---|
| 1 | The app never writes to `FOLLOW UP.xlsx` (reads a temp copy; SHA-256 unchanged) | The shop's file is its business record |
| 2 | Ledger row is written `pending` **before** sending; a unique index blocks a second claim | A crash can never cause a duplicate |
| 3 | After a crash, `pending` becomes `uncertain` and is never resent by itself | Staff check the chat and click "It WAS / was NOT sent" |
| 4 | Identity = HMAC(per-install secret, phone + name) + rule/series + DOC; no names, numbers or text stored | Privacy; the ledger alone reveals nobody |
| 5 | "Today" = internet-verified time in the shop's time zone; clock off by > 15 min blocks sending | A wrong PC clock cannot send on the wrong day |
| 6 | Nothing is sent until `shop_name` is set and the start date has passed; opt-outs are checked in code | No flood on day one; PDPA |
| 7 | Messages are filled by regex, never `str.format`; an empty field or a typo like `{nmae}` stops that message | No half-empty or broken texts |
| 8 | One worker thread owns the browser and the database; a second copy of the app refuses to start | No races |
| 9 | Bad row = skipped and listed; bad structure or setting = app stops with a plain message | Staff typing must never cause a wrong send |
| 10 | The chat box must hold exactly the message text before Enter is pressed (letters and digits compared) | An old draft is never sent |

## 4. What happens when things go wrong

| Situation | What the app does |
|---|---|
| PC clock wrong / no internet | Nothing is sent; banner says why |
| PC off or app closed on the due day | Sent later, up to the rule's late allowance (`grace_days`); after that, listed on **Missed** |
| First install on years of history | Nothing due before the start date is ever sent |
| Bad date, empty phone, unclear number | Row listed on **Data check**, nothing sent for it |
| File open in Excel / half-saved | That check is skipped, retried 5 minutes later |
| App killed or power cut mid-send | Message becomes **CHECK THE CHAT**; never resent by itself |
| WhatsApp logged out | Stops before claiming anything; banner says "Connect WhatsApp" |
| Invalid number | Recorded as not sent; retried up to 3 times, then shown as given up |
| 3 problems in a row | Stops the round; staff look, then turn OFF and ON |
| Browser call stuck | Watchdog turns the banner red: "close the app and open it again" |
| More than 30 due in a day | The rest go out the next day, still inside the late allowance |
| Phone, name or DOC corrected after a send | Seen as a new person; may repeat inside its window (accepted; correct typos the same day) |
| `state.db` lost | Messages still inside their window could repeat: the app keeps a daily copy (7 days) |

## 5. Security and privacy

- The WhatsApp session is the Edge profile `%LOCALAPPDATA%\FollowUpDesk\wa-profile`: whoever copies it has the shop's WhatsApp.
  Protect the PC with a password; never sync that folder (or `backup\`) to OneDrive or a cloud backup.
- The ledger holds pseudonymous ids, rule ids, dates and status only. Rows older than 730 days are deleted.
- Logs hold a masked number (`6012****789`), never message text. `--check` output and Activity exports contain names: keep them private.
- Exported Activity lists neutralise cells starting with `= + - @` so a name cannot run as an Excel formula.
- PDPA (Malaysia): the shop is the data user, the developer a processor. Keep a short data-processing clause in the contract.
  Store only what the messages need (no prescriptions or health results).
- The optional details file holds IC numbers (national ID). It is read from a temp copy like the shop's file; the IC gives the
  birth date and sex in memory only and is never written to `state.db`, logs or Data check.
- Dependencies: four pinned packages (`xlrd` only reads the POS system's old .xls export, which `openpyxl` cannot). Before a release, run `pip-audit` (see `docs/SYSTEM_REVIEW.md` for hash pinning).

## 6. Out of scope (by decision)

Writing back to the shop file; reading or answering replies; other languages;
paid Cloud API (upgrade path only); `.exe` bundling; web server; Windows service; Task Scheduler restart (declined); evasion features.
