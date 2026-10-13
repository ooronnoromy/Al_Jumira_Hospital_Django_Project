from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST


def hospital_login(request):
    return redirect(reverse('care:login') + '?workspace=hospital')


@require_POST
def hospital_logout(request):
    guest = request.session.get('care:guest_key')
    request.session.flush()
    if guest:
        request.session['care:guest_key'] = guest
    return redirect(reverse('care:home'))
