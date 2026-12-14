"""Isolated native GUI test. Offline by default; delivery requires explicit opt-in."""
import argparse
import hashlib
import importlib.util
import re
import shutil
import time
import uuid
from pathlib import Path

from .adapter import LogTail, Profile, parse_line
from . import probe_countries as countries
from . import probe_settings, probe_keys
from .core import Engine, Rejected, parties, signers
from .gameplay import SHIP_TYPES
from .i18n import EN, RU, Language, game_language
from .native import NativeBridge
from .offline import OfflineProvider
from .probe_gui import GUI
from .settings import Settings

CLIENT_SHA256 = '8bdc70eaa49b9385e0b7d52445befd128509d7e52e6427df4a7c91d4d6fe01d1'
ROOT = Path(__file__).resolve().parents[1]


def _picker_sections():
    triggers = countries.TRIGGERS.replace(
        'dc_local_choose_visible = { NOT = { has_country_flag = dc_local_target_set } }',
        'dc_local_choose_visible = { always = yes }')
    effects = countries.EFFECTS
    for op in ('send', 'confirm'):
        gate = 'NOT = { has_country_flag = dc_local_busy }'
        if op == 'confirm':
            gate += ' check_variable = { dc_local_offer_a > 0 } check_variable = { dc_local_offer_b > 0 }'
        triggers = triggers.replace(f'dc_{op}_click_enabled = {{', f'dc_{op}_click_enabled = {{ {gate}')
        heading = f'dc_{op}_click = {{\n dc_init = yes\n if = {{ limit = {{'
        effects = effects.replace(heading, heading + ' ' + gate)
    effects = effects.replace('  var:dc_local_target_country = { PREV = {',
                              '  set_variable = { dc_local_offer_a = 0 } set_variable = { dc_local_offer_b = 0 }\n'
                              '  var:dc_local_target_country = { PREV = {', 1)
    effects = effects.replace('  var:dc_local_target_country = { PREV = {',
                              '  set_country_flag = dc_local_busy\n  add_to_variable = { dc_local_dirty = 1 }\n'
                              '  var:dc_local_target_country = { PREV = {')
    return triggers, effects


_PICKER_TRIGGERS, _PICKER_EFFECTS = _picker_sections()
_SETTINGS_GATE = 'NOT = { has_country_flag = dc_local_settings_open }'
for _op in ('send', 'confirm'):
    _PICKER_TRIGGERS = _PICKER_TRIGGERS.replace(
        f'dc_{_op}_click_enabled = {{', f'dc_{_op}_click_enabled = {{ ' + _SETTINGS_GATE)
    _PICKER_EFFECTS = _PICKER_EFFECTS.replace(
        f'dc_{_op}_click = {{\n dc_init = yes\n if = {{ limit = {{',
        f'dc_{_op}_click = {{\n dc_init = yes\n if = {{ limit = {{ ' + _SETTINGS_GATE)
_PICKER_OPEN_GATE = 'NOT = { has_country_flag = dc_local_busy } ' + _SETTINGS_GATE
_PICKER_TRIGGERS += 'dc_local_choose_click_enabled = { ' + _PICKER_OPEN_GATE + ' }\n'
_PICKER_TRIGGERS += 'dc_local_selected_flag_click_enabled = { ROOT = { ' + _PICKER_OPEN_GATE + ' } }\n'
for _root in (False, True):
    _name = 'dc_local_selected_flag' if _root else 'dc_local_choose'
    _scope = 'ROOT = { ' if _root else ''
    _end = ' }' if _root else ''
    _original = f'{_name}_click = {{ {_scope}{countries._OPEN}{_end} }}'
    _guarded = (f'{_name}_click = {{ {_scope}if = {{ limit = {{ {_PICKER_OPEN_GATE} }} '
                'clr_country_flag = dc_local_settings_open clr_country_flag = dc_local_api_dropdown_open '
                f'{countries._OPEN} }}{_end} }}')
    _PICKER_EFFECTS = _PICKER_EFFECTS.replace(_original, _guarded)
