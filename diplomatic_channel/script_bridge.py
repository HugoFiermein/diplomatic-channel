"""HOI4 1.20.2: scripted GUI -> game.log -> manual run dc_reply.txt -> GUI."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
import time

from . import probe_countries as countries
from .adapter import LogTail, parse_line
from .core import Rejected
from .discovery import discover_install
from .script_panel import stage


def ack_marker(event):
    # run strips quotes: '=' inside a log value is parsed as another effect.
    s = event.selection
    return f'DC_ACK|{s.campaign}|{s.player}|{event.day}|{s.target}|{s.revision}'


CARD_INTENTS = ('non_aggression', 'supplies')
INTENTS = ('connection', 'relations') + CARD_INTENTS
EVIDENCE = frozenset(('db', 'da', 'rb', 'ra'))
REQUEST_FLAGS = {'non_aggression': 'dc_request_pact', 'supplies': 'dc_request_supply',
                 'relations': 'dc_request_relations'}


def intent_guard(intent):
    if intent == 'connection':
        return ' '.join(f'NOT={{has_country_flag={flag}}}' for flag in REQUEST_FLAGS.values())
    return f'has_country_flag={REQUEST_FLAGS[intent]}'


def reply(event, intent, *, explicit=False):
    s = event.selection
    # A relations reply is computed by the engine from game state; it never makes a card.
    status = ('dc_offer' if intent in CARD_INTENTS else
              'dc_relations' if intent == 'relations' else 'dc_connected')
    guard_flag = f' {intent_guard(intent)}' if explicit else ''
    # This file can publish a card, never accept it or execute a deal.
    guard = ' '.join(countries.selection_guard(s).split()).replace(' = ', '=')
    return (f'eval_effect if={{limit={{tag={s.player} is_ai=no '
            f'has_country_flag=dc_local_open has_country_flag=dc_waiting{guard_flag} '
            f'check_variable={{dc_day={event.day}}} {guard} }} '
            f'clr_country_flag=dc_waiting set_country_flag={status} '
            f'add_to_variable={{dc_local_dirty=1}} log="{ack_marker(event)}"}}\n')


CORRELATION = ('campaign', 'tag', 'target', 'day', 'revision')


def correlation(source):
    return {key: source[key] for key in CORRELATION}


def offer_of(event, intent):
    s = event.selection
    return dict(kind=intent, campaign=s.campaign, tag=s.player, target=s.target,
                day=str(event.day), revision=str(s.revision))


class ScriptBridge:
    def __init__(self, log, path, *, pact=False, deliver=None):
        self.deliver = deliver
        self.tail = LogTail(log)
        stat = self.tail.path.stat()
        self.tail.identity = (stat.st_dev, stat.st_ino)
        self.path = path
        if path.exists():
            raise Rejected('install_conflict')
        self.pact = pact
        self.load = self.pending = self.payload = self.offer = None
        self.pending_intent = 'connection'
        self.revision = 0

    def retire(self):
        if self.payload is not None and self.path.exists():
            if self.path.read_bytes() != self.payload:
                raise Rejected('install_conflict')
            self.path.unlink()
        self.pending = self.payload = self.offer = None
        self.pending_intent = 'connection'

    def publish(self, event, intent=None):
        explicit = intent is not None
        mode = intent if explicit else ('non_aggression' if self.pact else 'connection')
        data = reply(event, mode, explicit=explicit).encode('ascii')
        with tempfile.TemporaryDirectory(dir=self.path.parent) as tmp:
            src = Path(tmp) / 'reply'
            src.write_bytes(data)
            # Atomic publication without replacing a pre-existing command file.
            os.link(src, self.path)
        self.pending, self.payload = event, data
        self.pending_intent = mode

    def poll(self):
        reset, lines = self.tail.read()
        if reset or not self.tail.path.is_file():
            self.load = None
            self.retire()
            raise Rejected('bridge_unverified')
        events = []
        for line in lines:
            if any(x in line for x in ('Resetting game', 'Executing History from', 'Launching SINGLEPLAYER', 'DC_LOAD|')):
                self.retire()
                events.clear()
                self.load = None
                self.revision = 0
            if self.pending and re.search(r'\b' + re.escape(ack_marker(self.pending)) + r'\r?$', line):
                event, intent = self.pending, self.pending_intent
                self.retire()
                if intent in CARD_INTENTS:
                    self.offer = offer_of(event, intent)
                events.append('ack')
                continue
            parsed = parse_line(line)
            if not parsed:
                continue
            kind, fields = parsed
            if kind == 'LOAD' and set(fields) == {'campaign', 'tag', 'day'}:
                if re.fullmatch(r'[0-9]{1,7}', fields['day']):
                    self.load = fields
                continue
            if not self.load or any(fields.get(k) != self.load[k] for k in ('campaign', 'tag')):
                continue
            if kind == 'RESULT' and self.offer:
                status = fields.pop('status', None)
                result_kind = fields.pop('kind', None)
                evidence = {k: v for k, v in fields.items() if k not in CORRELATION}
                if (result_kind == self.offer['kind'] and status in ('verified', 'invalid', 'uncertain')
                        and correlation(fields) == correlation(self.offer)
                        and all(k in EVIDENCE and re.fullmatch(r'[0-9]{1,9}', v)
                                for k, v in evidence.items())):
                    events.append(status)
                    self.offer = None
                continue
            if kind == 'PROBE' and fields.get('op') == 'cancel':
                try:
                    countries.validate_event(dict(fields, op='select'))
                except Rejected:
                    continue
                active = self.offer
                if self.pending:
                    active = offer_of(self.pending, self.pending_intent)
                if active is not None and correlation(fields) == correlation(active):
                    self.retire()
                    if 'published' in events:
                        events.remove('published')
                    events.append('cancelled')
                continue
            if kind != 'PROBE' or fields.get('op') not in ('send', 'select'):
                continue
            intent = fields.get('intent')
            if 'intent' in fields and (fields['op'] != 'send' or intent not in INTENTS):
                continue
            try:
                event = countries.validate_event({k: v for k, v in fields.items() if k != 'intent'})
            except Rejected:
                continue
            if event.selection.revision > self.revision and event.day >= int(self.load['day']):
                self.retire()
                if 'published' in events:
                    events.remove('published')
                self.revision = event.selection.revision
                if event.op == 'send':
                    self.publish(event, intent)
                    events.append('published')
        # One attempt per published revision, only after the whole batch: a cancel or
        # reload in the same batch has already retired the file. Never retried.
        if self.deliver and self.pending and 'published' in events:
            try:
                self.deliver()
                events.append('delivered')
            except Rejected as error:
                events.append(f'delivery_failed:{error.args[0]}')
        return events


def check_profile(user):
    game, version = discover_install()
    if not game or version != '1.20.2.0':
        raise Rejected('unsupported_version', version=version)
    if user.resolve().name != 'HOI4-DC-Test-User':
        raise Rejected('install_conflict')
    mods = json.loads((user / 'dlc_load.json').read_text(encoding='utf-8-sig'))
    if not isinstance(mods, dict) or mods.get('enabled_mods') != ['mod/dc_script_bridge.mod']:
        raise Rejected('bad_mods')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--stage', type=Path, help='Create a new mod directory and sibling .mod descriptor')
    mode.add_argument('--userdir', type=Path, help='Watch the isolated profile before loading a campaign')
    parser.add_argument('--pact', action='store_true', help='Legacy fallback for old request events without an in-game intent')
    parser.add_argument('--auto-run', action='store_true',
                        help='Type run dc_reply.txt once per request while the game window is in the foreground')
    args = parser.parse_args()
    if args.stage:
        target = args.stage.resolve()
        descriptor = target.with_suffix('.mod')
        if target.name != 'dc_script_bridge' or descriptor.exists() or args.pact:
            parser.error('Use --stage <new directory>/dc_script_bridge without --pact')
        stage(target)
        with descriptor.open('x', encoding='utf-8') as out:
            out.write((target / 'descriptor.mod').read_text() + 'path="mod/dc_script_bridge"\n')
        print(descriptor)
        return
    user = args.userdir.resolve()
    check_profile(user)
    deliver = None
    if args.auto_run:
        from .console_run import ConsoleRun, user32
        deliver = ConsoleRun(user32()).send
    bridge = ScriptBridge(user / 'logs/game.log', user / 'dc_reply.txt', pact=args.pact, deliver=deliver)
    print('Waiting for DC_LOAD:', 'pact' if args.pact else 'connection check', flush=True)
    try:
        while True:
            for event in bridge.poll():
                print(event, flush=True)
            time.sleep(.2)
    finally:
        bridge.retire()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
