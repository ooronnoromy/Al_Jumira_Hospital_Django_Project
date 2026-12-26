# Deploy the hospital project to Railway

The repository includes a Docker build, Gunicorn startup, database migrations,
compressed static files, an HTTPS configuration, and a database health check.
Local `python manage.py runserver` continues to use your existing `.env`.

## Current Railway target

This checkout is linked to the `Al_Jumira_Hospital_Django_Project` service in
[devoted-serenity](https://railway.com/project/ea0d62a2-f58e-445a-b7fc-a55765567b67).
Production environment variables and a generated secret are saved in Railway.
The public domain is `aljumirahospital.up.railway.app`.

## Prepared fix for Server Error (500)

### Medicine pages: November 13, 2026

Railway runtime logs identified the stock, sales, and sales-list failures as
`Missing staticfiles manifest entry for 'css/responsive.css'`. Seven medicine
templates referenced this missing stylesheet, including stock movements,
the monthly report, and printable sales invoices.

The missing pharmacy stylesheet is now included. The Docker build also runs
`python manage.py verify_static_assets` after collecting production static
files. This checks literal hospital template assets against the generated
manifest and collected files, and fails the build if an asset is missing.
Local test databases and tooling folders are excluded from Docker and Railway
uploads.

Verification uses an isolated PostgreSQL database, not the hospital database:
30 medicine, deployment, and workspace tests cover purchases, stock units,
sales, refunds, supplier payments, all six medicine destinations, stock
movement views, printed invoices, production asset URLs, HTTPS proxy headers,
and framed navigation. The missing-asset failure was reproduced before the fix.
The Linux Railway Docker image also built successfully, including dependency
installation, production static collection, and verification of all 108 literal
hospital template assets.

Deploy the updated source with a new build of the existing application service.
Do not only restart the current deployment or redeploy its existing image.
The repository's `railway.json` applies migrations and runs `verify_database`
before startup. Keep the existing PostgreSQL database, secrets, and `/data`
volume. After deployment, sign in and verify these paths:

- `/hospital/medicine_stock_dashboard`
- `/hospital/medicine_sales`
- `/hospital/medicine_sales_list`
- `/hospital/medicine_monthly_report`
- `/hospital/medicine_return`
- `/hospital/medicine/payments`

The changes described here are prepared locally; they do not alter the running
Railway deployment until the updated source is deployed.

### Earlier static manifest fix

The October 29, 2026 audit found successful database health checks alongside
homepage 500 responses. The Docker build collected static files with debug
storage, which did not generate the manifest required by production templates.
This failure was reproduced locally as `Missing staticfiles manifest entry`.

The Docker build now collects with `DJANGO_DEBUG=0`, generating the compressed,
hashed manifest required by the production storage backend. Development still
uses unhashed URLs. Django errors now log to stderr for Railway diagnostics.
Regression tests build into a fresh directory with production storage and check
public/staff pages and their static assets with debug disabled.

Validation: all 143 hospital and appointment tests passed on PostgreSQL,
including seven deployment tests. Django database checks and migration
consistency checks passed. The production security check reported only the two
documented optional HSTS subdomain/preload warnings.

These changes are prepared locally and must be deployed to update the live site.
Push the changes to the connected repository's `main` branch (which deploys on
push), or run `railway up` against the existing application service. Keep the
existing production variables, PostgreSQL database, and upload volume. Railway
must build the updated source; redeploying an old image will retain the error.
After deployment, verify `/healthz/`, `/`, `/login`, `/find-doctor`, and the staff
workspace. A successful health check alone does not verify template rendering.

## Previous deployment verification

At the previous successful verification, deployment used the Hobby plan. PostgreSQL and the `/data` upload volume
are attached. The local hospital database was imported into Railway; row counts
matched for all 42 tables. Existing administrator accounts were preserved.
The live login page, health endpoint, stylesheet, hospital logo, dashboard,
administrator portal, patient information, doctors, services, and advertisement
page were verified. Temporary verification sessions were removed.

Migration and health-check settings are also saved directly on the Railway
service. An explicit static-build command is saved as a fallback for Railway's
default builder. The app uses the private PostgreSQL connection; the temporary
public connection used for migration was removed.

A local backup is stored under `backups/railway/`, which is excluded
from Git, Docker builds, and CLI uploads. Deployment used `railway up` from this
checkout; it did not push these changes to GitHub. Use `railway up` for updates
from this checkout, or push the prepared code before using GitHub autodeploys.

