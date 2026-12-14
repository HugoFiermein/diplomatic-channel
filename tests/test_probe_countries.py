import re
import unittest

from diplomatic_channel import probe_countries as countries
from diplomatic_channel.adapter import Profile, parse_line
from diplomatic_channel.core import Rejected


def fields(op='select', target='FRA', revision='1', **extra):
    value = dict(campaign='123456-654321', tag='GER', day='3', op=op,
                 target=target, revision=revision)
    return value | extra


class CountryValidationTests(unittest.TestCase):
    def test_selection_event_and_dynamic_target(self):
        event = countries.validate_event(fields(target='D01'))
        self.assertEqual(event.selection, countries.Selection('123456-654321', 'GER', 'D01', 1))
        self.assertEqual((event.op, event.day, event.offer), ('select', 3, None))
        self.assertEqual(countries.validate_target('D01', 'GER'), 'D01')

    def test_rejects_unsafe_or_unresolved_fields(self):
        invalid = [fields(target=t) for t in ('fra', ' FRA', 'FRA\n', 'FRA } annex_country = GER',
                                              '[PREV.GetTag]', 'GER', 'ÉNG', '', None, 123)]
        invalid += [fields(revision=r) for r in ('0', '-1', '01', '1.0', '١', '1000001', 1, None)]
        invalid += [fields(tag='ger'), fields(op='deliver'), fields(day='٣'), fields(day='2000001'),
                    fields(campaign='123456-65432١'), fields(unexpected='yes'), fields(offer='0-0'),
                    fields(op='confirm'), fields(op='confirm', offer='123456-654321|x=yes')]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(Rejected):
                countries.validate_event(value)

    def test_parse_line_rejects_duplicates_and_unexpanded_scope(self):
        self.assertIsNone(parse_line('DC_PROBE|target=FRA|target=ENG'))
        self.assertIsNone(parse_line('DC_PROBE|target=[PREV.GetTag]'))
        payload = '|'.join(f'{k}={v}' for k, v in fields().items())
        kind, value = parse_line('DC_PROBE|' + payload)
        self.assertEqual(kind, 'PROBE')
        self.assertEqual(countries.validate_event(value).selection.target, 'FRA')

    def test_send_may_bootstrap_but_select_invalidates_even_same_target(self):
        state = countries.PickerState()
        event = countries.validate_event(fields(op='send'))
        self.assertTrue(state.accept(event))
        state.bind_offer()
        self.assertFalse(state.accept(event))
        self.assertIsNotNone(state.offer_selection)
        self.assertTrue(state.accept(countries.validate_event(fields())))
        self.assertIsNone(state.offer_selection)

    def test_a_b_a_old_confirm_and_replayed_revision_are_rejected(self):
        state = countries.PickerState()
        state.accept(countries.validate_event(fields()))
        state.bind_offer()
        old = countries.validate_event(fields(op='confirm', offer='123456-654321'))
        state.accept(countries.validate_event(fields(target='ENG', revision='2')))
        state.accept(countries.validate_event(fields(revision='3')))
        with self.assertRaises(Rejected):
            state.confirm(old, '123456-654321')
        for event in (fields(revision='1'), fields(target='ENG', revision='3')):
            with self.subTest(event=event), self.assertRaises(Rejected):
                state.accept(countries.validate_event(event))

    def test_confirm_requires_current_bound_offer_and_token(self):
        state = countries.PickerState()
        event = countries.validate_event(fields(op='confirm', offer='123456-654321'))
        with self.assertRaises(Rejected):
            state.confirm(event, '123456-654321')
        state.accept(countries.validate_event(fields()))
        state.bind_offer()
        state.confirm(event, '123456-654321')
        with self.assertRaises(Rejected):
            state.confirm(event, '654321-123456')
        state.bind_offer()
        with self.assertRaises(Rejected):
            state.confirm(countries.validate_event(fields(op='confirm', offer='0-0')), '0-0')
        state.clear()
        with self.assertRaises(Rejected):
            state.confirm(event, '123456-654321')


