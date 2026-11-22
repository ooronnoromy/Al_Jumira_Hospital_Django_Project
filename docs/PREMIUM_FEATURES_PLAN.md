# Premium features plan

Status: **proposal for approval, no code written yet**. Prepared 2026-11-22.

Decisions already made:

- WhatsApp provider: **Meta WhatsApp Cloud API** (official), with a built-in **test mode** so everything works before Meta approval.
- Staff two-step sign-in code: **sent by WhatsApp**.
- Daily closing summary: **sent to the owner by WhatsApp**.
- Approach: approve this plan first, then build **one feature at a time**, tested and shown before the next.

---

## Build order

Two-step sign-in and the daily summary both send WhatsApp messages, so WhatsApp comes first.

| Step | Feature | Depends on | Size |
| --- | --- | --- | --- |
| 1 | WhatsApp messaging (+ scheduled jobs) | Meta account (test mode works without it) | Large |
| 2 | Two-step sign-in + sign-in history | Step 1 | Medium |
| 3 | Owner dashboard + daily closing summary | Step 1 (for sending only) | Medium |
| 4 | Bed board | none | Medium |
| 5 | Branding settings | none (touches the most pages, so it goes last) | Large |

From step 1 onward, every new page uses one shared "brand" value for the hospital name and logo, so step 5 does not have to rework pages built earlier.

---

## What you need to prepare (start now)

Meta approval can take several days, so begin these first.

1. **Meta / WhatsApp**
   - Create a Meta Business account and complete **business verification**.
   - Create a WhatsApp Business Account and add a **dedicated phone number** (one that is not active in the normal WhatsApp app).
   - Collect: Phone Number ID, WhatsApp Business Account ID, a **permanent System User access token**, and the App Secret.
   - Submit the message templates. Step 1 will give you their exact wording in English and Bangla.
   - Note: Meta charges per message. The price depends on the message type (utility or authentication) and the country. Check Meta's current rate card for Bangladesh.
2. **Phone numbers**: the owner's WhatsApp number(s) for the daily summary, and each staff member's WhatsApp number.
3. **Times**: when the day-before reminders go out (suggested 6:00 PM) and when the daily summary goes out (suggested 10:00 PM).
4. **Ward and bed list**: every ward/cabin/ICU with its beds and daily bed charge.
5. **Brand files**: logo as a high-resolution PNG (transparent background), a square icon version, and your brand colours.

---

## 1. WhatsApp messaging

### What people will see
- **Booking confirmation** right after an online booking: patient name, doctor, date, serial number, expected time, and a link to verify the booking.
- **Reminder the day before** the appointment, sent once, skipped if the booking was cancelled.
- **"Your lab report is ready"** when every test on a pathology bill has a result: one message per bill, not per test, with a link to the Patient Portal.
- **Administration → WhatsApp** page:
  - connection settings
  - on/off switch for each message type
  - test mode
  - "send a test message" button
- **Administration → Message log**: every message with its status (queued, sent, delivered, read, failed, test). Failed messages can be resent.

### How it works
- Every message first goes into a **message queue** (new database table), and is sent only after the booking or result is saved. If saving fails, nothing is sent.
- Each message has a **unique key**, for example "reminder for appointment 512". A message can never go out twice, even if a job runs twice.
- **Test mode** (default until you add Meta credentials): messages are recorded in the log but not sent. On your own computer, the text also prints in the terminal.
- **Scheduled jobs**: a Railway cron service runs one command every 10 minutes. It sends queued messages, creates the reminders at the chosen time, and retries failures up to 3 times.
- **Delivery status** (optional, recommended): Meta reports back whether each message was delivered or read. The app accepts these reports only if Meta's signature on them checks out.
- **Phone numbers**: Bangladesh numbers (`01XXXXXXXXX`) are converted to international format (`+8801XXXXXXXXX`). Invalid numbers are skipped and shown in the log.

### Privacy and rules
- **No medical details in WhatsApp.** The report message only says the report is ready. Opening it still requires the Patient Portal sign-in, and the portal still asks for unpaid dues first.
- **Consent**: Meta requires patients to agree to WhatsApp messages. The booking and registration forms get a "Send me updates on WhatsApp" checkbox (ticked by default, can be unticked), and the choice is saved.
- The access token lives only in Railway variables, never in the code or the database.

