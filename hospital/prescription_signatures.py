"""Manage prescription signature images for the existing doctor directory."""
from django import forms
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404

from .compat import get_current_request, redirect, render_template, request, url_for
from .models import Doctor, DoctorSignature
from .prescription_records import _authenticated
from .signature_images import signature_image_data


class DoctorSignatureForm(forms.Form):
    doctor = forms.ModelChoiceField(queryset=Doctor.objects.order_by('name', 'id'))
    image = forms.ImageField()

    def clean_image(self):
        return signature_image_data(self.cleaned_data['image'])


def signature_for_doctor(doctor_id):
    return DoctorSignature.objects.filter(doctor_id=doctor_id).values_list('image_data', flat=True).first() or ''


def _render_signatures(form=None, status=200):
    keyword = request.args.get('q', '').strip()[:120]
    state = request.args.get('status', '')
    if state not in ('ready', 'missing'):
        state = ''
    doctors = Doctor.objects.select_related('prescription_signature').order_by('name', 'id')
    total = doctors.count()
    ready = DoctorSignature.objects.count()
    if keyword:
        doctors = doctors.filter(Q(name__icontains=keyword) | Q(department__icontains=keyword)
                                 | Q(license_number__icontains=keyword))
    if state:
        doctors = doctors.filter(prescription_signature__isnull=state == 'missing')
    page = Paginator(doctors, 24).get_page(request.args.get('page'))
    edit = request.args.get('edit', '')
    initial = {'doctor': edit} if edit.isdecimal() else None

    def filter_url(**changes):
        params = {'q': keyword, 'status': state, **changes}
        return url_for('prescription_doctor_sign', **{key: value for key, value in params.items() if value})

    return render_template('prescription_doctor_sign.html', page=page, total=total, ready=ready,
                           missing=total - ready, keyword=keyword, state=state, filter_url=filter_url,
                           form=form if form is not None else DoctorSignatureForm(initial=initial),
                           open_editor=bool(initial or form is not None), notice=request.args.get('notice', '')), status


def prescription_doctor_sign():
    if not _authenticated():
        return redirect(url_for('login'))
    return _render_signatures()


def save_prescription_doctor_sign():
    if not _authenticated():
        return redirect(url_for('login'))
    form = DoctorSignatureForm(request.form, get_current_request().FILES)
    if not form.is_valid():
        return _render_signatures(form, status=400)
    DoctorSignature.objects.update_or_create(doctor=form.cleaned_data['doctor'],
                                            defaults={'image_data': form.cleaned_data['image']})
    return redirect(url_for('prescription_doctor_sign', notice='saved'))


def remove_prescription_doctor_sign():
    if not _authenticated():
        return redirect(url_for('login'))
    doctor_id = request.form.get('doctor_id', '')
    if not doctor_id.isdecimal() or not Doctor.objects.filter(pk=doctor_id).exists():
        raise Http404('Doctor not found.')
    DoctorSignature.objects.filter(doctor_id=doctor_id).delete()
    return redirect(url_for('prescription_doctor_sign', notice='removed'))
