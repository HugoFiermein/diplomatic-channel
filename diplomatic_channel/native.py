"""Typed access to a local native bridge. Never sends keyboard input or model commands."""
import math
import re

from .core import Rejected


def unescape(text):
    return re.sub(r'\\(.)', lambda m: '\n' if m[1] == 'n' else m[1], text)


class NativeBridge:
    def __init__(self, send):
        self.send = send

    def _request(self, command):
        if '\n' in command or '\r' in command or '\0' in command or len(command.encode('utf-8')) > 60000:
            raise Rejected('unsafe_input')
        try:
            replies = self.send(command)
        except Exception:
            raise Rejected('bridge_unverified') from None
        if (not isinstance(replies, (list, tuple)) or len(replies) != 1 or
                not isinstance(replies[0], str) or not replies[0].startswith('OK ')):
            raise Rejected('bridge_unverified')
        return replies[0][3:]

    def _name(self, name):
        if (name in ('dc_local_api_key', 'dc_local_api_key_current') or
                not isinstance(name, str) or not re.fullmatch(r'dc_local_[a-z_]{1,40}', name)):
            raise Rejected('invalid_id')
        return name

    def input(self, name):
        text = unescape(self._request('bridge.editbox ' + self._name(name)))
        if len(text) > 8000:
            raise Rejected('bad_message')
        return text

    def _chat_context(self, context):
        if (not isinstance(context, tuple) or len(context) != 7 or
                not isinstance(context[0], str) or not re.fullmatch(r'[0-9]{6}-[0-9]{6}', context[0]) or
                not isinstance(context[1], str) or not re.fullmatch(r'[A-Z][A-Z0-9]{2}', context[1]) or
                type(context[2]) is not int or not 0 <= context[2] <= 2_000_000 or
                not isinstance(context[3], str) or not re.fullmatch(r'[A-Z][A-Z0-9]{2}', context[3]) or
                not isinstance(context[4], str) or not re.fullmatch(r'[1-9][0-9]{0,5}|1000000', context[4]) or
                not isinstance(context[6], str) or not re.fullmatch(r'[1-9][0-9]{0,5}|1000000', context[6])):
            raise Rejected('unsafe_input')
        self._epoch(context[5])
        return ' '.join(map(str, context))

    def chat_read(self, context):
        text = unescape(self._request('bridge.chat.read ' + self._chat_context(context)))
        if not text or len(text.encode('utf-8')) > 8000 or '\0' in text:
            raise Rejected('bad_message')
        return text

    def chat_complete(self, context):
        if self._request('bridge.chat.complete ' + self._chat_context(context)) != 'completed':
            raise Rejected('bridge_unverified')

    def chat_release(self, context):
        if self._request('bridge.chat.release ' + self._chat_context(context)) != 'released':
            raise Rejected('bridge_unverified')

    def key_open(self, window, current):
        if (not isinstance(window, tuple) or len(window) != 4 or
                not re.fullmatch(r'[0-9]{6}-[0-9]{6}', str(window[1])) or
                not re.fullmatch(r'[A-Z][A-Z0-9]{2}', str(window[2])) or
                not re.fullmatch(r'[1-9][0-9]{0,5}|1000000', str(window[3]))):
            raise Rejected('unsafe_input')
        context = self._epoch(window[0]) + ' ' + ' '.join(window[1:])
        body = self._request('bridge.key.open ' + context + ' ' + self._key_hex(current))
        match = re.fullmatch(r'opened ([1-9][0-9]{0,19})', body)
        if match is None or int(match[1]) >= 2**64:
            raise Rejected('bridge_unverified')
        return int(match[1])

    def _key_hex(self, key):
        if not isinstance(key, str) or len(key.encode('utf-8')) > 4096 or any(ord(c) < 33 or c.isspace() for c in key):
            raise Rejected('api_config')
        return key.encode('utf-8').hex() or '-'

    def key_read(self, context):
        body = self._request('bridge.key.read_new ' + self._slider_context(context))
        match = re.fullmatch(r'key (-|(?:[0-9a-f]{2}){1,4096})', body)
        if match is None:
            raise Rejected('bridge_unverified')
        try:
            key = '' if match[1] == '-' else bytes.fromhex(match[1]).decode('utf-8')
            self._key_hex(key)
            return key
        except (ValueError, UnicodeError):
            raise Rejected('api_config') from None

    def key_finish(self, context, current, *, saved=True):
        mode = 'commit' if saved else 'refresh'
        if self._request('bridge.key.finish ' + self._slider_context(context) + ' ' + mode + ' ' + self._key_hex(current)) != 'updated':
            raise Rejected('bridge_unverified')

    def _epoch(self, epoch):
        if type(epoch) is not int or not 1 <= epoch <= 1_000_000:
            raise Rejected('unsafe_input')
        return str(epoch)

    def slider_load(self):
        body = self._request('bridge.slider.load')
        waiting = re.fullmatch(r'waiting (0|[1-9][0-9]{0,19})', body)
        if waiting and int(waiting[1]) <= 1_000_000:
            return (int(waiting[1]), None, None, None)
        loaded = re.fullmatch(r'load ([1-9][0-9]{0,19}) ([0-9]{6}-[0-9]{6}) '
                              r'([A-Z][A-Z0-9]{2}) (0|[1-9][0-9]{0,6})', body)
        if loaded and int(loaded[1]) <= 1_000_000 and int(loaded[4]) <= 2_000_000:
            return (int(loaded[1]), loaded[2], loaded[3], int(loaded[4]))
        raise Rejected('bridge_unverified')

    def slider_activate(self, epoch, session):
        if not isinstance(session, str) or not re.fullmatch(r'[0-9a-f]{32}', session):
            raise Rejected('unsafe_input')
        if self._request(f'bridge.slider.activate {self._epoch(epoch)} {session}') != 'activated':
            raise Rejected('bridge_unverified')

    def slider_bind(self, session, value, *, epoch=None):
        if (not isinstance(session, str) or not re.fullmatch(r'[0-9a-f]{32}', session)
                or type(value) not in (int, float) or not 0 <= value <= 100
                or not math.isfinite(value) or value != int(value)):
            raise Rejected('unsafe_input')
        suffix = '' if epoch is None else ' ' + self._epoch(epoch)
        if self._request(f'bridge.slider.bind {session} {int(value)}' + suffix) != 'bound':
            raise Rejected('bridge_unverified')

    def _slider_context(self, context):
        if (not isinstance(context, tuple) or len(context) != 6
                or not isinstance(context[0], str) or not re.fullmatch(r'[0-9]{6}-[0-9]{6}', context[0])
                or not isinstance(context[1], str) or not re.fullmatch(r'[A-Z][A-Z0-9]{2}', context[1])
                or type(context[2]) is not int or not 0 <= context[2] <= 2_000_000
                or not isinstance(context[3], str) or not re.fullmatch(r'[1-9][0-9]{0,5}|1000000', context[3])
                or not isinstance(context[4], str) or not re.fullmatch(r'[0-9a-f]{32}', context[4])
                or not isinstance(context[5], str) or not re.fullmatch(r'[1-9][0-9]{0,5}|1000000', context[5])):
            raise Rejected('unsafe_input')
        return ' '.join(map(str, context))

    def slider_release(self, context):
        suffix = self._slider_context(context)
        if self._request('bridge.slider.release ' + suffix) != 'released':
            raise Rejected('bridge_unverified')

    def slider_snapshot(self, context):
        suffix = self._slider_context(context)
        body = self._request('bridge.slider.snapshot ' + suffix)
        match = re.fullmatch(r'ready ([1-9][0-9]{0,19}) ([1-9][0-9]{0,19}) '
                             r'(0|[1-9][0-9]?|100) ' + re.escape(suffix), body)
        if match is None or any(int(value) > 2**64 - 1 for value in match.groups()[:2]):
            raise Rejected('bridge_unverified')
        return int(match[3])

    def clear(self, name):
        if self._request('bridge.editbox.set ' + self._name(name) + ' ') != 'cleared':
            raise Rejected('bridge_unverified')

    def display(self, key, text):
        if not isinstance(text, str) or len(text) > 12000:
            raise Rejected('bad_message')
        text = ''.join(c if c in '\n\t' or ord(c) >= 32 else ' ' for c in text)
        text = text.replace('\\', '/').replace('[', '(').replace(']', ')').replace('$', '').replace('§', '')
        text = text.replace('\t', ' ').replace('\n', r'\n')
        self._request('bridge.setloc ' + self._name(key) + ' ' + (text or ' '))

    def effect(self, compiled_script):
        # Only trusted fixed templates belong here; model replies go to display(), never effect().
        if not isinstance(compiled_script, str):
            raise Rejected('unsafe_input')
        body = self._request('bridge.query ' + compiled_script)
        return [unescape(line) for line in body.split('\x1e')] if body else []
