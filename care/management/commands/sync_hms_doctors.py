import secrets
from django.core.management.base import BaseCommand
from django.db import transaction
from werkzeug.security import generate_password_hash
from hospital.models import Doctor as HospitalDoctor
from care.models import Account, Doctor


class Command(BaseCommand):
    help = 'Publish existing HMS doctors in appointment booking, using explicit profile links.'

    @transaction.atomic
    def handle(self, **options):
        created = 0
        for profile in HospitalDoctor.objects.select_for_update().all():
            doctor = Doctor.objects.filter(hms_doctor=profile).first()
            if doctor:
                Doctor.objects.filter(pk=doctor.pk).update(specialty=profile.specialization,
                    qualification=profile.designation or '', fee=round(profile.consultation_fee or 0), active=profile.is_active)
                Account.objects.filter(pk=doctor.user_id).update(name=profile.name)
                continue
            # A unique internal identity avoids claiming an unrelated login by email.
            email = f'hms-doctor-{profile.pk}@doctor.internal.invalid'
            account = Account.objects.create(name=profile.name, email=email, role='doctor',
                                             password_hash=generate_password_hash(secrets.token_urlsafe(48)))
            Doctor.objects.create(user=account, hms_doctor=profile, specialty=profile.specialization,
                                  qualification=profile.designation or '', fee=round(profile.consultation_fee or 0),
                                  active=profile.is_active)
            created += 1
        self.stdout.write(self.style.SUCCESS(f'Published {created} HMS doctor profiles. Add their booking routines in the appointment workspace.'))
