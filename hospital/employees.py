"""Administrator-only employee directory and profiles."""
import base64
from io import BytesIO
import re

from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseForbidden, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import capfirst
from django.utils.cache import add_never_cache_headers
from PIL import Image, ImageOps, UnidentifiedImageError

from .compat import get_current_request, redirect, render_template, url_for
from .models import Employee

SECTIONS = [
    ('Personal information', 'fa-address-card', ['full_name', 'gender', 'date_of_birth', 'blood_group', 'national_id']),
    ('Employment details', 'fa-briefcase', ['designation', 'department', 'joining_date', 'employment_type', 'status']),
    ('Contact & address', 'fa-location-dot', ['phone', 'email', 'address', 'permanent_address']),
    ('Qualifications & experience', 'fa-graduation-cap', ['qualifications', 'experience']),
    ('Emergency contact', 'fa-phone-volume', ['emergency_name', 'emergency_relationship', 'emergency_phone']),
    ('Additional notes', 'fa-note-sticky', ['notes']),
]


class EmployeeForm(forms.ModelForm):
    photo = forms.ImageField(required=False, help_text='JPG, PNG or WebP. Maximum 5 MB.')
    remove_photo = forms.BooleanField(required=False, label='Remove current photo')

    class Meta:
        model = Employee
        fields = [name for _, _, names in SECTIONS for name in names]
        widgets = {
            **{name: forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}) for name in ('date_of_birth', 'joining_date')},
            **{name: forms.Textarea(attrs={'rows': 3}) for name in ('address', 'permanent_address', 'qualifications', 'experience', 'notes')},
        }

    def clean(self):
        data = super().clean()
        for name in ('full_name', 'designation', 'department'):
            if name in data:
                data[name] = ' '.join(data[name].split())
        for name in ('phone', 'emergency_phone'):
            value = data.get(name, '')
            if value and (not re.fullmatch(r'[+\d\s().-]+', value) or not 7 <= len(re.sub(r'\D', '', value)) <= 15):
                self.add_error(name, 'Enter a valid phone number with 7 to 15 digits.')
        dob, joined = data.get('date_of_birth'), data.get('joining_date')
        if dob and dob > timezone.localdate():
            self.add_error('date_of_birth', 'Date of birth cannot be in the future.')
        if dob and joined and joined < dob:
            self.add_error('joining_date', 'Joining date cannot be before date of birth.')
        return data

    def clean_photo(self):
        photo = self.cleaned_data.get('photo')
        if not photo:
            return ''
        if photo.size > 5 * 1024 * 1024:
            raise forms.ValidationError('Upload a photo smaller than 5 MB.')
        try:
            with Image.open(photo) as original:
                if original.format not in ('JPEG', 'PNG', 'WEBP') or original.width * original.height > 16000000:
                    raise forms.ValidationError('Use a JPG, PNG or WebP photo up to 16 megapixels.')
                image = ImageOps.exif_transpose(original).convert('RGB')
                image.thumbnail((480, 480))
                output = BytesIO()
                image.save(output, format='JPEG', quality=85)
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
            raise forms.ValidationError('Upload a valid image.')
        return 'data:image/jpeg;base64,' + base64.b64encode(output.getvalue()).decode('ascii')

    def save(self, commit=True):
        employee = super().save(commit=False)
        if self.cleaned_data.get('photo'):
            employee.photo_data = self.cleaned_data['photo']
        elif self.cleaned_data.get('remove_photo'):
            employee.photo_data = ''
        if commit:
            employee.save()
        return employee


def _render(**context):
    response = render_template('employees.html', **context)
    add_never_cache_headers(response)
    return response


def employee_details(employee_id=None, edit=False):
    from .legacy_views import add_system_log, isadmin
    request = get_current_request()
    if not isadmin():
        return HttpResponseForbidden('Employee profiles are available to administrators only.')
    if request.method not in ('GET', 'POST'):
        return HttpResponseNotAllowed(['GET', 'POST'])
    employee = get_object_or_404(Employee, pk=employee_id) if employee_id is not None else None
    creating = request.resolver_match.url_name == 'employee_create'
    if creating or edit:
        form = EmployeeForm(request.POST if request.method == 'POST' else None, request.FILES if request.method == 'POST' else None, instance=employee)
        if request.method == 'POST' and form.is_valid():
            with transaction.atomic():
                employee = form.save()
                add_system_log(f'{"Created" if creating else "Updated"} employee profile {employee.employee_code}')
            return redirect(url_for('employee_profile', employee_id=employee.pk, saved='1'))
        suggestions = {name: Employee.objects.exclude(**{name: ''}).order_by(name).values_list(name, flat=True).distinct()[:200]
                       for name in ('department', 'designation')}
        response = _render(mode='form', employee=employee, form=form, suggestions=suggestions,
                           sections=[(title, icon, [form[name] for name in names]) for title, icon, names in SECTIONS])
        if request.method == 'POST':
            response.status_code = 400
        return response
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    if employee:
        sections = [(title, icon, [(capfirst(Employee._meta.get_field(name).verbose_name),
                     getattr(employee, f'get_{name}_display')() if Employee._meta.get_field(name).choices else getattr(employee, name))
                     for name in names]) for title, icon, names in SECTIONS]
        return _render(mode='profile', employee=employee, sections=sections)
    q = request.GET.get('q', '').strip()[:150]
    status = request.GET.get('status', '')
    department = request.GET.get('department', '').strip()[:120]
    employees = Employee.objects.defer('photo_data')
    if q:
        search = Q(full_name__icontains=q) | Q(designation__icontains=q) | Q(department__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q)
        if re.fullmatch(r'EMP-\d+', q, re.I):
            search |= Q(pk=int(q.split('-')[1]))
        employees = employees.filter(search)
    if status in dict(Employee.STATUS_CHOICES):
        employees = employees.filter(status=status)
    if department:
        employees = employees.filter(department=department)
    page = Paginator(employees, 15).get_page(request.GET.get('page'))
    counts = Employee.objects.aggregate(total=Count('pk'), active=Count('pk', filter=Q(status='active')), leave=Count('pk', filter=Q(status='leave')))
    return _render(mode='list', page=page, counts=counts, q=q, status=status, department=department,
                   statuses=Employee.STATUS_CHOICES, departments=Employee.objects.order_by('department').values_list('department', flat=True).distinct())


def employee_edit(employee_id):
    return employee_details(employee_id, edit=True)
