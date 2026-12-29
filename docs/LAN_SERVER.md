# Hospital LAN server (Windows)

One Windows PC runs the software and its PostgreSQL database. Other PCs on the wired LAN open
it from a desktop icon. Daily work, including sign-in, needs no internet. Railway is separate:
**the two databases do not sync**, so enter patients in only one of them.

## Main PC

You need Windows 10/11, the project folder with its `.venv`, PostgreSQL for Windows (with the
`postgres` password), and internet during setup. Reserve the PC's LAN address in the router.

1. Start menu, type **PowerShell**, choose **Run as administrator**.
2. Go to the project folder and run (use this PC's own address):

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\lan\setup.ps1 -ServerIP 192.168.1.10
   ```

3. Type the `postgres` password, then choose the first administrator name and password.

Setup creates a **new** database, `al_jumira_lan`; it never changes an existing one. To start
with existing records, add `-RestoreFrom "D:\path\hms.dump"` the first time (see
[BACKUP_RESTORE.md](BACKUP_RESTORE.md) to make the file). Copy advertisement files to
`C:\ProgramData\AlJumiraHMS\advertisements` separately.

Keep the PC on: turn off sleep in Windows power settings and use a UPS.

## Other PCs

Copy `C:\ProgramData\AlJumiraHMS\client` to a USB drive. On each PC, copy it to the desktop,
right-click **Connect.cmd** and choose **Run as administrator**. This trusts the hospital's
certificate, adds the name `hms.lan` and creates the **Al-Jumira Hospital** icon.

If the server's address changes, run setup again with the new `-ServerIP`, then repeat this.

## Everyday tasks

| Task | How |
| --- | --- |
| Stop / start | `Stop-ScheduledTask 'AlJumiraHMS LAN Server'` / `Start-ScheduledTask 'AlJumiraHMS LAN Server'` |
| Install a new project version | Back up the database, replace the project files, run setup again |
| Find a problem | `C:\ProgramData\AlJumiraHMS\logs` (`server.log` first) |
| Attendance device address | Administration > HR & Payroll > Attendance Devices |

**Backups are not automatic yet.** Follow BACKUP_RESTORE.md for `al_jumira_lan` before real use.
Never share `C:\ProgramData\AlJumiraHMS` itself (only its `client` folder): it holds the
database password and the certificate key that every connected PC trusts.

## How it works

The scheduled task runs `scripts/lan/run_server.py` at boot, without administrator rights. It
starts and restarts Caddy (HTTPS, ports 80/443), Waitress (Django, this PC only, port 8010), the
attendance service (port 8765, or the next free one) and email alerts. The firewall rule admits
only the local subnet. Settings are in `lan.env`, loaded through `HMS_ENV_FILE`; the project's
`.env` is not used. `LAN_SIGN_IN_HOSTS` skips Turnstile only for that name and private addresses;
password checks and sign-in limits still apply.
