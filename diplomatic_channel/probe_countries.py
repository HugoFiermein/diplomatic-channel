"""Unwired country-picker fragments. See tools/country-picker-plan.md for vanilla sources.

GUI_* are guiTypes entries or window children; DYNAMIC_LISTS/PROPERTIES/TRIGGERS/
EFFECTS are section bodies, not complete scripted_gui definitions. Positions of
GUI_SELECTED is local to its host container. GUI_PICKER must be an independent
window with its own scripted GUI: nested container visibility is not controlled
by an element_visible trigger. PICKER_* section bodies belong to that GUI.
The integrator must remove the old target editbox and provide the chooser localisation key.
"""
import re
from dataclasses import dataclass

from .gameplay import compile_action
from .core import Rejected, parties

# ROOT owning a player_context dynamic entry is NOT vanilla/runtime verified.
SCOPE_CONTRACT_REQUIRES_RUNTIME_PROBE = True
LOCALISATION = {'dc_local_country_full_name': '[THIS.GetName]'}


def validate_target(target, player=None):
    if not isinstance(target, str) or not re.fullmatch(r'[A-Z][A-Z0-9]{2}', target):
        raise Rejected('bad_tag')
    if player is not None:
        validate_target(player)
        if target == player:
            raise Rejected('other_country')
    return target


@dataclass(frozen=True)
class Selection:
    campaign: str
    player: str
    target: str
    revision: int

    def __post_init__(self):
        validate_target(self.player)
        validate_target(self.target, self.player)
        if not isinstance(self.campaign, str) or not re.fullmatch(r'[0-9]{6}-[0-9]{6}', self.campaign):
            raise Rejected('bad_campaign')
        if type(self.revision) is not int or not 1 <= self.revision <= 1_000_000:
            raise Rejected('unsafe_input')


@dataclass(frozen=True)
class SelectionEvent:
    op: str
    selection: Selection
    day: int
    offer: str | None = None


def validate_event(fields):
    if not isinstance(fields, dict):
        raise Rejected('unsafe_input')
    op = fields.get('op')
    keys = {'campaign', 'tag', 'day', 'op', 'target', 'revision'}
    if op == 'confirm':
        keys.add('offer')
    if op not in ('select', 'send', 'confirm') or set(fields) != keys:
        raise Rejected('unsafe_input')
    for key in ('day', 'revision'):
        if not isinstance(fields[key], str) or not re.fullmatch(r'0|[1-9][0-9]{0,6}', fields[key]):
            raise Rejected('unsafe_input')
    day = int(fields['day'])
    if not 0 <= day <= 2_000_000:
        raise Rejected('bad_campaign')
    offer = fields.get('offer')
    if op == 'confirm' and (not isinstance(offer, str) or not re.fullmatch(r'[0-9]{1,6}-[0-9]{1,6}', offer)):
        raise Rejected('stale_deal')
    selection = Selection(fields['campaign'], fields['tag'], fields['target'], int(fields['revision']))
    return SelectionEvent(op, selection, day, offer)


class PickerState:
    def __init__(self):
        self.clear()

    def clear(self):
        self.selection = self.offer_selection = None

    def accept(self, event):
        """Select/send only. True means caller MUST invalidate its offer/session."""
        if event.op not in ('select', 'send'):
            raise Rejected('unsafe_input')
        previous, current = self.selection, event.selection
        if previous and (previous.campaign, previous.player) == (current.campaign, current.player):
            if current.revision < previous.revision or (current.revision == previous.revision and current != previous):
                self.offer_selection = None
                raise Rejected('stale_deal')
        changed = current != previous or event.op == 'select'
        if changed:
            self.offer_selection = None
        self.selection = current
        return changed

    def bind_offer(self):
        if self.selection is None:
            raise Rejected('no_country')
        self.offer_selection = self.selection

    def confirm(self, event, token):
        if (event.op != 'confirm' or self.selection is None or
                event.selection != self.selection or event.selection != self.offer_selection or
                event.offer != token or token is None):
            self.offer_selection = None
            raise Rejected('stale_deal')
        _token(token)


def _token(token):
    if not isinstance(token, str) or not re.fullmatch(r'[1-9][0-9]{5}-[1-9][0-9]{5}', token):
        raise Rejected('stale_deal')
    return token.split('-')


