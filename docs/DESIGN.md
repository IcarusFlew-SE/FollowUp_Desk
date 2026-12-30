# FollowUp Desk: Design

Why the app is built the way it is. Current as of 26 Dec 2026. Older design notes: git history.
For the code map see `docs/MAINTAINER.md`; for daily use see `docs/GUIDE.md`.

## 1. The core promise

Read the shop's Excel customer log, and send each pre-typed WhatsApp follow-up **once**, on time, with nobody clicking Send.

One rule decides every unclear case: **a missed message can be fixed later; a duplicate cannot.**
So whenever the app is unsure, it does not send, and it tells the shop.

**Objectives.** Every change should serve one of these; when two conflict, the higher one in this order wins: 3, 2, 7, 4, 8,
then the rest.

| # | Objective | How we know it is met | Today |
|---|---|---|---|
| 1 | Each customer gets the right message at the right time | Adults: 14 and 270 days after collection. Children: every 180 days, 6 times. Birthdays: during the birthday month | Built; live WhatsApp sending not proven |
| 2 | Never the same message twice | 0 duplicates, also after a restart or a lost file | Built |
| 3 | STOP is always respected | 0 messages to someone who opted out, on any of their rows or numbers | Built |
| 4 | Adults and children are told apart correctly | Under 18 on the day the message is due = child | Built; about 270 people have no birth date, so ITEM TYPE decides for them |
| 5 | Staff need no technical knowledge | Setup asks a few plain questions; daily work is only Excel; every problem says what to do next | Built; to be confirmed with staff in the pilot |
| 6 | The shop sees when its data is out of date | Newest collection and file dates are visible | Not built |
| 7 | Customer data stays private | Files only read; no names, numbers or birth dates in the send history or logs | Built |
| 8 | The shop's number is protected | At most 30 a day, slow gaps, sending hours only, stops after 3 problems in a row | Built |

The steps that close the gaps, in order: `CHECKLIST.md` section 1.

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
| 1 | The app never writes to `FOLLOW UP.xlsx` (reads it into memory; SHA-256 unchanged) | The shop's file is its business record |
| 2 | Ledger row is written `pending` **before** sending; a unique index blocks a second claim | A crash can never cause a duplicate |
| 3 | After a crash, `pending` becomes `uncertain` and is never resent by itself | Staff check the chat and click "It WAS / was NOT sent" |
| 4 | Identity = HMAC(per-install secret, phone + name) + rule/series + DOC; no names, numbers or text stored | Privacy; the ledger alone reveals nobody |
| 5 | "Today" = internet-verified time in the shop's time zone; clock off by > 15 min blocks sending | A wrong PC clock cannot send on the wrong day |
| 6 | Nothing is sent until `shop_name` is set and the start date has passed; opt-outs are checked in code | No flood on day one; PDPA |
| 7 | Messages are filled by regex, never `str.format`; an empty field or a typo like `{nmae}` stops that message | No half-empty or broken texts |
| 8 | One worker thread owns the browser and the database; a second copy of the app refuses to start | No races |
| 9 | Bad row = skipped and listed; bad structure or setting = app stops with a plain message | Staff typing must never cause a wrong send |
| 10 | The chat box must hold exactly the message text before Enter is pressed (letters and digits compared) | An old draft is never sent |
| 11 | One name on several numbers is one customer: messages go to the latest number, unless birth dates differ | Owner's decision, 22 Dec 2026 |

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
| 3 problems in a row | Stops all sending, with a red banner, until staff turn the app OFF and ON (or it restarts), so a changed WhatsApp page cannot use up every customer's 3 attempts. Failures on landlines do not count |
| Another customer file is chosen (e.g. test file, then the real one) | First-day approval is asked again |
| Closing time or midnight during a round, or the PC slept in it | Stops before the next message; the rest wait |
| WhatsApp's message box vanishes after sending | **CHECK THE CHAT**; never resent by itself |
| Hidden sheet in the customer file | Skipped and listed; a STOP on it still counts |
| Browser call stuck | Watchdog turns the banner red: "close the app and open it again" |
| More than 30 due in a day | The rest go out the next day, still inside the late allowance |
| Phone, name or DOC corrected after a send | Not sent again: a sent message whose row is gone from the file, matching on two of the three, is held and listed on Data check. Two details corrected at once are not recognised |
| Promotion to `latest N` customers | The group is fixed on the send date; shares the daily limit, after follow-ups |
| `state.db` lost | The app refuses to start and names the newest daily copy to restore (7 kept) |

## 5. Security and privacy

- The WhatsApp session is the Edge profile `%LOCALAPPDATA%\FollowUpDesk\wa-profile`: whoever copies it has the shop's WhatsApp.
  Protect the PC with a password; never sync that folder (or `backup\`) to OneDrive or a cloud backup.
- The ledger holds pseudonymous ids, rule ids, dates and status only. Rows older than 730 days are deleted.
- Logs hold a masked number (`6012****789`), never message text. Error details in `technical.log` have long numbers and
  web-address details removed; a name inside an error could still appear, so keep that file private. `--check` output and Activity exports contain names: keep them private.
- Exported Activity lists neutralise cells starting with `= + - @` so a name cannot run as an Excel formula.
- PDPA (Malaysia): the shop is the data user, the developer a processor. Keep a short data-processing clause in the contract.
  Store only what the messages need (no prescriptions or health results).
- The optional details file holds IC numbers (national ID). It is read into memory like the shop's file, with no copy on disk; the IC gives the
  birth date and sex in memory only and is never written to `state.db`, logs or Data check.
- Dependencies: four pinned packages (`xlrd` only reads the POS system's old .xls export, which `openpyxl` cannot). Before a release, run `pip-audit` (see `docs/SYSTEM_REVIEW.md` for hash pinning).

## 6. Out of scope (by decision)

Writing back to the shop file; reading or answering replies; other languages;
paid Cloud API (upgrade path only); `.exe` bundling; web server; Windows service; Task Scheduler restart (declined); evasion features.
