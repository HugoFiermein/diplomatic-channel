import unittest

from diplomatic_channel.core import Engine, Rejected, action


class GameplayActionTests(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(':memory:')
        self.addCleanup(self.engine.close)
        self.engine.bind('123456-654321', 'GER', 0, 'session')
        self.room = self.engine.private('FRA')

    def test_new_proposal_shapes_round_trip(self):
        values = [
            dict(kind='create_faction', actor='GER', partner='FRA'),
            dict(kind='join_faction', actor='GER', partner='FRA'),
            dict(kind='declare_war', actor='GER', partner='FRA', target='ITA', war_goal='annex_everything'),
            dict(kind='transfer_states', donor='GER', recipient='FRA', states=[28, 29]),
            dict(kind='select_focus', actor='FRA', partner='GER', focus='FRA_strengthen_government'),
            dict(kind='non_aggression', actor='GER', partner='FRA'),
        ]
        for value in values:
            with self.subTest(kind=value['kind']):
                self.assertEqual(action(value), value)
                deal = self.engine.propose(self.room, value, 'FRA')
                self.assertEqual(self.engine.deal(deal['id'])['kind'], value['kind'])
        self.assertEqual(len(self.engine.context(self.room, 'FRA')['deals']), len(values))

    def test_rejects_script_fields_duplicate_states_and_bad_ids(self):
        base = dict(kind='transfer_states', donor='GER', recipient='FRA', states=[28])
        invalid = [base | dict(states=[True]), base | dict(states=[28, 28]), base | dict(states=[]),
                   base | dict(states=[-1]), base | dict(command='annex FRA'),
                   dict(kind='select_focus', actor='FRA', partner='GER', focus='x } annex = GER'),
                   dict(kind='declare_war', actor='GER', partner='FRA', target='GER', war_goal='annex_everything'),
                   dict(kind='raw_script', actor='GER', partner='FRA', script='annex = ITA')]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(Rejected):
                action(value)

    def test_model_does_not_sign_player_and_bilateral_needs_both(self):
        deal = self.engine.propose(self.room, dict(kind='create_faction', actor='GER', partner='FRA'), 'FRA')
        with self.assertRaises(Rejected):
            self.engine.submit(deal['id'])
        self.engine.assent(deal['id'], 'GER')
        self.assertEqual(self.engine.submit(deal['id'])['status'], 'submitted')
        with self.assertRaises(Rejected):
            self.engine.submit(deal['id'])

    def test_war_victim_does_not_have_to_consent(self):
        value = dict(kind='declare_war', actor='GER', partner='FRA', target='FRA', war_goal='annex_everything')
        deal = self.engine.propose(self.room, value, 'GER')
        self.assertEqual(self.engine.submit(deal['id'])['status'], 'submitted')
        with self.assertRaises(Rejected):
            self.engine.assent(deal['id'], 'FRA')

    def test_war_against_third_party_requires_actor_not_victim(self):
        value = dict(kind='declare_war', actor='FRA', partner='GER', target='ITA', war_goal='annex_everything')
        deal = self.engine.propose(self.room, value, 'GER')
        self.assertEqual(deal['accepted'], [])
        with self.assertRaises(Rejected):
            self.engine.submit(deal['id'])
        self.engine.model_assent(deal['id'], 'FRA', 'FRA')
        self.engine.submit(deal['id'])

    def test_new_action_needs_advertised_capability_before_reply_commit(self):
        value = dict(kind='create_faction', actor='GER', partner='FRA')
        self.engine.prepare_turn(self.room, 'FRA', 'Союз?', {'allowed_actions': []})
        with self.assertRaises(Rejected):
            self.engine.apply_reply(self.room, 'FRA', dict(message='Да', proposal=value, accept=[]), 'session')
        self.assertEqual(self.engine.deals(self.room), [])

    def test_receipt_requires_matching_kind_and_measured_postcondition(self):
        value = dict(kind='create_faction', actor='GER', partner='FRA')
        deal = self.engine.propose(self.room, value, 'FRA')
        self.engine.assent(deal['id'], 'GER')
        self.engine.submit(deal['id'])
        receipt = dict(id=deal['id'], campaign=self.engine.campaign, status='applied',
                       kind='create_faction', before='0', after='1')
        self.engine.receipt(receipt | dict(after='0'))
        self.assertEqual(self.engine.deal(deal['id'])['status'], 'uncertain')
        self.engine.receipt(receipt | dict(kind='join_faction'))
        self.assertEqual(self.engine.deal(deal['id'])['status'], 'uncertain')
        self.engine.receipt(receipt)
        self.assertEqual(self.engine.deal(deal['id'])['status'], 'verified')

    def test_mixed_action_types_do_not_depend_on_json_field_order(self):
        self.engine.propose(self.room, dict(kind='create_faction', actor='GER', partner='FRA'), 'FRA')
        value = dict(donor='GER', recipient='FRA', states=[28], kind='transfer_states')
        first = self.engine.propose(self.room, value, 'FRA')
        self.assertEqual(first['id'], self.engine.propose(self.room, value, 'FRA')['id'])

    def test_provider_cannot_mutate_cached_capabilities(self):
        request = self.engine.prepare_turn(self.room, 'FRA', 'Привет', {'allowed_actions': []})
        request['facts']['allowed_actions'].append('create_faction')
        with self.assertRaises(Rejected):
            self.engine.apply_reply(self.room, 'FRA', dict(message='Да', proposal=dict(
                kind='create_faction', actor='GER', partner='FRA'), accept=[]), 'session')
        self.assertEqual(self.engine.deals(self.room), [])

    def test_unknown_promise_text_is_never_an_effect(self):
        self.engine.apply_reply(self.room, 'FRA', dict(message='Мы передадим все колонии.', proposal=None, accept=[]), 'session')
        self.assertEqual(self.engine.deals(self.room), [])