## Railway setup

1. Create a Railway project and add a PostgreSQL service named `Postgres`.
2. Add this repository as an application service. Select the folder containing
   `manage.py`, `Dockerfile`, and `railway.json` as the service root.
3. Add an application volume mounted at `/data`. Set `ADVERTISEMENT_ROOT` below
   so uploaded advertisements survive redeployments.
4. Set these variables on the application service:

   ```dotenv
   DJANGO_ENV=production
   DJANGO_DEBUG=0
   DJANGO_SECRET_KEY=<your-new-random-secret>
   DATABASE_URL=${{Postgres.DATABASE_URL}}
   ADVERTISEMENT_ROOT=/data/advertisements
   WEB_CONCURRENCY=2
   ```

   Generate the secret locally with:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(64))"
   ```

   Use the Railway database credentials, not the local PostgreSQL password.
   Do not commit `.env`, database exports, or uploaded media.

5. Generate a public domain under the application's Networking settings.
   `RAILWAY_PUBLIC_DOMAIN` supplies the allowed host and trusted CSRF origin.
   For a custom domain, also set `DJANGO_ALLOWED_HOSTS=hospital.example.com`
   and `DJANGO_CSRF_TRUSTED_ORIGINS=https://hospital.example.com`.
6. Deploy. The Docker build collects static files; the pre-deploy command applies
   migrations; Gunicorn binds to Railway's `PORT`. `/healthz/` must return 200
   before Railway marks the deployment healthy.
7. Verify `/login`, a stylesheet, administrator login, patient workflows, and
   advertisement upload. Redeploy once to verify uploaded files persist.

The application trusts Railway's `X-Forwarded-Proto` HTTPS header. Use this
production configuration behind Railway's proxy. HSTS is enabled for the app's
domain; enable public HTTPS before serving it.
HSTS preload and inclusion of subdomains are intentionally not enabled; only
enable those if you control the domain and all its subdomains use HTTPS.

## Railway config file is retired

Railway stops reading `railway.json` on 2027-01-01 (shown in the service settings).
Before then, enter the same values in the website service's Settings > Deploy:

- Pre-deploy command:
  `/bin/sh -c "python manage.py migrate --noinput && python manage.py verify_database"`
- Healthcheck path `/healthz/`, timeout 120
- Restart policy: on failure, 5 retries

Without the pre-deploy command, a deployment would no longer create new tables.

## Attendance devices (second service)

Fingerprint and face devices connect to a small WebSocket service, separate from
the website, so open device connections never slow the website down.

1. In the same Railway project, add another service from this repository.
2. In its Settings > Deploy, set the custom start command to
   `python manage.py device_server` and the healthcheck path to `/healthz`. Leave the
   pre-deploy command empty: the website's deployment runs the migrations, so deploy
   the website first. (Railway no longer accepts config files for new services.)
3. Give it these variables: `DJANGO_ENV=production`, `DJANGO_DEBUG=0`, the same
   `DJANGO_SECRET_KEY`, and `DATABASE_URL=${{Postgres.DATABASE_URL}}`.
4. Keep it at one replica and turn off app sleeping. Generate a public domain
   under Networking.
5. On the **website** service, set `DEVICE_SERVER_URL=wss://<that domain>`.
6. Sign in as an administrator, open HR & Payroll > Attendance Devices, add the
   device and type its address into the device.

To try it on this computer, run `python manage.py device_server` in a second
terminal; it listens on port 8765.

## Deploy from this computer with CLI

If Railway CLI is not installed, use `npx.cmd --yes @railway/cli` instead of
`railway` for each command on Windows:

```powershell
railway login
railway link
railway up
```

Link to the application service after configuring the database, volume, and
variables above. `.railwayignore` and `.dockerignore` exclude local secrets,
virtual environments, database exports, and uploaded advertisements.

## Existing hospital data

A new Railway database starts empty. Migration creates the schema, but does not
copy patients, accounts, or hospital records from your computer. Preserve a
backup and restore your local PostgreSQL database into the new Railway database
before using the application. Coordinate a final transfer while local writes
are stopped. Do not restore over a database that already contains live records.
Copy existing `assets/advertisements` into the volume's `/data/advertisements`
directory separately. Configure Railway database and volume backups.

For a fresh database, create the application's first administrator inside the
running service:

```bash
python manage.py admin_account USERNAME --email admin@example.com
```

This command prompts for a password. `createsuperuser` creates a Django admin
account; the hospital login uses the separate `admin_account` command.