SCRIPTED_GUI = '''scripted_gui = {
 dc_local_panel = {
  context_type = player_context
  window_name = "dc_local_window"
  parent_window_token = top_bar
  dirty = dc_local_dirty
  visible = { has_country_flag = dc_local_open }
  dynamic_lists = {\n''' + countries.DYNAMIC_LISTS + '''  }
  properties = {\n''' + countries.PROPERTIES + '''  }
  triggers = {\n''' + _PICKER_TRIGGERS + probe_settings.MAIN_TRIGGERS + '''  }
  effects = {\n''' + _PICKER_EFFECTS + probe_settings.MAIN_EFFECTS + '''
   dc_close_click = {
    clr_country_flag = dc_local_open
    clr_country_flag = dc_local_picker_open
    clr_country_flag = dc_local_settings_open
    clr_country_flag = dc_local_api_dropdown_open
    remove_decision = dc_local_open
    add_to_variable = { dc_local_dirty = 1 }
   }
  }
 }
 dc_local_picker_panel = {
  context_type = player_context
  window_name = "dc_local_picker"
  parent_scripted_gui = "dc_local_panel"
  dirty = dc_local_dirty
  visible = { has_country_flag = dc_local_open has_country_flag = dc_local_picker_open }
  dynamic_lists = {\n''' + countries.PICKER_DYNAMIC_LISTS + '''  }
  properties = {\n''' + countries.PICKER_PROPERTIES + '''  }
  triggers = {\n''' + countries.PICKER_TRIGGERS + '''  }
  effects = {\n''' + countries.PICKER_EFFECTS + '''  }
 }
 dc_local_settings_panel = {
  context_type = player_context
  window_name = "dc_local_settings_window"
  parent_scripted_gui = "dc_local_panel"
  dirty = dc_local_dirty
  visible = { has_country_flag = dc_local_open has_country_flag = dc_local_settings_open }
  triggers = {\n''' + probe_settings.TRIGGERS + '''  }
  effects = {\n''' + probe_settings.EFFECTS + '''  }
 }
}
'''
DECISIONS = '''dc_local_category = {
 dc_local_open = {
  icon = generic_political_discourse cost = 0 fire_only_once = no
  days_remove = -1
  days_re_enable = 0
  visible = { is_ai = no }
  complete_effect = {
   dc_init = yes
   set_country_flag = dc_local_open
   add_to_variable = { dc_local_dirty = 1 }
  }
  ai_will_do = { factor = 0 }
 }
}
'''


def _native_controls_files():
    slider = '''scrollbarType = {
 name = "dc_local_config_favorability"
 slider = "dc_favorability_slider" track = "dc_favorability_track"
 leftbutton = "dc_favorability_left" rightbutton = "dc_favorability_right"
 size = { x = 380 y = 26 } position = { x = 164 y = 392 }
 priority = 100 borderSize = { x = 16 y = 16 }
 maxValue = 100 minValue = 0 stepSize = 1 startValue = 50 horizontal = 1
 guiButtonType = { name = "dc_favorability_slider" quadTextureSprite = "GFX_scroll_drager" position = { x = 0 y = 0 } }
 guiButtonType = { name = "dc_favorability_track" quadTextureSprite = "yearslider_background" position = { x = 0 y = 20 } }
 guiButtonType = { name = "dc_favorability_left" quadTextureSprite = "GFX_scroll_left" position = { x = 0 y = 0 } }
 guiButtonType = { name = "dc_favorability_right" quadTextureSprite = "GFX_scroll_right" position = { x = 0 y = 120 } }
}
'''
    for value, x in ((0, 164), (25, 246), (50, 332), (75, 418), (100, 504)):
        slider += probe_settings._label('dc_local_favorability_tick_' + str(value), x, 423, 40, text=str(value))
    old = probe_settings._input('dc_local_config_favorability', 164, 392, 148)
    if GUI.count(old) != 1:
        raise Rejected('install_conflict')
    gui = GUI.replace(old, slider)
    gui, script = probe_keys.fragments(gui, SCRIPTED_GUI)
    save_marker = '  set_country_flag = dc_local_busy\n  clr_country_flag = dc_local_api_dropdown_open'
    if script.count(save_marker) != 1:
        raise Rejected('install_conflict')
    script = script.replace(save_marker,
                            '   add_to_variable = { dc_local_settings_save = 1 }\n' + save_marker)
    script = re.sub(r'(op=config(?:_refresh)?\|revision=\[\?dc_local_settings_revision\|0\](?:\|format=(?:openai|anthropic))?)"',
                    r'\1|save=[?dc_local_settings_save|0]"', script)
    close_log = ('log = "DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]'
                 '|op=config_close|revision=[?dc_local_settings_revision|0]"')
    script = script.replace('   clr_country_flag = dc_local_settings_open\n  } else = {',
                            '   ' + close_log + '\n   clr_country_flag = dc_local_settings_open\n  } else = {')
    script = script.replace('dc_local_config_close_click = {\n if = { limit = { NOT = { has_country_flag = dc_local_busy } }\n',
                            'dc_local_config_close_click = {\n if = { limit = { NOT = { has_country_flag = dc_local_busy } }\n  ' + close_log + '\n')
    script = script.replace('   dc_close_click = {\n', '   dc_close_click = {\n    if = { limit = { has_country_flag = dc_local_settings_open } ' + close_log + ' }\n')
    close_panel = ('log = "DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]'
                   '|op=panel_close|revision=[?dc_local_target_revision|0]"')
    script = script.replace('   dc_close_click = {\n', '   dc_close_click = {\n    ' + close_panel + '\n')
    def chat_turn(match):
        line = match[0]
        if '|op=send|' in line:
            line = 'add_to_variable = { dc_local_send_turn = 1 } ' + line
        return line[:-1] + '|turn=[?dc_local_send_turn|0]"'
    script = re.sub(r'log = "DC_PROBE\|[^"\n]*\|op=(?:send|select|confirm)\|[^"\n]*"', chat_turn, script)
    script = re.sub(r'(log = "DC_PROBE\|[^"\n]*)"',
                    r'\1|epoch=[?dc_local_native_epoch|0]"', script)
    script = script.replace('|turn=[?dc_local_send_turn|0]|epoch=[?dc_local_native_epoch|0]',
                            '|epoch=[?dc_local_native_epoch|0]|turn=[?dc_local_send_turn|0]')
    script = script.replace('NOT = { has_country_flag = dc_local_busy }',
                            'NOT = { has_country_flag = dc_local_busy } has_country_flag = dc_local_native_ready')
    return gui, script


