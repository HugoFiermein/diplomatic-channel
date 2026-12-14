import tempfile
import unittest
from pathlib import Path

from diplomatic_channel import script_bridge as sb
from diplomatic_channel.core import Rejected


LOAD = 'DC_LOAD|campaign=123456-654321|tag=GER|day=0'
SEND = 'DC_PROBE|campaign=123456-654321|tag=GER|day=0|op=send|target=FRA|revision=2'
ACK = 'DC_ACK|123456-654321|GER|0|FRA|2'


class ScriptBridgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / 'game.log'
        self.log.write_text(LOAD + '\n' + SEND + '\n')
        self.bridge = sb.ScriptBridge(self.log, self.root / 'dc_reply.txt', pact=True)

    def feed(self, text):
        with self.log.open('a', encoding='utf-8') as out:
            out.write(text)
        return self.bridge.poll()

    def test_requires_fresh_load_complete_line_and_selected_player(self):
        self.assertEqual(self.bridge.poll(), [])
        self.feed(SEND + '\n' + LOAD + '\n' + SEND.replace('GER', 'ITA') + '\n' + SEND[:-1])
        self.assertFalse(self.bridge.path.exists())
        self.assertEqual(self.feed('2\n'), ['published'])
        script = self.bridge.path.read_text()
        self.assertTrue(script.startswith('eval_effect if={limit={tag=GER '))
        self.assertEqual(len(script.splitlines()), 1)
        for token in ('dc_id_a=123456', 'dc_id_b=654321',
                      'dc_local_target_revision=2', 'tag=FRA', 'dc_day=0',
                      'has_country_flag=dc_waiting', 'clr_country_flag=dc_waiting',
                      'set_country_flag=dc_offer', 'DC_ACK|'):
            self.assertIn(token, script)
        self.assertNotIn('diplomatic_relation', script)
        self.assertEqual(self.feed(SEND + '\n'), [])

    def test_ack_requires_matching_request_and_retires_file(self):
        self.feed(LOAD + '\n' + SEND + '\n')
        ack = ACK
        self.assertIn(f'log="{ACK}"', self.bridge.path.read_text())
        self.assertEqual(self.feed(ack.replace('FRA', 'ITA') + '\n'), [])
        self.assertTrue(self.bridge.path.exists())
        self.assertEqual(self.feed(ack + '\n'), ['ack'])
        self.assertFalse(self.bridge.path.exists())
        self.assertEqual(self.feed(SEND + '\n'), [])
        self.assertEqual(self.feed(SEND.replace('revision=2', 'revision=3') + '\n'), ['published'])
        self.feed(LOAD + '\n')
        self.assertFalse(self.bridge.path.exists())

    def test_reset_stops_without_replaying_and_preserves_foreign_file(self):
        self.feed(LOAD + '\n' + SEND + '\n')
        self.bridge.path.write_text('other file')
        self.log.write_text('')
        with self.assertRaises(Rejected):
            self.bridge.poll()
        self.assertEqual(self.bridge.path.read_text(), 'other file')

    def test_smoke_mode_cannot_publish_pact(self):
        self.bridge = sb.ScriptBridge(self.log, self.root / 'dc_reply.txt')
        self.feed(LOAD + '\n' + SEND + '\n')
        script = self.bridge.path.read_text()
        self.assertIn('set_country_flag=dc_connected', script)
        self.assertNotIn('set_country_flag=dc_offer', script)
        ack = ACK
        self.assertEqual(self.feed(ack + '\n'), ['ack'])
        self.assertFalse(self.bridge.path.exists())

    def test_reload_cancels_publication_notice_in_same_batch(self):
        self.assertEqual(self.feed(LOAD + '\n' + SEND + '\n' + LOAD + '\n'), [])
        self.assertFalse(self.bridge.path.exists())

    def test_only_one_correlated_result_after_ack(self):
        ack = ACK
        result = SEND.replace('DC_PROBE', 'DC_RESULT').replace('|op=send', '') + '|kind=non_aggression|status=verified'
        self.assertEqual(self.feed(LOAD + '\n' + SEND + '\n' + result + '\n'), ['published'])
        self.assertEqual(self.feed(ack + '\n' + result.replace('FRA', 'ITA') + '\n'), ['ack'])
        self.assertEqual(self.feed((result + '\n') * 2), ['verified'])

    def test_in_game_intent_overrides_legacy_worker_mode(self):
        self.assertEqual(self.feed(LOAD + '\n' + SEND + '|intent=connection\n'), ['published'])
        script = self.bridge.path.read_text()
        self.assertIn('set_country_flag=dc_connected', script)
        self.assertIn('NOT={has_country_flag=dc_request_pact}', script)
        self.assertEqual(self.feed(ACK + '\n'), ['ack'])
        self.assertIsNone(self.bridge.offer)

        self.bridge.pact = False
        request = SEND.replace('revision=2', 'revision=3')
        self.assertEqual(self.feed(request + '|intent=non_aggression\n'), ['published'])
        script = self.bridge.path.read_text()
        self.assertIn('set_country_flag=dc_offer', script)
        self.assertIn('has_country_flag=dc_request_pact', script)
        self.assertNotIn('diplomatic_relation', script)
        self.assertEqual(self.feed(ACK[:-1] + '3\n'), ['ack'])
        self.assertEqual(self.bridge.offer['revision'], '3')
        result = request.replace('DC_PROBE', 'DC_RESULT').replace('|op=send', '')
        self.assertEqual(self.feed(result + '|kind=non_aggression|status=verified\n'), ['verified'])

    def test_rejects_unknown_intent_and_extra_fields_without_consuming_revision(self):
        self.feed(LOAD + '\n')
        for suffix in ('|intent=war', '|intent=', '|intent=connection|extra=yes'):
            self.assertEqual(self.feed(SEND + suffix + '\n'), [])
            self.assertFalse(self.bridge.path.exists())
        self.assertEqual(self.feed(SEND.replace('op=send', 'op=select') + '|intent=non_aggression\n'), [])
        self.assertEqual(self.feed(SEND + '|intent=connection\n'), ['published'])

    def test_stage_exposes_two_explicit_requests_behind_same_send_guard(self):
        mod = self.root / 'dc_script_bridge'
        sb.stage(mod)
        gui = (mod / 'interface/dc_local.gui').read_text()
        script = (mod / 'common/scripted_guis/dc_local.txt').read_text()
        self.assertIn('name = "dc_pact"', gui)
        self.assertIn('text = "dc_sb_connection"', gui)
        self.assertIn('text = "dc_sb_pact"', gui)
        self.assertIn('dc_pact_click_enabled = {', script)
        self.assertIn('|intent=connection', script)
        self.assertIn('|intent=non_aggression', script)
        self.assertEqual(script.count('diplomatic_relation ='), 1)
        connection, pact = script.split('dc_pact_click = {', 1)
        self.assertIn('clr_country_flag = dc_request_pact', connection)
        self.assertIn('set_country_flag = dc_request_pact', pact.split('dc_confirm_click', 1)[0])
        for lang in ('russian', 'english'):
            text = (mod / f'localisation/{lang}/dc_local_l_{lang}.yml').read_text(encoding='utf-8-sig')
            self.assertIn('dc_sb_connection:0', text)
            self.assertIn('dc_sb_pact:0', text)

    def test_cancel_retires_pending_file_and_rejects_late_ack(self):
        cancel = SEND.replace('op=send', 'op=cancel')
        self.assertEqual(self.feed(LOAD + '\n' + SEND + '\n' + cancel + '\n'), ['cancelled'])
        self.assertFalse(self.bridge.path.exists())
        self.assertIsNone(self.bridge.pending)
        self.assertEqual(self.feed(ACK + '\n' + SEND + '\n'), [])
        self.assertIsNone(self.bridge.offer)
        self.assertEqual(self.feed(SEND.replace('revision=2', 'revision=3') + '\n'), ['published'])

    def test_cancel_matches_only_current_request_or_offer(self):
        cancel = SEND.replace('op=send', 'op=cancel')
        self.feed(LOAD + '\n' + SEND + '\n')
        for wrong in (cancel.replace('FRA', 'ITA'), cancel.replace('revision=2', 'revision=3'),
                      cancel.replace('day=0', 'day=1'), cancel + '|intent=connection'):
            self.assertEqual(self.feed(wrong + '\n'), [])
            self.assertTrue(self.bridge.path.exists())
        self.assertEqual(self.feed(ACK + '\n'), ['ack'])
        self.assertIsNotNone(self.bridge.offer)
        self.assertEqual(self.feed(cancel + '\n'), ['cancelled'])
        result = SEND.replace('DC_PROBE', 'DC_RESULT').replace('|op=send', '')
        self.assertEqual(self.feed(result + '|kind=non_aggression|status=verified\n' + cancel + '\n'), [])
        self.assertIsNone(self.bridge.offer)

    def test_stage_has_cancel_without_diplomatic_effect_or_revision_increment(self):
        mod = self.root / 'dc_script_bridge'
        sb.stage(mod)
        gui = (mod / 'interface/dc_local.gui').read_text()
        script = (mod / 'common/scripted_guis/dc_local.txt').read_text()
        self.assertIn('name = "dc_cancel"', gui)
        self.assertIn('dc_cancel_click_enabled = {', script)
        cancel = script.split('dc_cancel_click = {', 1)[1].split('dc_close_click', 1)[0]
        self.assertIn('|op=cancel|', cancel)
        self.assertIn('clr_country_flag = dc_waiting', cancel)
        self.assertIn('clr_country_flag = dc_offer', cancel)
        self.assertIn('set_country_flag = dc_cancelled', cancel)
        self.assertNotIn('diplomatic_relation', cancel)
        self.assertNotIn('dc_local_target_revision = 1', cancel)
        for lang in ('russian', 'english'):
            text = (mod / f'localisation/{lang}/dc_local_l_{lang}.yml').read_text(encoding='utf-8-sig')
            self.assertIn('dc_sb_cancel:0', text)
            self.assertIn('dc_sb_cancelled:0', text)

    def test_supplies_intent_publishes_card_that_only_confirm_can_act_on(self):
        request = SEND + '|intent=supplies'
        self.assertEqual(self.feed(LOAD + '\n' + request + '\n'), ['published'])
        script = self.bridge.path.read_text()
        self.assertIn('set_country_flag=dc_offer', script)
        self.assertIn('has_country_flag=dc_request_supply', script)
        self.assertNotIn('send_equipment', script)
        self.assertEqual(self.feed(ACK + '\n'), ['ack'])
        self.assertEqual(self.bridge.offer['kind'], 'supplies')

    def test_supplies_result_needs_its_own_kind_and_matching_offer(self):
        request = SEND + '|intent=supplies'
        self.feed(LOAD + '\n' + request + '\n' + ACK + '\n')
        result = request.replace('DC_PROBE', 'DC_RESULT').replace('|op=send', '').replace('|intent=supplies', '')
        self.assertEqual(self.feed(result + '|kind=non_aggression|status=verified\n'), [])
        self.assertEqual(self.feed(result + '|kind=supplies|status=verified|db=50|da=0|rb=100|ra=150\n'),
                         ['verified'])
        self.assertIsNone(self.bridge.offer)

    def test_relations_intent_answers_from_game_state_without_offer(self):
        request = SEND + '|intent=relations'
        self.assertEqual(self.feed(LOAD + '\n' + request + '\n'), ['published'])
        script = self.bridge.path.read_text()
        self.assertIn('set_country_flag=dc_relations', script)
        self.assertIn('has_country_flag=dc_request_relations', script)
        self.assertNotIn('set_country_flag=dc_offer', script)
        self.assertEqual(self.feed(ACK + '\n'), ['ack'])
        self.assertIsNone(self.bridge.offer)

    def test_connection_guard_excludes_every_other_request(self):
        self.feed(LOAD + '\n' + SEND + '|intent=connection\n')
        script = self.bridge.path.read_text()
        for flag in ('dc_request_pact', 'dc_request_supply', 'dc_request_relations'):
            self.assertIn(f'NOT={{has_country_flag={flag}}}', script)

    def test_stage_relations_button_and_state_based_replies(self):
        mod = self.root / 'dc_script_bridge'
        sb.stage(mod)
        gui = (mod / 'interface/dc_local.gui').read_text()
        script = (mod / 'common/scripted_guis/dc_local.txt').read_text()
        loc = (mod / 'common/scripted_localisation/dc_local.txt').read_text()
        self.assertIn('name = "dc_relations"', gui)
        self.assertIn('text = "dc_sb_relations"', gui)
        cancel = gui.split('name = "dc_cancel"', 1)[1].split('}', 2)[0]
        self.assertIn('x = 700 y = 618', cancel)
        self.assertIn('|intent=relations', script)
        self.assertIn('dc_relations_click_enabled = {', script)
        section = script.split('dc_relations_click = {', 1)[1].split('dc_confirm_click', 1)[0]
        self.assertIn('set_country_flag = dc_request_relations', section)
        for effect in ('diplomatic_relation', 'send_equipment'):
            self.assertNotIn(effect, section)
        reply = loc.split('name = DC_LOCAL_REPLY', 1)[1]
        for trigger in ('has_war_with = PREV', 'has_non_aggression_pact_with = PREV', 'is_in_faction_with = PREV'):
            self.assertIn(trigger, reply)
        self.assertLess(reply.index('dc_sb_relations_war'), reply.index('dc_sb_relations_neutral'))
        self.assertEqual(loc.count('{'), loc.count('}'))
        for lang in ('russian', 'english'):
            text = (mod / f'localisation/{lang}/dc_local_l_{lang}.yml').read_text(encoding='utf-8-sig')
            for key in ('relations', 'relations_war', 'relations_pact', 'relations_faction', 'relations_neutral'):
                self.assertIn(f'dc_sb_{key}:0', text)

    def test_unknown_result_fields_are_ignored(self):
        self.feed(LOAD + '\n' + SEND + '\n' + ACK + '\n')
        result = SEND.replace('DC_PROBE', 'DC_RESULT').replace('|op=send', '')
        self.assertEqual(self.feed(result + '|kind=non_aggression|status=verified|dealer=yes\n'), [])
        self.assertEqual(self.feed(result + '|kind=non_aggression|status=verified\n'), ['verified'])

    def test_stage_has_supply_action_behind_the_same_confirm(self):
        mod = self.root / 'dc_script_bridge'
        sb.stage(mod)
        gui = (mod / 'interface/dc_local.gui').read_text()
        script = (mod / 'common/scripted_guis/dc_local.txt').read_text()
        self.assertIn('name = "dc_supply"', gui)
        self.assertIn('text = "dc_sb_supply"', gui)
        self.assertIn('|intent=supplies', script)
        self.assertIn('dc_supply_click_enabled = {', script)
        confirm = script.split('dc_confirm_click = {', 1)[1].split('dc_cancel_click', 1)[0]
        self.assertEqual(confirm.count('send_equipment'), 1)
        self.assertIn('has_country_flag = dc_request_supply', confirm)
        self.assertIn('set_country_flag = dc_supplies_verified', confirm)
        self.assertNotIn('dc_verified_supplies', confirm)
        donor = confirm.split('side=donor', 1)[1].split('"', 1)[0]
        self.assertIn('day=[?ROOT.dc_day|0]', donor)
        self.assertIn('revision=[?ROOT.dc_local_target_revision|0]', donor)
        self.assertIn('clr_country_flag = dc_supplies_verified', script)
        self.assertLess(confirm.index('clr_country_flag = dc_offer'), confirm.index('send_equipment'))
        for token in ('num_equipment@infantry_equipment', 'DC_EVENT|', 'subtract_from_variable'):
            self.assertIn(token, confirm)
        for f in mod.rglob('*'):
            if f.suffix in ('.gui', '.txt'):
                body = f.read_text(encoding='utf-8-sig')
                self.assertEqual(body.count('{'), body.count('}'), f)
        for lang in ('russian', 'english'):
            text = (mod / f'localisation/{lang}/dc_local_l_{lang}.yml').read_text(encoding='utf-8-sig')
            self.assertIn('dc_sb_supply:0', text)

    def auto(self, outcome=None):
        calls = []

        def deliver():
            calls.append(1)
            if outcome:
                raise Rejected(outcome)

        self.bridge = sb.ScriptBridge(self.log, self.root / 'dc_reply.txt', pact=True, deliver=deliver)
        return calls

    def test_auto_delivery_runs_once_per_published_request(self):
        calls = self.auto()
        self.assertEqual(self.feed(LOAD + '\n' + SEND + '\n'), ['published', 'delivered'])
        self.assertEqual(len(calls), 1)
        self.assertTrue(self.bridge.path.exists())
        self.assertEqual(self.feed(''), [])
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.feed(ACK + '\n'), ['ack'])
        self.assertEqual(len(calls), 1)

    def test_failed_delivery_is_reported_once_and_keeps_manual_path(self):
        calls = self.auto('not_foreground')
        self.assertEqual(self.feed(LOAD + '\n' + SEND + '\n'), ['published', 'delivery_failed:not_foreground'])
        self.assertTrue(self.bridge.path.exists())
        for _ in range(3):
            self.assertEqual(self.feed(''), [])
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.feed(ACK + '\n'), ['ack'])

    def test_no_delivery_for_request_cancelled_or_reloaded_in_same_batch(self):
        calls = self.auto()
        cancel = SEND.replace('op=send', 'op=cancel')
        self.assertEqual(self.feed(LOAD + '\n' + SEND + '\n' + cancel + '\n'), ['cancelled'])
        self.assertEqual(self.feed(SEND.replace('revision=2', 'revision=3') + '\n' + LOAD + '\n'), [])
        self.assertEqual(calls, [])
        self.assertFalse(self.bridge.path.exists())

    def test_new_revision_gets_its_own_single_delivery(self):
        calls = self.auto()
        self.feed(LOAD + '\n' + SEND + '\n')
        self.assertEqual(self.feed(SEND.replace('revision=2', 'revision=3') + '\n'), ['published', 'delivered'])
        self.assertEqual(len(calls), 2)

    def test_conflicting_file_is_not_overwritten(self):
        self.bridge.path.write_text('other file')
        with self.assertRaises((Rejected, FileExistsError)):
            self.feed(LOAD + '\n' + SEND + '\n')
        self.assertEqual(self.bridge.path.read_text(), 'other file')

    def test_profile_requires_matching_game_and_isolated_mod(self):
        from unittest.mock import patch
        user = self.root / 'HOI4-DC-Test-User'
        user.mkdir()
        config = user / 'dlc_load.json'
        config.write_text('{"enabled_mods":["mod/dc_script_bridge.mod"]}')
        with patch.object(sb, 'discover_install', return_value=(self.root, '1.20.1.0')):
            with self.assertRaises(Rejected):
                sb.check_profile(user)
        with patch.object(sb, 'discover_install', return_value=(self.root, '1.20.2.0')):
            sb.check_profile(user)
            config.write_text('{"enabled_mods":["mod/dc_script_bridge.mod","mod/other.mod"]}')
            with self.assertRaises(Rejected):
                sb.check_profile(user)

    def test_stage_has_only_one_pact_effect_behind_confirm(self):
        mod = self.root / 'dc_script_bridge'
        sb.stage(mod)
        gui = (mod / 'common/scripted_guis/dc_local.txt').read_text()
        before, confirm = gui.split('dc_confirm_click = {')
        self.assertNotIn('diplomatic_relation', before)
        self.assertEqual(confirm.count('diplomatic_relation ='), 1)
        self.assertLess(confirm.index('clr_country_flag = dc_offer'), confirm.index('diplomatic_relation'))
        self.assertIn('DC_RESULT|', confirm)
        self.assertIn('1.20.2.*', (mod / 'descriptor.mod').read_text())
        for f in mod.rglob('*'):
            if f.suffix in ('.gui', '.txt'):
                body = f.read_text(encoding='utf-8-sig')
                self.assertEqual(body.count('{'), body.count('}'), f)
        with self.assertRaises(Rejected):
            sb.stage(mod)
