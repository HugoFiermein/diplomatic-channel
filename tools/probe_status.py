"""Read-only, bounded HOI4 diagnostics. Only the local cursor file is written."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    'campaign': r'[0-9]{6}-[0-9]{6}',
    **dict.fromkeys(('tag', 'target', 'donor', 'recipient', 'sender'), r'[A-Z][A-Z0-9]{2}'),
    **dict.fromkeys(('day', 'revision', 'seq'), r'[0-9]{1,7}'),
    **dict.fromkeys(('save', 'epoch'), r'[1-9][0-9]{0,5}|1000000'),
    'turn': r'0|[1-9][0-9]{0,5}|1000000',
    **dict.fromkeys(('db', 'da', 'rb', 'ra'), r'-?[0-9]{1,12}(?:\.[0-9]{1,6})?'),
    'id': r'[a-f0-9]{32}', 'offer': r'[0-9]{1,6}-[0-9]{1,6}',
    'op': r'select|send|confirm|config|config_open|config_refresh|config_close|panel_close|key_show|key_hide',
    'status': r'applied|stock|stale', 'format': r'openai|anthropic',
    'date': r'[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2}', 'kind': r'war',
}


def event(line):
    match = re.search(r'\bDC_(LOAD|STATE|END|OPEN|PROBE|RESULT|EVENT)\|([^\r\n]*)', line)
    if match:
        result = {'kind': match[1]}
        for item in match[2].split('|'):
            key, sep, value = item.partition('=')
            if sep and key in FIELDS and re.fullmatch(FIELDS[key], value):
                result['event_kind' if key == 'kind' else key] = value
        return result
    if 'slider_diag ' in line:
        values = dict(re.findall(r'\b(kind|role|gen|frame|thread|live|active)=([0-9]{1,12})\b', line))
        if values:
            if 'kind' in values:
                values['diagnostic_kind'] = values.pop('kind')
            return {'kind': 'slider_diag', **values}
    return None


def checkpoint(stream, path, offset, dropping=False):
    stat = os.fstat(stream.fileno())
    stream.seek(max(0, offset - 64))
    anchor = hashlib.sha256(stream.read(min(offset, 64))).hexdigest()
    return dict(path=str(path.resolve()), identity=f'{stat.st_dev}:{stat.st_ino}',
                offset=offset, anchor=anchor, dropping=dropping)


def scan_log(path, previous, *, errors=False, baseline=False, limit=25, max_bytes=65536):
    path = Path(path)
    result = dict(status='ok', events=[], new_lines=0, fingerprints=[], reset=False,
                  skipped_bytes=0, partial_line=False, pending_bytes=0, read_bytes=0)
    try:
        stream = path.open('rb')
    except FileNotFoundError:
        result['status'] = 'missing'
        return result, previous
    except OSError:
        result['status'] = 'unreadable'
        return result, previous
    with stream:
        stat = os.fstat(stream.fileno())
        size = stat.st_size
        offset = previous.get('offset', 0)
        dropping = previous.get('dropping', False)
        if previous:
            current = checkpoint(stream, path, min(offset, size))
            if any(current[key] != previous.get(key) for key in ('path', 'identity', 'anchor')) or offset > size:
                offset, dropping = 0, False
                result['reset'] = True
        if baseline:
            result['skipped_bytes'] = size
            stream.seek(max(0, size - 1))
            dropping = size > 0 and stream.read(1) != b'\n'
            return result, checkpoint(stream, path, size, dropping)
        if not previous and size > max_bytes:
            offset = size - max_bytes
            stream.seek(offset - 1)
            dropping = stream.read(1) != b'\n'
            result['skipped_bytes'] = offset
        stream.seek(offset)
        data = stream.read(max_bytes)
        result['read_bytes'] = len(data)
        position = 0
        for raw in data.splitlines(keepends=True):
            complete = raw.endswith(b'\n')
            if not complete:
                result['partial_line'] = True
                if dropping or len(data) == max_bytes:
                    position += len(raw)
                    dropping = True
                    result['skipped_bytes'] += len(raw)
                break
            if dropping:
                position += len(raw)
                result['skipped_bytes'] += len(raw)
                dropping = False
                continue
            parsed = None if errors else event(raw.decode('utf-8-sig', errors='replace'))
            if parsed and len(result['events']) == limit:
                break
            position += len(raw)
            if not raw.strip():
                continue
            result['new_lines'] += 1
            if errors:
                fingerprint = hashlib.sha256(raw.strip()).hexdigest()[:16]
                if fingerprint not in result['fingerprints'] and len(result['fingerprints']) < limit:
                    result['fingerprints'].append(fingerprint)
            elif parsed:
                result['events'].append(parsed)
        offset += position
        result['pending_bytes'] = max(0, size - offset)
        return result, checkpoint(stream, path, offset, dropping)


def window_status():
    if sys.platform != 'win32':
        return dict(status='unsupported', windows=[])
    from ctypes import wintypes as w
    user = ctypes.WinDLL('user32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumWindows.argtypes = [callback_type, w.LPARAM]
    user.EnumWindows.restype = w.BOOL
    user.GetForegroundWindow.restype = w.HWND
    user.IsWindowVisible.argtypes = [w.HWND]
    user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    foreground = user.GetForegroundWindow()
    windows = []

    @callback_type
    def visit(hwnd, _):
        if user.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(512)
            user.GetWindowTextW(hwnd, title, len(title))
            if 'Hearts of Iron IV' in title.value:
                pid = w.DWORD()
                user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                windows.append(dict(pid=pid.value, hwnd=hwnd, foreground=hwnd == foreground))
        return True

    ok = user.EnumWindows(visit, 0)
    return dict(status='ok' if ok else 'unknown', windows=windows)


def load_cursor(path):
    if not path.exists():
        return {}
    with path.open('rb') as stream:
        raw = stream.read(65537)
    try:
        data = json.loads(raw) if len(raw) <= 65536 else None
        if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('logs'), dict):
            raise ValueError()
        for entry in data['logs'].values():
            if not isinstance(entry, dict):
                raise ValueError()
            if not entry:
                continue
            if (type(entry.get('offset')) is not int or entry['offset'] < 0
                    or not isinstance(entry.get('path'), str)
                    or not isinstance(entry.get('identity'), str)
                    or not isinstance(entry.get('anchor'), str)
                    or not re.fullmatch('[a-f0-9]{64}', entry['anchor'])
                    or type(entry.get('dropping')) is not bool):
                raise ValueError()
        return data['logs']
    except (ValueError, TypeError, UnicodeError):
        raise ValueError('invalid_cursor') from None


def save_cursor(path, logs):
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
            name = stream.name
            json.dump(dict(version=1, logs=logs), stream, separators=(',', ':'))
        os.replace(name, path)
    finally:
        if name and Path(name).exists():
            Path(name).unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--userdir', type=Path, default=Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HOI4-DC-Test-User')
    parser.add_argument('--cursor', type=Path, default=ROOT / 'local/native-probe/diagnostics/cursor.json')
    parser.add_argument('--bridge-log', type=Path)
    parser.add_argument('--worker-error', type=Path)
    parser.add_argument('--baseline', action='store_true', help='Start at EOF; existing contents are not checked.')
    args = parser.parse_args()
    sources = dict(game=(args.userdir / 'logs/game.log', False), error=(args.userdir / 'logs/error.log', True))
    if args.bridge_log:
        sources['bridge'] = (args.bridge_log, False)
    if args.worker_error:
        sources['worker_error'] = (args.worker_error, True)
    try:
        if any(args.cursor.resolve() == path.resolve() for path, _ in sources.values()):
            raise ValueError('cursor_is_source')
        previous = load_cursor(args.cursor)
        logs, cursors = {}, {}
        for name, (path, errors) in sources.items():
            logs[name], cursors[name] = scan_log(path, previous.get(name, {}), errors=errors, baseline=args.baseline)
        result = dict(read_only=True, baseline=args.baseline, window=window_status(), logs=logs,
                      limitations=['Log events are historical observations, not live GUI state or visual verification.',
                                   'No bridge calls, game input, settings, secrets or save files are accessed.'])
        save_cursor(args.cursor, cursors)
        print(json.dumps(result, ensure_ascii=True, separators=(',', ':')))
        return 0
    except (ValueError, OSError) as error:
        print(json.dumps(dict(error=str(error) if isinstance(error, ValueError) else 'diagnostics_io_error')))
        return 2


if __name__ == '__main__':
    sys.exit(main())