def selection_guard(selection, token=None):
    """Limit body in PLAYER country scope; check inside the actual transaction."""
    Selection(selection.campaign, selection.player, selection.target, selection.revision)
    a, b = selection.campaign.split('-')
    guard = f'''has_country_flag = dc_local_target_set
check_variable = {{ dc_id_a = {a} }} check_variable = {{ dc_id_b = {b} }}
check_variable = {{ dc_local_target_revision = {selection.revision} }}
var:dc_local_target_country = {{ tag = {selection.target} exists = yes NOT = {{ has_capitulated = yes }} }}'''
    if token is not None:
        a, b = _token(token)
        guard += f' check_variable = {{ dc_local_offer_a = {a} }} check_variable = {{ dc_local_offer_b = {b} }}'
    return guard


def offer_publication(selection, token):
    a, b = _token(token)
    return f'''{selection.player} = {{ if = {{ limit = {{ {selection_guard(selection)} }}
set_variable = {{ dc_local_offer_a = {a} }} set_variable = {{ dc_local_offer_b = {b} }}
add_to_variable = {{ dc_local_dirty = 1 }} }} }}'''.replace('\n', ' ')


def guarded_transfer(deal, profile, selection, token):
    """Atomic outer selection guard around a fixed, validated game action."""
    if (profile.id != 'native-probe-1.20.1' or deal['campaign'] != selection.campaign or
            deal['player'] != selection.player or
            set(parties(deal)) != {selection.player, selection.target}):
        raise Rejected('stale_deal')
    guard = selection_guard(selection, token)
    _token(token)
    body = compile_action(deal, profile).removeprefix('eval_effect ').strip()
    receipt = f"DC_RESULT|id={deal['id']}|campaign={selection.campaign}|status=stale"
    return f'{selection.player} = {{ if = {{ limit = {{ {guard} }} {body} }} else = {{ log = "{receipt}" }} }}'.replace('\n', ' ')


def _entry(kind):
    return f'''containerWindowType = {{
 name = "dc_local_{kind}_entry" position = {{ x = 0 y = 0 }} size = {{ width = 120 height = 52 }}
 buttonType = {{
  name = "dc_local_{kind}_flag" spriteType = "GFX_flag_small2" position = {{ x = 38 y = 0 }}
  pdx_tooltip = "dc_local_country_full_name"
 }}
 instantTextboxType = {{
  name = "dc_local_{kind}_name" position = {{ x = 2 y = 28 }}
  text = "[THIS.GetName]" font = "hoi_16mbs" maxWidth = 116 maxHeight = 18
  format = center truncate = yes fixedsize = yes pdx_tooltip = "dc_local_country_full_name"
 }}
}}
'''


GUI_ENTRIES = _entry('country') + _entry('selected')
GUI_SELECTED = '''buttonType = {
 name = "dc_local_choose" position = { x = 0 y = 0 } quadTextureSprite = "GFX_button_148x34"
 font = "hoi_16mbs" text = "dc_local_choose_country"
}
gridBoxType = {
 name = "dc_local_selected_grid" position = { x = 0 y = 0 } size = { width = 120 height = 52 }
 slotsize = { width = 120 height = 52 } max_slots_horizontal = 1 max_slots_vertical = 1
}
'''
GUI_PICKER = '''containerWindowType = {
 name = "dc_local_picker" position = { x = 0 y = 0 } size = { width = 780 height = 290 }
 verticalScrollbar = "right_vertical_slider" scroll_wheel_factor = 52 smooth_scrolling = yes
 background = { name = "Background" quadTextureSprite = "GFX_tiled_window_1b_border" }
 gridBoxType = {
  name = "dc_local_country_grid" position = { x = 8 y = 8 } size = { width = 720 height = 274 }
  slotsize = { width = 120 height = 52 } max_slots_horizontal = 6 format = "UPPER_LEFT"
 }
}
'''
DYNAMIC_LISTS = '''dc_local_selected_grid = {
 array = dc_local_selected entry_container = dc_local_selected_entry change_scope = yes
}
'''
PICKER_DYNAMIC_LISTS = '''dc_local_country_grid = {
 array = dc_local_targets entry_container = dc_local_country_entry change_scope = yes
}
'''
PROPERTIES = '''dc_local_selected_flag = { image = [THIS.GetFlag] }
'''
PICKER_PROPERTIES = '''dc_local_country_flag = { image = [THIS.GetFlag] }
'''
_AVAILABLE = 'exists = yes NOT = { has_capitulated = yes } NOT = { tag = ROOT }'
_SELECTED = '''has_country_flag = dc_local_target_set
var:dc_local_target_country = { exists = yes NOT = { has_capitulated = yes } NOT = { tag = PREV } }'''
TRIGGERS = f'''dc_local_choose_visible = {{ NOT = {{ has_country_flag = dc_local_target_set }} }}
dc_reply_visible = {{ NOT = {{ has_country_flag = dc_local_picker_open }} }}
dc_send_click_enabled = {{ {_SELECTED} }}
dc_confirm_click_enabled = {{ {_SELECTED} }}
'''
PICKER_TRIGGERS = f'''dc_local_country_flag_click_enabled = {{ {_AVAILABLE} ROOT = {{ check_variable = {{ dc_local_target_revision < 1000000 }} }} }}
'''
SCRIPTED_EFFECTS = '''dc_local_rebuild_targets = {
 clear_array = dc_local_targets
 every_country = {
  limit = { exists = yes NOT = { has_capitulated = yes } NOT = { tag = PREV } }
  PREV = { add_to_array = { dc_local_targets = PREV.id } }
 }
 add_to_variable = { dc_local_dirty = 1 }
}
'''