def _shared_send(script):
    start = script.index('dc_send_click = {')
    opening = script.index('{', start)
    depth = 1
    end = opening + 1
    while depth:
        depth += (script[end] == '{') - (script[end] == '}')
        end += 1
    body = script[opening + 1:end - 1]
    body = body.replace('if = { limit = {', 'if = { limit = { has_country_flag = dc_local_open check_variable = { dc_local_send_turn < 1000000 }', 1)
    return (script[:start] + 'dc_send_click = { dc_local_request_send = yes }' + script[end:],
            'dc_local_request_send = {' + body + '}\n')


def stage_mod(target, *, native_controls=False):
    target = Path(target)
    marker = target / '.dc-probe-owned'
    if target.exists() and (not marker.is_file() or marker.read_text() != 'dc-native-probe-1'):
        raise Rejected('install_conflict')
    gui, scripted_gui = _native_controls_files() if native_controls else (GUI, SCRIPTED_GUI)
    files = {
        'descriptor.mod': 'name="Diplomatic Channel - Native Probe"\nversion="0.1.0-probe"\nsupported_version="1.20.1.*"\n',
        'interface/dc_local.gui': gui,
        'common/scripted_guis/dc_local.txt': scripted_gui,
        'common/scripted_effects/dc_local_picker.txt': countries.SCRIPTED_EFFECTS,
        'common/scripted_localisation/dc_local.txt': ''.join(
            f'defined_text = {{ name = DC_LOCAL_{part.upper()} text = {{ localization_key = dc_local_{part} }} }}\n'
            for part in ('title', 'hint', 'reply')) +
            'defined_text = { name = DC_LOCAL_OFFER text = { localization_key = dc_local_offer_details } }\n' +
            probe_settings.SCRIPTED_LOCALISATION,
        'common/on_actions/dc_local.txt': 'on_actions = { on_startup = { effect = { every_country = { limit = { is_ai = no } dc_init = yes log = "DC_LOAD|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]" } } } on_daily = { effect = { every_country = { limit = { is_ai = no } dc_init = yes add_to_variable = { dc_day = 1 } } } } }\n',
        'common/decisions/dc_local.txt': DECISIONS,
        'common/decisions/categories/dc_local.txt': 'dc_local_category = { icon = generic_political_discourse allowed = { always = yes } visible = { is_ai = no } }\n',
    }
    if native_controls:
        shared_gui, shared_effect = _shared_send(files['common/scripted_guis/dc_local.txt'])
        files['common/scripted_guis/dc_local.txt'] = shared_gui
        files['common/scripted_effects/dc_local_picker.txt'] += shared_effect
        startup = files['common/on_actions/dc_local.txt']
        startup = startup.replace('dc_init = yes log = "DC_LOAD|',
                                  'dc_init = yes set_variable = { dc_local_native_epoch = 0 } '
                                  'clr_country_flag = dc_local_native_ready '
                                  'clr_country_flag = dc_local_busy clr_country_flag = dc_local_settings_open '
                                  'clr_country_flag = dc_local_api_dropdown_open '
                                  'set_variable = { dc_local_offer_a = 0 } set_variable = { dc_local_offer_b = 0 } '
                                  'log = "DC_LOAD|')
        files['common/on_actions/dc_local.txt'] = startup
    target.mkdir(parents=True, exist_ok=True)
    marker.write_text('dc-native-probe-1')
    for name, content in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    effects = target / 'common/scripted_effects'
    effects.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / 'mod/diplomatic_channel/common/scripted_effects/dc_export.txt', effects / 'dc_export.txt')
    for name, strings in (('english', EN), ('russian', RU)):
        values = dict(
            dc_local_title=strings['probe_title_offline'], dc_local_hint=strings['probe_hint_offline'],
            dc_local_send=strings['send'], dc_local_confirm=strings['confirm'], dc_local_close=strings['close'],
            dc_local_reply='—', dc_local_category=strings['probe_category'],
            dc_local_category_desc=strings['probe_category_desc'], dc_local_open=strings['open'],
            dc_local_open_desc=strings['probe_open_desc'], dc_local_recipient=strings['recipient'],
            dc_local_conversation=strings['conversation'], dc_local_message=strings['message'],
            dc_local_offer=strings['offer'], dc_local_no_offer=strings['no_offer'],
            dc_local_settings=strings['settings'], dc_local_status=strings['status_label'],
            dc_local_enter_hint=strings['enter_unavailable'], dc_local_target_hint=strings['target_hint'],
            dc_local_offer_details=strings['no_offer'],
            dc_local_choose_country='Выбрать страну' if name == 'russian' else 'Choose country',
            **countries.LOCALISATION)
        values.update(probe_settings.LOCALISATION['ru' if name == 'russian' else 'en'])
        if native_controls:
            values.update(probe_keys.LOCALISATION['ru' if name == 'russian' else 'en'])
        path = target / f'localisation/{name}/dc_local_l_{name}.yml'
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = ['l_' + name + ':']
        for key, value in values.items():
            value = value.replace('\\', '\\\\').replace('"', '\\"').replace('\r', r'\r').replace('\n', r'\n')
            lines.append(f' {key}:0 "{value}"')
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8-sig')


