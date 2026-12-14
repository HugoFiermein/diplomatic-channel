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


ACTION_FIELDS = {
    'direct_delivery': ('donor', 'recipient', 'equipment', 'quantity'),
    'transfer_ships': ('donor', 'recipient', 'ship_type', 'quantity'),
    'create_faction': ('actor', 'partner'),
    'join_faction': ('actor', 'partner'),
    'declare_war': ('actor', 'partner', 'target', 'war_goal'),
    'transfer_states': ('donor', 'recipient', 'states'),
    'select_focus': ('actor', 'partner', 'focus'),
    'non_aggression': ('actor', 'partner'),
}


def parties(value):
    if value['kind'] in ('direct_delivery', 'transfer_states', 'transfer_ships'):
        return (value['donor'], value['recipient'])
    return (value['actor'], value['partner'])


def signers(value):
    return (value['actor'],) if value['kind'] == 'declare_war' else parties(value)


def action(value):
    if not isinstance(value, dict) or not isinstance(value.get('kind'), str):
        raise Rejected('action_only')
    fields = ACTION_FIELDS.get(value['kind'])
    if fields is None or set(value) != {'kind', *fields}:
        raise Rejected('action_only')
    for key in fields:
        if key not in ('quantity', 'states'):
            identifier(value[key])
    if parties(value)[0] == parties(value)[1]:
        raise Rejected('same_parties')
    if 'quantity' in fields and (type(value['quantity']) is not int or not 1 <= value['quantity'] <= 100000):
        raise Rejected('bad_quantity')
    if value['kind'] == 'transfer_ships' and value['quantity'] > 100:
        raise Rejected('bad_quantity')
    if 'states' in fields:
        states = value['states']
        if (not isinstance(states, list) or not 1 <= len(states) <= 16 or
                any(type(s) is not int or not 1 <= s <= 100000 for s in states) or len(set(states)) != len(states)):
            raise Rejected('invalid_id')
    if value['kind'] == 'declare_war' and value['actor'] == value['target']:
        raise Rejected('same_parties')
    return json.loads(json.dumps(value))


def validate_available(value, facts):
    a = action(value)
    if a['kind'] not in facts.get('allowed_actions', ['direct_delivery']):
        raise Rejected('not_supported')
    if 'equipment' in a and 'allowed_equipment' in facts and a['equipment'] not in facts['allowed_equipment']:
        raise Rejected('unknown_equipment')
    if 'ship_type' in a and a['ship_type'] not in facts.get('allowed_ship_types', []):
        raise Rejected('unknown_equipment')
    if 'states' in a and any(s not in facts.get('allowed_states', []) for s in a['states']):
        raise Rejected('invalid_id')
    if a['kind'] == 'declare_war':
        if a['war_goal'] not in facts.get('allowed_war_goals', []):
            raise Rejected('not_supported')
        if a['target'] not in (*parties(a), *facts.get('allowed_targets', [])):
            raise Rejected('no_country')
    return a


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
        self.turn_facts = {}

    def close(self):
        self.db.close()

    def bind(self, campaign, player, day, session):
        if not isinstance(campaign, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', campaign):
            raise Rejected('no_campaign_id')
        identifier(player)
        changed = (campaign, player, session) != (self.campaign, self.player, self.session) or day < self.day
        if changed:
            self.turn_facts.clear()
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
        visible_deals = [{k: d[k] for k in ('kind', *ACTION_FIELDS[d['kind']], 'id', 'status', 'accepted')}
                         for d in self.deals(room) if d['status'] == 'proposed']
        return dict(speaker=speaker, player=self.player, members=r['members'], history=self.history(room),
                    deals=visible_deals)

    def propose(self, room, value, speaker):
        a = action(value)
        r = self._room(room)
        countries = parties(a)
        if not all(p in r['members'] for p in countries) or speaker not in countries:
            raise Rejected('proposal_parties')
        for d in self.deals(room):
            if d['status'] == 'proposed' and d['kind'] == a['kind'] and all(d[k] == a[k] for k in a):
                return d
        d = a | dict(id=uuid.uuid4().hex, campaign=self.campaign, room=room, player=self.player,
                     day=self.day, session=self.session, status='proposed', accepted=[speaker] if speaker in signers(a) else [], result=None)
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
        if country not in signers(d):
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
        if set(d['accepted']) != set(signers(d)):
            raise Rejected('need_assent')
        # Commit before touching the game: crashes must never cause automatic retry.
        d['status'] = 'submitted'
        d['submitted_at'] = time.time()
        with self.db:
            self._save(d)
        return d

    def mark_uncertain(self, deal_id):
        d = self.deal(deal_id)
        if d['status'] == 'submitted':
            d['status'] = 'uncertain'
            with self.db:
                self._save(d)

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
        if 'kind' in fields and fields['kind'] != d['kind']:
            self.mark_uncertain(d['id'])
            return
        d['result'] = fields
        if fields.get('status') == 'applied' and d['kind'] not in ('direct_delivery', 'transfer_ships'):
            d['status'] = ('verified' if fields.get('kind') == d['kind'] and
                           fields.get('before') == '0' and fields.get('after') == '1' else 'uncertain')
        elif fields.get('status') == 'applied':
            try:
                before_d, after_d, before_r, after_r = [float(fields[k]) for k in ('db', 'da', 'rb', 'ra')]
            except (ValueError, KeyError):
                raise Rejected('bad_receipt') from None
            qty = d['quantity']
            valid_counts = d['kind'] == 'direct_delivery' or (
                fields.get('kind') == 'transfer_ships' and
                all(n >= 0 and n.is_integer() for n in (before_d, after_d, before_r, after_r)))
            d['status'] = ('verified' if valid_counts and abs(before_d-after_d-qty) < .1 and
                           abs(after_r-before_r-qty) < .1 else 'uncertain')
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
        request['facts'] = json.loads(json.dumps(facts))
        self.turn_facts[(room, speaker)] = (self.session, json.loads(json.dumps(request['facts'])))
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
            pending = self.turn_facts.get((room, speaker))
            facts = pending[1] if pending and pending[0] == session else {}
            proposed = validate_available(reply['proposal'], facts)
            members = self._room(room)['members']
            if speaker not in parties(proposed) or not all(c in members for c in parties(proposed)):
                raise Rejected('proposal_parties')
        for deal_id in reply['accept']:
            if not isinstance(deal_id, str):
                raise Rejected('bad_accept')
            d = self.deal(deal_id)
            if d['room'] != room:
                raise Rejected('cross_room')
            if speaker not in signers(d) or speaker == self.player:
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
