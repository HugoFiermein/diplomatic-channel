import json
import tempfile
import unittest
from pathlib import Path

from diplomatic_channel.core import Engine, Rejected
from diplomatic_channel.adapter import compile_transfer, parse_line, Profile


ACTION = dict(kind='direct_delivery', donor='AAA', recipient='BBB', equipment='infantry_equipment', quantity=100)


class FakeProvider:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = []

    def chat(self, context):
        self.calls.append(context)
        return next(self.replies)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'memory.sqlite'
        self.e = Engine(self.path)
        self.e.bind('123456-654321', 'AAA', 20, 'session1')
        self.room = self.e.private('BBB')

    def tearDown(self):
        self.e.close()
        self.tmp.cleanup()

    def proposal(self):
        return self.e.propose(self.room, ACTION, 'BBB')

    def test_receipt_timeout_is_uncertain_and_a_late_receipt_can_verify(self):
        d = self.proposal()
        self.e.assent(d['id'], 'AAA')
        sent = self.e.submit(d['id'])
        self.assertTrue(self.e.expire_receipts(sent['submitted_at'] + 16))
        self.assertEqual(self.e.deal(d['id'])['status'], 'uncertain')
        with self.assertRaises(Rejected):
            self.e.submit(d['id'])
        self.e.receipt(dict(id=d['id'], campaign=self.e.campaign, status='applied', db='200', da='100', rb='5', ra='105'))
        self.assertEqual(self.e.deal(d['id'])['status'], 'verified')

    def test_wrong_stock_delta_is_not_reported_as_success(self):
        d = self.proposal()
        self.e.assent(d['id'], 'AAA')
        self.e.submit(d['id'])
        self.e.receipt(dict(id=d['id'], campaign=self.e.campaign, status='applied', db='99', da='0', rb='5', ra='105'))
        self.assertEqual(self.e.deal(d['id'])['status'], 'uncertain')

    def test_invalid_reply_cannot_partially_commit_a_proposal(self):
        reply = dict(message='Agree', proposal=ACTION, accept=['nonexistent'])
        with self.assertRaises(Rejected):
            self.e.apply_reply(self.room, 'BBB', reply, self.e.session)
        self.assertEqual(self.e.deals(self.room), [])

    def test_requires_separate_player_assent_then_explicit_execution(self):
        d = self.proposal()
        with self.assertRaises(Rejected):
            self.e.submit(d['id'])
        self.e.assent(d['id'], 'AAA')
        self.assertEqual(self.e.submit(d['id'])['status'], 'submitted')
        with self.assertRaises(Rejected):
            self.e.submit(d['id'])

    def test_cannot_sign_for_other_country(self):
        d = self.proposal()
        with self.assertRaises(Rejected):
            self.e.model_assent(d['id'], speaker='BBB', claimed='AAA')

    def test_rejects_unknown_action_injected_tag_and_bool_quantity(self):
        for changes in [dict(kind='raw_console'), dict(donor='AAA } annex = BBB'), dict(quantity=True), dict(quantity=-1), dict(extra='code')]:
            with self.subTest(changes=changes), self.assertRaises(Rejected):
                self.e.propose(self.room, ACTION | changes, 'BBB')

    def test_group_history_does_not_copy_private_messages(self):
        self.e.message(self.room, 'AAA', 'PRIVATE SECRET')
        group = self.e.invite(self.room, 'CCC')
        self.assertNotEqual(group, self.room)
        self.assertNotIn('PRIVATE SECRET', json.dumps(self.e.context(group, 'CCC')))
        self.e.message(group, 'AAA', 'Explicitly shared')
        self.assertIn('Explicitly shared', json.dumps(self.e.context(group, 'CCC')))
        self.e.invite(group, 'DDD')
        with self.assertRaises(Rejected):
            self.e.invite(group, 'EEE')

    def test_new_invitee_cannot_sign_or_rewrite_existing_deal(self):
        group = self.e.invite(self.room, 'CCC')
        d = self.e.propose(group, ACTION, 'BBB')
        with self.assertRaises(Rejected):
            self.e.assent(d['id'], 'CCC')
        self.assertEqual(self.e.deal(d['id'])['accepted'], ['BBB'])

    def test_submitted_survives_restart_but_never_replays(self):
        d = self.proposal()
        self.e.assent(d['id'], 'AAA')
        self.e.submit(d['id'])
        self.e.close()
        self.e = Engine(self.path)
        self.e.bind('123456-654321', 'AAA', 20, 'session2')
        self.assertEqual(self.e.deal(d['id'])['status'], 'uncertain')
        with self.assertRaises(Rejected):
            self.e.submit(d['id'])
        self.assertEqual(len(self.e.rooms()), 1)

    def test_load_invalidates_unconfirmed_deals(self):
        d = self.proposal()
        self.e.bind('123456-654321', 'AAA', 10, 'load2')
        with self.assertRaises(Rejected):
            self.e.assent(d['id'], 'AAA')

    def test_events_deduplicate_cooldown_limit_and_no_backlog(self):
        self.assertFalse(self.e.event('old', 'BBB', 'war', 19))
        self.assertTrue(self.e.event('1', 'BBB', 'war', 20))
        self.assertFalse(self.e.event('1', 'BBB', 'war', 20))
        self.assertFalse(self.e.event('2', 'BBB', 'war', 21))
        self.e.initiative = False
        self.assertFalse(self.e.event('3', 'CCC', 'war', 22))

    def test_only_addressed_speaker_receives_turn(self):
        group = self.e.invite(self.room, 'CCC')
        p = FakeProvider([dict(message='Нет.', proposal=None, accept=[])])
        self.e.turn(group, 'BBB', 'Поставьте 100 винтовок', {}, p)
        self.assertEqual(len(p.calls), 1)
        self.assertEqual(p.calls[0]['speaker'], 'BBB')
        self.assertNotIn('PRIVATE SECRET', json.dumps(p.calls))

    def test_bad_model_response_cannot_create_deal(self):
        p = FakeProvider([dict(message='Да', proposal=ACTION | dict(quantity=0), accept=[])])
        with self.assertRaises(Rejected):
            self.e.turn(self.room, 'BBB', 'Привет', {}, p)
        self.assertEqual(self.e.deals(self.room), [])


