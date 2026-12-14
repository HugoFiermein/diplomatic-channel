"""Fixed HOI4 1.20.1 effects; never execute model text. See tasks/gameplay-actions.md."""
import re
from pathlib import Path

from .adapter import compile_transfer
from .core import ACTION_FIELDS, Rejected, action, parties


SUPPORTED_ACTIONS = ('create_faction', 'join_faction', 'declare_war', 'transfer_states',
                     'non_aggression', 'transfer_ships')
SHIP_TYPES = ('destroyer', 'light_cruiser', 'heavy_cruiser', 'battle_cruiser',
              'battleship', 'carrier', 'submarine')


def native_catalog(game):
    if game is None:
        return (), ()
    game = Path(game)
    states = sorted({int(m[1]) for p in (game / 'history/states').glob('*.txt')
                     if (m := re.match(r'([1-9][0-9]*)-', p.name))})
    countries = set()
    try:
        for path in (game / 'common/country_tags').glob('*.txt'):
            countries.update(re.findall(r'^\s*([A-Z][A-Z0-9]{2})\s*=', path.read_text(encoding='utf-8-sig'), re.M))
    except (OSError, UnicodeError):
        countries.clear()
    return tuple(states), tuple(sorted(countries))


def _payload(deal):
    kind = deal.get('kind')
    if not isinstance(kind, str) or kind not in ACTION_FIELDS:
        raise Rejected('action_only')
    try:
        return action({k: deal[k] for k in ('kind', *ACTION_FIELDS[kind])})
    except KeyError:
        raise Rejected('action_only') from None


def _metadata(deal, value):
    for key, pattern, error in (('id', r'[a-f0-9]{32}', 'bad_deal_id'),
                                ('campaign', r'[0-9]{6}-[0-9]{6}', 'bad_campaign')):
        if not isinstance(deal.get(key), str) or re.fullmatch(pattern, deal[key]) is None:
            raise Rejected(error)
    for tag in (*parties(value), deal.get('player'), value.get('target', parties(value)[0])):
        if not isinstance(tag, str) or re.fullmatch(r'[A-Z][A-Z0-9]{2}', tag) is None:
            raise Rejected('bad_tag')
    if deal['player'] not in parties(value):
        raise Rejected('proposal_parties')
    if type(deal.get('day')) is not int or not 0 <= deal['day'] <= 2000000:
        raise Rejected('bad_day')