### Database changes
- New tables: the message queue/log and the WhatsApp settings.
- New fields: a WhatsApp consent field on patients and appointments.
- Existing records are not changed.

### Tests
- Messages are queued only after a save succeeds, and never twice.
- Test mode never contacts Meta.
- Reports from Meta are rejected if the signature does not match.
- No report content appears in any message.

---

## 2. Two-step sign-in and sign-in history

### What staff will see
1. Sign in with email/username and password as today.
2. If two-step sign-in is on for that account: *"Enter the 6-digit code sent to WhatsApp ending in 4821."*
3. Optional **"Trust this computer for 30 days"**. This also reduces message costs.
4. **10 one-time backup codes**, shown once, for use when WhatsApp is not available.

### Safety rules
- Codes expire after **5 minutes**, are stored only in scrambled (hashed) form, and stop working after **5 wrong tries**.
- "Resend code" waits **60 seconds**, with at most 3 sends per 15 minutes.
- **Lockout protection**:
  - Two-step can only be turned on after the staff member's number receives and confirms a code.
  - It cannot be turned on while WhatsApp is in test mode on the live site.
  - An admin can reset another person's two-step setting; this is recorded.
  - A server command can reset an admin who is locked out.
- **Policy switch**: "Require two-step sign-in for all admins" and/or "for all staff".
- Changing the password signs out trusted computers.
- The Django `/admin/` page uses separate accounts. It will either require a hospital admin who has passed two-step sign-in, or be switched off on the live site. You choose before step 2.

### Sign-in history
- Every attempt is recorded: who, when, result, IP address, browser/device.
  - Results: success, wrong password, wrong code, backup code used, blocked by rate limit, signed out.
- **Administration → Sign-in history**: filter by person, result and date, and export to CSV.
- Each staff member sees their own recent sign-ins on their account page.
- History is kept for 1 year.

### Database changes
- New fields on staff accounts: WhatsApp number, number-verified date, two-step on/off.
- New tables: sign-in codes, backup codes, trusted computers, sign-in history.

### Tests
- Password alone does not create a session when two-step is on.
- Expired, reused and wrong codes are rejected.
- The rate limits work.
- Backup codes work once only.
- Trusted-computer cookies cannot be copied to another account.
- Two-step cannot be turned on in a way that locks everyone out.

---

## 3. Owner dashboard and daily closing summary

### What the owner will see
**Administration → Owner Dashboard**: admin-only, or given to chosen managers through a new page permission.
- **Period**: today, last 7 days, this month, or custom dates, compared with the previous period (▲/▼ %).
- **Summary cards**: total billing, total collection, net cash, total due, expenses, pharmacy sales (shown separately), patients (new and returning), admissions/discharges, and bed occupancy (once step 4 exists).
- **Charts**:
  - daily billing vs collection trend
  - income per doctor
  - busiest hours (hour of day × weekday)
  - top tests by count and revenue
  - payment method split
  - largest outstanding dues
- **Daily Closing** page: a printable one-page summary for any date.

### Daily closing summary by WhatsApp
- Sent to the owner number(s) at the chosen time, once per day.
- Contents: date, collection, refunds, expenses, net cash, today's due, patient count, admissions, top 3 tests, and a link to the Daily Closing page.

### Accuracy rule
- All money figures come from the **same calculations** as the All Transactions and Collection History pages, following `docs/transaction-accounting.md`. There are no new money formulas.
- A test checks that the dashboard totals equal the All Transactions totals for the same dates.

### Database changes
- None required. Database indexes may be added if pages are slow.

### Decide before step 3
- **"Income per doctor"**: doctor ticket fees only, or also the tests and admissions that doctor referred?

---

## 4. Bed board

### What staff will see
**Bed Board page**: one coloured tile per bed, grouped by ward.

