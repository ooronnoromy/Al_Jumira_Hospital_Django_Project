"""Clinic-defined booking categories and their fixed session routing."""
PATIENT_TYPE_SHIFTS = {'infertility': 'evening', 'pregnant': 'morning'}
PATIENT_TYPE_DEFAULTS = {
    'patient_type_title': 'Choose patient type',
    'patient_type_intro': 'Select the appointment type to see the correct session and available dates.',
    'infertility_label': 'Infertility',
    'infertility_note': 'Infertility appointments are available in the evening session.',
    'pregnant_label': 'Pregnant',
    'pregnant_note': 'Pregnancy appointments are available in the morning session.',
}


def patient_type_options(settings):
    return [{'id': key, 'label': settings.get(key+'_label', PATIENT_TYPE_DEFAULTS[key+'_label']),
             'note': settings.get(key+'_note', PATIENT_TYPE_DEFAULTS[key+'_note']),
             'shift': shift.title()} for key, shift in PATIENT_TYPE_SHIFTS.items()]
