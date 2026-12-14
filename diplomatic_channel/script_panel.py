"""In-game controls for the file bridge. Only Confirm can change diplomacy."""
from . import probe_countries as countries
from . import probe_settings
from .local_probe import GUI, SCRIPTED_GUI, stage_mod


RESET = ' '.join('clr_country_flag = dc_' + name for name in
                 ('waiting', 'connected', 'offer', 'verified', 'invalid', 'uncertain', 'request_pact',
                  'request_supply', 'supplies_verified', 'supplies_invalid', 'supplies_uncertain',
                  'request_relations', 'relations', 'cancelled'))
READY = '''is_ai = no has_country_flag = dc_local_open
 NOT = { has_country_flag = dc_local_picker_open }
 has_country_flag = dc_local_target_set
 var:dc_local_target_country = { exists = yes NOT = { has_capitulated = yes } NOT = { tag = PREV } }'''
SEND = READY + ''' NOT = { has_country_flag = dc_waiting } NOT = { has_country_flag = dc_offer }
 check_variable = { dc_local_target_revision < 1000000 }'''
CONFIRM = READY + ' has_country_flag = dc_offer'
CANCEL = '''is_ai = no has_country_flag = dc_local_open
 NOT = { has_country_flag = dc_local_picker_open }
 OR = { has_country_flag = dc_waiting has_country_flag = dc_offer }'''
LOG = ('campaign=[?dc_id_a|0]-[?dc_id_b|0]|tag=[THIS.GetTag]|day=[?dc_day|0]'
       '|target=[PREV.GetTag]|revision=[?dc_local_target_revision|0]')
SUPPLY_EQ = 'infantry_equipment'
SUPPLY_AMOUNT = 50


def result(kind, status):
    flag = f'dc_{status}' if kind == 'non_aggression' else f'dc_{kind}_{status}'
    return (f'set_country_flag = {flag} var:dc_local_target_country = {{ PREV = {{ '
            f'log = "DC_RESULT|{LOG}|kind={kind}|status={status}" }} }}')


def request(button, intent):
    flag = {'non_aggression': 'set_country_flag = dc_request_pact',
            'supplies': 'set_country_flag = dc_request_supply',
            'relations': 'set_country_flag = dc_request_relations'}.get(intent, '')
    log = countries._log('send')[:-1] + f'|intent={intent}"'
    return f'''
 dc_{button}_click = {{
  if = {{ limit = {{ {SEND} }}
   {RESET} {flag} add_to_variable = {{ dc_local_target_revision = 1 }}
   set_country_flag = dc_waiting
   var:dc_local_target_country = {{ PREV = {{ {log} }} }}
   add_to_variable = {{ dc_local_dirty = 1 }}
  }}
 }}
'''


PACT = f'''if = {{ limit = {{
     is_subject = no NOT = {{ has_capitulated = yes }}
     var:dc_local_target_country = {{
      is_subject = no NOT = {{ has_war_with = PREV }}
      NOT = {{ has_non_aggression_pact_with = PREV }}
      PREV = {{ NOT = {{ has_non_aggression_pact_with = PREV }} }}
     }}
    }}
     var:dc_local_target_country = {{
      diplomatic_relation = {{ country = PREV relation = non_aggression_pact active = yes }}
     }}
     if = {{ limit = {{ var:dc_local_target_country = {{
      has_non_aggression_pact_with = PREV
      PREV = {{ has_non_aggression_pact_with = PREV }}
     }} }} {result("non_aggression", "verified")} }}
     else = {{ {result("non_aggression", "uncertain")} }}
    }}
    else = {{ {result("non_aggression", "invalid")} }}
'''


