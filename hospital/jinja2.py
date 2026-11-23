from jinja2 import Environment
from django.templatetags.static import static
from .compat import request, session, url_for

def _session_idle():
    """Settings for static/session-idle.js, or None when disabled or its routes are not installed."""
    from django.conf import settings
    from django.urls import NoReverseMatch, reverse
    seconds = int(getattr(settings, 'SESSION_IDLE_SECONDS', 0) or 0)
    if not seconds:
        return None
    try:
        return {'seconds': seconds, 'keepalive_url': reverse('session_keep_alive'),
                'signout_url': reverse('session_idle_sign_out'),
                'login_url': reverse('care:login') + '?workspace=hospital'}
    except NoReverseMatch:
        return None


def environment(**options):
    env = Environment(**options)
    env.globals.update({
        'url_for': url_for,
        'request': request,
        'session': session,
        'static': static,
        'session_idle': _session_idle,
    })
    try:
        from . import legacy_views
        env.globals.update(legacy_views.inject_permission_helpers())
    except Exception:
        pass
    return env
