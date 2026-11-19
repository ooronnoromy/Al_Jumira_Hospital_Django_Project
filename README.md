# Al-Jumira Hospital: public website and hospital workspace

One Django project and one PostgreSQL database serve both applications. Run the project from this folder.

| Address | Purpose |
| --- | --- |
| `/` | Care / Serial public hospital website |
| `/find-doctor` | Doctor search and appointment booking |
| `/login` | Shared patient and staff sign-in |
| `/workspace` | Appointment management for clinic staff |
| `/hospital/admin_portal` | Hospital management workspace for administrators |
| `/admin/` | Separate Django administration interface |

The **Hospital WorkSpace** button on the public website opens hospital management. Guests are asked to sign in. Existing hospital usernames/email addresses and passwords work at the shared login. Patient accounts cannot access staff pages; hospital staff retain their page permissions.

## Start on this computer

Double-click `start_server.cmd`, then open http://127.0.0.1:8000/. PostgreSQL must be running. The launcher checks the database and pending migrations, then starts both modules together.

The local application uses the limited PostgreSQL login `hospital_app`. When an update adds migrations, run `python manage.py migrate_as_admin` first. Enter the PostgreSQL administrator username and password when prompted; these credentials are used only for that command and are not saved in `.env`. Then start the launcher again. The application account can read and save records but cannot alter the database schema.

The root `.env` uses the combined PostgreSQL database. The duplicate `care-serial/` project has been removed. Legacy SQLite databases and configuration are preserved in `backups/legacy/`; previous PostgreSQL dumps are in `backups/railway/`. Backups are excluded from Git and deployment builds. The active PostgreSQL databases were not changed during cleanup.

## Set up on another computer

Use Python 3.12 or newer and PostgreSQL. In this project folder:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with a strong secret and your PostgreSQL credentials (or `DATABASE_URL`). `PUBLIC_BASE_URL` controls receipt QR links; set it to the URL patients will use. Create an empty database matching `POSTGRES_DB`, or start the supplied database container with `docker compose --env-file .env up -d db`.

```powershell
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py runserver
```

`manage.py` automatically selects a root `.venv` or `venv` when launched with system Python. On a fresh installation, visit `/setup` to create the first administrator; setup closes once either module has an administrator. Existing hospital administrators can sign in without running setup. Django `/admin/` uses a separate `createsuperuser` account.

Administrators can install the hospital website from **Administration → Install App**. Chrome and Edge show an installation prompt when available; the button provides browser-menu instructions for other devices, including iPhone/iPad and Mac. Use the HTTPS hospital website (or localhost for development). The installed app uses the existing login and requires a live network connection. The service worker stores no hospital pages or API responses. Installation metadata is served at `/hospital/app.webmanifest` and `/hospital/app-worker.js`.

## Bring existing records into a fresh database

After migrations, import hospital records first, then Care / Serial records. Run these only for a fresh target; imports refuse to overwrite populated tables.

```powershell
python manage.py import_hms_postgres --source-env "C:\path\to\original-hms\.env"
python manage.py import_care_sqlite "C:\path\to\legacy\care.sqlite3"
python manage.py sync_hms_doctors
```

Both imports read the source databases without writing to them and preserve IDs and password hashes. Copy hospital advertisement media separately when moving computers. Old Flask browser sessions do not transfer. Publishing hospital doctors creates explicit profile links; add their appointment schedules in the appointment workspace. Appointment bookings and clinical registrations remain separate records.

## Project structure

- `care/`: public website, booking, receipts, schedules, clinic staff, Django models and migrations.
- `hospital/`: hospital registration, billing, pharmacy, pathology, admissions, reports and permissions.
- `pulse_hms/`: shared settings, middleware and URLs.
- `templates/` and `static/`: hospital workspace screens and assets.
- `care/templates/care/` and `care/static/care/`: public and appointment screens and assets.

## Public hospital website

