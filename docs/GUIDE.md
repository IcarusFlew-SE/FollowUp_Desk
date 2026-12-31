# FollowUp Desk: Client Guide

How to set up, use and look after the shop's automatic WhatsApp follow-ups.

Current as of 31 December 2026. For the developer: `docs/MAINTAINER.md`.

---

## Start here

Find yourself in the left column, then read the parts on the right.

| If you are... | Read |
|---|---|
| The shop owner | [1](#1-what-followup-desk-does), [2](#2-must-knows-before-you-go-live), then [6](#6-the-window-explained) to [12](#12-looking-after-it) |
| Staff using it every day | [6](#6-the-window-explained), [7](#7-everyday-tasks) and [10](#10-troubleshooting) |
| Installing it on the shop PC | [3](#3-what-you-need), [4](#4-setting-it-up-on-the-shop-pc) and the [go-live checklist](#13-go-live-checklist) |
| Trying it on your own computer | [5](#5-trying-it-on-your-own-computer) |
| Maintaining the app | `docs/MAINTAINER.md` |

---

## Contents

1. [What FollowUp Desk does](#1-what-followup-desk-does)
2. [Must-knows before you go live](#2-must-knows-before-you-go-live)
3. [What you need](#3-what-you-need)
4. [Setting it up on the shop PC](#4-setting-it-up-on-the-shop-pc)
5. [Trying it on your own computer](#5-trying-it-on-your-own-computer)
6. [The window, explained](#6-the-window-explained)
7. [Everyday tasks](#7-everyday-tasks)
    - [Task 1. The morning look](#task-1-the-morning-look)
    - [Task 2. Add customers](#task-2-add-customers)
    - [Task 3. Move a follow-up date](#task-3-move-a-follow-up-date)
    - [Task 4. Fix a row listed on Data check](#task-4-fix-a-row-listed-on-data-check)
    - [Task 5. Answer a CHECK THE CHAT line](#task-5-answer-a-check-the-chat-line)
    - [Task 6. A customer replies STOP](#task-6-a-customer-replies-stop)
    - [Task 7. Send late (missed) messages](#task-7-send-late-missed-messages)
    - [Task 8. Reconnect WhatsApp](#task-8-reconnect-whatsapp)
    - [Task 9. Pause sending](#task-9-pause-sending)
8. [Writing your messages](#8-writing-your-messages)
9. [Changing settings](#9-changing-settings)
10. [Troubleshooting](#10-troubleshooting)
11. [What happens when things go wrong](#11-what-happens-when-things-go-wrong)
12. [Looking after it](#12-looking-after-it)
13. [Go-live checklist](#13-go-live-checklist)
14. [Glossary](#glossary)

---

## 1. What FollowUp Desk does

FollowUp Desk sends each customer **one pre-typed WhatsApp message on their follow-up date**.

- It sends from the shop's own WhatsApp account.
- Nobody needs to click Send.
- After that one message, the conversation is yours. The app never reads or answers replies.

### Where it gets its information

The app reads your customer file, **FOLLOW UP.xlsx**, exactly as your staff keep it today.

Each row with a DOC (Date of Collection) is one collection. **18 or over on the day a message is due = adult. Under 18 = child.** The age comes from the customer's birth date (IC NO column or POS file, see Birthdays below). With no birth date, ITEM TYPE decides: a row containing **KID** is a child's, every other row is an adult's. To correct one row, type ADULT or KID in a CUSTOMER TYPE column; that always wins. A child who turns 18 gets no more check-ups; the adult messages take over. Children have no 14-day message: their first is after about 6 months.

| Who | Message | When it is sent |
|---|---|---|
| Adult | 1st follow-up | On the date in the **1ST FOLLOW UP** column. Normally DOC + 14 days. |
| Adult | 2nd follow-up | On the date in the **2ND FOLLOW UP** column. Normally DOC + 270 days, about 9 months. |
| Child (sent to the parent) | Six check-ups | One every 6 months for 3 years, on the dates in **KID FOLLOW UP 1** to **6** (DOC + 180, 360, 540, 720, 900 and 1,080 days). Rules K1 to K6. |
| Anyone (a child's goes to the parent) | Birthday wishes (optional) | Once a year during the birthday month: born in March = sent on some day in March, spread over the month, after the day's follow-ups. Not sent by the end of the month: Missed tab. Works when FOLLOW UP.xlsx has an IC NO column or a customer details (POS) file is linked (in the app or in `details_file`). One rule, B1, for adults and children, message `birthday`. |

**Birthdays.** The birthday is worked out from the customer's **Malaysian IC number** (MyKad, e.g. 901014-14-5678: the first six digits are the birth date, 14 Oct 1990; the last digit is odd for a man, even for a woman). The simplest way: add a column headed **IC NO** (or NRIC, MYKAD, DOB, DATE OF BIRTH) to FOLLOW UP.xlsx and type the IC number on the customer's row; nothing else to set. An old IC, a passport number or a typo gives no birthday. The app can also read a second file, for example the customer list exported from your sales system, with an **IC number** or a **date of birth** for each customer. There are **two ways to link it**: (1) in the app, **More > Link the customer details (POS) file...** and pick it (it can be anywhere on the PC; **More > Unlink** stops using it), or (2) type its file name in `details_file` (Settings) if it is in the same folder as FOLLOW UP.xlsx, or its full path (e.g. `D:\POS\customers.xlsx`) if it is elsewhere. When both are set, the setting wins. When you pick a customer file and the app creates a new settings file, it also asks for this file. The file can be the **.xls** that the sales system exports (e.g. DB01.XLS) or an .xlsx; there is no need to open or re-save it. Always export to the **same folder and the same file name**, and the app picks up the new version by itself. If the file is missing, in use, half exported or on a drive that is not connected, birthday messages **and follow-ups** pause, because the app cannot tell who is under 18 (the window and Data check say why). They go on by themselves when the file is back; what waited longer than its `grace_days` is on the Missed tab. Rows with ADULT or KID in CUSTOMER TYPE, or an IC number in FOLLOW UP.xlsx, do not wait. To go on without the file, unlink it. A .csv export: open it in Excel and Save As .xlsx. The app only reads it, never changes it, and keeps nothing from it except the birth date and Mr./Ms. while it runs; other columns (race, religion, company and so on) are never used. A new settings file already names the POS export's headings: `ENAME` (name), `HANDPHONE, CONTACT` (both numbers are used), `NIDENTITY` (IC number), `DOB`, `GENDER` (Mr./Ms. when there is no IC number) and `ACTIVE` (rows marked N, No, 0, False or Inactive are used for the age only, not for birthdays). Other common headings (for example NAME, CUSTOMER NAME, MOBILE, NRIC, DATE OF BIRTH) are found automatically. A customer is matched only when the **same phone number and the same name** are in both files (spaces, case and punctuation ignored); Data check counts how many customers were matched and how many have their number in the details file under a different name. If two columns could be the name, IC number or date of birth, birthdays and follow-ups stay off until you type the one to use in the matching `details_col_` setting. A date of birth typed as text, such as 03/04/1990, is read day-first or month-first from the other dates in its column; if the column does not show which way it is written, that date is not used (the IC number is used instead, if there is one). Typing dates as Excel dates avoids this. Dates such as 14-Oct-90 are read too; a two-digit year that would be in the future means 19xx (27 is 1927 while it is 2026).
- Each customer is matched by **CONTACT NO** and the **same NAME** (spaces, capitals and punctuation do not matter: `Tan, Mei-Ling` = `TAN MEI LING`). A name one letter different is NOT matched, because a mother and daughter on one phone can be one letter apart; correct the spelling to get the birthday message. A name alone is never enough.
- The birth date comes from the date of birth column, or else from the first 6 digits of the IC number (YYMMDD). An old IC or a passport number has no birth date.
- One wish a year per person, even if they are on many rows, their name is spelled two ways, or they used two numbers (then the number on their latest collection gets it).
- Nothing is sent, and **Data check** says why, when the date of birth and the IC number disagree, when one number has two different birth dates for the same name, or when the file cannot be read. In the first two cases ITEM TYPE decides adult or child.
- A customer stopped on the Opt-out sheet or with STOP in a STATUS cell on any of their rows gets no birthday message.

**Look-alike customers.** Data check lists (1) the same name on several numbers: treated as one customer, and every message goes to the number of the **latest collection** (if they are two different people, make the names different, e.g. add a second name; people with different birth dates are kept apart automatically), (2) the same number and DOC with names that differ only slightly (treated as one person, unless their birth dates differ) and (3) the same person in the details file with two numbers or two birth dates. Sort FOLLOW UP.xlsx by NAME, then by CONTACT NO, to see them side by side.

**Mr. and Ms.** The app reads the **GENDER** column (M or F). Wherever a message says `{name}`, an adult with M is greeted as "Mr." and one with F as "Ms." followed by the **first word** of the name (TAN AH KOW becomes "Mr. TAN"; an initial such as "A. RAHMAN", or a part name such as MOHD, NUR or SITI, keeps the full name). A blank gender, a name that already starts with a title (MRS, DR and so on), or a child gives the full name with no title. To turn this off, set `title_names` to **No** in Settings.

**Gender from the IC.** An adult with a blank GENDER gets Mr. or Ms. from the last digit of their IC number in the details file (odd = Mr., even = Ms.). A GENDER you typed is never changed, and children are not affected.

### Which date is used

- If the follow-up cell holds a sensible date, the message goes on that date.
- So staff can move a follow-up just by typing a different date.
- If the cell is empty, or does not hold a usable date, the app counts 14, 270 (or 180 to 1,080 for a child) days from DOC instead.
- When that happens, the app notes it on the **Data check** tab.

> **Note.** A "sensible date" is not too soon after the DOC (at least 7 days for the 1st follow-up, 90 days for the 2nd, a third of the wait for a child's check-up), and no more than 180 days later than the normal date (DOC + 14, + 270, or the child's check-up day). Any other date is treated as a typo, listed on Data check, and the normal date is used.

### What it promises

- Each message goes out **once per customer per collection**. Never twice.
- This holds even if the PC restarts or someone edits the file.
- A customer who collects again later gets new follow-ups for the new collection.

### What it does not do

- It does not reply to customers or read their messages.
- It does not book appointments, send reminders or chase anyone.
- It never changes, saves or rearranges your customer file.

Anything after the first message is handled by your staff, as today.

### How it works, in one picture

```
 Staff type customers       FollowUp Desk reads a copy        WhatsApp Web, on the        The customer gets
 in FOLLOW UP.xlsx    --->  every 5 minutes and works   --->  shop PC, sends it from ---> one message per
 (as today)                 out who is due today              the shop's account          follow-up date
```

Three things to remember:

1. **Your customer file is only read.** Your messages and settings live in a second file, **FollowUp Settings.xlsx**. The app creates it next to your customer file.
2. **WhatsApp Web does the sending.** It runs in Microsoft Edge on the shop PC. You log it in once by scanning a QR code. WhatsApp Business accounts work the same way.
3. **The app remembers what it has sent.** It records each message before sending it. That is how it avoids double messages.

[Back to contents](#contents)

---

## 2. Must-knows before you go live

Please read all seven points. Each one affects how you use the shop's WhatsApp.

**1. The sending method is free, but unofficial.**

- WhatsApp's rules do not allow automatic messages through WhatsApp Web.
- So WhatsApp **can restrict or ban the number**.
- If WhatsApp changes its web page, sending can stop until the app is updated.
- The app keeps volume low to reduce the risk: at most 30 messages a day, with pauses. The risk cannot be removed completely.
- The official alternative is WhatsApp's paid Business API. The app can move to it later without changing how you use it.
- Please accept this risk in writing before going live.

**2. Use a separate WhatsApp number if you can.** Then a restriction never cuts you off from your customers.

**3. The shop PC must be on, logged in and online during shop hours.** While the app is ON, it stops the PC from going to sleep when nobody uses it (the screen may still turn off). Do not close a laptop's lid, do not choose Sleep, and keep a laptop plugged in. You can shut the PC down as usual: the app closes by itself and is ON again when the PC starts. If it is off for a while, late messages still go out by themselves for a time:

- up to 10 days late for the 1st follow-up;
- up to 14 days late for the 2nd follow-up.

**4. Your customer file is never changed.** Keep entering customers exactly as you do now.

**5. Respect consent and privacy (PDPA).**

- Only message customers who agreed in the shop to be contacted.
- The starter messages end with "Reply STOP if you would rather not receive these messages". The app does not add this line to your own wording, so keep it in your messages if you want customers to have an easy way to stop.
- When someone replies STOP, add their number to the Opt-out list the same day. See [Task 6](#task-6-a-customer-replies-stop).

**6. Replies are yours.** Customers reply in the normal WhatsApp chat on the shop phone.

**7. The WhatsApp linked to the PC is the one that sends.** If you link your personal WhatsApp while testing, messages go out from your personal number.

[Back to contents](#contents)

---

## 3. What you need

| Item | Details |
|---|---|
| A Windows PC | Windows 10 or 11, protected by a password. At the shop, it must stay on during shop hours. |
| Microsoft Edge | Already on every Windows 10 and 11 PC. Setup checks for it. |
| Python | Version 3.11 or newer. Free from python.org. Versions 3.11 and 3.14 were tested. |
| Internet | Any normal connection. The app also uses it to check the PC clock. |
| A phone | The shop phone with WhatsApp or WhatsApp Business. You scan the QR code with it once. |
| Your customer file | `FOLLOW UP.xlsx`, kept in one fixed folder. |
| The app folder | `followup-desk`, supplied by the developer. |

You do not need a server, a subscription or any extra account.

### What is in the app folder

| File | What it does |
|---|---|
| `install.bat` | Sets the app up. Run it once. You can run it again to repair the setup. |
| `Try Demo.bat` | Opens the app with made-up customers. **It never sends anything.** |
| `Start FollowUp Desk.bat` | Opens the real app. The desktop shortcut "FollowUp Desk" does the same. |
| `Remove FollowUp Desk.bat` | Removes the shortcuts. It asks before deleting anything else. |
| `docs\GUIDE.md` | This guide. |

[Back to contents](#contents)

---

## 4. Setting it up on the shop PC

Setup takes about one hour and is done once. The shop owner needs to be there for the WhatsApp step.

> **Note.** Nothing is sent to a real customer until step 16.

### A. Install the app (about 15 minutes)

1. Unzip the app you got from the developer to a permanent place, for example `C:\FollowUpDesk`. It holds one folder, `followup-desk`.
    - Do not use the Desktop, or any folder that syncs to OneDrive.
    - **Updating later:** close the app, unzip the new version over the old one, then run `install.bat` again. The send history and the WhatsApp login are kept.
2. Install **Python** from <https://www.python.org/downloads/>.
    - On the first screen, tick **Add python.exe to PATH**.
    - Then click **Install Now**.
3. Open the `followup-desk` folder and double-click **`install.bat`**.
    - A black window works through five steps. Each one should end with "OK":

    ```
    [1 of 5] Checking Python...            Found Python 3.14.2. OK.
    [2 of 5] Checking Microsoft Edge...    Found. OK.
    [3 of 5] Preparing the app's private Python folder (venv)...   OK.
    [4 of 5] Downloading the app's components...   OK.
    [5 of 5] Creating shortcuts...         Desktop shortcut "FollowUp Desk" created.
    ```

    - If a step says **PROBLEM**, read the **FIX** line under it. Do what it says, then run `install.bat` again.
4. The window asks **"Start with Windows? [Y/N]"**.
    - On the shop PC, press **Y**. The app will then open by itself every time the PC starts.
    - When it says "Setup finished", press any key to close the window.
5. Double-click **`Try Demo.bat`**.
    - A window opens with made-up customers.
    - Click **Turn ON** and watch messages appear on the **Activity** tab.
    - Nothing is sent to anyone. Close the demo when you have seen it.

### B. Link the shop's WhatsApp (about 5 minutes)

6. Double-click the **FollowUp Desk** shortcut on the desktop.
    - It asks "Do you already have a customer file?". Click **Cancel** for now.
    - The banner at the top says "Choose your customer file to begin."
7. Click **Connect WhatsApp**.
    - An Edge window opens WhatsApp Web, showing a QR code.
    - **Leave that Edge window open.** Closing it stops the connection.
8. On the shop phone, open WhatsApp and scan the code:
    - **Android:** tap **⋮**, then **Linked devices**, then **Link a device**.
    - **iPhone:** tap **Settings**, then **Linked devices**, then **Link a device**.
    - The bottom of the app window then says "WhatsApp is connected."
    - The PC stays logged in from now on.

### C. Send a test message to yourself (about 15 minutes)

9. Make a test file in a **new, empty folder**, for example `C:\FollowUpDesk-test\Test.xlsx`.
    - Row 1 holds the headings. Row 2 holds one test customer: you.

    | DOC | NAME | CONTACT NO | GENDER | OR NO | ITEM TYPE | 1ST FOLLOW UP | 2ND FOLLOW UP |
    |---|---|---|---|---|---|---|---|
    | a recent date | your name | your mobile | M | 1 | SV | today's date | a later date |

    - Typing today's date in **1ST FOLLOW UP** makes the 1st follow-up due today.
    - The file must be in a folder of its own. The app keeps one settings file per folder.
10. In the app, click **More > Choose a different customer file**. Answer **Yes**, and pick `Test.xlsx`.
    - A message says the file will only be read.
    - It also says a settings file was created next to it.
11. Click **Open Messages & Settings**.
    - Go to the **Settings** sheet.
    - Type the shop name in the yellow cell next to **Shop name**.
    - Save, and close Excel.
12. Click **Check the files now (F5)**.
    - The **Due now** tab shows one line: your name and the 1st follow-up.
13. Click **Turn ON**. Do this between 09:00 and 22:00, the sending hours.
    - On the **Due now** tab, click **Approve today's messages** and confirm. Until you do, nothing is sent.
    - Within about a minute, your phone receives the message.
    - The **Activity** tab shows **Sent**.
    - Check the wording on your phone, then click **Turn OFF**.

### D. Connect the real customer file (about 15 minutes)

14. If the developer gave you a prepared **FollowUp Settings.xlsx**, first copy it into the same folder as **FOLLOW UP.xlsx**. Then click **More > Choose a different customer file**, answer **Yes**, and pick the real **FOLLOW UP.xlsx**.
    - Without a prepared settings file, a new one is created beside it.
    - The customer file itself is not touched.
15. Click **Open Messages & Settings** and set three things on the **Settings** sheet:
    - **Shop name**: the name your customers know you by.
    - **Owner's WhatsApp number**: gets a short summary every evening. No summary one evening means the app or the PC was not running, so this is the owner's alarm.
    - **Go-live date**: today's date. Follow-ups that fell due before this date are never sent. This stops a flood of old messages on day one.

    Then read the messages on the **Messages** sheet. Change the wording if you wish (see [section 8](#8-writing-your-messages)). Save, and close Excel.
16. Click **Check the files now (F5)**, then:
    - Open the **Data check** tab. Fix any listed rows in FOLLOW UP.xlsx, or accept that those rows get no message.
    - Open the **Due now** tab. These customers will get a message today.
    - When you are happy, click **Turn ON**, then **Approve today's messages**. The app asks for this again for each customer file you choose, so your test in step 13 does not approve the real list.

### E. Check that it runs by itself

17. Restart the PC.
    - The app should open by itself, already **ON**.
    - WhatsApp Web should open without asking for a new scan.
18. On the first day, keep an eye on the **Activity** tab and the shop phone.

From then on, nobody needs to click anything.

### What is automatic, and what is not

**Automatic after setup:**
- The app starts with Windows.
- It stays ON after restarts and power cuts.
- It opens WhatsApp Web by itself.
- It sends each message on the right date.

**Still done by a person:**
- Clicking Turn ON the first time.
- Scanning the QR code again, if WhatsApp ever logs the PC out.
- Answering customers' replies.
- The occasional CHECK THE CHAT line. See [Task 5](#task-5-answer-a-check-the-chat-line).

[Back to contents](#contents)

---

## 5. Trying it on your own computer

You can try FollowUp Desk on any Windows computer before installing it at the shop.

> **Warning.** Never test with the real customer list while a WhatsApp account is linked.
> If the shop name is filled in and the app is ON, it **will message real customers**.
> It sends from whichever WhatsApp is linked, which could be your personal number.
> Always test with a file that holds only your own number.

### Steps

1. **Install.** Follow [section 4](#4-setting-it-up-on-the-shop-pc), steps 2 to 4.
    - At **"Start with Windows? [Y/N]"**, press **N**. The app will then not open every time your computer starts.
2. **Try the demo.** Double-click **`Try Demo.bat`** and click **Turn ON**.
    - Look at each tab, and click **Open log**.
    - The demo never sends anything. It also never touches your real settings.
3. **Link WhatsApp.** This is optional. Follow section 4, steps 6 to 8.
    - Use a number you are happy to send test messages from.
4. **Send yourself one real message.** Follow section 4, steps 9 to 13.
5. **Check the result.** Look at the **Activity** tab, your phone, and **Open log**. See [section 10](#10-troubleshooting) if something is unclear.

### When you have finished

Double-click **`Remove FollowUp Desk.bat`** and answer its two questions:

1. "Remove the shortcuts now?" Press **Y**.
2. "To delete the app's memory and WhatsApp login, type DELETE."
    - Type **DELETE** only on a test computer.
    - **On the shop PC, just press Enter.** Otherwise the app would forget which customers already got a message.

Then:
- On your phone, open WhatsApp, go to **Linked devices**, tap this computer and choose **Log out**.
- Delete the `followup-desk` folder and your test folder, if you no longer need them.

### Good to know when testing

- **Keep each customer file in its own folder.** The app makes one `FollowUp Settings.xlsx` per folder. Two customer files in the same folder share one settings file.
- **If you already pointed the app at a copy of the real list:** leave the app **OFF**. Click **More > Choose a different customer file** and pick your test file instead. Then delete the `FollowUp Settings.xlsx` that was made next to the copy.
- **Settings files made before 14 November 2026** do not read typed follow-up dates. Delete the old settings file and pick the customer file again to get a new one. You will need to type the shop name again. Or ask the developer to update it (`docs/MAINTAINER.md`).

[Back to contents](#contents)

---

## 6. The window, explained

This section shows what each part of the window means.

```
+--------------------------------------------------------------------------------------------+
|  BANNER: a colour and one sentence saying what the app is doing (click it to go there)     |
+--------------------------------------------------------------------------------------------+
|  [Next: ...] Getting started: v Customer file  v Files read  x Owner's number ...          |
|  [Turn ON] [Connect WhatsApp] [Open Customer Info File] [Open Messages & Settings]         |
|            [Check the files now (F5)]                                          [More v]    |
|  Find: [__________] [Clear]                                                                |
|  Tabs:   Due now  |  Coming up  |  Missed  |  Activity  |  Data check                      |
|  Footer: sending hours, messages sent today, and the latest notice                         |
+--------------------------------------------------------------------------------------------+
```
The **Getting started** line is shown only until everything needed is done. Its button always does the next step.

### The banner

The banner is the coloured strip at the top. Read it first. Click it to open the tab that needs you.

| Colour | What it means | Example |
|---|---|---|
| Green | ON and working. | "ON. Last check 14:05. Next check in about 4 min." |
| Orange | ON, but waiting. Most waits clear by themselves. | "ON, but waiting: Outside sending hours (09:00 to 22:00)." |
| Grey | OFF. Nothing will be sent. | "OFF. Nothing will be sent." |
| Red | A problem that needs you. | "FollowUp Settings.xlsx: Setting 'shop_name' is empty" |

### The buttons

| Button | What it does |
|---|---|
| **Turn ON / Turn OFF** | The main switch (first button, green or red). When OFF, nothing is sent. The app remembers your choice after a restart. |
| **Connect WhatsApp** | Opens WhatsApp Web so you can scan the QR code. Needed the first time, or if WhatsApp logs the PC out. |
| **Open Customer Info File** | Opens FOLLOW UP.xlsx in Excel. |
| **Open Messages & Settings** | Opens FollowUp Settings.xlsx in Excel. |
| **Check the files now (F5)** | Reads both files again straight away, instead of waiting up to 5 minutes. |
| **More > Choose a different customer file** | Chooses which customer file the app reads. |
| **More > Link / Unlink the customer details (POS) file** | Chooses the customer list exported from your sales system, used for birthdays and to tell adults from children. |
| **More > Save the Activity list to Excel** | Saves what is on the Activity tab as an Excel file (for example as a monthly record). It holds customer names: keep it private. |
| **More > Open log** | Opens the app's diary of what it did. See [section 10](#reading-the-log). |

### The tabs

| Tab | What it shows | What you do |
|---|---|---|
| **Due now** | Messages going out today, with the exact text each customer will get. | Nothing. They send by themselves. **First day only:** read them, then click **Approve today's messages**. |
| **Coming up** | What becomes due in the next 14 days. | Nothing. |
| **Missed** | Messages that were due, but are now too late. For example, the PC was off for two weeks. | Optional. See [Task 7](#task-7-send-late-missed-messages). |
| **Activity** | Every message sent, with its result: **Sent**, **Failed** or **CHECK THE CHAT**. | Only act on CHECK THE CHAT. See [Task 5](#task-5-answer-a-check-the-chat-line). |
| **Data check** | Rows the app cannot use, and phone numbers that look wrong. | Correct the row when convenient. See [Task 4](#task-4-fix-a-row-listed-on-data-check). |

**Handy keys and clicks:** double-click a line (or press Enter) to read it in full; in that window, **Send me a test** asks once (showing the number, partly hidden) and sends the message to the shop's own number. Click a column heading to sort by it. Ctrl+F finds, Ctrl+1 to 5 switch tabs, F5 checks the files now.

### Closing the window

Closing the window stops all automatic messages until the app is opened again. The app asks you to confirm first.

Leave the window open, and minimise it instead.

Shutting down or restarting Windows needs no extra click: the app closes by itself, without a question, and is ON again after the next start. If a message was being sent at that moment, it shows as CHECK THE CHAT.

[Back to contents](#contents)

---

## 7. Everyday tasks

Each task below is a short set of steps.

### Task 1. The morning look

This takes about 10 seconds.

1. Look at the banner.
    - **Green:** nothing to do.
    - **Orange:** read the sentence. Most waits clear by themselves.
    - **Red**, or **Grey** when it should be on: see [section 10](#10-troubleshooting).
2. If the footer at the bottom mentions something new, look at the **Activity** tab.

### Task 2. Add customers

1. Type the new row in FOLLOW UP.xlsx, exactly as you do today. Save.
2. For an overseas number, type **+** and the country code first. For example: `+65 9123 4567` (Singapore) or `+86 138 1234 5678` (China).
   If you forget the **+**, the app reads a number it recognises (for example an 11-digit China mobile) and asks you on **Data check** to confirm it. A number whose country is unclear is **not messaged** until you type `0` (Malaysia) or `+` and the country code.
3. For a child's collection, put **KID** in ITEM TYPE. The message is then addressed to the parent.

That is all. The app picks up the new row within 5 minutes.

> **Note.** Sorting, filtering and inserting rows are all safe. So is typing the same order on several rows.
> Please do not rename these headings: **DOC**, **NAME**, **CONTACT NO**, **1ST FOLLOW UP** and **2ND FOLLOW UP**.

### Task 3. Move a follow-up date

1. Find the customer's row in FOLLOW UP.xlsx.
2. Type the new date in **1ST FOLLOW UP** or **2ND FOLLOW UP**. Save.

The message now goes on the new date.

If the message was already sent, changing the date does not send it again.

### Task 4. Fix a row listed on Data check

1. Open the **Data check** tab.
    - The first line is a summary. For example: "1,200 customer rows read: 5 must be fixed, 8 to check."
    - Below it, the most important lines come first.
    - Three or more rows with the same problem share one line, such as "7 lines: row 12 (TAN), row 40 (LEE)...". Double-click it to see every row.
2. Read the line. It says what to do, which file to fix it in, where, and what the problem is. For example:
    - **Must fix** · Customer file · row 1926 (TAN) · CONTACT NO is missing or not a valid phone number.
3. Click **Open Customer Info File**. Go to that row, correct it, and save.
4. Click **Check the files now (F5)**. The line disappears from Data check.

What the levels mean:

| Level | Meaning |
|---|---|
| Must fix | This row gets **no** message until it is corrected. This level is also used for a message that failed 3 times. |
| Please check | The row is used, but something looks wrong. For example, a phone number with a digit too many. |
| Notes | Just for your information, folded into one line at the bottom (double-click it to read). For example, the same customer on several rows (they are messaged once). |

> **Tip.** Sometimes the app can tell what was probably meant. It then suggests it, for example:
> "The rows around it are from Aug 2024: did you mean 04 Aug 2024?"
> The app only suggests. It never changes your file.

### Task 5. Answer a CHECK THE CHAT line

CHECK THE CHAT means the app is not sure a message went out. For example, the power failed while it was sending, or WhatsApp still showed a clock instead of a tick because the internet dropped. A message with a clock can still go out later: wait until the clock is gone before you answer.

The app never resends these by itself, so a customer never gets the same message twice.

1. On the **Activity** tab, note the customer's name on the CHECK THE CHAT line.
2. On the shop phone, open that customer's chat.
3. In the app, click the line. Then click one of these:
    - **It WAS sent**, if you can see the message in the chat.
    - **It was NOT sent**, if you cannot. The app then sends it at the next check.

### Task 6. A customer replies STOP

1. Click **Open Messages & Settings**. Go to the **Opt-out** sheet.
2. Type their phone number on the next empty line, under `phone`. Save, and close Excel.

Within 5 minutes, every row with that number stops getting messages.

Keep the sheet's name (**Opt-out**) and its heading `phone`. If the app cannot find them, it messages nobody and says so on the Data check tab.

If your customer file has a `STATUS` column, you can also type `Stop` there. It stops all of that customer's rows, everyone on the same number, and the same name on any other number (Data check lists those). Blank, `Active` or `OK` means messages may go out; any other word also stops them, and Data check asks you to confirm.

You can reply to the customer as you wish.

### Task 7. Send late (missed) messages

1. Open the **Missed** tab. Decide whether each late message is still worth sending.
2. Click **Send these now...** and confirm.
    - Up to 5 messages go out, with pauses between them.
3. When they appear on the **Activity** tab, click again for the next 5, if needed.

Missed messages you leave alone disappear from the list after 30 days.

### Task 8. Reconnect WhatsApp

Do this when the banner says "WhatsApp is not connected".

1. Click **Connect WhatsApp**. An Edge window opens with a QR code. Leave it open.
2. On the shop phone, open WhatsApp, go to **Linked devices**, tap **Link a device**, and scan the code.
3. The footer says "WhatsApp is connected." Sending starts again at the next check.

### Task 9. Pause sending

For example, during a holiday or when the shop is closed.

1. Click **Turn OFF**. Nothing is sent while the app is off.
2. When you are back, click **Turn ON**.

Late messages still go out by themselves, up to 10 days late for the 1st follow-up and 14 days for the 2nd. Older ones wait on the **Missed** tab.

[Back to contents](#contents)

---

## 8. Writing your messages

You can write the messages in your own words and style. Each message goes out exactly as you type it, with the customer's details filled in.

### Where the messages are

The messages are on the **Messages** sheet of FollowUp Settings.xlsx.

- The first column says when each message is sent.
- The yellow **Text** column is what the customer receives. **This is what you edit.**

| When it is sent | Who reads it |
|---|---|
| Adults: 14 days after collection | The customer |
| Adults: about 9 months after collection | The customer |
| Kids (under 18): 1st check-up, 6 months after collection | The parent, or the teenager |
| Kids (under 18): check-ups 2 to 6, every 6 months | The parent, or the teenager |
| Everyone: during their birthday month | The customer (a child's goes to the number on file) |
| One-off notice | Only used by the Scheduled sheet |

### How to edit a message

1. Click **Open Messages & Settings**, and go to the **Messages** sheet.
2. Click the yellow **Text** cell of the message you want to change.
    - Edit it in the formula bar at the top of Excel. Long text is easier to read there.
3. Save, and close Excel.
4. In the app, click **Check the files now (F5)**.
5. Open the **Due now** tab. It shows the new text, exactly as each customer will receive it.
6. Open the **Data check** tab.
    - If you made a mistake in a word in curly brackets, it is listed here.
    - That message is switched off until you correct it. Nothing half-written is ever sent.

### Adding the customer's details

Words in curly brackets are replaced with each customer's own details.

| Type this | The customer sees |
|---|---|
| `{name}` | Their name, from the NAME column. For example: TAN AH KOW |
| `{shop_name}` | Your shop name, from the Settings sheet |
| `{title}` | Mr. or Ms. You rarely need it: adults with GENDER M or F already get "Mr./Ms." before `{name}` by themselves. Use `{title}` only to put it somewhere else |
| `{doc}` | The collection date. For example: 01 Nov 2026 |
| `{item_type}` | What they collected, from ITEM TYPE. For example: SV |
| `{or_no}` | The receipt number |
| `{1st_follow_up}` | Their 1st follow-up date. For example: 15 Nov 2026 |
| `{2nd_follow_up}` | Their 2nd follow-up date |

**You can use any column from your customer file.** Follow three steps:

1. Write the column heading in small letters.
2. Put an underscore `_` wherever there is a space.
3. Put curly brackets around it.

So `OR NO` becomes `{or_no}`.

**You can also add your own details.** Add a row under the last one on the **Settings** sheet. For example, type `Voucher code` in the first column and `ABC10` next to it. Then `{voucher_code}` works in every message.

> **Note.** Names appear exactly as staff typed them. Most names in the shop's file are in capital letters.
> So "Hi {name}" becomes "Hi Mr. TAN" for an adult with GENDER M: with a title only the first word of the name is used. With a blank gender it stays "Hi TAN AH KOW" (switch off with `title_names` = No).

### Making it look good

WhatsApp has its own simple formatting. Type these symbols and WhatsApp shows the style.

| To get | Type this |
|---|---|
| **Bold** | `*Thank you*` |
| *Italic* | `_eye check-up_` |
| ~~Crossed out~~ | `~old price~` |
| A new line | Press **Alt + Enter** inside the Excel cell |
| A blank line between paragraphs | Press **Alt + Enter** twice |
| A bullet point | Start the line with a dash and a space: `- ` |
| A numbered list | Start the lines with `1. `, `2. `, and so on |
| A quote | Start the line with `> ` |
| An emoji 👓 😊 | Press the **Windows key** and **.** (full stop) together in Excel |
| A link | Paste the full web address. WhatsApp makes it clickable. |

### An example

What you type in the `text` cell. Each new line is made with Alt + Enter.

```
Hi *{name}* 👓

Thank you for collecting your new eyewear from *{shop_name}* on {doc}.

If anything feels uncomfortable, we can adjust it for free:
- Reply to this message, or
- Visit us: https://maps.google.com/?q=Your+Shop

_Reply STOP if you would rather not receive these messages._
```

What the customer receives:

> Hi **Mr. TAN** 👓
>
> Thank you for collecting your new eyewear from **Your Shop** on 01 Nov 2026.
>
> If anything feels uncomfortable, we can adjust it for free:
> - Reply to this message, or
> - Visit us: https://maps.google.com/?q=Your+Shop
>
> *Reply STOP if you would rather not receive these messages.*

### Rules to keep

1. **Use curly brackets only for details.** "Save {10%}" is not allowed. Write "Save 10%" instead.
2. **Spell each detail exactly.** A typo such as `{nmae}` switches the message off. Data check tells you.
3. **Only use details that every row has.** If a customer's cell is empty, their message is held back. It is listed on Data check. NAME, DOC and the shop name are always safe.
4. **Keep the STOP line.** It is how customers opt out, as PDPA requires.
5. **Write both versions.** The child version is read by the parent. So write "{name}'s new glasses", not "your new glasses".

### Test before it goes to customers

The quick way: on **Due now** or **Coming up**, double-click a line and click **Send me a test**. The app shows the number it will use (for example `6012****000`) and asks first. It goes to the **Owner's WhatsApp number** on the Settings sheet, starts with "TEST", and is not counted as sent to the customer.

To test the whole route instead, after a big change:

1. Click **More > Choose a different customer file**, and pick your test file. See [section 4, step 9](#c-send-a-test-message-to-yourself-about-15-minutes).
2. Type today's date in its **1ST FOLLOW UP** cell, and save.
3. Click **Turn OFF**, then **Turn ON**.
4. Check how the message looks on your phone.
5. Pick the real customer file again.

### Tips for good follow-up messages

- **Keep it short.** Three or four short lines get read. Long paragraphs get skipped.
- **Make it personal.** Use the name. Mention what they collected, or when.
- **Give one clear next step.** For example: "Reply here to book a time."
- **Keep it a service message, not an advert.** Discounts and promotions count as marketing. Marketing needs the customer's separate agreement under PDPA. It also makes WhatsApp more likely to restrict the number.
- **Sending a promotion?** Send it to your latest customers, not to everyone. On the Scheduled sheet, type for example `latest 300` under `customer_ids`: it goes to the 300 customers with the newest collections up to the send date. With `audience` on Adult it takes the latest 300 adults. Set `grace_days` high enough: at 30 messages a day, 300 customers need at least 10 days, so 10 or more. Data check warns when it is too low. Follow-ups always go first.

### What messages cannot do

These need WhatsApp's paid Business API. They are not possible with the free method this app uses.

- Buttons, quick-reply choices or menus.
- Pictures, PDFs or other attachments, such as a voucher image.
- Branded message templates with a header image.

Each message is plain text, with the formatting above, links and emoji.

[Back to contents](#contents)

---

## 9. Changing settings

Everything you can change is in **FollowUp Settings.xlsx**, next to your customer file.

To change something:

1. Click **Open Messages & Settings**.
2. Make the change, then save and close Excel.
3. The app uses the change within 5 minutes. To use it straight away, click **Check the files now (F5)**.

### The sheets in the settings file

| Sheet | What it holds |
|---|---|
| **Settings** | Ten yellow cells: shop name, owner's number, go-live date, the four On/Off switches, sending hours, daily limit. |
| **Messages** | The wording of your messages. See [section 8](#8-writing-your-messages). |
| **Opt-out** | Phone numbers that must never get a message. |
| **Scheduled** | One-off notices on a set date. Not used for follow-ups. Leave Enabled on No unless the developer sets one up. |
| **Help** | One short page of instructions. |
| Rules and Advanced (hidden) | Timing and technical settings, for support. Right-click a sheet tab > **Unhide**. |

### Common changes

| I want to... | Do this |
|---|---|
| Change a message's wording | See [section 8](#8-writing-your-messages). |
| Stop the adults' 1st or 2nd follow-up | Settings sheet: **1st follow-up** or **2nd follow-up** to **Off**. |
| Stop the kids' check-ups | Settings sheet: **Kids' check-ups** to **Off**. |
| Stop birthday messages | Settings sheet: **Birthday messages** to **Off**. |
| Change the sending hours | Settings sheet: **Send from** and **Send until**. |
| Stop messaging someone | Opt-out sheet: add their phone number. |

### Please do not

- Rename or move either Excel file. If you must, click **More > Choose a different customer file** and pick it again.
- Rename the sheets.
- Delete rows on the Settings sheet or the hidden Rules sheet. Use the On/Off switches instead.
- Change the `id` or `series` columns on the Rules sheet.

### The Rules sheet (hidden, for support)

Each row is one message rule. These columns control timing:

| Column | What it means | Delivered value |
|---|---|---|
| `due_column` | The column in your customer file that holds the follow-up date. | 1ST FOLLOW UP, 2ND FOLLOW UP |
| `offset_days` | Days after DOC, used when the follow-up cell is empty. Below 0 switches a follow-up off (birthdays may use it). | 14 and 270 for adults, 180 to 1,080 for children |
| `grace_days` | How many days late a message may still go out by itself. | 10 and 14 |
| `enabled` | Yes to send this message, No to stop it. | Yes |

### All settings (for support)

The first ten are on the **Settings** sheet under plain names; the rest are on the hidden **Advanced** sheet. In a settings file made before 22 Dec 2026 they are all on the Settings sheet.

| Setting | Delivered value | What it means |
|---|---|---|
| `shop_name` | (you type it) | Your shop name, used as `{shop_name}`. **Nothing is sent while it is empty.** |
| `consent_basis` | collected in store | Records how customers agreed to be contacted (PDPA). |
| `timezone` | Asia/Kuala_Lumpur | The shop's time zone. Dates stay right even if the PC's time zone is wrong. |
| `send_start` | 09:00 | Messages are only sent from this time... |
| `send_end` | 22:00 | ...until this time. |
| `max_per_day` | 30 | The most messages in one day. The rest wait until tomorrow. |
| `batch_size` | 5 | The most messages in one check. |
| `gap_min_seconds` | 30 | The shortest pause between two messages. |
| `gap_max_seconds` | 90 | The longest pause between two messages. |
| `check_every_minutes` | 5 | How often the app looks for messages that are due. |
| `country_code` | 60 | Added to numbers that start with 0. 60 is Malaysia. |
| `missed_visible_days` | 30 | How long a missed message stays on the Missed tab. |
| `start_date` | your go-live date | Nothing due before this date is ever sent. |
| `shop_phone` | (blank) | Optional. The shop's own WhatsApp number. Use the owner's own WhatsApp number (the owner then notifies themselves). Used for **Send me a test** and for a **daily summary** (counts only, no names) in the last hour of sending; if it fails it is tried once more. The same summary is shown at the top of the **Activity** tab, even when this is blank. **If the summary does not arrive one evening, the app or the PC was not running: open FollowUp Desk.** |
| `approve_first_day` | Yes | Yes = until the first message has really gone out, each day's messages wait for **Approve today's messages** on Due now. Choosing another customer file asks again. No = send without asking. |
| `child_item_types` | KID | The word in ITEM TYPE that marks a child's collection when no birth date is known. Several words: separate them with commas. Data check lists every item type and marks the ones that count as a child. |
| `col_customer_type` | CUSTOMER TYPE | Optional. If you add a column with this heading to the customer file and type ADULT or KID in a row, that decides for the row, whatever the birth date or ITEM TYPE says. Leave the column out if you do not need it. |
| `future_days_allowed` | 60 | A DOC further ahead than this is treated as a typo. |
| `customer_sheet` | (blank) | Blank means read every sheet with the right headings, except hidden ones. Or type one sheet's name. Do not hide last year's sheet while its follow-ups are still to come. |
| `details_file` | (blank) | Optional. Your customer details (POS) file: its file name if it is in the same folder as FOLLOW UP.xlsx, or its full path. Blank = the file linked in the app (More > Link the customer details (POS) file), if any. This setting wins when both are set. |
| `details_col_name`, `details_col_phone`, `details_col_ic`, `details_col_dob`, `details_col_gender`, `details_col_active` | ENAME, HANDPHONE, CONTACT, NIDENTITY, DOB, GENDER, ACTIVE | The headings in the details file (the shop's POS export). Several phone headings may be separated by commas; every number is used. Common headings (e.g. NAME, MOBILE, NRIC, DATE OF BIRTH) are found when these are missing. Only one of the IC number and DOB is needed; gender and active are optional. Settings files made before 18 Dec 2026 show NAME, CONTACT NO, IC NO, DOB here: they still read the POS export. |

**Moving an older settings file to the new layout** (support): run `venv\Scripts\python.exe -m followup_desk.template --upgrade "FollowUp Settings.xlsx" "FollowUp Settings new.xlsx"`. It copies the shop's values, wording, timing, notices and opt-outs, and only reads the old file. Check the new file, close the app, keep the old file as a backup, then give the new one the name `FollowUp Settings.xlsx`.

**Settings files made before 13 Dec 2026** do not have the birthday rows. The upgrade above adds them. Or add them by hand (on a backup): a Messages row `birthday` (one wording that suits adults and children, e.g. "Happy birthday month, {name}! Warm wishes from all of us at {shop_name}."; files that already have a `birthday` row: check its wording) and one Rules row B1 (name "Birthday wishes, during the birthday month (everyone)", enabled Yes, audience All, when Birth month, date_column birthday, offset_days 0, grace_days 0, message birthday, series BDAY, due_column blank). Settings files made between 13 and 18 Dec 2026 have B1 (adults) and B2 (children) instead: they work too; to change to one rule, set B1's audience to All, `when` to Birth month, and switch B2 to No (keep the row: its history still counts). A new settings file made with **More > Choose a different customer file** has them already.

The settings starting with `col_` hold your customer file's headings: `col_date` is DOC, `col_name` is NAME, and so on. Change them only if a heading is ever renamed.

[Back to contents](#contents)

---

## 10. Troubleshooting

Start with the banner, or the latest notice in the footer. It always says what the app is waiting for.

### Messages you may see

**When opening the app**

| You see | What to do |
|---|---|
| "FollowUp Desk is not set up on this PC yet" | Run `install.bat`. See [section 4, step 3](#a-install-the-app-about-15-minutes). |
| "FollowUp Desk could not start" | Restart the PC and try again. If it still fails, contact support and send `technical.log`. |
| "FollowUp Desk is already running on this PC" | It is already open. Find it on the taskbar. |
| "The app seems stuck: a check has not finished for a long time" | WhatsApp Web or Edge stopped responding. Close FollowUp Desk and open it again. Nothing is sent twice: a message that was being sent shows as CHECK THE CHAT. |

**About your files**

| You see | What to do |
|---|---|
| "Choose your customer file to begin" | Click **Next: Choose file** and pick FOLLOW UP.xlsx. |
| "Setting 'shop_name' is empty" | Click **Open Messages & Settings**, type the shop name, and save. |
| "The messages and settings file ... was not found" | The settings file was moved, renamed or deleted. Put it back next to FOLLOW UP.xlsx. Or pick the customer file again to make a new one. |
| "The Rules sheet has a new rule ... but no longer has ..." | A rule was renamed. Nothing is sent, so nobody gets a message twice. Contact support. |
| "The data file cannot be read right now" | The file is open and locked. Close it in Excel. The app tries again within 5 minutes. |
| "The data file could not be opened. It may be half-saved or damaged" | Open the file in Excel and save it again. |

**About WhatsApp**

| You see | What to do |
|---|---|
| "WhatsApp is not connected" | Reconnect. See [Task 8](#task-8-reconnect-whatsapp). |
| "...the QR code was not scanned within 3 minutes, or the WhatsApp window was closed" | Click **Connect WhatsApp** again. Keep the Edge window open while you scan. |
| "...needs a component that is not on this PC yet" (Data check) | Close the app, run `install.bat` once with internet, then start the app again. Birthday messages and follow-ups wait for this. |
| "Microsoft Edge could not be opened for WhatsApp Web" | Restart the PC. If it still fails, run `install.bat` again. It checks Edge. |
| "Stopped after 3 problems in a row" | Sending is paused until you act. Check the shop phone and the Activity tab, then click Turn OFF and Turn ON. If it stops again, leave it OFF and contact support: after 3 tries the app gives up on a message. |

**About time and limits**

| You see | What to do |
|---|---|
| "Cannot verify the PC clock (no internet)" | Reconnect to the internet. Sending starts again by itself. |
| "The PC clock differs from internet time" | In Windows Settings, open **Time & language** and turn on **Set time automatically**. |
| "Outside sending hours" | Nothing. This is normal outside 09:00 to 22:00. |
| "Stopped because the sending hours ended" | Nothing. The rest go out when sending hours start again. |
| "This sheet is hidden, so its ... customer row(s) get no messages" (Data check) | Nothing, if it is an old copy. If its customers should get messages, right-click any sheet tab in Excel, choose **Unhide**, and save. |
| "'Send until' is there 2 times" (Data check) | The same setting is on two rows. Type the right value on the row the line names, and delete the other row. |
| "The app could not see WhatsApp's tick" (Activity, Detail column) | Look in the chat. If the message has a tick, all is well; if every message says this, tell support. |
| "Daily limit of 30 messages reached" | Nothing. The rest go out tomorrow. |

**Anything else**

| You see | What to do |
|---|---|
| "Something went wrong while ..." | The app carries on by itself. If it keeps happening, contact support and send `technical.log`. |

### A customer did not get a message

Check these, in order:

1. Is the app ON, with a green banner?
2. Is the customer's row on the **Data check** tab?
3. Is their number on the **Opt-out** sheet?
4. Was their follow-up due before your **Go-live date**?
5. What does the **Activity** tab say for their name? Or the log, for their receipt number?

### Reading the log

Click **Open log**. The log is a diary of what the app did, with the newest line at the bottom.

```
16 Nov 2026 08:58  Opening FollowUp Desk.
16 Nov 2026 08:58  FollowUp Desk started.
16 Nov 2026 08:58  Waiting: Outside sending hours (09:00 to 22:00). Waiting until they start.
16 Nov 2026 09:00  Ready again: sending is running normally.
16 Nov 2026 10:00  Sent: '2nd follow-up, 270 days after collection (adults)' to customer 1234 (6013****995).
16 Nov 2026 10:01  NOT sent: '1st follow-up, 14 days after collection (adults)' to customer 1301 (6011****567). The chat did not open (invalid number, or WhatsApp not ready)
```

| A line starting with | Means |
|---|---|
| Sent | The message went out. |
| NOT sent | It did not go out. The reason follows. The app tries again, up to 3 times in all. |
| CHECK THE CHAT | The app is not sure. See [Task 5](#task-5-answer-a-check-the-chat-line). |
| Waiting | Sending is paused, and why. This is written once, not every 5 minutes. |
| Ready again | The wait is over. |
| Something went wrong | An unexpected problem. The app carries on. If it keeps happening, contact support. |

Good to know:

- The log shows customers by **receipt number** (OR NO) and a hidden-digit phone number. It never holds names or message text.
- The Activity tab in the window does show names.
- Some lines end with "(technical details for support: technical.log)". That file sits next to the log and is for the developer. Send it if support asks.
- The logs are in `%LOCALAPPDATA%\FollowUpDesk\logs`. Paste that into the File Explorer address bar to open the folder.

[Back to contents](#contents)

---

## 11. What happens when things go wrong

The app follows one rule: **when in doubt, it does not send, and it tells you why.**

A late message can be sent later. A wrong or double message cannot be taken back.

Every case below was tested on a copy of the shop's real customer file.

### Everyday situations: nothing to do

| Situation | What the app does |
|---|---|
| A normal day | Sends each due message once, between 09:00 and 22:00, with pauses between messages. |
| More than 30 messages due in a day | Sends 30. The rest go out the next day, still on time. |
| Staff sort, filter or insert rows | Nothing changes. Nobody gets a second message. |
| The same order is typed on several rows | The customer gets one message. |
| A customer collects again | The new collection gets its own two follow-ups. |
| ITEM TYPE is corrected to KID after a message | No repeat message. |
| FOLLOW UP.xlsx is open in Excel, or half-saved | That check is skipped. The next one carries on. |
| The PC or app was off for a few days | Catches up by itself, within the late allowance. |
| Two copies of the app are opened | The second one refuses to start. |

### Situations that need a quick look

| Situation | What the app does | What you do |
|---|---|---|
| A missing or wrong phone number, or a mistyped date | Skips that row and lists it on Data check. Everyone else is unaffected. | Correct the row. See [Task 4](#task-4-fix-a-row-listed-on-data-check). |
| A mobile number with a digit too many or too few | Holds that row and lists it on Data check. | Check the number with the customer and correct it. |
| No internet, or the PC clock is wrong | Sends nothing. The banner says why. | Fix the internet or the clock. |
| WhatsApp is logged out | Sends nothing, and marks nothing as sent. | Reconnect. See [Task 8](#task-8-reconnect-whatsapp). |
| A landline number (03-, 04-, 082-...) | Lists a warning on Data check and still tries. WhatsApp will probably not reach it. | Type a mobile number if the customer has one. |
| A number is not on WhatsApp | Tries 3 times, then lists it on Data check. | Contact the customer another way. |
| 3 send problems in a row | Turns the banner red and stops sending until you act. The evening summary does not come either. | Check the phone, then Turn OFF and ON. |
| The PC was off for a long time | Puts late messages on the Missed tab. It never sends them unexpectedly. | Optional. See [Task 7](#task-7-send-late-missed-messages). |
| A power cut in the middle of sending | Marks that one message CHECK THE CHAT. It never resends it blindly. | See [Task 5](#task-5-answer-a-check-the-chat-line). |
| A customer's phone number is corrected after a message | Does not send the same message again, and lists it on Data check. The same goes for a corrected name or DOC. | If the customer never got it, for example because the old number was wrong, send it yourself in WhatsApp. Correct one detail at a time: if two change together, the app sees a new customer. |
| WhatsApp restricts the number, or changes its page | Sending pauses after 3 failures and the banner turns red. The other messages wait. | Turn OFF and contact support. |
| The app crashes | It opens again the next time Windows starts. | Restart the PC, or use the desktop shortcut. |

[Back to contents](#contents)

---

## 12. Looking after it

This takes about five minutes a week.

| How often | What to do |
|---|---|
| Every morning | Look at the banner. See [Task 1](#task-1-the-morning-look). |
| Every week | Back up three files (see below). |
| Every week | Look at the Data check tab, and correct any listed rows. |
| Every month | Let Windows install its updates, then restart the PC. |

### The weekly backup

Copy these three files to a USB drive or the shop's backup:

1. **FOLLOW UP.xlsx**
2. **FollowUp Settings.xlsx**
3. **state.db**, the app's memory of what it has sent. It is in `%LOCALAPPDATA%\FollowUpDesk`. Paste that into the File Explorer address bar to find it.

The app also keeps a daily copy of `state.db` by itself (made when it opens and at the first check of each day): the last 7 days, in `%LOCALAPPDATA%\FollowUpDesk\backup` (named `state-YYYY-MM-DD.db`). These copies stay on the same PC, so they do not replace the weekly copy to a USB drive.

**If `state.db` is lost or damaged:** close the app, copy the newest `state-YYYY-MM-DD.db` from the `backup` folder into `%LOCALAPPDATA%\FollowUpDesk`, and rename it to `state.db`. Messages sent after that copy was made are not in it and could go out twice, so **before opening the app**, set **Go-live date** on the Settings sheet to tomorrow's date. Anything that was due up to today is then not sent by the app; check WhatsApp and send what is missing by hand. If `state.db` is missing, the app refuses to start until this is done.

### Important

- **Never delete `state.db` on the shop PC.** Without it, the app forgets who already got which message. (`Remove FollowUp Desk.bat` deletes it only if you type DELETE.)
- **Keep the folder `%LOCALAPPDATA%\FollowUpDesk\wa-profile` private.** It is the PC's WhatsApp login. Never copy, email or sync it.
- **Protect the PC** with a Windows password. If possible, also turn on BitLocker drive encryption.

### Moving to a new PC

1. Install the app on the new PC, as in [section 4](#4-setting-it-up-on-the-shop-pc).
2. Copy across the two Excel files and `state.db`.
3. Pick the customer file again, and scan the QR code once.

Do not copy the `wa-profile` folder.

### Growth

- Today's file has about 1,600 rows. The app reads it in under a second.
- A copy grown to 50,000 rows was tested. A full check took about 5 seconds.
- The daily limit of 30 messages sets the pace, not the file size. On the shop's data, that is about 2 messages a day on average.

### Privacy

- `state.db` holds no names, phone numbers or message text. It only holds scrambled codes, dates and results.
- The customer details file (IC numbers) is only read. The app uses the IC for the birth date and Mr./Ms. while it runs and never saves the IC or the birth date anywhere.
- The log shows receipt numbers and partly hidden phone numbers only.

[Back to contents](#contents)

---

## 13. Go-live checklist


- [ ] The owner has read [section 2](#2-must-knows-before-you-go-live) and accepted the WhatsApp risk in writing.
- [ ] A separate WhatsApp number has been decided.
- [ ] `install.bat` has been run, with "Start with Windows" answered **Y**.
- [ ] The demo has been seen.
- [ ] WhatsApp is linked by QR code.
- [ ] A test message was received on our own number, and the wording is approved.
- [ ] The real FOLLOW UP.xlsx is connected.
- [ ] **Shop name**, **Owner's WhatsApp number** and **Go-live date** are set.
- [ ] The Data check tab has been reviewed.
- [ ] The app is TURNED ON, today's messages were approved, and the first day was watched.
- [ ] The PC was restarted once, and the app reopened by itself, still ON.
- [ ] A weekly backup is arranged, and the PC has a Windows password.
- [ ] Staff have been shown sections [6](#6-the-window-explained), [7](#7-everyday-tasks) and [10](#10-troubleshooting).
- [ ] Support contact (name, phone, hours): ______________________

[Back to contents](#contents)

---

## Glossary

| Word | Meaning |
|---|---|
| Batch | The up to 5 messages sent in one check. |
| CHECK THE CHAT | The app is not sure a message went out. You check and confirm. |
| Data check | The tab that lists rows the app cannot use. |
| DOC | Date of Collection. Follow-ups are counted from it. |
| Follow-up | The one message sent on a follow-up date. |
| Grace days (late allowance) | How many days late a message may still go out by itself. After that it moves to Missed. |
| Log | The app's diary: `app.log` in plain English, `technical.log` for support. |
| Missed | A message that was due, but is now too late to send by itself. It waits for your decision. |
| Opt-out | A phone number that must never get a message again. |
| OR NO | The receipt number. The log uses it to identify a customer. |
| QR code | The square code on WhatsApp Web. You scan it with the shop phone to log in. |
| state.db (send history) | The app's private record of what it has sent. Never delete it. |

[Back to contents](#contents)