class AdapterTests(unittest.TestCase):
    def test_generated_effect_checks_stock_before_transfer_and_receipts_after(self):
        d = ACTION | dict(id='a' * 32, campaign='123456-654321', player='AAA', day=20)
        script = compile_transfer(d, Profile.vanilla())
        self.assertIn('has_equipment = { infantry_equipment > 99 }', script)
        self.assertEqual(script.count('send_equipment ='), 1)
        self.assertNotIn('add_equipment_to_stockpile', script)
        self.assertLess(script.index('has_equipment'), script.index('send_equipment'))
        self.assertIn('dc_tx_' + 'a' * 32, script)
        self.assertIn('DC_RESULT|', script)
        self.assertIn('num_equipment@infantry_equipment', script)

    def test_unknown_profile_disallows_effects_and_unknown_ids(self):
        d = ACTION | dict(id='a' * 32, campaign='123456-654321', player='AAA', day=20)
        with self.assertRaises(Rejected):
            compile_transfer(d, Profile.unknown('Конфликт модов'))
        with self.assertRaises(Rejected):
            compile_transfer(d | dict(equipment='not_real'), Profile.vanilla())

    def test_protocol_parser_rejects_unresolved_script_tokens(self):
        self.assertIsNone(parse_line('DC_STATE|tag=[This.GetTag]|day=2'))
        kind, fields = parse_line('[12:00][1936.1.1]: DC_STATE|tag=AAA|day=2')
        self.assertEqual(kind, 'STATE')
        self.assertEqual(fields['tag'], 'AAA')


if __name__ == '__main__':
    unittest.main()
