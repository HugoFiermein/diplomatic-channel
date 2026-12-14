"""Offline API configuration; credentials stay in the existing DPAPI store.

Key and settings writes are not one transaction. On an origin change, first
persist an empty URL/model, then the key, then the final configuration. A failed
change stays disabled and requires an explicit key to recover. On the same
origin, a successful key write is not rolled back if settings saving fails.
Call only while provider requests and other settings writers are stopped.
"""
import unicodedata
from urllib.parse import urlsplit

from . import secrets
from .core import Rejected
from .provider import validate_api_options, validate_url
from .settings import Settings


MAX_URL_LENGTH = 2048
MAX_MODEL_LENGTH = 200
MAX_KEY_LENGTH = 4096


def _has_controls(text):
    return any(unicodedata.category(char).startswith('C') for char in text)


def _url(value):
    if (not isinstance(value, str) or not value or len(value) > MAX_URL_LENGTH
            or _has_controls(value) or any(char.isspace() for char in value)
            or '\\' in value or '?' in value or '#' in value):
        raise Rejected('api_config')
    value = validate_url(value)
    parsed = urlsplit(value)
    if parsed.username is not None or parsed.password is not None:
        raise Rejected('api_config')
    return value


def _origin(url):
    parsed = urlsplit(_url(url))
    return parsed.scheme, parsed.hostname, parsed.port or 443


def _key(value):
    if (not isinstance(value, str) or not value or len(value) > MAX_KEY_LENGTH
            or _has_controls(value) or any(char.isspace() for char in value)):
        raise Rejected('api_config')
    return value


def configure(settings: Settings, base_url, model, key=None, *, api_format=None, favorability=None,
              key_loader=None, key_saver=None):
    """Save validated input and return only ``base_url`` and ``model``.

    ``None``/empty key preserves a valid existing key, on the same origin only.
    Dependency injection follows secrets.load_key(settings)/save_key(settings,
    key). All failures are reported as Rejected('api_config'), without details.
    No connection, DNS or HTTP checks are performed.
    """
    try:
        if api_format is None:
            api_format = settings.values.get('api_format', 'openai')
        if favorability is None:
            favorability = settings.values.get('favorability', 50)
        if isinstance(favorability, str):
            if _has_controls(favorability) or len(favorability) > 32:
                raise Rejected('api_config')
            favorability = float(favorability.strip())
        api_format, favorability = validate_api_options(api_format, favorability)
        base_url = _url(base_url)
        if (not isinstance(model, str) or not model.strip() or len(model) > MAX_MODEL_LENGTH
                or _has_controls(model)):
            raise Rejected('api_config')
        model = model.strip()
        replace_key = key is not None and key != ''
        if replace_key:
            _key(key)
        try:
            same_origin = _origin(settings.values.get('base_url')) == _origin(base_url)
        except (Rejected, ValueError, TypeError):
            same_origin = False
        if not replace_key:
            if not same_origin:
                raise Rejected('api_config')
            _key((key_loader or secrets.load_key)(settings))
    except Exception:
        raise Rejected('api_config') from None

    previous = dict(settings.values)
    safe_values = previous
    try:
        if not same_origin:
            # Empty origin also prevents re-enabling an uncertain key after failure.
            disabled = previous | dict(base_url='', model='')
            settings.values = disabled
            settings.save()
            safe_values = disabled
        if replace_key:
            (key_saver or secrets.save_key)(settings, key)
        settings.values = previous | dict(base_url=base_url, model=model, api_format=api_format, favorability=favorability)
        settings.save()
    except Exception:
        settings.values = safe_values
        raise Rejected('api_config') from None
    return dict(base_url=base_url, model=model)