class Probe:
    def __init__(self, engine, bridge, language, profile=None, provider=None, settings=None, *, native_controls=False):
        self.engine, self.bridge = engine, bridge
        self.native_controls = native_controls
        self.native_epoch = None
        self.settings_saves = {}
        self.settings = settings
        self.selection = countries.PickerState()
        self.language = Language(language)
        self.probe_settings = (probe_settings.ProbeSettings(settings, bridge, language, native_keys=native_controls)
                               if settings is not None else None)
        self.profile = profile
        self.live_api = provider is not None
        self.provider = provider if provider is not None else OfflineProvider()
        self.api_used = False
        self.session = uuid.uuid4().hex
        self.room = None
        self.offer = None
        self.offer_token = None
        self.settings_context = None
        self.settings_seen = {}

    def show_mode(self):
        mode = 'live' if self.live_api else 'offline'
        self.bridge.display('dc_local_title', self.language.text('probe_title_' + mode))
        self.bridge.display('dc_local_hint', self.language.text('probe_hint_' + mode))
        setup = ''
        if self.probe_settings is not None:
            self.probe_settings.show()
            operation = 'set' if self.settings.values.get('api_format', 'openai') == 'anthropic' else 'clr'
            setup = f'{operation}_country_flag = dc_local_config_format_anthropic '
        self.bridge.effect('every_country = { limit = { is_ai = no } ' + setup +
                           'add_to_variable = { dc_local_dirty = 1 } }')

    def invalidate(self, clear_selection=True, *, loaded=False, native_bind=True):
        self.session = uuid.uuid4().hex
        if loaded:
            self.settings_seen.clear()
            self.settings_saves.clear()
        if self.native_controls and native_bind:
            self.bridge.slider_bind(self.session, self.settings.values.get('favorability'))
        self.settings_context = None
        self.room = None
        self.offer = self.offer_token = None
        if clear_selection:
            self.selection.clear()
        else:
            self.selection.offer_selection = None
        self.bridge.display('dc_local_offer_details', self.language.text('no_offer'))

    def handle(self, fields, *, chat_context=None):
        if self.native_controls and isinstance(fields, dict) and fields.get('op') == 'panel_close':
            self.settings_context = None
            return
        if self.native_controls and isinstance(fields, dict) and fields.get('op') in ('key_show', 'key_hide'):
            if set(fields) != {'campaign', 'tag', 'day', 'op', 'revision'}:
                raise Rejected('unsafe_input')
            probe_settings.validate_event(fields | dict(op='config', format='openai'))
            return
        if self.native_controls and isinstance(fields, dict) and fields.get('op') == 'config_close':
            if set(fields) != {'campaign', 'tag', 'day', 'op', 'revision'}:
                raise Rejected('unsafe_input')
            campaign, tag, day = probe_settings.validate_event(fields | dict(op='config', format='openai'))
            context = self.settings_context
            if context is not None and (campaign, tag, fields['revision']) == (context[0], context[1], context[3]):
                self.settings_context = None
            return
        if isinstance(fields, dict) and fields.get('op') in ('config_open', 'config_refresh'):
            validation = fields
            if self.native_controls and fields.get('op') == 'config_refresh':
                if set(fields) != {'campaign', 'tag', 'day', 'op', 'revision', 'save'}:
                    raise Rejected('unsafe_input')
                probe_settings.validate_event(fields | dict(op='config', format='openai'))
                validation = {key: value for key, value in fields.items() if key != 'save'}
            if set(validation) != {'campaign', 'tag', 'day', 'op', 'revision'}:
                raise Rejected('unsafe_input')
            campaign, tag, day = probe_settings.validate_event(validation | dict(op='config', format='openai'))
            revision = int(fields['revision'])
            seen = self.settings_seen.get((campaign, tag))
            if fields['op'] == 'config_open':
                if seen is not None and (revision <= seen[0] or day < seen[1]):
                    raise Rejected('stale_deal')
            else:
                context = self.settings_context
                if (context is None or (campaign, tag, fields['revision'], self.session) !=
                        (context[0], context[1], context[3], context[4]) or day < context[2]):
                    raise Rejected('stale_deal')
            if ((campaign, tag) == (self.engine.campaign, self.engine.player) and day < self.engine.day):
                raise Rejected('stale_deal')
            self.engine.bind(campaign, tag, day, self.session)
            self.settings_context = (campaign, tag, day, fields['revision'], self.session)
            self.settings_seen[(campaign, tag)] = (revision, day)
            if self.native_controls and self.native_epoch is not None and fields['op'] == 'config_open':
                try:
                    current = probe_settings.current_key(self.settings)
                except Rejected:
                    self.probe_settings.show('failed')
                    return
                self.bridge.key_open((self.native_epoch, campaign, tag, fields['revision']), current)
            return
        if isinstance(fields, dict) and fields.get('op') == 'config':
            campaign, tag, day = probe_settings.validate_event(fields)
            selection = self.selection.selection
            modern = 'revision' in fields
            if self.native_controls and ('save' not in fields or not modern):
                raise Rejected('unsafe_input')
            if not self.native_controls and 'save' in fields:
                raise Rejected('unsafe_input')
            context = (campaign, tag, day, fields.get('revision'), self.session)
            if (self.probe_settings is None or
                    (campaign, tag, day) != (self.engine.campaign, self.engine.player, self.engine.day) or
                    self.engine.session != self.session or
                    (modern and self.settings_context != context) or
                    (not modern and (selection is None or
                     (selection.campaign, selection.player) != (campaign, tag)))):
                raise Rejected('stale_deal')
            options = {}
            if self.native_controls:
                save = int(fields['save'])
                identity = (campaign, tag)
                if save <= self.settings_saves.get(identity, 0):
                    raise Rejected('stale_deal')
                self.settings_saves[identity] = save
                options['slider_context'] = context + (fields['save'],)
            if self.probe_settings.handle(fields, **options):
                try:
                    self.invalidate()
                    if modern:
                        self.engine.bind(campaign, tag, day, self.session)
                        self.settings_context = (campaign, tag, day, fields['revision'], self.session)
                finally:
                    self.bridge.effect(f'{tag} = {{ set_variable = {{ dc_local_offer_a = 0 }} '
                                       'set_variable = { dc_local_offer_b = 0 } }')
            return
        event = countries.validate_event(fields)
        selection = event.selection
        tag, campaign, day = selection.player, selection.campaign, event.day
        target = selection.target
        if event.op in ('select', 'send'):
            if self.selection.accept(event):
                self.invalidate(clear_selection=False)
        else:
            self.selection.confirm(event, self.offer_token)
        self.engine.bind(campaign, tag, day, self.session)
        if event.op == 'select':
            return
        if event.op == 'confirm':
            return self.confirm(event)
        if self.native_controls:
            if chat_context is None:
                raise Rejected('unsafe_input')
            text = self.bridge.chat_read(chat_context)
        else:
            text = self.bridge.input('dc_local_input')
        if not text.strip():
            raise Rejected('bad_message')
        if self.live_api and self.api_used:
            raise Rejected('rate_limit')
        self.offer = self.offer_token = None
        self.selection.offer_selection = None
        self.bridge.display('dc_local_offer_details', self.language.text('no_offer'))
        self.room = self.engine.private(target)
        allowed_equipment = self.profile.equipment if self.profile else ('infantry_equipment',)
        facts = {'allowed_equipment': list(allowed_equipment),
                 'allowed_actions': list(self.profile.actions) if self.profile else ['direct_delivery'],
                 'allowed_ship_types': list(SHIP_TYPES),
                 'allowed_states': list(self.profile.states) if self.profile else [],
                 'allowed_targets': list(self.profile.countries) if self.profile else [],
                 'allowed_war_goals': ['annex_everything'],
                 'unavailable_actions': ['lend_lease', 'select_focus', 'arbitrary_script'],
                 'ownership_and_availability': 'Unknown; checked by the game at Confirm. Never claim delivery.'}
        context = self.engine.prepare_turn(self.room, target, text, facts)
        if self.live_api:
            self.api_used = True
            self.bridge.display('dc_local_hint', self.language.text('api_busy'))
            self.bridge.effect(f'{tag} = {{ add_to_variable = {{ dc_local_dirty = 1 }} }}')
        try:
            reply = self.provider.chat(context)
        finally:
            if self.live_api:
                self.bridge.display('dc_local_hint', self.language.text('probe_hint_live'))
        if isinstance(reply, dict) and isinstance(reply.get('proposal'), dict):
            if ('equipment' in reply['proposal'] and
                    reply['proposal']['equipment'] not in allowed_equipment):
                raise Rejected('unknown_equipment')
        if not self.live_api:
            reply['message'] = '[OFFLINE TEST] ' + target + ': ' + text + '\n\n' + reply['message']
            reply['message'] = reply['message'][:8000]
        self.engine.apply_reply(self.room, target, reply, self.session)
        shown = '\n\n'.join(m['speaker'] + ': ' + m['text'] for m in self.engine.history(self.room)[-2:])
        if reply['proposal']:
            deal = next(d for d in reversed(self.engine.deals(self.room)) if d['status'] == 'proposed' and d['kind'] == reply['proposal']['kind'] and
                        all(d[k] == v for k, v in reply['proposal'].items()))
            self.offer = deal['id']
            a, b = (100000 + uuid.uuid4().int % 900000 for _ in range(2))
            self.offer_token = f'{a}-{b}'
            self.selection.bind_offer()
            shown += '\n\n' + self.language.action(reply['proposal'])
            shown += '\n' + (self.language.text('execute') if self.profile and self.profile.writable else '[PROBE: execution disabled]')
        self.bridge.display('dc_local_reply', shown[:12000])
        self.bridge.display('dc_local_offer_details', self.language.action(reply['proposal'])
                            if reply['proposal'] else self.language.text('no_offer'))
        if self.profile and self.profile.writable and self.offer_token:
            self.bridge.effect(countries.offer_publication(selection, self.offer_token))
        if self.native_controls:
            self.bridge.chat_complete(chat_context)
        else:
            self.bridge.clear('dc_local_input')

    def confirm(self, event):
        if not self.profile or not self.profile.writable:
            raise Rejected('effects_disabled', reason='read-only probe')
        if not self.offer:
            raise Rejected('stale_deal')
        target = event.selection.target
        deal = self.engine.deal(self.offer)
        if (deal['player'] != self.engine.player or deal['session'] != self.session or
                deal['room'] != self.room or target not in parties(deal) or target == self.engine.player):
            raise Rejected('stale_deal')
        script = countries.guarded_transfer(deal | dict(day=self.engine.day), self.profile,
                                            event.selection, self.offer_token)
        if self.engine.player in signers(deal):
            self.engine.assent(deal['id'], self.engine.player)
        self.engine.submit(deal['id'])
        try:
            for line in self.bridge.effect(script):
                parsed = parse_line(line)
                if parsed and parsed[0] == 'RESULT' and parsed[1].get('id') == deal['id']:
                    self.engine.receipt(parsed[1])
        finally:
            self.engine.mark_uncertain(deal['id'])
            self.show_result(deal['id'])

    def show_result(self, deal_id):
        deal = self.engine.deal(deal_id)
        shown = self.language.action(deal) + '\n' + self.language.text(deal['status'])
        result = deal.get('result')
        if result and all(k in result for k in ('db', 'da', 'rb', 'ra')):
            shown += f"\ndonor {result['db']} -> {result['da']}; recipient {result['rb']} -> {result['ra']}"
        self.bridge.display('dc_local_reply', shown)
        self.bridge.display('dc_local_offer_details', shown)