# Donor and recipient measure their own stock before and after; only a matching
# pair of deltas counts as verified.
SUPPLY = f'''if = {{ limit = {{
     is_subject = no NOT = {{ has_capitulated = yes }}
     var:dc_local_target_country = {{
      is_subject = no NOT = {{ has_capitulated = yes }}
      NOT = {{ has_war_with = ROOT }}
      has_equipment = {{ {SUPPLY_EQ} > {SUPPLY_AMOUNT - 1} }}
     }}
    }}
    var:dc_local_target_country = {{
     set_variable = {{ dc_sp_db = num_equipment@{SUPPLY_EQ} }}
     ROOT = {{ set_variable = {{ dc_sp_rb = num_equipment@{SUPPLY_EQ} }} }}
     send_equipment = {{ type = {SUPPLY_EQ} amount = {SUPPLY_AMOUNT} target = ROOT }}
     set_variable = {{ dc_sp_da = num_equipment@{SUPPLY_EQ} }}
     ROOT = {{ set_variable = {{ dc_sp_ra = num_equipment@{SUPPLY_EQ} }} }}
     log = "DC_EVENT|op=supply|side=donor|player=[ROOT.GetTag]|donor=[THIS.GetTag]|day=[?ROOT.dc_day|0]|revision=[?ROOT.dc_local_target_revision|0]|db=[?dc_sp_db|0]|da=[?dc_sp_da|0]"
     subtract_from_variable = {{ dc_sp_db = dc_sp_da }}
    }}
    log = "DC_EVENT|op=supply|side=recipient|player=[THIS.GetTag]|day=[?dc_day|0]|revision=[?dc_local_target_revision|0]|rb=[?dc_sp_rb|0]|ra=[?dc_sp_ra|0]"
    subtract_from_variable = {{ dc_sp_ra = dc_sp_rb }}
    if = {{ limit = {{
      check_variable = {{ dc_sp_ra = {SUPPLY_AMOUNT} }}
      var:dc_local_target_country = {{ check_variable = {{ dc_sp_db = {SUPPLY_AMOUNT} }} }}
     }}
     {result("supplies", "verified")}
    }}
    else = {{ {result("supplies", "uncertain")} }}
   }}
   else = {{ {result("supplies", "invalid")} }}
'''


EFFECTS = (request('send', 'connection') + request('pact', 'non_aggression')
           + request('supply', 'supplies') + request('relations', 'relations') + f'''
 dc_confirm_click = {{
  if = {{ limit = {{ {CONFIRM} }}
   clr_country_flag = dc_offer
   if = {{ limit = {{ has_country_flag = dc_request_supply }} {SUPPLY} }}
   else = {{ {PACT} }}
   add_to_variable = {{ dc_local_dirty = 1 }}
  }}
 }}
 dc_cancel_click = {{
   if = {{ limit = {{ {CANCEL} }}
    var:dc_local_target_country = {{ PREV = {{ {countries._log('cancel')} }} }}
    {RESET} set_country_flag = dc_cancelled
    add_to_variable = {{ dc_local_dirty = 1 }}
   }}
  }}
 dc_close_click = {{
  {RESET} clr_country_flag = dc_local_open clr_country_flag = dc_local_picker_open
  remove_decision = dc_local_open add_to_variable = {{ dc_local_dirty = 1 }}
 }}
''')