def _log(op):
    suffix = '|offer=[?dc_local_offer_a|0]-[?dc_local_offer_b|0]' if op == 'confirm' else ''
    return ('log = "DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]'
            f'|op={op}|target=[PREV.GetTag]|revision=[?dc_local_target_revision|0]{suffix}"')


_OPEN = 'dc_local_rebuild_targets = yes set_country_flag = dc_local_picker_open add_to_variable = { dc_local_dirty = 1 }'
EFFECTS = f'''dc_local_choose_click = {{ {_OPEN} }}
dc_local_selected_flag_click = {{ ROOT = {{ {_OPEN} }} }}
'''
PICKER_EFFECTS = f'''dc_local_country_flag_click = {{
 if = {{ limit = {{ {_AVAILABLE} ROOT = {{ check_variable = {{ dc_local_target_revision < 1000000 }} }} }}
  ROOT = {{
   dc_init = yes set_variable = {{ dc_local_target_country = PREV }}
   clear_array = dc_local_selected add_to_array = {{ dc_local_selected = PREV.id }}
   set_country_flag = dc_local_target_set clr_country_flag = dc_local_picker_open
   add_to_variable = {{ dc_local_target_revision = 1 }}
   set_variable = {{ dc_local_offer_a = 0 }} set_variable = {{ dc_local_offer_b = 0 }}
   add_to_variable = {{ dc_local_dirty = 1 }}
   {_log('select')}
  }}
 }}
}}
'''
for _op in ('send', 'confirm'):
    EFFECTS += f'''dc_{_op}_click = {{
 dc_init = yes
 if = {{ limit = {{ {_SELECTED} }}
  var:dc_local_target_country = {{ PREV = {{ {_log(_op)} }} }}
 }}
}}
'''

SCOPE_PROBE_GUI = '''buttonType = {
 name = "dc_local_scope_owner" position = { x = 0 y = 60 }
 quadTextureSprite = "GFX_button_148x34" font = "hoi_16mbs" text = "dc_local_choose_country"
}
'''
# Override these named effects/triggers, never append duplicate keys. Run with no worker.
SCOPE_PROBE_TRIGGERS = '''dc_local_country_flag_click_enabled = { exists = yes }
dc_send_click_enabled = { always = yes }
dc_confirm_click_enabled = { always = yes }
'''
SCOPE_PROBE_EFFECTS = '''dc_local_scope_owner_click = {
 log = "DC_SCOPE|stage=owner|this=[THIS.GetTag]|root=[ROOT.GetTag]"
}
dc_local_country_flag_click = {
 log = "DC_SCOPE|stage=entry|this=[THIS.GetTag]|root=[ROOT.GetTag]"
 ROOT = { log = "DC_SCOPE|stage=root|this=[THIS.GetTag]|prev=[PREV.GetTag]" }
}
dc_local_selected_flag_click = {
 log = "DC_SCOPE|stage=selected|this=[THIS.GetTag]|root=[ROOT.GetTag]"
}
dc_send_click = { log = "DC_SCOPE|stage=send|this=[THIS.GetTag]|root=[ROOT.GetTag]" }
dc_confirm_click = { log = "DC_SCOPE|stage=confirm|this=[THIS.GetTag]|root=[ROOT.GetTag]" }
'''
