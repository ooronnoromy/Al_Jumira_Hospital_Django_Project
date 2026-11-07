"""Staff job titles; page grants remain the authority for workspace access."""
STAFF_ROLE_CHOICES = (
    ('user', 'Staff / User'),
    ('manager', 'Manager'),
    ('receptionist', 'Receptionist'),
    ('doctor', 'Doctor'),
    ('pathologist', 'Pathologist'),
    ('blood_collector', 'Blood Collector'),
)
STAFF_ROLE_LABELS = dict(STAFF_ROLE_CHOICES)