| Colour | Status | Tile shows |
| --- | --- | --- |
| Green | Free | bed name; click to admit a patient here |
| Red | Occupied | patient name, admit date, days admitted, doctor; click to open the inpatient record |
| Yellow | Cleaning | after discharge; click "Ready" when cleaned |
| Grey | Maintenance | out of service |
| Blue | Reserved | held for a planned admission |

- Each ward shows its counts and occupancy %. The board refreshes itself every 30 seconds.
- **Setup page**: add wards (name, type, floor, daily bed charge) and beds, including "add beds 1–20" in one step.
- **Admission form**: ward/bed become a choice of **free beds only**. A "Transfer bed" action is added. Discharge moves the bed to Cleaning automatically.

### Safety rules
- Two staff members cannot assign the same bed at the same moment: a database lock plus a uniqueness rule (one current admission per bed).
- **Existing admissions keep their current ward/bed text.** After you create the bed list, a matching tool links currently admitted patients to beds where the names match exactly, and lists the rest for manual linking.
- Bed charges on the discharge bill are **not changed automatically**. At most, the suggested amount (daily rate × days) is shown, and the cashier decides.

### Database changes
- New tables: wards, beds, bed history.
- New field: an optional link from an admission to a bed.
- The existing text fields stay, so old prints still work.

### Permissions
- New page permissions: "Bed board" (view) and "Manage beds" (setup, cleaning, maintenance).

### Tests
- A bed cannot be double-booked.
- Discharge moves the bed to Cleaning.
- Transfers free the old bed.
- Old admissions without a linked bed still open and print.

---

## 5. Branding settings

### What the admin will see
**Administration → Branding**, with a live preview and "reset to default". Settings:
- **Identity**: hospital name (English and Bangla), short name, tagline, licence/registration number, address, phones, email, website.
- **Logos**: main logo, square icon (also used for the installed app icon and the browser tab icon), and a print logo.
- **Colours**: primary, secondary and accent, with a warning if text would be hard to read.
- **Report header**: logo position, which address lines to show, header text, footer text, optional watermark.
- **Receipt layout**: thermal 58 mm / 80 mm or A4/A5, show QR code, footer note.
- **Prescription pad header**.

### How it works
- One branding record is shared by the hospital workspace and the public booking site. The booking site's existing clinic settings move into it.
- The **73 templates** that currently hard-code "AL-JUMIRA HOSPITAL" or its address read from this record instead. Your current values become the defaults, so nothing changes visually until you edit them.
- **Colours** are applied through shared CSS variables, in this order:
  1. headers, buttons, sidebar, print headers
  2. remaining page details

  Some page styles use fixed colours today, so recolouring every corner is done gradually.
- **Logo uploads**: only PNG, JPG and WebP files are accepted. SVG is refused because it can contain scripts. Images are size-limited and re-saved by the server, as the signature images already are.
- WhatsApp templates approved by Meta have fixed wording, so the hospital name in them is sent as a value filled in at sending time.

### Database changes
- A new branding settings table and uploaded image storage, on the same persistent volume as advertisements.

### Tests
- Every page and print document renders with default and custom branding.
- Unsafe files are rejected.
- No template still contains the hard-coded name, checked by an automatic search.

---

## How each step will be delivered

- Work happens on a separate branch per feature, then merges into `main` after your review.
- Each step includes automated tests. The full test suite is run, and the result must match the known 7 errors that come from the local test setup.
- Pages are checked in a browser, including phone size and print view.
- Database changes are added as Django migrations. Railway runs them automatically on deploy (`preDeployCommand`). No existing patient or financial record is edited, except the bed-linking tool in step 4, which only runs when an admin clicks it.
- `docs/PROJECT_MAP.md` is updated with the new files after each step.

## Questions to answer before the matching step

| Step | Question |
| --- | --- |
| 1 | Messages in Bangla, English, or both (chosen per patient)? Also send a message when a booking is cancelled? |
| 2 | Django `/admin/`: require hospital two-step sign-in, or turn it off on the live site? |
| 3 | Does "income per doctor" include referred tests and admissions? |
| 4 | Should a free bed be reservable for a future admission? |
| 5 | Will this software run for other hospitals too (one install per hospital), or only Al-Jumira? |
