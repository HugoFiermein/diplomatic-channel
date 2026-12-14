"""Native settings window. Saving is offline and retains the DPAPI origin guard."""
import re
import unicodedata

from .api_configuration import _url, configure
from .core import Rejected
from .i18n import EN, RU


LOCALISATION = {}
for _language, _strings in (('ru', RU), ('en', EN)):
    LOCALISATION[_language] = dict(
        dc_local_config_title=_strings['settings'],
        dc_local_config_url_label='URL API',
        dc_local_config_model_label=_strings['model'],
        dc_local_config_save='Сохранить' if _language == 'ru' else 'Save',
        dc_local_config_close=_strings['close'],
        dc_local_config_format_label='Формат API' if _language == 'ru' else 'API format',
        dc_local_config_openai='OpenAI', dc_local_config_anthropic='Anthropic',
        dc_local_config_favorability_label='Благосклонность' if _language == 'ru' else 'Favorability',
        dc_local_config_current='—', dc_local_config_status='—',
        dc_local_config_unverified='—',
        dc_local_config_saved='Сохранено.' if _language == 'ru' else 'Saved.',
        dc_local_config_failed='Не сохранено.' if _language == 'ru' else 'Not saved.',
        dc_local_config_saved_refresh_failed='Сохранено. Откройте настройки заново.' if _language == 'ru' else 'Saved. Reopen settings.',
    )


def validate_event(fields):
    """Validate the old schema or the new schema with an explicit API format."""
    if (not isinstance(fields, dict) or set(fields) not in (
            {'campaign', 'tag', 'day', 'op'}, {'campaign', 'tag', 'day', 'op', 'format'},
            {'campaign', 'tag', 'day', 'op', 'format', 'revision'},
            {'campaign', 'tag', 'day', 'op', 'format', 'revision', 'save'})
            or ('save' in fields and (not isinstance(fields['save'], str) or
                not re.fullmatch(r'[1-9][0-9]{0,5}|1000000', fields['save'])))
            or fields['op'] != 'config'
            or ('revision' in fields and (not isinstance(fields['revision'], str) or
                not re.fullmatch(r'[1-9][0-9]{0,5}|1000000', fields['revision'])))
            or ('format' in fields and fields['format'] not in ('openai', 'anthropic'))
            or not isinstance(fields['campaign'], str)
            or not re.fullmatch(r'[0-9]{6}-[0-9]{6}', fields['campaign'])
            or not isinstance(fields['tag'], str)
            or not re.fullmatch(r'[A-Z][A-Z0-9]{2}', fields['tag'])
            or not isinstance(fields['day'], str)
            or not re.fullmatch(r'0|[1-9][0-9]{0,6}', fields['day'])
            or int(fields['day']) > 2_000_000):
        raise Rejected('unsafe_input')
    return fields['campaign'], fields['tag'], int(fields['day'])


def current_key(settings):
    from .secrets import load_key
    try:
        return load_key(settings)
    except Rejected:
        try:
            (settings.root / 'provider.dpapi').stat()
        except FileNotFoundError:
            return ''
        except OSError:
            pass
        raise


def _preview(value):
    if not isinstance(value, str):
        return '—'
    text = ''.join(char for char in value
                   if not unicodedata.category(char).startswith('C')
                   and char not in '[]$§\\').strip()
    return (text[:79] + '…' if len(text) > 80 else text) or '—'