TEXT = {
    'title': ('Дипломатический канал · 1.20.2', 'Diplomatic Channel · 1.20.2'),
    'hint': ('Выберите страну и отправьте запрос. Тестовый канал без ИИ.',
             'Choose a country and send a request. Test channel without AI.'),
    'message': ('Выберите запрос · автономный тест без ИИ', 'Choose a request · offline test without AI'),
    'connection': ('Проверить связь', 'Check connection'),
    'pact': ('Предложить пакт', 'Propose pact'),
    'supply': ('Запросить поставку', 'Request supplies'),
    'relations': ('Об отношениях', 'Ask about relations'),
    'relations_war': ('Ответ по состоянию игры, без ИИ: мы находимся в состоянии войны.',
                      'Reply from game state, no AI: we are at war.'),
    'relations_faction': ('Ответ по состоянию игры, без ИИ: мы союзники по одной фракции.',
                          'Reply from game state, no AI: we are members of the same faction.'),
    'relations_pact': ('Ответ по состоянию игры, без ИИ: между нами действует пакт о ненападении.',
                       'Reply from game state, no AI: a non-aggression pact is in force between us.'),
    'relations_neutral': ('Ответ по состоянию игры, без ИИ: войны, пакта и общей фракции между нами нет.',
                          'Reply from game state, no AI: no war, pact or shared faction between us.'),
    'cancel': ('Отменить', 'Cancel'),
    'cancelled': ('Запрос отменён. Договор не создавался.', 'Request cancelled. No pact was created.'),
    'idle': ('Ожидание запроса.', 'Ready for a request.'),
    'waiting': ('Ожидание ответа. Не переключайте окно. Если ответа нет, введите в консоли: run dc_reply.txt',
                'Waiting for the reply. Keep this window active. If nothing arrives, use the console: run dc_reply.txt'),
    'connected': ('Ответ получен. Связь проверена. Договор не создавался.',
                  'Reply received. Connection checked. No pact was created.'),
    'offer': ('Пакт о ненападении с выбранной страной. Для заключения нажмите «Подтвердить».',
              'Non-aggression pact with the selected country. Press Confirm to conclude it.'),
    'verified': ('Пакт подтверждён обеими сторонами.', 'Both countries report the pact.'),
    'invalid': ('Игровые условия пакта не выполнены.', 'Pact conditions not met.'),
    'uncertain': ('Результат не подтверждён. Проверьте дипломатию.', 'Outcome unknown. Check diplomacy.'),
    'offer_supplies': ('Поставка 50 пехотного снаряжения с выбранной страной. Для передачи нажмите «Подтвердить».',
                       '50 infantry equipment from the selected country. Press Confirm to transfer it.'),
    'supplies_verified': ('Поставка прошла: запасы обеих сторон изменились согласованно.',
                          'Transfer complete: both stockpiles changed consistently.'),
    'supplies_invalid': ('Поставка невозможна: условия не выполнены.', 'Transfer not possible: conditions not met.'),
    'supplies_uncertain': ('Поставка не подтверждена. Проверьте запасы.',
                           'Transfer unconfirmed. Check the stockpiles.'),
}


