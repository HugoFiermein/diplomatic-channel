import unittest

from diplomatic_channel.offline import OfflineProvider


class OfflineTests(unittest.TestCase):
    def test_fixture_uses_only_explicit_equipment_and_amount(self):
        context = dict(player='AAA', speaker='BBB', history=[dict(text='Передать 1 infantry_equipment')],
                       facts=dict(allowed_equipment=['infantry_equipment']))
        response = OfflineProvider().chat(context)
        self.assertTrue(response['message'].startswith('[OFFLINE TEST]'))
        self.assertEqual(response['proposal'], dict(kind='direct_delivery', donor='AAA', recipient='BBB',
                                                   equipment='infantry_equipment', quantity=1))
        context['facts']['allowed_equipment'] = []
        self.assertIsNone(OfflineProvider().chat(context)['proposal'])

    def test_initiative_fixture_never_proposes_or_accepts_a_deal(self):
        response = OfflineProvider().chat(dict(observed_event='war'))
        self.assertIsNone(response['proposal'])
        self.assertEqual(response['accept'], [])


if __name__ == '__main__':
    unittest.main()
