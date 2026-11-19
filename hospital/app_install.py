"""Public installation metadata; the installed app retains normal authentication."""
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, JsonResponse
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_GET


@require_GET
def app_manifest(request):
    scope = reverse('app_manifest').rsplit('/', 1)[0] + '/'
    response = JsonResponse({
        'id': scope,
        'name': 'AL-JUMIRA Hospital',
        'short_name': 'Al-Jumira',
        'description': 'Al-Jumira Hospital management workspace',
        'lang': 'en',
        'start_url': reverse('dashboard'),
        'scope': scope,
        'display': 'standalone',
        'background_color': '#ffffff',
        'theme_color': '#10386f',
        'icons': [
            {'src': static(f'pwa/hospital-{size}.png'), 'sizes': f'{size}x{size}',
             'type': 'image/png', 'purpose': 'any maskable'}
            for size in (192, 512)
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