def _sync_native_load(probe, state):
    probe.invalidate(loaded=True, native_bind=False)
    epoch, campaign, tag, day = state
    probe.native_epoch = epoch if campaign is not None else None
    if campaign is None:
        return
    probe.bridge.slider_bind(probe.session, probe.settings.values.get('favorability'), epoch=epoch)
    probe.engine.bind(campaign, tag, day, probe.session)
    probe.show_mode()
    probe.bridge.slider_activate(epoch, probe.session)


def _read_current_lines(tail, probe):
    reset, lines = tail.read()
    if reset:
        if getattr(probe, 'native_controls', False) is True:
            raise Rejected('bridge_unverified')
        probe.invalidate(loaded=True)
        # A reset batch is history, including any remainder beyond LogTail's read cap.
        try:
            tail.offset = tail.path.stat().st_size
        except OSError:
            pass
        tail.pending = b''
        return []
    return lines


def _release_busy(bridge, fields, player='', *, native_controls=False, slider_context=None, chat_context=None):
    if native_controls and fields.get('op') == 'send':
        if chat_context is not None:
            try:
                bridge.chat_release(chat_context)
            except Rejected:
                pass
        return
    if fields.get('op') in ('config_open', 'config_refresh', 'config_close', 'key_show', 'key_hide', 'panel_close'):
        return
    tag = fields.get('tag', player or '')
    if not re.fullmatch(r'[A-Z][A-Z0-9]{2}', tag):
        return
    body = 'clr_country_flag = dc_local_busy add_to_variable = { dc_local_dirty = 1 }'
    if native_controls and fields.get('op') == 'config':
        try:
            campaign, player_tag, day = probe_settings.validate_event(fields)
            a, b = fields['campaign'].split('-')
            revision, save = fields['revision'], fields['save']
            if (not isinstance(slider_context, tuple) or len(slider_context) != 6 or
                    slider_context[:4] != (campaign, player_tag, day, revision) or slider_context[5] != save):
                return
            bridge.slider_release(slider_context)
        except (Rejected, KeyError, ValueError):
            return
        body = ('if = { limit = { '
                f'check_variable = {{ dc_id_a = {a} }} check_variable = {{ dc_id_b = {b} }} '
                f'check_variable = {{ dc_local_settings_revision = {revision} }} '
                f'check_variable = {{ dc_local_settings_save = {save} }} '
                '} ' + body + ' }')
    bridge.effect(tag + ' = { ' + body + ' }')


