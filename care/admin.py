from django.contrib import admin
from . import models

for model in (models.Account, models.Doctor, models.Schedule, models.Appointment, models.DayLimit,
              models.AppointmentDetail, models.Routine, models.RoutineSession, models.ClinicSetting,
              models.Audit, models.LoginAttempt, models.HospitalIdentity):
    admin.site.register(model)
