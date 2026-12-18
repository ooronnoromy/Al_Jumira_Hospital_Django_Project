"""Server-side verification for the shared sign-in form."""
import json
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings


def turnstile_required(hostname, remote_addr):
    """Keep local debug sign-in independent of Cloudflare availability."""
    loopback_hosts = {'localhost', '127.0.0.1', '::1'}
    return not (
        settings.DEBUG
        and not settings.PRODUCTION
        and hostname in loopback_hosts
        and remote_addr in {'127.0.0.1', '::1'}
    )


def verify_turnstile(token, hostname):
    if not settings.TURNSTILE_SECRET_KEY or not token or len(token) > 2048:
        return False
    body = urlencode({
        'secret': settings.TURNSTILE_SECRET_KEY,
        'response': token,
    }).encode('utf-8')
    verification = Request(
        'https://challenges.cloudflare.com/turnstile/v0/siteverify',
        data=body,
        headers={'Content-Type': 'application/x-www-form-urlencoded'},
        method='POST',
    )
    try:
        with urlopen(verification, timeout=5) as response:
            result = json.load(response)
    except (URLError, OSError, ValueError):
        return False
    return (
        isinstance(result, dict)
        and result.get('success') is True
        and result.get('action') == 'login'
        and result.get('hostname') == hostname
    )