class CountryGenerationTests(unittest.TestCase):
    def setUp(self):
        self.selection = countries.Selection('123456-654321', 'GER', 'FRA', 7)
        self.profile = Profile('native-probe-1.20.1', ('infantry_equipment',))
        self.deal = dict(id='a' * 32, campaign=self.selection.campaign, player='GER', day=3,
                         kind='direct_delivery', donor='GER', recipient='FRA',
                         equipment='infantry_equipment', quantity=1)

    def test_gui_fragments_are_bounded_localised_and_scrollable(self):
        gui = countries.GUI_ENTRIES + countries.GUI_SELECTED + countries.GUI_PICKER
        for name in ('dc_local_country_flag', 'dc_local_selected_flag', 'dc_local_country_grid',
                     'dc_local_selected_grid'):
            self.assertIn(f'name = "{name}"', gui)
        self.assertIn('text = "[THIS.GetName]"', gui)
        self.assertIn('truncate = yes', gui)
        self.assertIn('fixedsize = yes', gui)
        self.assertIn('pdx_tooltip = "dc_local_country_full_name"', gui)
        self.assertIn('verticalScrollbar = "right_vertical_slider"', countries.GUI_PICKER)
        self.assertNotIn('max_slots_vertical', countries.GUI_PICKER)
        self.assertNotIn('editBoxType', gui)
        self.assertEqual(countries.LOCALISATION['dc_local_country_full_name'], '[THIS.GetName]')

    def test_scripted_fragments_clear_offer_and_log_snapshot(self):
        self.assertEqual((countries.DYNAMIC_LISTS + countries.PICKER_DYNAMIC_LISTS).count('change_scope = yes'), 2)
        self.assertIn('array = dc_local_targets', countries.PICKER_DYNAMIC_LISTS)
        self.assertIn('image = [THIS.GetFlag]', countries.PROPERTIES)
        self.assertNotIn('dc_local_picker_visible', countries.TRIGGERS)
        self.assertIn('dc_local_rebuild_targets = {', countries.SCRIPTED_EFFECTS)
        self.assertIn('every_country = {', countries.SCRIPTED_EFFECTS)
        self.assertIn('dc_local_targets = PREV.id', countries.SCRIPTED_EFFECTS)
        for op in ('select', 'send', 'confirm'):
            self.assertIn(f'|op={op}|target=[PREV.GetTag]|revision=[?dc_local_target_revision|0]', countries.EFFECTS + countries.PICKER_EFFECTS)
        self.assertIn('add_to_variable = { dc_local_target_revision = 1 }', countries.PICKER_EFFECTS)
        for key in ('dc_local_offer_a', 'dc_local_offer_b'):
            self.assertIn(f'set_variable = {{ {key} = 0 }}', countries.PICKER_EFFECTS)

    def test_scope_probe_is_explicit_and_has_no_delivery_or_worker_event(self):
        self.assertTrue(countries.SCOPE_CONTRACT_REQUIRES_RUNTIME_PROBE)
        probe = countries.SCOPE_PROBE_EFFECTS
        self.assertIn('DC_SCOPE|stage=owner|this=[THIS.GetTag]|root=[ROOT.GetTag]', probe)
        self.assertIn('DC_SCOPE|stage=entry|this=[THIS.GetTag]|root=[ROOT.GetTag]', probe)
        self.assertIn('DC_SCOPE|stage=root|this=[THIS.GetTag]|prev=[PREV.GetTag]', probe)
        for unsafe in ('DC_PROBE', 'send_equipment', 'country_event', 'set_variable', 'set_country_flag',
                       'dc_local_rebuild_targets'):
            self.assertNotIn(unsafe, probe)
        self.assertIn('dc_local_country_flag_click_enabled = { exists = yes }', countries.SCOPE_PROBE_TRIGGERS)
        self.assertNotIn('ROOT', countries.SCOPE_PROBE_TRIGGERS)

    def test_guarded_transfer_checks_selection_in_the_same_effect_before_transfer(self):
        script = countries.guarded_transfer(self.deal, self.profile, self.selection, '123456-654321')
        self.assertNotIn('eval_effect', script)
        for guard in ('dc_local_target_revision = 7', 'dc_local_offer_a = 123456',
                      'dc_local_offer_b = 654321', 'var:dc_local_target_country', 'tag = FRA'):
            self.assertLess(script.index(guard), script.index('send_equipment'))
        self.assertIn('DC_RESULT|id=' + self.deal['id'] + '|campaign=123456-654321|status=stale', script)
        self.assertIn('has_global_flag = dc_tx_', script)
        self.assertIn('dc_day = 3', script)
        self.assertIn('has_equipment', script)

    def test_guarded_offer_publication_does_not_check_the_old_token(self):
        script = countries.offer_publication(self.selection, '123456-654321')
        self.assertIn('check_variable = { dc_local_target_revision = 7 }', script)
        self.assertNotIn('check_variable = { dc_local_offer_a', script)
        self.assertLess(script.index('tag = FRA'), script.index('set_variable = { dc_local_offer_a'))
        self.assertNotIn('send_equipment', script)

    def test_generation_rejects_untrusted_target_token_deal_or_profile(self):
        for token in ('0-0', '123456-654321 }', None):
            with self.subTest(token=token), self.assertRaises(Rejected):
                countries.offer_publication(self.selection, token)
        with self.assertRaises(Rejected):
            countries.Selection('123456-654321', 'GER', 'FRA }', 7)
        with self.assertRaises(Rejected):
            countries.Selection('123456-654321', 'GER', 'FRA', True)
        for player in (None, '', 'GER }', 3):
            with self.subTest(player=player), self.assertRaises(Rejected):
                countries.Selection('123456-654321', player, 'FRA', 7)
        for change in (dict(recipient='ENG'), dict(player='ITA'), dict(campaign='654321-123456')):
            with self.subTest(change=change), self.assertRaises(Rejected):
                countries.guarded_transfer(self.deal | change, self.profile, self.selection, '123456-654321')
        with self.assertRaises(Rejected):
            countries.guarded_transfer(self.deal, Profile('vanilla-1.11', ('infantry_equipment',)),
                                       self.selection, '123456-654321')

    def test_generated_blocks_have_balanced_braces_and_unique_gui_names(self):
        for fragment in (countries.GUI_ENTRIES, countries.GUI_SELECTED, countries.GUI_PICKER,
                         countries.EFFECTS, countries.SCOPE_PROBE_EFFECTS, countries.SCRIPTED_EFFECTS,
                         countries.DYNAMIC_LISTS, countries.PROPERTIES, countries.TRIGGERS,
                         countries.PICKER_DYNAMIC_LISTS, countries.PICKER_PROPERTIES,
                         countries.PICKER_TRIGGERS, countries.PICKER_EFFECTS):
            with self.subTest(fragment=fragment[:60]):
                self.assertEqual(fragment.count('{'), fragment.count('}'))
        names = re.findall(r'name = "([^"]+)"', countries.GUI_ENTRIES + countries.GUI_SELECTED + countries.GUI_PICKER)
        self.assertEqual(len(names), len(set(names)))


if __name__ == '__main__':
    unittest.main()
