"""Administrator-controlled left and right laboratory report sign-off blocks."""
from django import forms

from .models import PathologyPrintSettings
from .signature_images import signature_image_data, trim_signature_image_data


class PathologyPrintSettingsForm(forms.ModelForm):
    left_image = forms.ImageField(required=False)
    right_image = forms.ImageField(required=False)
    clear_left_image = forms.BooleanField(required=False)
    clear_right_image = forms.BooleanField(required=False)

    class Meta:
        model = PathologyPrintSettings
        fields = ['left_name', 'left_designation', 'left_details',
                  'right_name', 'right_designation', 'right_details']

    def clean_left_image(self):
        upload = self.cleaned_data.get('left_image')
        return signature_image_data(upload) if upload else ''

    def clean_right_image(self):
        upload = self.cleaned_data.get('right_image')
        return signature_image_data(upload) if upload else ''

    def clean(self):
        cleaned = super().clean()
        for side in ('left', 'right'):
            key = side + '_details'
            text = '\n'.join(line.strip() for line in (cleaned.get(key) or '').splitlines()).strip()
            if len(text) > 1500 or len(text.splitlines()) > 10:
                self.add_error(key, 'Use up to 10 additional lines, with at most 1500 characters in total.')
            else:
                cleaned[key] = text
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.pk = 1
        for side in ('left', 'right'):
            image = self.cleaned_data.get(side + '_image')
            if image:
                setattr(instance, side + '_signature_data', image)
            elif self.cleaned_data.get('clear_' + side + '_image'):
                setattr(instance, side + '_signature_data', '')
        if commit:
            instance.save()
        return instance


def get_pathology_print_settings():
    return PathologyPrintSettings.objects.filter(pk=1).first() or PathologyPrintSettings(pk=1)


def pathology_signatories(settings=None):
    settings = settings if settings is not None else get_pathology_print_settings()
    return [{'side': side, 'name': getattr(settings, side + '_name'),
             'designation': getattr(settings, side + '_designation'),
             'details': getattr(settings, side + '_details'),
             'image': trim_signature_image_data(getattr(settings, side + '_signature_data'))}
            for side in ('left', 'right')]


def pathology_print_settings():
    from .compat import get_current_request, redirect, render_template, request, url_for
    from .legacy_views import add_system_log, isadmin

    if not isadmin():
        return redirect(url_for('login'))
    settings = get_pathology_print_settings()
    form = PathologyPrintSettingsForm(instance=settings)
    status = 200
    if request.method == 'POST':
        form = PathologyPrintSettingsForm(request.form, get_current_request().FILES, instance=settings)
        if form.is_valid():
            form.save()
            add_system_log('Updated pathology report print signatories')
            return redirect(url_for('pathology_print_settings', pathology_saved='1') + '#pathology-print-settings')
        status = 400
    return render_template('pathology_print_settings.html', pathology_footer_form=form,
                           pathology_signatories=pathology_signatories(settings)), status
