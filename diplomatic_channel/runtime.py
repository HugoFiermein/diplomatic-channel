"""Game-log ingestion and verified execution; all engine calls are on the UI thread."""
import re
import time
import uuid

from .adapter import detect_profile, parse_line
from .gameplay import compile_action
from .core import Rejected, parties


class Runtime:
    def __init__(self, engine, settings, userdir, version, bridge):
        self.engine, self.settings, self.userdir, self.version, self.bridge = engine, settings, userdir, version, bridge
        self.nations = {}
        self.pending_nations = {}
        self.snapshot = None
        self.pending_snapshot = None
        self.ready = False
        self.session = uuid.uuid4().hex
        self.received_at = 0
        self.letters = []
        self.profile = detect_profile(userdir, version, settings.values['profile'])

    def invalidate(self):
        self.ready = False
        self.session = uuid.uuid4().hex
        self.nations = {}
        self.pending_nations = {}
        self.snapshot = None
        self.pending_snapshot = None
        self.letters = []
        if self.engine.campaign:
            self.engine.bind(self.engine.campaign, self.engine.player, self.engine.day, self.session)

    def feed(self, line):
        if any(marker in line for marker in ('Resetting game', 'Executing History from', 'Launching SINGLEPLAYER', 'DC_LOAD|')):
            self.invalidate()
            return 'loaded'
        parsed = parse_line(line)
        if parsed is None:
            return None
        kind, f = parsed
        try:
            if kind == 'STATE':
                if not re.fullmatch(r'\d{6}-\d{6}', f['campaign']) or not re.fullmatch(r'[A-Z][A-Z0-9]{2}', f['tag']):
                    return None
                day = int(f['day'])
                if not 0 <= day <= 2000000:
                    return None
                if self.snapshot and (f['campaign'] != self.snapshot['campaign'] or day < int(self.snapshot['day'])):
                    self.invalidate()
                self.pending_snapshot = f
                self.pending_nations = {}
            elif kind == 'NATION' and self.pending_snapshot:
                if re.fullmatch(r'[A-Z][A-Z0-9]{2}', f['tag']):
                    self.pending_nations[f['tag']] = {k: v for k, v in f.items() if k in ('tag', 'name', 'leader', 'stability', 'war', 'war_with_player', 'faction_with_player', 'neighbor')}
            elif kind == 'END' and self.pending_snapshot and all(f.get(k) == self.pending_snapshot[k] for k in ('campaign', 'day')):
                s = self.pending_snapshot
                self.engine.bind(s['campaign'], s['tag'], int(s['day']), self.session)
                self.snapshot, self.nations = s, self.pending_nations
                self.pending_snapshot = None
                self.received_at = time.monotonic()
            elif kind == 'OPEN' and self.snapshot and f['campaign'] == self.snapshot['campaign']:
                self.ready = True
                self.profile = detect_profile(self.userdir, self.version, self.settings.values['profile'])
                return 'open'
            elif kind == 'RESULT' and self.engine.campaign:
                self.engine.receipt(f)
                return 'receipt'
            elif kind == 'EVENT' and self.ready and f['campaign'] == self.engine.campaign and f.get('kind') == 'war':
                self.engine.initiative = self.settings.values['initiative']
                event_id = ':'.join((f['seq'], f['sender'], f['kind']))
                if self.engine.event(event_id, f['sender'], f['kind'], int(f['day'])):
                    self.letters.append(dict(sender=f['sender'], kind=f['kind'], day=int(f['day']), session=self.session))
                    return 'event'
        except (KeyError, ValueError, TypeError):
            return None
        return None

    def facts(self, members):
        self.profile = detect_profile(self.userdir, self.version, self.settings.values['profile'])
        return dict(date=self.snapshot.get('date') if self.snapshot else None, day=self.engine.day,
                    countries={m: self.nations[m] for m in members if m in self.nations},
                    allowed_equipment=list(self.profile.equipment) if self.ready and self.profile.writable else [],
                    stockpiles='unknown; rechecked by the game before direct delivery',
                    unavailable=['economy', 'frontlines', 'stockpile quantities', 'ideology', 'relations not explicitly exported'])

    def execute(self, deal_id):
        if not self.ready or not self.snapshot or time.monotonic()-self.received_at > 1800:
            raise Rejected('bridge_unverified')
        self.profile = detect_profile(self.userdir, self.version, self.settings.values['profile'])
        d = self.engine.deal(deal_id)
        if any(c not in self.nations for c in parties(d)):
            raise Rejected('no_country')
        # The same-day engine guard is refreshed only at explicit execution, not by model output.
        command = compile_action(d | dict(day=self.engine.day), self.profile)
        self.bridge.preflight()
        self.engine.submit(deal_id)
        try:
            self.bridge.execute(command)
        except Exception:
            pending = self.engine.deal(deal_id)
            pending['status'] = 'uncertain'
            with self.engine.db:
                self.engine._save(pending)
            raise