def run(userdir, bundle, enable_delivery=False, version='', live_api=False, *, native_controls=False,
        settings_root=None, enable_actions=False):
    if enable_delivery and not enable_actions:
        raise Rejected('not_supported')
    userdir, bundle = Path(userdir).resolve(), Path(bundle).resolve()
    # Never auto-discover the main Documents profile or fall back to the console bridge.
    if userdir.name != 'HOI4-DC-Test-User' or not (userdir / 'logs').is_dir():
        raise Rejected('install_conflict')
    client = bundle / 'hoi4bridge.py'
    if hashlib.sha256(client.read_bytes()).hexdigest() != CLIENT_SHA256:
        raise Rejected('bridge_unverified')
    spec = importlib.util.spec_from_file_location('dc_reviewed_native_client', client)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    bridge = NativeBridge(module.send)
    profile = Profile.native_probe(userdir, version) if enable_actions else None
    if enable_actions and not profile.writable:
        raise profile.reason
    settings = Settings(settings_root) if settings_root is not None else Settings()
    provider = None
    if live_api:
        from .provider import Provider, validate_api_options, validate_url
        from .secrets import load_key
        validate_url(settings.values['base_url'])
        validate_api_options(settings.values['api_format'], settings.values['favorability'])
        if not settings.values['model'] or not load_key(settings):
            raise Rejected('api_config')
        provider = Provider(settings)
    tail = LogTail(userdir / 'logs/game.log')
    engine = Engine(bundle / 'probe.sqlite')
    probe = Probe(engine, bridge, game_language(userdir), profile, provider, settings=settings,
                  native_controls=native_controls)
    if native_controls:
        bridge.slider_bind(probe.session, settings.values.get('favorability'))
    if not native_controls:
        bridge.effect('every_country = { limit = { is_ai = no } clr_country_flag = dc_local_busy '
                      'clr_country_flag = dc_local_settings_open clr_country_flag = dc_local_api_dropdown_open '
                      'set_variable = { dc_local_offer_a = 0 } set_variable = { dc_local_offer_b = 0 } }')
        probe.show_mode()
    native_load = None
    try:
        while not (bundle / 'stop').exists():
            if native_controls:
                current_load = bridge.slider_load()
                if current_load != native_load:
                    _sync_native_load(probe, current_load)
                    native_load = current_load
            for line in _read_current_lines(tail, probe):
                if any(marker in line for marker in ('Resetting game', 'Executing History from', 'Launching SINGLEPLAYER', 'DC_LOAD|')):
                    if not native_controls:
                        probe.invalidate(loaded=True)
                    continue
                parsed = parse_line(line)
                if not parsed or parsed[0] not in ('PROBE', 'RESULT'):
                    continue
                fields = parsed[1]
                if native_controls and parsed[0] == 'PROBE':
                    if (native_load is None or native_load[1] is None or
                            fields.pop('epoch', None) != str(native_load[0])):
                        continue
                chat_context = None
                if native_controls and fields.get('op') in ('select', 'send', 'confirm'):
                    turn = fields.pop('turn', None)
                    if not isinstance(turn, str) or not re.fullmatch(r'0|[1-9][0-9]{0,5}|1000000', turn):
                        continue
                    if fields['op'] == 'send':
                        try:
                            event = countries.validate_event(fields)
                        except Rejected:
                            continue
                        selection = event.selection
                        chat_context = (selection.campaign, selection.player, event.day, selection.target,
                                        fields['revision'], native_load[0], turn)
                slider_context = None
                if native_controls and fields.get('op') == 'config':
                    try:
                        campaign, tag, day = probe_settings.validate_event(fields)
                        slider_context = (campaign, tag, day, fields['revision'], probe.session, fields['save'])
                    except (Rejected, KeyError):
                        pass
                try:
                    if parsed[0] == 'RESULT':
                        if not probe.offer or fields.get('id') != probe.offer or fields.get('campaign') != engine.campaign:
                            continue
                        engine.receipt(fields)
                        probe.show_result(probe.offer)
                    else:
                        if enable_actions:
                            probe.profile = Profile.native_probe(userdir, version)
                        if native_controls:
                            probe.handle(fields, chat_context=chat_context)
                        else:
                            probe.handle(fields)
                except Rejected as error:
                    if fields.get('op') == 'config' and probe.probe_settings is not None:
                        probe.probe_settings.show('failed')
                    bridge.display('dc_local_reply', probe.language.text(error.key, **error.values))
                finally:
                    # A delayed receipt does not own the current UI operation.
                    if parsed[0] == 'PROBE':
                        _release_busy(bridge, fields, engine.player, native_controls=native_controls,
                                      slider_context=slider_context, chat_context=chat_context)
            time.sleep(0.2)
    finally:
        engine.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', type=Path)
    parser.add_argument('--userdir', type=Path)
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--enable-delivery', action='store_true', help='Legacy flag; native instant delivery is disabled')
    parser.add_argument('--enable-actions', action='store_true',
                        help='Enable fixed game actions after separate acceptance consent; does not enable native lend-lease')
    parser.add_argument('--version', default='')
    parser.add_argument('--live-api', action='store_true', help='Allow one real provider request; no automatic retry')
    parser.add_argument('--native-controls', action='store_true', help='Require the native slider candidate; start worker before loading a campaign')
    parser.add_argument('--settings-root', type=Path, help='Use a separate settings/DPAPI directory for offline acceptance')
    args = parser.parse_args()
    if args.stage:
        stage_mod(args.stage, native_controls=args.native_controls)
    elif args.userdir and args.bundle:
        run(args.userdir, args.bundle, args.enable_delivery, args.version, live_api=args.live_api,
            native_controls=args.native_controls, settings_root=args.settings_root, enable_actions=args.enable_actions)
    else:
        parser.error('Choose --stage PATH or --userdir PATH --bundle PATH')


if __name__ == '__main__':
    main()
