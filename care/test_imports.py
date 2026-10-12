from contextlib import closing
from pathlib import Path
import io
import sqlite3
import tempfile

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from werkzeug.security import generate_password_hash, check_password_hash
from .models import Account, Appointment, AppointmentDetail, Schedule, ClinicSetting
from .tests import PASSWORD, seed_defaults


class LegacyImportTests(TestCase):
    def setUp(self):
        seed_defaults()
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.source = Path(self.directory.name) / 'care.sqlite3'
        schema = (Path(__file__).resolve().parent / 'fixtures' / 'legacy_schema.sql').read_text(encoding='utf-8')
        with closing(sqlite3.connect(self.source)) as database:
            database.executescript(schema)
            database.execute("INSERT INTO users(id,name,email,password_hash,role) VALUES (11,'Original Admin','original@example.test',?,'admin')", (generate_password_hash(PASSWORD),))
            database.execute("INSERT INTO users(id,name,email,password_hash,role) VALUES (21,'Original Doctor','original-doctor@example.test',?,'doctor')", (generate_password_hash(PASSWORD),))
            database.execute("INSERT INTO doctors(id,user_id,specialty,qualification,fee) VALUES (31,21,'Obstetrics','MBBS',1200)")
            database.execute("INSERT INTO schedules(id,doctor_id,date,start_time,end_time,interval,capacity,location) VALUES (41,31,'2027-01-05','16:00','17:00',15,4,'Room 1')")
            database.execute("INSERT INTO appointments(id,token,guest_key,schedule_id,serial,slot,patient_name,phone,age,fee,doctor_name,specialty,location) VALUES (51,'old-opaque-qr-token','old-private-guest-key',41,7,0,'Original Guest','01712345678',30,1200,'Original Doctor','Obstetrics','Room 1')")
            database.execute("INSERT INTO appointment_details VALUES (51,'infertility',11)")
            database.execute("INSERT INTO settings VALUES ('clinic_name','Original Clinic')")
            database.commit()

    def test_import_preserves_ids_tokens_ownership_and_passwords(self):
        call_command('import_care_sqlite', self.source, stdout=io.StringIO())
        account = Account.objects.get(pk=11)
        self.assertTrue(check_password_hash(account.password_hash, PASSWORD))
        appointment = Appointment.objects.get(pk=51)
        self.assertEqual(appointment.token, 'old-opaque-qr-token')
        self.assertEqual(appointment.guest_key, 'old-private-guest-key')
        self.assertIsNone(appointment.patient_id)
        self.assertEqual((appointment.serial, appointment.schedule_id), (7, 41))
        self.assertEqual(AppointmentDetail.objects.get(pk=51).patient_type, 'infertility')
        self.assertEqual(ClinicSetting.objects.get(pk='clinic_name').value, 'Original Clinic')
        # Sequence resets prevent the next ordinary booking from colliding.
        next_account = Account.objects.create(name='Next Patient', email='next@example.test', role='patient', password_hash=generate_password_hash(PASSWORD))
        self.assertGreater(next_account.pk, 21)
        with closing(sqlite3.connect(self.source.resolve().as_uri() + '?mode=ro', uri=True)) as database:
            self.assertEqual(database.execute('SELECT COUNT(*) FROM appointments').fetchone()[0], 1)

    def test_repeated_import_refuses_to_replace_target_records(self):
        call_command('import_care_sqlite', self.source, stdout=io.StringIO())
        with self.assertRaises(CommandError):
            call_command('import_care_sqlite', self.source, stdout=io.StringIO())
        self.assertEqual(Appointment.objects.count(), 1)
