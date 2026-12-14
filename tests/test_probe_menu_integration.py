import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from diplomatic_channel.core import Engine, Rejected
from diplomatic_channel.i18n import Language
from diplomatic_channel.local_probe import Probe, stage_mod
from diplomatic_channel.probe_gui import GUI


class Bridge:
    def __init__(self):
        self.values = {'dc_local_target': 'FRA', 'dc_local_input': 'Send 1 infantry_equipment'}
        self.shown = {}
        self.effects = []

    def input(self, name):
        return self.values[name]

    def clear(self, name):
        self.values[name] = ''

    def display(self, key, text):
        self.shown[key] = text

    def effect(self, script):
        self.effects.append(script)
        return []


class ProbeMenuIntegrationTests(unittest.TestCase):
    def probe(self):
        engine = Engine(':memory:')
        self.addCleanup(engine.close)
        bridge = Bridge()
        return Probe(engine, bridge, 'ru'), bridge

    def test_stage_uses_new_menu_and_localises_all_new_dynamic_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'mod'
            stage_mod(root)
            self.assertEqual((root / 'interface/dc_local.gui').read_text(encoding='utf-8'), GUI)
            scripted = (root / 'common/scripted_localisation/dc_local.txt').read_text()
            self.assertIn('name = DC_LOCAL_OFFER', scripted)
            self.assertIn('localization_key = dc_local_offer_details', scripted)
            picker = (root / 'common/scripted_effects/dc_local_picker.txt').read_text()
            self.assertIn('dc_local_rebuild_targets = {', picker)
            self.assertIn('every_country = {', picker)
            self.assertNotIn('send_equipment', picker)
            for lang, code in (('english', 'en'), ('russian', 'ru')):
                text = (root / f'localisation/{lang}/dc_local_l_{lang}.yml').read_text(encoding='utf-8-sig')
                self.assertIn(' dc_local_target_hint:0 ', text)
                chooser = 'Выбрать страну' if code == 'ru' else 'Choose country'
                self.assertIn(' dc_local_choose_country:0 "' + chooser + '"', text)
                self.assertIn(' dc_local_country_full_name:0 "[THIS.GetName]"', text)
                self.assertIn(' dc_local_offer_details:0 "' + Language(code).text('no_offer') + '"', text)
                self.assertIn(' dc_local_enter_hint:0 "' + Language(code).text('enter_unavailable') + '"', text)

    def test_settings_window_has_independent_scripted_visibility_and_handlers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'mod'
            stage_mod(root)
            script = (root / 'common/scripted_guis/dc_local.txt').read_text()
            self.assertIn(' dc_local_settings_panel = {', script)
            main, settings = script.split(' dc_local_settings_panel = {', 1)
            self.assertIn('window_name = "dc_local_settings_window"', settings)
            self.assertIn('parent_scripted_gui = "dc_local_panel"', settings)
            self.assertIn('visible = { has_country_flag = dc_local_open has_country_flag = dc_local_settings_open }', settings)
            self.assertIn('dc_local_config_save_click = {', settings)
            self.assertNotIn('dc_local_config_save_click = {', main)
            close = main.split('dc_close_click = {', 1)[1].split('\n   }', 1)[0]
            for flag in ('dc_local_open', 'dc_local_picker_open',
                         'dc_local_settings_open', 'dc_local_api_dropdown_open'):
                self.assertIn(f'clr_country_flag = {flag}', close)
            self.assertEqual(script.count('{'), script.count('}'))

    def test_close_releases_open_decision_without_waiting_for_game_time(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'mod'
            stage_mod(root)
            decisions = (root / 'common/decisions/dc_local.txt').read_text()
            self.assertIn('days_remove = -1', decisions)
            self.assertIn('days_re_enable = 0', decisions)
            self.assertIn('fire_only_once = no', decisions)
            complete = decisions.split('complete_effect = {', 1)[1].split('ai_will_do', 1)[0]
            self.assertIn('set_country_flag = dc_local_open', complete)
            self.assertNotIn('remove_decision', complete)
            script = (root / 'common/scripted_guis/dc_local.txt').read_text()
            close = script.split('dc_close_click = {', 1)[1].split('\n   }', 1)[0]
            self.assertIn('clr_country_flag = dc_local_open', close)
            self.assertIn('remove_decision = dc_local_open', close)
            self.assertIn('add_to_variable = { dc_local_dirty = 1 }', close)

    def test_proposal_card_is_updated_and_cleared_on_invalidation(self):
        probe, bridge = self.probe()
        probe.handle({'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'})
        self.assertIn('infantry_equipment', bridge.shown['dc_local_offer_details'])
        self.assertIsNotNone(probe.offer)
        probe.invalidate()
        self.assertIsNone(probe.offer)
        self.assertIsNone(probe.selection.selection)
        self.assertIsNone(probe.selection.offer_selection)
        self.assertEqual(bridge.shown['dc_local_offer_details'], Language('ru').text('no_offer'))

    def test_dialogue_without_proposal_has_no_offer_card(self):
        probe, bridge = self.probe()
        bridge.values['dc_local_input'] = 'Hello'
        probe.handle({'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'})
        self.assertEqual(bridge.shown['dc_local_offer_details'], Language('ru').text('no_offer'))
    def test_live_request_shows_waiting_and_clears_old_offer_before_http(self):
        probe, bridge = self.probe()
        provider = Mock()
        probe.live_api, probe.provider = True, provider
        bridge.shown['dc_local_offer_details'] = 'Old offer'

        def reply(context):
            self.assertEqual(bridge.shown['dc_local_hint'], Language('ru').text('api_busy'))
            self.assertEqual(bridge.shown['dc_local_offer_details'], Language('ru').text('no_offer'))
            self.assertTrue(any('dc_local_dirty' in effect for effect in bridge.effects))
            return {'message': 'Bonjour', 'proposal': None, 'accept': []}

        provider.chat.side_effect = reply
        probe.handle({'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'})
        self.assertEqual(bridge.shown['dc_local_hint'], Language('ru').text('probe_hint_live'))
        provider.chat.assert_called_once()

    def test_live_error_restores_mode_and_never_retries(self):
        probe, bridge = self.probe()
        probe.live_api, probe.provider = True, Mock()
        probe.provider.chat.side_effect = Rejected('api_error')
        fields = {'campaign': '123456-654321', 'tag': 'GER', 'day': '0', 'op': 'send', 'target': 'FRA', 'revision': '1'}
        with self.assertRaises(Rejected):
            probe.handle(fields)
        self.assertEqual(bridge.shown['dc_local_hint'], Language('ru').text('probe_hint_live'))
        with self.assertRaises(Rejected):
            probe.handle(fields)
        probe.provider.chat.assert_called_once()

    def test_scripted_clicks_have_shared_busy_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'mod'
            stage_mod(root)
            script = (root / 'common/scripted_guis/dc_local.txt').read_text()
            self.assertIn('dc_send_click_enabled', script)
            self.assertIn('dc_confirm_click_enabled', script)
            self.assertIn('dc_local_config_save_click_enabled', script)
            self.assertEqual(script.count('set_country_flag = dc_local_busy'), 3)
            gate = 'NOT = { has_country_flag = dc_local_busy }'
            self.assertEqual(script.count(gate), 22)
            self.assertIn('dc_local_choose_visible = { always = yes }', script)
            names = re.findall(r'(?m)^\s*(dc_\w+) = \{', script)
            self.assertEqual(len(names), len(set(names)), names)
            for op in ('select', 'send', 'confirm'):
                self.assertIn('|op=' + op + '|target=[PREV.GetTag]|revision=[?dc_local_target_revision|0]', script)
            for op in ('send', 'confirm'):
                trigger = script.split('dc_' + op + '_click_enabled = {', 1)[1].split('\n}', 1)[0]
                click = script.split('dc_' + op + '_click = {', 1)[1].split('\n}', 1)[0]
                limit = click.split('limit = {', 1)[1].split('var:dc_local_target_country', 1)[0]
                self.assertIn(gate, trigger)
                self.assertIn(gate, limit)
                self.assertIn('set_country_flag = dc_local_busy', click)
                if op == 'send':
                    self.assertIn('set_variable = { dc_local_offer_a = 0 }', click)
                    self.assertIn('set_variable = { dc_local_offer_b = 0 }', click)
                if op == 'confirm':
                    for part in ('a', 'b'):
                        positive = 'check_variable = { dc_local_offer_' + part + ' > 0 }'
                        self.assertIn(positive, trigger)
                        self.assertIn(positive, limit)


if __name__ == '__main__':
    unittest.main()
