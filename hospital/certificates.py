"""Hospital document templates, validation, saved copies and A4 print views."""
from datetime import date
from types import SimpleNamespace

from django import forms
from django.http import Http404, HttpResponseNotAllowed
from django.utils import timezone

from .compat import get_current_request, request, redirect, render_template as legacy_render, url_for
from .models import Certificate

KINDS = {
    'birth': ('Birth Certificate', 'Record birth details in your own words.', 'fa-baby'),
    'fitness': ('Medical Fitness Certificate', 'Examination, fitness decision and purpose.', 'fa-person-circle-check'),
    'sick_leave': ('Sick Leave Certificate', 'Leave dates and advice in your own words.', 'fa-bed-pulse'),
    'medical': ('Medical Certificate', 'Clinical findings, advice and rest period.', 'fa-file-medical'),
    'referral': ('Referral Letter', 'Clinical summary and referral to another provider.', 'fa-hospital-user'),
}

DOCUMENT_TEXT_TEMPLATES = {
    'birth': (
        'This is to certify that the child named above was born at Al-Jumira Hospital, '
        'Milk Vita Road, Dewla, Tangail, on [date of birth] at [time of birth].\n\n'
        "Mother's name: [mother's full name]\n"
        "Father's name: [father's full name]\n"
        'Address: [permanent address]\n'
        'Hospital birth record number: [record number]\n\n'
        'The particulars stated above are certified according to the birth record maintained by this hospital.'
    ),
    'fitness': (
        'This is to certify that the person named above was medically examined at '
        'Al-Jumira Hospital on [examination date] for [purpose of examination].\n\n'
        'Relevant examination findings: [record the findings].\n\n'
        'Based on the examination, the person is assessed as [fit / fit with restrictions / unfit] '
        'for [specified work, study, travel, or other activity].\n\n'
        'Restrictions or additional advice: [specify, or write None].\n\n'
        'This assessment relates to the examination findings on the date stated above.'
    ),
    'sick_leave': (
        'This is to certify that the patient named above was examined at Al-Jumira Hospital '
        'on [examination date].\n\n'
        'On clinical assessment, the patient requires absence from [work / school / college] '
        'for [number of days] day(s), from [start date] to [end date], inclusive, '
        'for medical reasons.\n\n'
        'Advice and follow-up: [enter the advice and review date, if applicable].\n\n'
        'This certificate is issued at the request of the patient for submission to '
        '[employer / educational institution / other recipient].'
    ),
    'medical': (
        'This is to certify that the patient named above was examined at Al-Jumira Hospital '
        'on [examination date].\n\n'
        'Relevant history and clinical findings: [enter the recorded history and findings].\n\n'
        'Diagnosis or clinical impression: [enter the diagnosis or clinical impression].\n\n'
        'Treatment and recommendations: [enter the treatment and advice].\n\n'
        'Follow-up: [enter the review date or follow-up instructions].\n\n'
        'This certificate is issued at the request of the patient for [purpose of certificate].'
    ),
    'referral': (
        'To\n[Receiving doctor / department]\n[Hospital / institution]\n\n'
        'Dear Doctor,\n\n'
        'I am referring the patient named above for your assessment and further management.\n\n'
        'Presenting complaints and relevant history: [enter the clinical history].\n\n'
        'Examination findings and clinical impression: [enter the findings and impression].\n\n'
        'Treatment given and current medicines: [enter the treatment and medicines].\n\n'
        'Investigations and reports enclosed: [list the results or enclosed reports].\n\n'
        'Reason for referral and urgency: [state the requested assessment and urgency].\n\n'
        'Kindly assess the patient and advise on further management. Thank you for your assistance.'
    ),
}


def render_template(name, **context):
    from django.utils.cache import add_never_cache_headers
    response = legacy_render(name, **context)
    add_never_cache_headers(response)
    return response


def text(label, required=True, length=200):
    return forms.CharField(label=label, required=required, max_length=length)


def day(label, required=True):
    return forms.DateField(label=label, required=required, widget=forms.DateInput(attrs={'type': 'date'}))


