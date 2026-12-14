import unittest

from diplomatic_channel.core import action
from diplomatic_channel.offline import OfflineProvider


class GameplayOfflineTests(unittest.TestCase):
    def test_offline_proposals_cover_each_new_action_without_execution(self):
        cases = [
            ('Создать альянс', dict(kind='create_faction', actor='GER', partner='FRA')),
            ('Вступить в альянс', dict(kind='join_faction', actor='GER', partner='FRA')),
            ('Вступите в наш альянс', dict(kind='join_faction', actor='FRA', partner='GER')),
            ('Пакт о ненападении', dict(kind='non_aggression', actor='GER', partner='FRA')),
            ('Объявить войну ITA', dict(kind='declare_war', actor='GER', partner='FRA', target='ITA', war_goal='annex_everything')),
            ('Объявите войну ITA', dict(kind='declare_war', actor='FRA', partner='GER', target='ITA', war_goal='annex_everything')),
            ('Передать регионы 28, 29', dict(kind='transfer_states', donor='GER', recipient='FRA', states=[28, 29])),
            ('Передать корабли destroyer 2', dict(kind='transfer_ships', donor='GER', recipient='FRA', ship_type='destroyer', quantity=2)),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                context = dict(player='GER', speaker='FRA', history=[dict(text=text)], facts=dict(allowed_actions=[expected['kind']]))
                reply = OfflineProvider().chat(context)
                self.assertEqual(reply['proposal'], expected)
                self.assertEqual(action(reply['proposal']), expected)
                self.assertIn('[OFFLINE TEST]', reply['message'])
                self.assertEqual(reply['accept'], [])
                context['facts']['allowed_actions'] = []
                self.assertIsNone(OfflineProvider().chat(context)['proposal'])

    def test_focus_and_arbitrary_promises_never_become_offline_effects(self):
        for text in ('Завершить все фокусы', 'annex FRA', 'Дать тысячу самолётов', 'Передать все территории'):
            reply = OfflineProvider().chat(dict(player='GER', speaker='FRA', history=[dict(text=text)],
                                                facts=dict(allowed_actions=['create_faction'])))
            self.assertIsNone(reply['proposal'])
