"""Negotiation domain. No game IDs, dates, ideologies or execution commands."""
import json
import re
import sqlite3
import time
import uuid


class Rejected(ValueError):
    def __init__(self, key, **values):
        super().__init__(key)
        self.key = key
        self.values = values


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_]{1,80}', value):
        raise Rejected('invalid_id')
    return value


def action(value):
    keys = {'kind', 'donor', 'recipient', 'equipment', 'quantity'}
    if not isinstance(value, dict) or set(value) != keys or value['kind'] != 'direct_delivery':
        raise Rejected('action_only')
    for key in ('donor', 'recipient', 'equipment'):
        identifier(value[key])
    if value['donor'] == value['recipient']:
        raise Rejected('same_parties')
    if type(value['quantity']) is not int or not 1 <= value['quantity'] <= 100000:
        raise Rejected('bad_quantity')
    return dict(value)


class Engine:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS rooms(id TEXT PRIMARY KEY, campaign TEXT, members TEXT, private INTEGER);
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, room TEXT, speaker TEXT, text TEXT);
        CREATE TABLE IF NOT EXISTS deals(id TEXT PRIMARY KEY, campaign TEXT, room TEXT, body TEXT);
        CREATE TABLE IF NOT EXISTS events(id TEXT, campaign TEXT, sender TEXT, kind TEXT, day INTEGER, shown INTEGER,
          PRIMARY KEY(id,campaign));
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS inbox(id TEXT PRIMARY KEY, campaign TEXT, sender TEXT, room TEXT, text TEXT, unread INTEGER);
        ''')
        self.campaign = None
        self.player = None
        self.session = None
        self.day = 0
        self.floor = 0
        self.initiative = True
        self.max_letters = 3
        self.cooldown = 14

    def close(self):
        self.db.close()

    def bind(self, campaign, player, day, session):
        if not isinstance(campaign, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', campaign):
            raise Rejected('no_campaign_id')
        identifier(player)
        changed = (campaign, player, session) != (self.campaign, self.player, self.session) or day < self.day
        if changed:
            with self.db:
                for row in self.db.execute('SELECT id,body FROM deals'):
                    d = json.loads(row['body'])
                    if d['status'] in ('proposed', 'submitted'):
                        d['status'] = 'uncertain' if d['status'] == 'submitted' else 'expired'
                        self._save(d)
            self.floor = day
        self.campaign, self.player, self.day, self.session = campaign, player, day, session
        return changed

    def _require(self):
        if not self.campaign:
            raise Rejected('open_current')

    def _room(self, room):
        row = self.db.execute('SELECT * FROM rooms WHERE id=? AND campaign=?', (room, self.campaign)).fetchone()
        if row is None:
            raise Rejected('wrong_room')
        return dict(row) | {'members': json.loads(row['members'])}

    def rooms(self):
        return [dict(r) | {'members': json.loads(r['members'])} for r in self.db.execute(
            'SELECT * FROM rooms WHERE campaign=? ORDER BY rowid', (self.campaign,))]

    def private(self, country):
        self._require()
        identifier(country)
        if country == self.player:
            raise Rejected('other_country')
        members = [self.player, country]
        for r in self.rooms():
            if r['private'] and r['members'] == members:
                return r['id']
        return self._create_room(members, True)

    def _create_room(self, members, private):
        room = uuid.uuid4().hex
        with self.db:
            self.db.execute('INSERT INTO rooms VALUES(?,?,?,?)', (room, self.campaign, json.dumps(members), int(private)))
        return room

    def invite(self, room, country):
        identifier(country)
        r = self._room(room)
        if country in r['members']:
            raise Rejected('already_member')
        if len(r['members']) >= 4:
            raise Rejected('room_full')
        if r['private']:
            return self._create_room(r['members'] + [country], False)
        with self.db:
            self.db.execute('UPDATE rooms SET members=? WHERE id=?', (json.dumps(r['members'] + [country]), room))
        return room

    def message(self, room, speaker, text):
        if speaker not in self._room(room)['members'] and speaker != 'system':
            raise Rejected('not_member')
        if not isinstance(text, str) or not text.strip() or len(text) > 8000:
            raise Rejected('bad_message')
        with self.db:
            self.db.execute('INSERT INTO messages(room,speaker,text) VALUES(?,?,?)', (room, speaker, text))

    def history(self, room):
        self._room(room)
        rows = self.db.execute('SELECT speaker,text FROM messages WHERE room=? ORDER BY id DESC LIMIT 40', (room,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def context(self, room, speaker):
        r = self._room(room)
        if speaker not in r['members'] or speaker == self.player:
            raise Rejected('no_country')
        visible_deals = [{k: d[k] for k in ('id', 'kind', 'donor', 'recipient', 'equipment', 'quantity', 'status', 'accepted')}
                         for d in self.deals(room) if d['status'] == 'proposed']
        return dict(speaker=speaker, player=self.player, members=r['members'], history=self.history(room),
                    deals=visible_deals)

    def propose(self, room, value, speaker):
        a = action(value)
        r = self._room(room)
        parties = [a['donor'], a['recipient']]
        if not all(p in r['members'] for p in parties) or speaker not in parties:
            raise Rejected('proposal_parties')
        for d in self.deals(room):
            if d['status'] == 'proposed' and all(d[k] == a[k] for k in a):
                return d
        d = a | dict(id=uuid.uuid4().hex, campaign=self.campaign, room=room, player=self.player,
                     day=self.day, session=self.session, status='proposed', accepted=[speaker], result=None)
        with self.db:
            self.db.execute('INSERT INTO deals VALUES(?,?,?,?)', (d['id'], self.campaign, room, json.dumps(d)))
        return d

    def _save(self, d):
        self.db.execute('UPDATE deals SET body=? WHERE id=?', (json.dumps(d, ensure_ascii=False), d['id']))

    def deal(self, deal_id):
        row = self.db.execute('SELECT body FROM deals WHERE id=? AND campaign=?', (deal_id, self.campaign)).fetchone()
        if row is None:
            raise Rejected('deal_missing')
        return json.loads(row['body'])

    def deals(self, room):
        self._room(room)
        return [json.loads(r['body']) for r in self.db.execute('SELECT body FROM deals WHERE room=? ORDER BY rowid', (room,))]

    def assent(self, deal_id, country):
        d = self.deal(deal_id)
        if d['status'] != 'proposed' or d['session'] != self.session or self.day - d['day'] > 3:
            raise Rejected('stale_deal')
        if country not in (d['donor'], d['recipient']):
            raise Rejected('own_obligation')
        if country not in d['accepted']:
            d['accepted'].append(country)
            with self.db:
                self._save(d)
        return d

    def model_assent(self, deal_id, speaker, claimed):
        if claimed != speaker or speaker == self.player:
            raise Rejected('self_assent')
        return self.assent(deal_id, speaker)

    def submit(self, deal_id):
        d = self.deal(deal_id)
        if d['status'] != 'proposed' or d['session'] != self.session or self.day - d['day'] > 3:
            raise Rejected('replay')
        if set(d['accepted']) != {d['donor'], d['recipient']}:
            raise Rejected('need_assent')
        # Commit before touching the game: crashes must never cause automatic retry.
        d['status'] = 'submitted'
        d['submitted_at'] = time.time()
        with self.db:
            self._save(d)
        return d

    def expire_receipts(self, now=None):
        now = time.time() if now is None else now
        changed = False
        with self.db:
            for row in self.db.execute('SELECT body FROM deals WHERE campaign=?', (self.campaign,)):
                d = json.loads(row['body'])
                if d['status'] == 'submitted' and now - d.get('submitted_at', now) >= 15:
                    d['status'] = 'uncertain'
                    self._save(d)
                    changed = True
        return changed

    def receipt(self, fields):
        d = self.deal(fields['id'])
        if d['status'] not in ('submitted', 'uncertain'):
            return
        if fields.get('campaign') != self.campaign:
            raise Rejected('wrong_receipt')
        d['result'] = fields
        if fields.get('status') == 'applied':
            try:
                before_d, after_d, before_r, after_r = [float(fields[k]) for k in ('db', 'da', 'rb', 'ra')]
            except (ValueError, KeyError):
                raise Rejected('bad_receipt') from None
            qty = d['quantity']
            d['status'] = 'verified' if abs(before_d-after_d-qty) < .1 and abs(after_r-before_r-qty) < .1 else 'uncertain'
        else:
            d['status'] = 'rejected' if fields.get('status') in ('stock', 'stale', 'invalid') else 'uncertain'
        with self.db:
            self._save(d)

    def event(self, event_id, sender, kind, day):
        self._require()
        identifier(sender)
        with self.db:
            if self.db.execute('SELECT 1 FROM events WHERE id=? AND campaign=?', (event_id, self.campaign)).fetchone():
                return False
            last = self.db.execute('SELECT MAX(day) FROM events WHERE campaign=? AND sender=? AND shown=1', (self.campaign, sender)).fetchone()[0]
            count = self.db.execute('SELECT COUNT(*) FROM events WHERE campaign=? AND shown=1 AND day>?', (self.campaign, day-7)).fetchone()[0]
            show = (self.initiative and sender != self.player and day >= self.floor and
                    (last is None or day-last >= self.cooldown) and count < self.max_letters)
            self.db.execute('INSERT INTO events VALUES(?,?,?,?,?,?)', (event_id, self.campaign, sender, kind, day, int(show)))
        return show

    def add_letter(self, sender, text):
        room = self.private(sender)
        self.message(room, sender, text)
        with self.db:
            self.db.execute('INSERT INTO inbox VALUES(?,?,?,?,?,1)',
                            (uuid.uuid4().hex, self.campaign, sender, room, text))

    def inbox(self):
        return [dict(r) for r in self.db.execute('SELECT * FROM inbox WHERE campaign=? ORDER BY rowid DESC LIMIT 20', (self.campaign,))]

    def read_letter(self, letter_id):
        with self.db:
            self.db.execute('UPDATE inbox SET unread=0 WHERE id=? AND campaign=?', (letter_id, self.campaign))

    def prepare_turn(self, room, speaker, text, facts):
        request = self.context(room, speaker)
        self.message(room, self.player, text)
        request['history'] = self.history(room)
        request['facts'] = facts
        return request

    def apply_reply(self, room, speaker, reply, session):
        if session != self.session:
            raise Rejected('changed_session')
        if not isinstance(reply, dict) or set(reply) != {'message', 'proposal', 'accept'}:
            raise Rejected('bad_response')
        if not isinstance(reply['message'], str) or not 1 <= len(reply['message']) <= 8000:
            raise Rejected('bad_response_text')
        if not isinstance(reply['accept'], list) or len(reply['accept']) > 8:
            raise Rejected('bad_accept')
        if reply['proposal'] is not None:
            proposed = action(reply['proposal'])
            members = self._room(room)['members']
            if speaker not in (proposed['donor'], proposed['recipient']) or not all(
                    c in members for c in (proposed['donor'], proposed['recipient'])):
                raise Rejected('proposal_parties')
        for deal_id in reply['accept']:
            if not isinstance(deal_id, str):
                raise Rejected('bad_accept')
            d = self.deal(deal_id)
            if d['room'] != room:
                raise Rejected('cross_room')
            if speaker not in (d['donor'], d['recipient']) or speaker == self.player:
                raise Rejected('self_assent')
            if d['status'] != 'proposed' or d['session'] != self.session or self.day-d['day'] > 3:
                raise Rejected('stale_deal')
        with self.db:
            if reply['proposal'] is not None:
                self.propose(room, reply['proposal'], speaker)
            for deal_id in reply['accept']:
                d = self.deal(deal_id)
                if d['room'] != room:
                    raise Rejected('cross_room')
                self.model_assent(deal_id, speaker, speaker)
            self.message(room, speaker, reply['message'])
        return reply['message']

    def turn(self, room, speaker, text, facts, provider):
        session = self.session
        request = self.prepare_turn(room, speaker, text, facts)
        return self.apply_reply(room, speaker, provider.chat(request), session)