class CertificateForm(forms.Form):
    def __init__(self, kind, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields = {
            'patient_name': text('Name'),
            'issued_date': day('Date'),
            'age': text('Age (years / months / days)', length=40),
            'gender': forms.ChoiceField(label='Sex', choices=[
                ('', 'Select sex'), ('Female', 'Female'), ('Male', 'Male'), ('Other', 'Other')]),
            'document_text': forms.CharField(
                label='Document text', max_length=12000,
                widget=forms.Textarea(attrs={
                    'rows': 12, 'placeholder': 'Write the complete text to appear on the document.'})),
        }
        for field in self.fields.values():
            field.widget.attrs['class'] = 'certificate-input'
            if isinstance(field.widget, forms.Textarea):
                field.widget.attrs['class'] += ' certificate-textarea'
        if not self.is_bound:
            self.initial.setdefault('issued_date', timezone.localdate())
            self.initial.setdefault('document_text', DOCUMENT_TEXT_TEMPLATES[kind])


def _signed_in():
    from .legacy_views import isadmin, isuser
    return isadmin() or isuser()


def certificates():
    if not _signed_in():
        return redirect(url_for('login'))
    if request.method not in ('GET', 'POST'):
        return HttpResponseNotAllowed(['GET', 'POST'])
    kind = (request.form if request.method == 'POST' else request.args).get('type', 'birth')
    if kind not in KINDS:
        raise Http404('Unknown certificate type.')
    form = CertificateForm(kind, get_current_request().POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        from .legacy_views import get_current_actor
        details = {key: value.isoformat() if hasattr(value, 'isoformat') else str(value or '')
                   for key, value in form.cleaned_data.items()}
        record = Certificate.objects.create(document_type=kind, patient_name=form.cleaned_data['patient_name'],
                                            issued_date=form.cleaned_data['issued_date'], details=details,
                                            created_by=get_current_actor()[2])
        return redirect(url_for('certificate_detail', certificate_id=record.pk))
    history = Certificate.objects.all()
    query = request.args.get('q', '').strip()[:200]
    if query:
        from django.db.models import Q
        ref = query.upper().removeprefix('AJH-C-').lstrip('0')
        condition = Q(patient_name__icontains=query)
        if ref.isascii() and ref.isdigit() and len(ref) < 10:
            condition |= Q(pk=int(ref))
        history = history.filter(condition)
    return render_template('certificates.html', kinds=KINDS, kind=kind, title=KINDS[kind][0],
                           certificate_form=form, records=history[:30], query=query)


def _display_date(value):
    try:
        return date.fromisoformat(str(value)).strftime('%d %B %Y').lstrip('0')
    except (ValueError, TypeError):
        return value or '-'


def document_context(record, demo=False, auto_print=False):
    d, kind = record.details, record.document_type
    issued = _display_date(record.issued_date)
    rows, paragraphs = [], []
    if 'document_text' in d:
        rows = [('Name', record.patient_name), ('Age', d.get('age')), ('Sex', d.get('gender'))]
        paragraphs = [('', d['document_text'])]
    elif kind == 'birth':
        rows = [('Child’s name', d['patient_name']), ('Sex', d.get('gender')), ('Date of birth', _display_date(d.get('birth_date'))),
                ('Time of birth', d.get('birth_time')), ('Place of birth', d.get('birth_place')),
                ('Mother’s name', d.get('mother_name')), ('Father’s name', d.get('father_name')),
                ('Address', d.get('address'))]
        if d.get('birth_weight'):
            rows.append(('Birth weight', d['birth_weight'] + ' kg'))
        paragraphs = [('Hospital birth record', 'This is to certify that the birth details stated below are recorded at Al-Jumira Hospital.')]
    elif kind == 'fitness':
        status = {'fit': 'fit', 'restricted': 'fit with the restrictions stated below', 'unfit': 'unfit'}[d['fitness_status']]
        paragraphs = [('Examination', f"This is to certify that {d['patient_name']} was examined on {_display_date(d['exam_date'])}."),
                      ('Clinical findings', d['findings']),
                      ('Fitness assessment', f"Based on the recorded examination, the patient is assessed as {status} for {d['purpose']}.")]
        if d.get('restrictions'):
            paragraphs.append(('Restrictions / advice', d['restrictions']))
    elif kind == 'medical':
        paragraphs = [('Examination', f"This is to certify that {d['patient_name']} was examined on {_display_date(d['exam_date'])}."),
                      ('Clinical findings / diagnosis', d['diagnosis']), ('Recommendation', d['recommendation'])]
        if d.get('rest_from'):
            paragraphs.append(('Recommended rest period', f"From {_display_date(d['rest_from'])} through {_display_date(d['rest_to'])}, inclusive."))
        if d.get('purpose'):
            paragraphs.append(('Purpose', d['purpose']))
    else:
        paragraphs = [('To', d['referred_to']), ('Referral priority', d['urgency']),
                      ('Clinical summary', d['clinical_summary']), ('Reason for referral', d['referral_reason'])]
        for key, label in [('treatment', 'Treatment / current medication'), ('investigations', 'Investigations / enclosures')]:
            if d.get(key):
                paragraphs.append((label, d[key]))
        paragraphs.append(('', 'Kindly assess the patient and advise on further management.'))
    if kind != 'birth' and 'document_text' not in d:
        rows = [('Patient name', d['patient_name']), ('Age / sex', ' / '.join(filter(None, [d.get('age'), d.get('gender')]))), ('Address', d.get('address'))]
    if d.get('uhid'):
        rows.append(('UHID / reference', d['uhid']))
    return {'record': record, 'details': d, 'title': KINDS[kind][0], 'issued': issued,
            'rows': [(label, value) for label, value in rows if value],
            'paragraphs': paragraphs, 'demo': demo, 'auto_print': auto_print,
            'embedded': demo and get_current_request().GET.get('embedded') == '1',
            'custom_text': 'document_text' in d,
            'certificate_number': 'DEMO - NOT ISSUED' if demo else record.certificate_number}


def certificate_demo(kind):
    if not _signed_in():
        return redirect(url_for('login'))
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    if kind not in KINDS:
        raise Http404('Unknown certificate type.')
    today = timezone.localdate().isoformat()
    data = dict(patient_name='Example Patient' if kind != 'birth' else 'Example Baby',
                age='30 years' if kind != 'birth' else '2 days', gender='Female', issued_date=today,
                document_text=DOCUMENT_TEXT_TEMPLATES[kind])
    record = SimpleNamespace(document_type=kind, patient_name=data['patient_name'], details=data, issued_date=timezone.localdate(), certificate_number='DEMO')
    return render_template('certificate_print.html', **document_context(record, demo=True))


def _saved_document(certificate_id, auto_print=False):
    if not _signed_in():
        return redirect(url_for('login'))
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    try:
        record = Certificate.objects.get(pk=certificate_id)
    except Certificate.DoesNotExist:
        raise Http404('Certificate not found.')
    return render_template('certificate_print.html', **document_context(record, auto_print=auto_print))


def certificate_detail(certificate_id):
    return _saved_document(certificate_id)


def certificate_print(certificate_id):
    return _saved_document(certificate_id, auto_print=True)
