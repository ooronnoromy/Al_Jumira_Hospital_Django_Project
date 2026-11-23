# Backup and restore

Patient, billing and pharmacy records live in one PostgreSQL database. Advertisement
media lives in `ADVERTISEMENT_ROOT` (`/data/advertisements` on Railway). Back up **both**.
Never restore over a database that already holds live records unless you mean to replace them.

## What to back up

| Item | Where | How often |
| --- | --- | --- |
| PostgreSQL database | Railway `Postgres` service, or local `hospital_db` | Automatic daily + a manual dump before every deploy that has migrations |
| Advertisement files | Railway volume (`/data/advertisements`) or `assets/advertisements/` | Weekly, and after uploads |
| `.env` / Railway variables | Password manager (never Git) | When they change |

Keep at least: 7 daily, 4 weekly and 6 monthly copies, with one copy **off the server**
(for example an encrypted external drive kept outside the hospital building).
Backups contain patient data: store them encrypted and restrict who can open them.

## Railway

1. Railway dashboard → `Postgres` service → **Backups**: turn on scheduled backups
   (daily) and check the retention period.
2. Volume backups: the application service → **Volumes** → enable backups for the
   advertisement volume.
3. Before a deploy with migrations, take a manual dump (below) as well.

## Manual dump (PowerShell)

Use the PostgreSQL client tools of the same major version as the server.

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmm'
New-Item -ItemType Directory -Force backups\manual | Out-Null
# DATABASE_URL: Railway → Postgres → Connect → public URL (do not paste it into chat or Git).
pg_dump --format=custom --no-owner --no-privileges --file "backups\manual\hms-$stamp.dump" $env:DATABASE_URL
```

`backups/` and `*.dump` are already ignored by Git and Docker. Check every dump:

```powershell
pg_restore --list "backups\manual\hms-$stamp.dump" | Select-Object -First 20
```

## Restore test (do this monthly)

Restore into a **new, empty** database, never into the live one, then start the app
against it and open a few patients and bills.

```powershell
createdb hms_restore_test
pg_restore --no-owner --no-privileges --dbname hms_restore_test "backups\manual\hms-YYYYMMDD-HHMM.dump"
$env:DATABASE_URL = 'postgresql://USER:PASSWORD@127.0.0.1:5432/hms_restore_test'
.venv\Scripts\python.exe manage.py verify_database
```

## Real restore (after data loss)

1. Stop the application service so nobody writes during the restore.
2. Take one more dump of the current (damaged) database and keep it.
3. Create a new database, restore the chosen dump into it, run `verify_database`.
4. Point `DATABASE_URL` at the restored database and start the service.
5. Tell staff which time the data now ends at; re-enter anything recorded after it.

## After restoring an old dump

Run `python manage.py migrate` only after checking `python manage.py showmigrations`;
Railway does this automatically in `preDeployCommand`.
