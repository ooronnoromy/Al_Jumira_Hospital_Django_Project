"""Read-only, atomic import of the original appointment database."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connection, transaction, models
from care import models as care

TABLE_MODELS = [('users', care.Account), ('doctors', care.Doctor), ('schedules', care.Schedule),
                ('appointments', care.Appointment), ('doctor_day_limits', care.DayLimit),
                ('appointment_details', care.AppointmentDetail), ('schedule_routines', care.Routine),
                ('routine_sessions', care.RoutineSession), ('audit', care.Audit), ('login_attempts', care.LoginAttempt)]


class Command(BaseCommand):
    help = 'Import Care / Serial SQLite records into an empty appointment module, preserving IDs, passwords and QR tokens.'

    def add_arguments(self, parser):
        parser.add_argument('source', type=Path)

    def handle(self, source, **options):
        if connection.vendor != 'postgresql':
            raise CommandError('Use the PostgreSQL target for this migration.')
        if not source.is_file():
            raise CommandError('Source database does not exist.')
        if any(model.objects.exists() for name, model in TABLE_MODELS):
            raise CommandError('Appointment tables already contain records. Import into a fresh target; no records were replaced.')
        imported = 0
        with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as old:
            old.row_factory = sqlite3.Row
            old.execute('BEGIN')
            existing = {row[0] for row in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'users', 'doctors', 'schedules', 'appointments'}.issubset(existing):
                raise CommandError('This is not a Care / Serial database.')
            with transaction.atomic():
                care.WriteLock.objects.select_for_update().get(pk=1)
                for table, model in TABLE_MODELS:
                    if table not in existing:
                        continue
                    records = []
                    for row in old.execute('SELECT * FROM "' + table + '"'):
                        values = {}
                        for field in model._meta.concrete_fields:
                            if field.attname not in row.keys():
                                continue
                            value = row[field.attname]
                            if isinstance(field, models.DateTimeField) and value:
                                value = datetime.fromisoformat(value)
                                if value.tzinfo is None:
                                    value = value.replace(tzinfo=timezone.utc)
                            values[field.attname] = value
                        records.append(model(**values))
                    model.objects.bulk_create(records, batch_size=500)
                    imported += len(records)
                if 'settings' in existing:
                    for row in old.execute('SELECT key,value FROM settings'):
                        care.ClinicSetting.objects.update_or_create(key=row['key'], defaults={'value': row['value']})
                with connection.cursor() as cursor:
                    for statement in connection.ops.sequence_reset_sql(no_style(), [model for table, model in TABLE_MODELS]):
                        cursor.execute(statement)
        # Guest browser sessions cannot be translated between Flask and Django.
        self.stdout.write(self.style.SUCCESS(f'Imported {imported} appointment-module records. QR tokens and account passwords preserved.'))
        self.stdout.write('Old guest browser cookies cannot be reused; clinic staff retain receipt access.')