class ProbeSettings:
    def __init__(self, settings, bridge, language='en', *, native_keys=False):
        self.settings, self.bridge = settings, bridge
        self.native_keys = native_keys
        self.strings = LOCALISATION['ru' if language == 'ru' else 'en']

    def show(self, status='unverified'):
        if status not in ('unverified', 'saved', 'failed', 'saved_refresh_failed'):
            status = 'unverified'
        try:
            url = _url(self.settings.values.get('base_url'))
        except Exception:
            url = ''
        current = 'URL: ' + _preview(url) + '\nID: '
        current += _preview(self.settings.values.get('model'))
        favorability = self.settings.values.get('favorability', 50)
        if type(favorability) in (int, float) and 0 <= favorability <= 100:
            current += f' · {self.strings["dc_local_config_favorability_label"]}: {favorability:g}'
        for key, text in (('dc_local_config_current', current),
                          ('dc_local_config_status', self.strings['dc_local_config_' + status])):
            try:
                self.bridge.display(key, text)
            except Exception:
                pass

    def refresh_key(self, context, *, saved=False):
        try:
            current = current_key(self.settings)
            self.bridge.key_finish(context, current, saved=saved)
            return True
        except Rejected:
            return False

    def handle(self, fields, *, slider_context=None):
        validate_event(fields)
        if ('save' in fields) != (slider_context is not None):
            raise Rejected('unsafe_input')
        names = ['dc_local_config_url', 'dc_local_config_model']
        key_attempt = False
        try:
            captured = None
            if slider_context is not None:
                if (len(slider_context) != 6 or slider_context[:4] !=
                        (fields['campaign'], fields['tag'], int(fields['day']), fields.get('revision'))
                        or slider_context[5] != fields.get('save')):
                    raise Rejected('stale_deal')
                captured = self.bridge.slider_snapshot(slider_context)
                if type(captured) is not int or not 0 <= captured <= 100:
                    raise Rejected('bridge_unverified')
            url = self.bridge.input(names[0])
            model = self.bridge.input(names[1])
            options = {}
            if 'format' in fields:
                if slider_context is None:
                    names.append('dc_local_config_favorability')
                    favorability = self.bridge.input(names[2])
                    captured = favorability if favorability.strip() else self.settings.values.get('favorability', 50)
                options = dict(api_format=fields['format'], favorability=captured)
            if self.native_keys:
                options['key'] = self.bridge.key_read(slider_context)
                key_attempt = True
            configure(self.settings,
                      url if url.strip() else self.settings.values.get('base_url'),
                      model if model.strip() else self.settings.values.get('model'), **options)
        except Exception:
            if key_attempt:
                self.refresh_key(slider_context)
            self.show('failed')
            return False
        status = 'saved'
        if key_attempt and not self.refresh_key(slider_context, saved=True):
            status = 'saved_refresh_failed'
        for name in names if 'format' not in fields else ():
            try:
                self.bridge.clear(name)
            except Exception:
                pass
        self.show(status)
        return True


def _label(name, x, y, width, height=20, text=None):
    return f'''instantTextBoxType = {{
 name = "{name}" position = {{ x = {x} y = {y} }}
 font = "hoi_16mbs" text = "{text or name}"
 maxWidth = {width} maxHeight = {height} format = left fixedsize = yes truncate = yes
}}
'''


def _button(name, x, y, text):
    return f'''buttonType = {{
 name = "{name}" position = {{ x = {x} y = {y} }}
 quadTextureSprite = "GFX_button_148x34" font = "hoi_16mbs" text = "{text}"
}}
'''


def _input(name, x, y, width):
    return f'''containerWindowType = {{
 name = "{name}_frame" position = {{ x = {x} y = {y} }} size = {{ width = {width} height = 36 }}
 background = {{ name = "{name}_background" spriteType = "console_background" alwaystransparent = yes }}
}}
editBoxType = {{
 name = "{name}" position = {{ x = {x} y = {y} }} size = {{ x = {width} y = 36 }}
 font = "hoi_16mbs" borderSize = {{ x = 4 y = 4 }}
 text = "" instantTextBoxType = yes cursor = {{ x = 0 y = 0 }}
}}
'''


MAIN_GUI = '''buttonType = {
 name = "dc_local_settings" position = { x = 848 y = 25 }
 spriteType = "GFX_theater_group_settings_btn"
}
'''
GUI = '''containerWindowType = {
 name = "dc_local_settings_window" position = { x = 230 y = 70 }
 size = { width = 600 height = 560 } clipping = yes
 background = { name = "dc_settings_background" quadTextureSprite = "GFX_tiled_window_1b_border" }
''' + _label('dc_local_config_title', 24, 18, 380, 28) + _button(
    'dc_local_config_close', 428, 18, 'dc_local_config_close') + _label(
    'dc_local_config_format_label', 24, 66, 132, 24) + _button(
    'dc_local_config_format_openai', 164, 60, 'dc_local_config_openai') + _button(
    'dc_local_config_format_anthropic', 164, 60, 'dc_local_config_anthropic') + _button(
    'dc_local_config_openai', 164, 100, 'dc_local_config_openai') + _button(
    'dc_local_config_anthropic', 164, 138, 'dc_local_config_anthropic') + _label(
    'dc_local_config_current_label', 24, 182, 552, 60, '[DC_LOCAL_CONFIG_CURRENT]') + _label(
    'dc_local_config_url_label', 24, 254, 552) + _input(
    'dc_local_config_url', 24, 278, 552) + _label(
    'dc_local_config_model_label', 24, 326, 552) + _input(
    'dc_local_config_model', 24, 350, 552) + _label(
    'dc_local_config_favorability_label', 24, 398, 132, 24) + _input(
    'dc_local_config_favorability', 164, 392, 148) + _label(
    'dc_local_config_status_label', 24, 444, 552, 48, '[DC_LOCAL_CONFIG_STATUS]') + _button(
    'dc_local_config_save', 428, 510, 'dc_local_config_save') + '}\n'

