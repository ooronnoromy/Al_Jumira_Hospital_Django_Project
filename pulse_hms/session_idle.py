"""Sign people out after a period without activity (default 30 minutes).

Two layers:
* Server: SessionIdleMiddleware ends a signed-in session when no request arrived for
  SESSION_IDLE_SECONDS (a closed tab or a computer left off).
* Browser: static/session-idle.js watches real keyboard/mouse/touch activity on workspace
  pages, because background polling (registration list, queues, bed board) keeps sending
  requests. It warns two minutes early, then POSTs to idle_sign_out.

Guest booking receipts (care:guest_key) survive, exactly as with a normal sign-out.
Set SESSION_IDLE_MINUTES=0 to disable.
"""
import time

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.http import require_GET, require_POST

LAST_ACTIVITY_KEY = 'idle:last'
# Polled by open workspace windows, so these requests are not activity.
BACKGROUND_PATHS = ('/notifications/feed', '/devices/dashboard/feed')
SIGNED_IN_KEYS = ('care:uid', 'user_id', 'role', 'patient_portal_identity')
STAFF_KEYS = ('care:uid', 'user_id', 'role')


def idle_limit():
    return int(getattr(settings, 'SESSION_IDLE_SECONDS', 0) or 0)


def signed_in(session):
    return any(key in session for key in SIGNED_IN_KEYS)


def end_session(request, notice=True):
    """Flush the session like the normal sign-out, keeping only the guest receipt key."""
    was_staff = any(key in request.session for key in STAFF_KEYS)
    guest = request.session.get('care:guest_key')
    request.session.flush()
    if guest:
        request.session['care:guest_key'] = guest
    if notice and was_staff:
        minutes = max(1, idle_limit() // 60)
        messages.add_message(request, messages.ERROR,
                             f'You were signed out after {minutes} minutes without activity. Please sign in again.',
                             extra_tags='care-error')


class SessionIdleMiddleware:
    """Must run after SessionMiddleware and MessageMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        limit = idle_limit()
        session = getattr(request, 'session', None)
        if limit and session is not None and signed_in(session):
            now = int(time.time())
            last = session.get(LAST_ACTIVITY_KEY)
            if isinstance(last, (int, float)) and now - last > limit:
                end_session(request)
            elif last is None or not request.path.endswith(BACKGROUND_PATHS):
                session[LAST_ACTIVITY_KEY] = now
        if session is not None and session.get('user_id'):
            from hospital.login_devices import note_device
            note_device(request)
        return self.get_response(request)


@require_GET
def keep_alive(request):
    """Called by session-idle.js while someone is working without saving anything."""
    if not signed_in(request.session):
        return JsonResponse({'ok': False}, status=401)
    return JsonResponse({'ok': True, 'idle_seconds': idle_limit(), 'csrf_token': get_token(request)})


@require_POST
def idle_sign_out(request):
    """End the session after the browser saw no activity for the idle limit (CSRF protected)."""
    if signed_in(request.session):
        end_session(request)
    return HttpResponse(status=204)
