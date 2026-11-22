"""Small request-level security middleware shared by both applications."""
import ipaddress
import time

from django.http import HttpResponse

PERMISSIONS_POLICY = 'camera=(), microphone=(), geolocation=(), payment=(), usb=()'
BASELINE_CSP = "base-uri 'self'; object-src 'none'; form-action 'self'"
ADMIN_LOGIN_PATH ='/admin/login/'
ADMIN_LOGIN_LIMIT = 10
ADMIN_LOGIN_WINDOW = 900


class ForwardedClientIPMiddleware:
    """Use the visitor's address when the app runs behind one trusted reverse proxy.

    On Railway, gunicorn's peer is the edge proxy, so REMOTE_ADDR is the same for every
    visitor and per-IP login limits become one shared bucket. The right-most
    X-Forwarded-For entry is the one written by the trusted proxy; entries to its left
    are supplied by the client and are ignored. Enabled only by TRUST_PROXY_FORWARDED_FOR.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        candidate = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[-1].strip()
        if candidate:
            try:
                ipaddress.ip_address(candidate)
            except ValueError:
                pass
            else:
                request.META['REMOTE_ADDR'] = candidate
        return self.get_response(request)


class SecurityHeadersMiddleware:
    """Limit Django admin password guessing and send headers Django does not set itself."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == 'POST' and request.path == ADMIN_LOGIN_PATH:
            response = self.admin_login(request)
        else:
            response = self.get_response(request)
        response.headers.setdefault('Permissions-Policy', PERMISSIONS_POLICY)
        if response.get('Content-Type', '').startswith('text/html') and not 300 <= response.status_code < 400:
            # Hospital pages rely on inline scripts, so script-src stays open; these
            # directives still block <base> hijacking, plugins and off-site form posts.
            # Pages with their own complete policy (the Care site) are left unchanged.
            policy = response.get('Content-Security-Policy', '')
            if 'base-uri' not in policy:
                response['Content-Security-Policy'] = '; '.join(filter(None, [policy.strip().rstrip(';'), BASELINE_CSP]))
        return response

    def admin_login(self, request):
        from care.models import LoginAttempt

        key = 'django-admin:' + request.META.get('REMOTE_ADDR', 'local')
        now = time.time()
        attempt = LoginAttempt.objects.filter(pk=key).first()
        if attempt and attempt.count >= ADMIN_LOGIN_LIMIT and attempt.until > now:
            return HttpResponse('Too many sign-in attempts. Please try again in 15 minutes.',
                                status=429, content_type='text/plain; charset=utf-8')
        response = self.get_response(request)
        if response.status_code == 302:  # Django admin redirects only after a successful sign-in.
            LoginAttempt.objects.filter(pk=key).delete()
        elif response.status_code == 200:  # The form is shown again after a rejected password.
            count = attempt.count + 1 if attempt and attempt.until > now else 1
            LoginAttempt.objects.update_or_create(pk=key, defaults={'count': count, 'until': now + ADMIN_LOGIN_WINDOW})
        return response
