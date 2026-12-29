"""Server-side verification for the shared sign-in form."""
import ipaddress
import json
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings


def _on_hospital_lan(hostname, remote_addr):
    """A private-network visitor using a configured LAN server name (settings.LAN_SIGN_IN_HOSTS)."""
    if not hostname or hostname.lower() not in settings.LAN_SIGN_IN_HOSTS:
        return False
    try:
        return ipaddress.ip_address(remote_addr or '').is_private
    except ValueError:
        return False


def turnstile_required(hostname, remote_addr):
    """Keep local debug and hospital LAN sign-in independent of Cloudflare availability."""
    if _on_hospital_lan(hostname, remote_addr):
        return False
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
