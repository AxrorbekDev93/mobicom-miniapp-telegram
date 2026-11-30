"""Strict metadata-only diagnostics; never retain bodies or header values."""
import re
from urllib.parse import urlsplit, urljoin
import requests

CONTEXT_HEADERS = ('user_id', 'filial_id', 'project_code', 'lang_code', 'Content-Type')
SAFE_SEGMENTS = {'login', 'login.html', 'auth', 'authentication', 'signin', 'signin.html',
                 'index.html', 'error', 'error.html', 'b', 'anor', 's', 'm'}


def safe_location(value, base):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = urlsplit(urljoin(base, value))
        # Never expose query, fragment, userinfo, route parameters or unknown segments.
        host = parsed.hostname or ''
        if not re.fullmatch(r'[a-zA-Z0-9.-]+', host):
            host = '[yashirilgan]'
        path = '/'.join(part if part in SAFE_SEGMENTS or part == '' else '[yashirilgan]'
                        for part in parsed.path.split('/'))
        return {'host': host, 'path': path or '/'}
    except ValueError:
        return {'host': '[yashirilgan]', 'path': '[yashirilgan]'}


def response_metadata(response, supplied_headers, base, data, json_ok):
    request = getattr(response, 'request', None)
    actual = isinstance(request, requests.PreparedRequest)
    headers = request.headers if actual else supplied_headers
    cookie = headers.get('Cookie', '')
    names = [part.split('=', 1)[0].strip() for part in cookie.split(';') if '=' in part]
    raw_type = response.headers.get('Content-Type', '')
    media = raw_type.split(';', 1)[0].strip().lower() if isinstance(raw_type, str) else ''
    if not re.fullmatch(r'[a-z0-9.+-]+/[a-z0-9.+-]+', media):
        media = '[noma’lum]'
    envelope = (json_ok and isinstance(data, list) and len(data) == 3 and data[0] == '(^_^)'
                and isinstance(data[1], dict) and isinstance(data[2], dict))
    is_html = False
    if not json_ok:
        # Look only at a short prefix for type classification; never return or log it.
        prefix = str(getattr(response, 'text', '')).lstrip()[:64].lower()
        is_html = prefix.startswith(('<!doctype html', '<html')) or media == 'text/html'
    return {
        'HTTP status': response.status_code,
        'Content-Type': media,
        'Redirect': response.status_code in [301, 302, 303, 307, 308],
        'Location': safe_location(response.headers.get('Location'), base),
        'Response turi': 'JSON' if json_ok else 'HTML' if is_html else 'noma’lum',
        'Model envelope': bool(envelope),
        'Session cookie yuborildi': 'JSESSIONID' in names,
        'Header manbasi': 'haqiqiy PreparedRequest' if actual else 'transportga berilgan headerlar',
        **{name + ' yuborildi': bool(headers.get(name)) for name in CONTEXT_HEADERS},
    }
