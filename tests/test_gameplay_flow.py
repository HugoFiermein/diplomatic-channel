import unittest
from unittest.mock import Mock

from diplomatic_channel.adapter import Profile
from diplomatic_channel.core import Engine, Rejected
from diplomatic_channel.i18n import Language
from diplomatic_channel.local_probe import Probe


class Bridge:
    def __init__(self):
        self.effects = []
        self.shown = {}
        self.receipts = []
        self.text = 'Предлагаю договориться.'

    def effect(self, script):
        self.effects.append(script)
        return self.receipts

    def input(self, name):
        return self.text

    def display(self, key, text):
        self.shown[key] = text

    def clear(self, name):
        self.text = ''


class GameplayFlowTests(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(':memory:')
        self.addCleanup(self.engine.close)
        self.bridge = Bridge()
        self.provider = Mock()
        self.profile = Profile('native-probe-1.20.1', (), actions=(
            'create_faction', 'join_faction', 'declare_war', 'transfer_states', 'non_aggression', 'transfer_ships'),
            states=(28, 29), countries=('GER', 'FRA', 'ITA'))
        self.probe = Probe(self.engine, self.bridge, 'ru', self.profile, self.provider)
        self.fields = dict(campaign='123456-654321', tag='GER', day='0', op='send', target='FRA', revision='1')

    def send(self, action):
        self.provider.chat.return_value = dict(message='Обсудим условия.', proposal=action, accept=[])
        self.probe.handle(self.fields)
        return self.probe.offer

    def confirm(self):
        self.probe.handle(self.fields | dict(op='confirm', offer=self.probe.offer_token))

    def test_all_supported_actions_reach_card_but_not_game_until_confirm(self):
        self.send(dict(kind='create_faction', actor='GER', partner='FRA'))
        self.assertIn('GER — лидер', self.bridge.shown['dc_local_offer_details'])
        self.assertFalse(any('create_faction =' in s for s in self.bridge.effects))
        self.assertIn('create_faction', self.provider.chat.call_args.args[0]['facts']['allowed_actions'])
        self.assertNotIn('direct_delivery', self.provider.chat.call_args.args[0]['facts']['allowed_actions'])
        deal_id = self.probe.offer
        self.bridge.receipts = [f'DC_RESULT|id={deal_id}|campaign=123456-654321|kind=create_faction|status=applied|before=0|after=1']
        self.confirm()
        self.assertEqual(self.engine.deal(deal_id)['status'], 'verified')
        scripts = [s for s in self.bridge.effects if 'create_faction =' in s]
        self.assertEqual(len(scripts), 1)
        self.assertIn('dc_local_target_revision = 1', scripts[0])
        self.assertIn('dc_local_offer_a', scripts[0])
        with self.assertRaises(Rejected):
            self.confirm()
        self.assertEqual(len([s for s in self.bridge.effects if 'create_faction =' in s]), 1)

    def test_ship_delivery_uses_two_navy_deltas_and_never_spawns_ships(self):
        deal_id = self.send(dict(kind='transfer_ships', donor='GER', recipient='FRA', ship_type='destroyer', quantity=2))
        self.bridge.receipts = [f'DC_RESULT|id={deal_id}|campaign=123456-654321|kind=transfer_ships|status=applied|db=20|da=18|rb=5|ra=7']
        self.confirm()
        self.assertEqual(self.engine.deal(deal_id)['status'], 'verified')
        script = self.bridge.effects[-1]
        self.assertEqual(script.count('transfer_ship ='), 2)
        self.assertNotIn('create_equipment', script)
        self.assertIn('не конвойная доставка', self.bridge.shown['dc_local_reply'])

    def test_no_receipt_never_claims_execution_or_retries(self):
        deal_id = self.send(dict(kind='non_aggression', actor='GER', partner='FRA'))
        self.confirm()
        self.assertEqual(self.engine.deal(deal_id)['status'], 'uncertain')
        effects = len(self.bridge.effects)
        with self.assertRaises(Rejected):
            self.confirm()
        self.assertEqual(len(self.bridge.effects), effects)

    def test_lost_pact_response_is_visible_and_only_closes_current_submission(self):
        pact = dict(kind='non_aggression', actor='GER', partner='FRA')
        current = self.send(pact)
        other = self.engine.propose(self.probe.room, pact | dict(kind='create_faction'), 'FRA')['id']
        self.engine.assent(other, 'GER')
        self.engine.submit(other)
        self.bridge.effect = Mock(side_effect=Rejected('bridge_unverified'))
        with self.assertRaisesRegex(Rejected, 'bridge_unverified'):
            self.confirm()
        self.assertEqual(self.engine.deal(other)['status'], 'submitted')
        self.assertEqual(self.engine.deal(current)['status'], 'uncertain')
        self.assertIn('неопределён', self.bridge.shown['dc_local_offer_details'])
        with self.assertRaises(Rejected):
            self.confirm()
        self.bridge.effect.assert_called_once()

    def test_wrong_kind_refusal_cannot_block_a_late_pact_receipt(self):
        deal_id = self.send(dict(kind='non_aggression', actor='GER', partner='FRA'))
        self.bridge.receipts = [f'DC_RESULT|id={deal_id}|campaign=123456-654321|kind=declare_war|status=invalid']
        self.confirm()
        self.assertEqual(self.engine.deal(deal_id)['status'], 'uncertain')
        self.engine.receipt(dict(id=deal_id, campaign=self.engine.campaign, kind='non_aggression',
                                 status='applied', before='0', after='1'))
        self.assertEqual(self.engine.deal(deal_id)['status'], 'verified')

    def test_impossible_ship_counts_do_not_verify_even_with_matching_deltas(self):
        deal_id = self.send(dict(kind='transfer_ships', donor='GER', recipient='FRA', ship_type='destroyer', quantity=2))
        self.bridge.receipts = [f'DC_RESULT|id={deal_id}|campaign=123456-654321|kind=transfer_ships|status=applied|db=1|da=-1|rb=0|ra=2']
        self.confirm()
        self.assertEqual(self.engine.deal(deal_id)['status'], 'uncertain')

    def test_requesting_ai_war_does_not_need_victim_or_player_signature(self):
        deal_id = self.send(dict(kind='declare_war', actor='FRA', partner='GER', target='ITA', war_goal='annex_everything'))
        self.bridge.receipts = [f'DC_RESULT|id={deal_id}|campaign=123456-654321|kind=declare_war|status=applied|before=0|after=1']
        self.confirm()
        self.assertEqual(self.engine.deal(deal_id)['accepted'], ['FRA'])
        self.assertEqual(self.engine.deal(deal_id)['status'], 'verified')

    def test_unsupported_delivery_focus_and_ids_are_rejected_before_card(self):
        values = [dict(kind='direct_delivery', donor='GER', recipient='FRA', equipment='fighter_equipment', quantity=10),
                  dict(kind='select_focus', actor='FRA', partner='GER', focus='FRA_unknown'),
                  dict(kind='transfer_states', donor='GER', recipient='FRA', states=[99999]),
                  dict(kind='transfer_ships', donor='GER', recipient='FRA', ship_type='invented_hull', quantity=1)]
        for value in values:
            with self.subTest(value=value):
                self.setUp()
                with self.assertRaises(Rejected):
                    self.send(value)
                self.assertIsNone(self.probe.offer)
                self.assertEqual(self.engine.deals(self.probe.room), [])
                self.assertFalse(any('dc_tx_' in s for s in self.bridge.effects))

    def test_worker_rechecks_profile_before_confirm_with_new_flag(self):
        import hashlib
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from diplomatic_channel import local_probe
        self.send(dict(kind='non_aggression', actor='GER', partner='FRA'))
        fields = self.fields | dict(op='confirm', offer=self.probe.offer_token)
        line = 'DC_PROBE|' + '|'.join(f'{k}={v}' for k, v in fields.items())
        with tempfile.TemporaryDirectory() as temp:
            userdir, bundle = Path(temp, 'HOI4-DC-Test-User'), Path(temp, 'bundle')
            (userdir / 'logs').mkdir(parents=True)
            bundle.mkdir()
            client = b'def send(*args): raise AssertionError("No bridge calls allowed")\n'
            (bundle / 'hoi4bridge.py').write_bytes(client)
            with (patch.object(local_probe, 'CLIENT_SHA256', hashlib.sha256(client).hexdigest()),
                  patch.object(local_probe, 'NativeBridge', return_value=self.bridge),
                  patch.object(local_probe, 'Engine', return_value=self.engine),
                  patch.object(local_probe, 'Settings'),
                  patch.object(local_probe, 'Probe', return_value=self.probe),
                  patch.object(local_probe.Profile, 'native_probe', side_effect=[self.profile, Profile.unknown('changed')]) as factory,
                  patch.object(local_probe, '_read_current_lines', return_value=[
                      'DC_RESULT|campaign=123456-654321|id=old|status=stale', line]),
                  patch.object(local_probe, '_release_busy', wraps=local_probe._release_busy) as release,
                  patch.object(local_probe.time, 'sleep', side_effect=StopIteration)):
                with self.assertRaises(StopIteration):
                    local_probe.run(userdir, bundle, version='1.20.1', enable_actions=True)
                self.assertEqual(factory.call_count, 2)
                release.assert_called_once()
                self.assertEqual(release.call_args.args[1]['op'], 'confirm')
        self.assertFalse(self.probe.profile.writable)
        self.assertFalse(any('diplomatic_relation =' in s for s in self.bridge.effects))

    def test_localised_summaries_always_include_action_targets(self):
        values = [dict(kind='create_faction', actor='GER', partner='FRA'),
                  dict(kind='join_faction', actor='GER', partner='FRA'),
                  dict(kind='non_aggression', actor='GER', partner='FRA'),
                  dict(kind='declare_war', actor='GER', partner='FRA', target='ITA', war_goal='annex_everything'),
                  dict(kind='transfer_states', donor='GER', recipient='FRA', states=[28, 29])]
        for lang in ('ru', 'en'):
            for value in values:
                with self.subTest(lang=lang, value=value):
                    text = Language(lang).action(value)
                    self.assertIn('GER', text)
                    if value['kind'] == 'declare_war':
                        self.assertIn('ITA', text)
                    elif value['kind'] == 'transfer_states':
                        self.assertIn('28, 29', text)
                    else:
                        self.assertIn('FRA', text)
