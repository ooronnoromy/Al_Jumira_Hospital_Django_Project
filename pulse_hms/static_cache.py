"""Let browsers keep development static files between page switches.

With DEBUG on, WhiteNoise sends ``Cache-Control: max-age=0``, so every workspace
page switch re-validates 10-20 stylesheets/scripts plus the icon fonts against the
single-process dev server before the page can paint. Hospital CSS/JS URLs already
carry ``rev=<file mtime>`` (``hospital.compat.url_for``), so an edited file gets a
new URL; those, and the never-edited vendored Font Awesome files, can be cached
outright. Production is untouched: its manifest storage hashes file names and
WhiteNoise already marks them immutable.
"""
from django.conf import settings

LONG_CACHE = 'public, max-age=31536000, immutable'


class DevelopmentStaticCacheMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.prefix = settings.STATIC_URL
        self.vendor = self.prefix + 'vendor/'

    def __call__(self, request):
        response = self.get_response(request)
        if (settings.DEBUG and response.status_code == 200
                and request.path.startswith(self.prefix)
                and ('rev' in request.GET or request.path.startswith(self.vendor))):
            response['Cache-Control'] = LONG_CACHE
        return response
