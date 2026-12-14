"""HOI4 adapter. Generated commands are fixed templates, never model text."""
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .core import Rejected, action


@dataclass(frozen=True)
class Profile:
    id: str
    equipment: tuple
    reason: str = ''
    actions: tuple = ('direct_delivery',)
    states: tuple = ()
    countries: tuple = ()

    @classmethod
    def vanilla(cls):
        data = json.loads((Path(__file__).resolve().parents[1] / 'profiles/vanilla-1.11.json').read_text(encoding='utf-8'))
        return cls(data['id'], tuple(data['equipment']))

    @classmethod
    def native_probe(cls, userdir, version):
        if version != '1.20.1':
            return cls.unknown(Rejected('unsupported_version', version=version))
        try:
            mods = json.loads((Path(userdir) / 'dlc_load.json').read_text(encoding='utf-8-sig'))['enabled_mods']
        except (OSError, ValueError, KeyError):
            return cls.unknown(Rejected('bad_mods'))
        if mods != ['mod/dc_native_probe.mod']:
            return cls.unknown(Rejected('unknown_profile'))
        from .discovery import discover_install
        from .gameplay import SUPPORTED_ACTIONS, native_catalog
        game, installed_version = discover_install()
        compatible = installed_version == '1.20.1' or installed_version.startswith('1.20.1.')
        if not compatible or game is None:
            return cls.unknown(Rejected('unsupported_version', version=installed_version))
        states, countries = native_catalog(game)
        actions = tuple(k for k in SUPPORTED_ACTIONS if k != 'transfer_states' or states)
        return cls('native-probe-1.20.1', (), actions=actions, states=states, countries=countries)

    @classmethod
    def unknown(cls, reason):
        return cls('unknown', (), reason, actions=())

    @property
    def writable(self):
        return self.id in ('vanilla-1.11', 'native-probe-1.20.1') and not self.reason


def detect_profile(userdir, version, requested='auto'):
    try:
        mods = json.loads((Path(userdir) / 'dlc_load.json').read_text(encoding='utf-8-sig'))['enabled_mods']
        if not isinstance(mods, list):
            raise ValueError()
    except (OSError, ValueError, KeyError):
        return Profile.unknown(Rejected('bad_mods'))
    foreign = [m for m in mods if m != 'mod/diplomatic_channel.mod']
    if foreign:
        return Profile.unknown(Rejected('foreign_mods', mods=', '.join(str(m) for m in foreign)))
    if version != '1.11.12':
        return Profile.unknown(Rejected('unsupported_version', version=version))
    if requested not in ('auto', 'vanilla-1.11'):
        return Profile.unknown(Rejected('readonly_profile', profile=requested))
    return Profile.vanilla()


def parse_line(line):
    match = re.search(r'\bDC_([A-Z]+)\|([^\r\n]*)', line)
    if not match or len(line) > 16000:
        return None
    fields = {}
    for item in match[2].split('|'):
        if '=' not in item:
            return None
        key, value = item.split('=', 1)
        if key in fields or '[' in value or ']' in value:
            return None
        fields[key] = value
    return match[1], fields


def compile_transfer(deal, profile):
    a = action({k: deal[k] for k in ('kind', 'donor', 'recipient', 'equipment', 'quantity')})
    if not profile.writable or 'direct_delivery' not in profile.actions:
        raise Rejected('effects_disabled', reason=profile.reason or 'instant delivery disabled')
    if a['equipment'] not in profile.equipment:
        raise Rejected('unknown_equipment')
    if not re.fullmatch(r'[a-f0-9]{32}', deal['id']):
        raise Rejected('bad_deal_id')
    if not re.fullmatch(r'\d{6}-\d{6}', deal['campaign']):
        raise Rejected('bad_campaign')
    for tag in (a['donor'], a['recipient'], deal['player']):
        if not re.fullmatch(r'[A-Z][A-Z0-9]{2}', tag):
            raise Rejected('bad_tag')
    if type(deal['day']) is not int or not 0 <= deal['day'] <= 2000000:
        raise Rejected('bad_day')
    d, r, eq, q = a['donor'], a['recipient'], a['equipment'], a['quantity']
    player, day = deal['player'], deal['day']
    ca, cb = (int(s) for s in deal['campaign'].split('-'))
    flag = 'dc_tx_' + deal['id']
    receipt = f"DC_RESULT|id={deal['id']}|campaign={deal['campaign']}"
    # One synchronous engine effect: no yields between checking, moving and measuring.
    return f'''eval_effect {player} = {{ if = {{ limit = {{ NOT = {{ has_global_flag = {flag} }} check_variable = {{ dc_id_a = {ca} }} check_variable = {{ dc_id_b = {cb} }} check_variable = {{ dc_day = {day} }} is_ai = no }}
      if = {{ limit = {{ {d} = {{ exists = yes NOT = {{ has_capitulated = yes }} NOT = {{ has_war_with = {r} }} has_equipment = {{ {eq} > {q-1} }} }} {r} = {{ exists = yes NOT = {{ has_capitulated = yes }} }} }}
        set_global_flag = {flag}
        {d} = {{ set_variable = {{ dc_db = num_equipment@{eq} }} }}
        {r} = {{ set_variable = {{ dc_rb = num_equipment@{eq} }} }}
        {d} = {{ send_equipment = {{ type = {eq} amount = {q} target = {r} }} set_variable = {{ dc_da = num_equipment@{eq} }} }}
        {r} = {{ set_variable = {{ dc_ra = num_equipment@{eq} }} }}
        log = "{receipt}|status=applied|db=[?{d}.dc_db|0]|da=[?{d}.dc_da|0]|rb=[?{r}.dc_rb|0]|ra=[?{r}.dc_ra|0]"
      }} else = {{ log = "{receipt}|status=stock" }}
    }} else = {{ log = "{receipt}|status=stale" }} }}
'''.replace('\n', ' ') + '\n'


class LogTail:
    def __init__(self, path):
        self.path = Path(path)
        self.offset = self.path.stat().st_size if self.path.exists() else 0
        self.pending = b''
        self.identity = None

    def read(self):
        try:
            stat = self.path.stat()
            identity = (stat.st_dev, stat.st_ino)
            reset = stat.st_size < self.offset or (self.identity is not None and identity != self.identity)
            self.identity = identity
            if reset:
                self.offset = 0
                self.pending = b''
            with self.path.open('rb') as f:
                f.seek(self.offset)
                data = f.read(256000)
                self.offset = f.tell()
            parts = (self.pending + data).split(b'\n')
            self.pending = parts.pop()[-16000:]
            return reset, [p.decode('utf-8', errors='replace') for p in parts]
        except OSError:
            return False, []