def _operation(a, deal):
    kind = a['kind']
    first, second = parties(a)
    available = ' '.join(f'{tag} = {{ exists = yes NOT = {{ has_capitulated = yes }} is_subject = no }}'
                         for tag in (first, second))
    peace = f'{first} = {{ NOT = {{ has_war_with = {second} }} }}'
    if kind in ('create_faction', 'join_faction'):
        leader, member = (first, second) if kind == 'create_faction' else (second, first)
        compatible = (f'{member} = {{ OR = {{ has_government = {leader} '
                      'has_rule = can_join_opposite_factions } }')
        member_gate = f'{member} = {{ is_in_faction = no has_rule = can_join_factions }}'
        if kind == 'create_faction':
            gate = f'{leader} = {{ is_in_faction = no has_rule = can_create_factions }}'
            effect = f'{leader} = {{ create_faction = "DC-{leader}-{member}" add_to_faction = {member} }}'
        else:
            gate = (f'{leader} = {{ is_faction_leader = yes '
                    f'NOT = {{ any_allied_country = {{ has_war_with = {member} }} }} }}')
            effect = f'{leader} = {{ add_to_faction = {member} }}'
        post = f'{leader} = {{ is_faction_leader = yes is_in_faction_with = {member} }}'
        return f'{available} {peace} {compatible} {member_gate} {gate}', effect, post
    if kind == 'declare_war':
        target, goal = a['target'], a['war_goal']
        if goal != 'annex_everything':
            raise Rejected('not_supported')
        gate = (f'{available} {target} = {{ exists = yes NOT = {{ has_capitulated = yes }} }} '
                f'{first} = {{ can_declare_war_on = {target} '
                f'has_wargoal_against = {{ target = {target} type = {goal} }} '
                f'NOT = {{ has_war_with = {target} }} NOT = {{ is_in_faction_with = {target} }} }}')
        effect = f'{first} = {{ declare_war_on = {{ target = {target} type = {goal} }} }}'
        return gate, effect, f'{first} = {{ has_war_with = {target} }}'
    if kind == 'transfer_states':
        states = a['states']
        gate = available + ' ' + ' '.join(f'{tag} = {{ has_war = no }}' for tag in (first, second))
        gate += ' ' + ' '.join(f'{s} = {{ is_owned_by = {first} is_fully_controlled_by = {first} is_capital = no }}'
                                for s in states)
        effect = f'{second} = {{ ' + ' '.join(f'transfer_state = {s}' for s in states) + ' }'
        post = ' '.join(f'{s} = {{ is_owned_by = {second} is_fully_controlled_by = {second} }}' for s in states)
        return gate, effect, post
    if kind == 'non_aggression':
        forward = f'{first} = {{ has_non_aggression_pact_with = {second} }}'
        reverse = f'{second} = {{ has_non_aggression_pact_with = {first} }}'
        effect = (f'{first} = {{ diplomatic_relation = {{ country = {second} '
                  'relation = non_aggression_pact active = yes } }')
        gate = f'{available} {peace} NOT = {{ {forward} }} NOT = {{ {reverse} }}'
        return gate, effect, f'{forward} {reverse}'
    if kind == 'transfer_ships':
        ship, qty = a['ship_type'], a['quantity']
        if ship not in SHIP_TYPES:
            raise Rejected('unknown_equipment')
        gate = (f'{available} {peace} {first} = {{ has_war = no '
                f'has_navy_size = {{ size > {qty-1} unit = {ship} }} }} {second} = {{ has_war = no }}')
        counts_before = (f'{first} = {{ set_variable = {{ dc_ship_db = num_ships }} }} '
                         f'{second} = {{ set_variable = {{ dc_ship_rb = num_ships }} }}')
        transfers = ' '.join(f'transfer_ship = {{ type = {ship} target = {second} exclude_refitting = no }}'
                             for _ in range(qty))
        effect = (f'{counts_before} {first} = {{ {transfers} '
                  f'set_variable = {{ dc_ship_da = num_ships }} }} '
                  f'{second} = {{ set_variable = {{ dc_ship_ra = num_ships }} }}')
        return gate, effect, None
    raise Rejected('not_supported')


def compile_action(deal, profile):
    a = _payload(deal)
    if a['kind'] == 'direct_delivery':
        return compile_transfer(deal, profile)
    if not profile.writable or profile.id != 'native-probe-1.20.1' or a['kind'] not in profile.actions:
        raise Rejected('not_supported')
    _metadata(deal, a)
    if a['kind'] == 'transfer_states' and any(s not in profile.states for s in a['states']):
        raise Rejected('invalid_id')
    if (a['kind'] == 'declare_war' and a['target'] not in parties(a) and
            a['target'] not in profile.countries):
        raise Rejected('no_country')
    gate, effect, post = _operation(a, deal)
    player, day = deal['player'], deal['day']
    ca, cb = map(int, deal['campaign'].split('-'))
    flag = 'dc_tx_' + deal['id']
    receipt = f"DC_RESULT|id={deal['id']}|campaign={deal['campaign']}|kind={a['kind']}"
    if post is None:
        d, r = parties(a)
        result = (f'log = "{receipt}|status=applied|db=[?{d}.dc_ship_db|0]|da=[?{d}.dc_ship_da|0]'
                  f'|rb=[?{r}.dc_ship_rb|0]|ra=[?{r}.dc_ship_ra|0]"')
    else:
        if a['kind'] != 'non_aggression':
            gate += f' NOT = {{ {post} }}'
        result = (f'if = {{ limit = {{ {post} }} log = "{receipt}|status=applied|before=0|after=1" '
                  f'}} else = {{ log = "{receipt}|status=applied|before=0|after=0" }}')
    return (f'eval_effect {player} = {{ if = {{ limit = {{ NOT = {{ has_global_flag = {flag} }} '
            f'check_variable = {{ dc_id_a = {ca} }} check_variable = {{ dc_id_b = {cb} }} '
            f'check_variable = {{ dc_day = {day} }} is_ai = no }} '
            f'if = {{ limit = {{ {gate} }} set_global_flag = {flag} {effect} {result} '
            f'}} else = {{ log = "{receipt}|status=invalid" }} '
            f'}} else = {{ log = "{receipt}|status=stale" }} }}\n')
