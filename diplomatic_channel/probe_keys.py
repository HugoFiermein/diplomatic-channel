"""Native-only transient key controls; key bytes never enter localisation or scripts."""
from . import probe_settings as panel

LOCALISATION = {
    'ru': dict(dc_local_key_current_label='Сохранённый ключ', dc_local_key_new_label='Новый ключ',
               dc_local_key_show='Показать', dc_local_key_hide='Скрыть'),
    'en': dict(dc_local_key_current_label='Saved key', dc_local_key_new_label='New key',
               dc_local_key_show='Show', dc_local_key_hide='Hide'),
}


def fragments(gui, script):
    gui = gui.replace('size = { width = 1060 height = 700 }', 'size = { width = 1060 height = 840 }')
    gui = gui.replace('size = { width = 600 height = 560 }', 'size = { width = 600 height = 740 }')
    gui = gui.replace('name = "dc_local_config_status_label" position = { x = 24 y = 444 }',
                      'name = "dc_local_config_status_label" position = { x = 24 y = 634 }')
    gui = gui.replace('name = "dc_local_config_save" position = { x = 428 y = 510 }',
                      'name = "dc_local_config_save" position = { x = 428 y = 690 }')
    anchor = panel._label('dc_local_config_status_label', 24, 634, 552, 48, '[DC_LOCAL_CONFIG_STATUS]')
    fields = (panel._label('dc_local_key_current_label', 24, 446, 552) +
              panel._input('dc_local_api_key_current', 24, 468, 552) +
              panel._label('dc_local_key_new_label', 24, 512, 552) +
              panel._input('dc_local_api_key', 24, 534, 552) +
              panel._button('dc_local_key_show', 428, 584, 'dc_local_key_show') +
              panel._button('dc_local_key_hide', 428, 584, 'dc_local_key_hide'))
    if gui.count(anchor) != 1:
        raise ValueError('key panel anchor mismatch')
    gui = gui.replace(anchor, fields + anchor)
    triggers = ('dc_local_key_show_visible = { NOT = { has_country_flag = dc_local_key_revealed } }\n'
                'dc_local_key_hide_visible = { has_country_flag = dc_local_key_revealed }\n')
    effects = ''
    for op in ('show', 'hide'):
        triggers += f'dc_local_key_{op}_click_enabled = {{ NOT = {{ has_country_flag = dc_local_busy }} }}\n'
        effects += f'''dc_local_key_{op}_click = {{
 if = {{ limit = {{ NOT = {{ has_country_flag = dc_local_busy }} }}
  {'set' if op == 'show' else 'clr'}_country_flag = dc_local_key_revealed
  log = "DC_PROBE|campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]|op=key_{op}|revision=[?dc_local_settings_revision|0]"
  add_to_variable = {{ dc_local_dirty = 1 }}
 }}
}}
'''
    script = script.replace(panel.TRIGGERS, panel.TRIGGERS + triggers)
    script = script.replace(panel.EFFECTS, panel.EFFECTS + effects)
    script = script.replace('set_country_flag = dc_local_settings_open\n',
                            'clr_country_flag = dc_local_key_revealed\n   set_country_flag = dc_local_settings_open\n')
    return gui, script
