"""Public installation metadata; the installed app retains normal authentication."""
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, JsonResponse
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_GET


@require_GET
def app_manifest(request):
    app_id = reverse('app_manifest').rsplit('/', 1)[0] + '/'
    response = JsonResponse({
        'id': app_id,  # never change: phones use it to recognise the installed app
        'name': 'AL-JUMIRA Hospital',
        'short_name': 'Al-Jumira',
        'description': 'Al-Jumira Hospital management workspace',
        'lang': 'en',
        'start_url': reverse('dashboard'),
        # Sign-in and the public pages live outside /hospital/; without them in scope the phone
        # shows a browser title bar over the installed app there.
        'scope': '/',
        'display': 'standalone',
        'background_color': '#ffffff',
        'theme_color': '#ffffff',  # the white workspace top bar; keep equal to templates/app_install_head.html
        'icons': [
            {'src': static(f'pwa/hospital-logo-{size}.png'), 'sizes': f'{size}x{size}',
             'type': 'image/png', 'purpose': 'any'}
            for size in (192, 512)
        ],
        'prefer_related_applications': False,
    }, content_type='application/manifest+json')
    response['Cache-Control'] = 'no-cache'
    return response


@require_GET
def public_manifest(request):
    """The public website (booking, receipts, sign in) as its own home-screen app."""
    response = JsonResponse({
        'id': '/',
        'name': 'AL-JUMIRA Hospital Appointments',
        'short_name': 'Al-Jumira',
        'description': 'Book appointments, view receipts and contact Al-Jumira Hospital',
        'lang': 'en',
        'start_url': '/',
        'scope': '/',
        'display': 'standalone',
        'background_color': '#ffffff',
        'theme_color': '#68b2f5',
        'icons': [
            {'src': static(f'care/images/app-icon-{size}.png'), 'sizes': f'{size}x{size}',
             'type': 'image/png', 'purpose': purpose}
            for size in (192, 512) for purpose in ('any', 'maskable')
        ],
        'prefer_related_applications': False,
    }, content_type='application/manifest+json')
    response['Cache-Control'] = 'no-cache'
    return response


@require_GET
def app_worker(request):
    response = FileResponse(
        (Path(settings.BASE_DIR) / 'static' / 'hospital-app-worker.js').open('rb'),
        content_type='text/javascript',
    )
    response['Cache-Control'] = 'no-cache'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