MAIN_TRIGGERS = '''dc_local_settings_click_enabled = { NOT = { has_country_flag = dc_local_busy } }
'''
MAIN_EFFECTS = '''dc_local_settings_click = {
 if = { limit = { NOT = { has_country_flag = dc_local_busy } }
  clr_country_flag = dc_local_picker_open
  clr_country_flag = dc_local_api_dropdown_open
  if = { limit = { has_country_flag = dc_local_settings_open }
   clr_country_flag = dc_local_settings_open
  } else = {
   dc_init = yes
   add_to_variable = { dc_local_settings_revision = 1 }
   set_country_flag = dc_local_settings_open
   log = "DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]|op=config_open|revision=[?dc_local_settings_revision|0]"
  }
  add_to_variable = { dc_local_dirty = 1 }
 }
}
'''
TRIGGERS = '''dc_local_config_format_openai_visible = { NOT = { has_country_flag = dc_local_config_format_anthropic } }
dc_local_config_format_anthropic_visible = { has_country_flag = dc_local_config_format_anthropic }
dc_local_config_openai_visible = { has_country_flag = dc_local_api_dropdown_open }
dc_local_config_anthropic_visible = { has_country_flag = dc_local_api_dropdown_open }
'''
for _name in ('save', 'close', 'format_openai', 'format_anthropic', 'openai', 'anthropic'):
    TRIGGERS += f'dc_local_config_{_name}_click_enabled = {{ NOT = {{ has_country_flag = dc_local_busy }} }}\n'

EFFECTS = '''dc_local_config_close_click = {
 if = { limit = { NOT = { has_country_flag = dc_local_busy } }
  clr_country_flag = dc_local_settings_open
  clr_country_flag = dc_local_api_dropdown_open
  add_to_variable = { dc_local_dirty = 1 }
 }
}
'''
for _format in ('openai', 'anthropic'):
    EFFECTS += f'''dc_local_config_format_{_format}_click = {{
 if = {{ limit = {{ NOT = {{ has_country_flag = dc_local_busy }} }}
  if = {{ limit = {{ has_country_flag = dc_local_api_dropdown_open }}
   clr_country_flag = dc_local_api_dropdown_open
  }} else = {{ set_country_flag = dc_local_api_dropdown_open }}
  add_to_variable = {{ dc_local_dirty = 1 }}
 }}
}}
dc_local_config_{_format}_click = {{
 if = {{ limit = {{ NOT = {{ has_country_flag = dc_local_busy }} }}
  {'set' if _format == 'anthropic' else 'clr'}_country_flag = dc_local_config_format_anthropic
  clr_country_flag = dc_local_api_dropdown_open
  add_to_variable = {{ dc_local_dirty = 1 }}
 }}
}}
'''
EFFECTS += '''dc_local_config_save_click = {
 if = {
  limit = { NOT = { has_country_flag = dc_local_busy } }
  dc_init = yes
  set_country_flag = dc_local_busy
  clr_country_flag = dc_local_api_dropdown_open
  add_to_variable = { dc_local_dirty = 1 }
  log = "DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]|op=config_refresh|revision=[?dc_local_settings_revision|0]"
  if = { limit = { has_country_flag = dc_local_config_format_anthropic }
   log = "DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]|op=config|revision=[?dc_local_settings_revision|0]|format=anthropic"
  } else = {
   log = "DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]|op=config|revision=[?dc_local_settings_revision|0]|format=openai"
  }
 }
}
'''
SCRIPTED_LOCALISATION = '''defined_text = { name = DC_LOCAL_CONFIG_CURRENT text = { localization_key = dc_local_config_current } }
defined_text = { name = DC_LOCAL_CONFIG_STATUS text = { localization_key = dc_local_config_status } }
'''