The public homepage follows the supplied mother and child hospital reference with a navy and red identity, photographic hero, service cards, delivery philosophy, real doctor profiles, care plans, hospital gallery, Bengali stories, appointment bar and hospital contact footer. The existing Bengali maternity information and campaign images remain available in matching cards. Booking, sign-in, appointment administration and hospital workspaces share the updated identity.

The `aronno2romy/` folder is a design reference, excluded from deployment builds. The production design uses Django templates, local CSS and JavaScript without the reference project's React runtime or external portfolio content. Edit `care/templates/care/home.html`, `care/static/care/public.css` and `care/static/care/public.js` to maintain it. Hospital photographs are in `care/static/care/images/`.

The current design uses responsive cards, a sticky navigation header and a native mobile menu. Campaigns open in a dialog with the full image and support Escape and closing buttons. The homepage appointment bar opens the existing doctor booking route with the selected visit type and date. Announcements retain administration controls and respect reduced-motion preferences. See [the current design notes](docs/NEW_LOOK.md); the earlier [reference design analysis](docs/PUBLIC_REFERENCE_DESIGN.md) describes the superseded stencil design.

The public doctor page guides visitors through choosing a visit type, date and time. It shows the consultation fee, matching morning/evening sessions, live availability, next-available booking and direct time choices. No account is required. Calendar and session links preserve the chosen visit type, and full or unavailable sessions offer another date or the hospital contact number.

Both modules use Django requests, CSRF protection, database sessions and the same PostgreSQL connection. Jinja templates and SQL compatibility adapters preserve the existing workflows. Account links share verified staff login while preserving page permissions. PostgreSQL row locking and constraints protect appointment serial and slot allocation.

Patient details now include a required address for new bookings. Addresses are saved on the appointment and appear in the authorized queue and private receipt, including downloaded receipts; public QR verification excludes patient contact details. Existing receipts without an address remain valid. Admins and staff with the Appointments permission can book multiple patients, with the booking recorded under their staff account. They do not receive ownership of those bookings through a guest browser session.

Booking confirmation rechecks current availability, shift limits and any changed session time, room, doctor or fee. Duplicate checks normalize patient names and Bangladesh phone formats across patient accounts, guest bookings and reception bookings. Date changes preserve patient fields; outdated availability responses and repeated confirmation clicks are guarded. Sessions are classified by their start time: morning sessions may continue after noon, while overlapping morning and evening hours are rejected. Editing an empty session recalculates its automatic appointment spacing. Sessions with receipts remain protected against schedule edits.

## Verification and deployment

```powershell
python manage.py check --database default
python manage.py makemigrations --check --dry-run
python manage.py test hospital care --noinput
node --check care/static/care/app.js
node --check care/static/care/booking.js
```

The tests use a separate PostgreSQL test database. Hospital regression tests retain their old route layout; appointment integration tests check the combined `/hospital/` routes.

Verified after the public redesign: 73 tests passed on PostgreSQL; Django checks, migration consistency and JavaScript syntax passed. Live HTTP checks verified the homepage, its 12 image/script/style assets, section links, doctor search, doctor detail and hospital sign-in redirect. JavaScript interaction checks covered the scroll rail, section menu, campaign viewer and theme button. Interactive browser layout verification was unavailable in this session.

The subsequent appointment audit passed 89 appointment tests and 22 hospital tests across full suites and targeted follow-up runs. PostgreSQL concurrency checks cover the last shift place, allocation across sessions, competing requests for the same time, and simultaneous staff/guest requests for the same patient. Tests also cover addresses, private receipts, staff permissions, changed sessions, cancellation, and bounded query counts for a 60-day calendar. Django, migration consistency and JavaScript syntax checks passed; the address migration was applied locally. Interactive browser verification was unavailable during this audit. No public deployment was performed.

For deployment, use the root Dockerfile and Railway configuration. Set production variables, a PostgreSQL `DATABASE_URL`, allowed hosts, trusted CSRF origins and the public URL. Apply migrations and collect static assets before serving traffic. See [RAILWAY.md](RAILWAY.md) for deployment instructions. No public deployment was performed.