def stage(target):
    from .core import Rejected
    if target.exists():
        raise Rejected('install_conflict')
    stage_mod(target)
    (target / '.dc-probe-owned').unlink()
    (target / 'descriptor.mod').write_text(
        'name="Diplomatic Channel - Script Bridge"\nversion="0.1"\nsupported_version="1.20.2.*"\n')
    gui = GUI.replace(probe_settings.MAIN_GUI, '').replace(probe_settings.GUI, '')
    start = gui.index('  containerWindowType = {\n   name = "dc_input_frame"')
    gui = gui[:start] + gui[gui.index('  buttonType = {\n   name = "dc_send"', start):]
    gui = gui.replace('position = { x = 872 y = 474 }', 'position = { x = 292 y = 474 }')
    gui = gui.replace('text = "dc_local_send"', 'text = "dc_sb_connection"')
    gui = gui.replace('  instantTextBoxType = {\n   name = "dc_offer_label"', '''  buttonType = {
   name = "dc_pact"
   position = { x = 470 y = 474 }
   quadTextureSprite = "GFX_button_148x34"
   font = "hoi_18mbs"
   text = "dc_sb_pact"
  }
  buttonType = {
   name = "dc_supply"
   position = { x = 648 y = 474 }
   quadTextureSprite = "GFX_button_148x34"
   font = "hoi_18mbs"
   text = "dc_sb_supply"
  }
  buttonType = {
   name = "dc_relations"
   position = { x = 826 y = 474 }
   quadTextureSprite = "GFX_button_148x34"
   font = "hoi_18mbs"
   text = "dc_sb_relations"
  }
  buttonType = {
   name = "dc_cancel"
   position = { x = 700 y = 618 }
   quadTextureSprite = "GFX_button_148x34"
   font = "hoi_18mbs"
   text = "dc_sb_cancel"
  }
  instantTextBoxType = {
   name = "dc_offer_label"''')
    # Offer details must end before Cancel (x=700) in the offer panel.
    gui = gui.replace('maxWidth = 548 maxHeight = 56', 'maxWidth = 396 maxHeight = 56')
    (target / 'interface/dc_local.gui').write_text(gui, encoding='utf-8')
    panel = SCRIPTED_GUI.split('  triggers = {', 1)[0]
    picker = SCRIPTED_GUI[SCRIPTED_GUI.index(' dc_local_picker_panel = {'):SCRIPTED_GUI.index(' dc_local_settings_panel = {')]
    picker = picker.replace('dc_init = yes', 'dc_init = yes ' + RESET)
    script = panel + f'''  triggers = {{
   dc_local_choose_visible = {{ always = yes }}
   dc_reply_visible = {{ NOT = {{ has_country_flag = dc_local_picker_open }} }}
   dc_send_click_enabled = {{ {SEND} }}
   dc_pact_click_enabled = {{ {SEND} }}
   dc_supply_click_enabled = {{ {SEND} }}
   dc_relations_click_enabled = {{ {SEND} }}
   dc_confirm_click_enabled = {{ {CONFIRM} }}
   dc_cancel_click_enabled = {{ {CANCEL} }}
  }}
  effects = {{ {countries.EFFECTS.split("dc_send_click =", 1)[0]} {EFFECTS} }}
 }}
''' + picker + '}\n'
    (target / 'common/scripted_guis/dc_local.txt').write_text(script, encoding='utf-8')
    startup = target / 'common/on_actions/dc_local.txt'
    startup.write_text(startup.read_text().replace('dc_init = yes', 'dc_init = yes ' + RESET +
                       ' add_to_variable = { dc_local_dirty = 1 }'))
    loc = target / 'common/scripted_localisation/dc_local.txt'
    definitions = ''.join(f'defined_text = {{ name = DC_LOCAL_{k.upper()} text = {{ localization_key = dc_sb_{k} }} }}\n'
                          for k in ('title', 'hint'))
    for field, states in [('REPLY', (
            ('has_country_flag = dc_offer has_country_flag = dc_request_supply', 'offer_supplies'),
            ('has_country_flag = dc_offer', 'offer'),
            ('has_country_flag = dc_supplies_verified', 'supplies_verified'),
            ('has_country_flag = dc_supplies_invalid', 'supplies_invalid'),
            ('has_country_flag = dc_supplies_uncertain', 'supplies_uncertain'),
            ('has_country_flag = dc_verified', 'verified'),
            ('has_country_flag = dc_invalid', 'invalid'),
            ('has_country_flag = dc_uncertain', 'uncertain'),
            ('has_country_flag = dc_relations var:dc_local_target_country = { has_war_with = PREV }', 'relations_war'),
            ('has_country_flag = dc_relations var:dc_local_target_country = { is_in_faction_with = PREV }',
             'relations_faction'),
            ('has_country_flag = dc_relations var:dc_local_target_country = { has_non_aggression_pact_with = PREV }',
             'relations_pact'),
            ('has_country_flag = dc_relations', 'relations_neutral'),
            ('has_country_flag = dc_connected', 'connected'),
            ('has_country_flag = dc_cancelled', 'cancelled'),
            ('has_country_flag = dc_waiting', 'waiting'))),
            ('OFFER', (
                ('has_country_flag = dc_offer has_country_flag = dc_request_supply', 'offer_supplies'),
                ('has_country_flag = dc_offer', 'offer')))]:
        definitions += f'defined_text = {{ name = DC_LOCAL_{field}\n'
        for trigger, key in states:
            definitions += f' text = {{ trigger = {{ {trigger} }} localization_key = dc_sb_{key} }}\n'
        definitions += ' text = { localization_key = dc_sb_idle }\n}\n'
    loc.write_text(definitions)
    for i, lang in enumerate(('russian', 'english')):
        path = target / f'localisation/{lang}/dc_local_l_{lang}.yml'
        lines = [s for s in path.read_text(encoding='utf-8-sig').splitlines() if not s.startswith(' dc_local_message:')]
        lines += [f' dc_local_message:0 "{TEXT["message"][i]}"']
        lines += [f' dc_sb_{key}:0 "{pair[i]}"' for key, pair in TEXT.items() if key != 'message']
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8-sig')
