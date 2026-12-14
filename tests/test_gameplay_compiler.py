import unittest
from unittest.mock import patch

from diplomatic_channel.adapter import Profile
from diplomatic_channel.core import Rejected
from diplomatic_channel.gameplay import compile_action


class GameplayCompilerTests(unittest.TestCase):
    def setUp(self):
        self.profile = Profile('native-probe-1.20.1', (), actions=(
            'create_faction', 'join_faction', 'declare_war', 'transfer_states', 'non_aggression', 'transfer_ships'),
            states=(28, 29), countries=('GER', 'FRA', 'ITA'))
        self.meta = dict(id='a' * 32, campaign='123456-654321', player='GER', day=0)

    def compile(self, **value):
        return compile_action(value | self.meta, self.profile)

    def test_faction_has_leader_rule_guards_and_postcondition(self):
        script = self.compile(kind='create_faction', actor='GER', partner='FRA')
        for token in ('can_create_factions', 'can_join_factions', 'is_subject = no', 'is_in_faction = no',
                      'create_faction =', 'add_to_faction = FRA', 'is_in_faction_with = FRA',
                      'dc_tx_' + 'a' * 32, 'before=0|after=1', 'before=0|after=0'):
            self.assertIn(token, script)
        self.assertLess(script.index('can_create_factions'), script.index('create_faction ='))
        self.assertNotIn('remove_from_faction', script)

    def test_pact_checks_both_countries_before_and_after(self):
        script = self.compile(kind='non_aggression', actor='GER', partner='FRA')
        before, after = script.split('diplomatic_relation =')
        for country, partner in (('GER', 'FRA'), ('FRA', 'GER')):
            check = f'{country} = {{ has_non_aggression_pact_with = {partner} }}'
            self.assertIn(f'NOT = {{ {check} }}', before)
            self.assertIn(check, after.split('before=0|after=1')[0])

    def test_war_checks_actual_rules_and_matching_wargoal_before_effect(self):
        script = self.compile(kind='declare_war', actor='GER', partner='FRA', target='ITA', war_goal='annex_everything')
        for token in ('can_declare_war_on = ITA', 'has_wargoal_against =', 'type = annex_everything',
                      'declare_war_on =', 'has_war_with = ITA'):
            self.assertIn(token, script)
        self.assertLess(script.index('can_declare_war_on'), script.index('declare_war_on ='))
        self.assertNotIn('create_wargoal', script)

    def test_states_all_checked_before_any_transfer_and_capital_excluded(self):
        script = self.compile(kind='transfer_states', donor='GER', recipient='FRA', states=[28, 29])
        self.assertEqual(script.count('transfer_state ='), 2)
        self.assertIn('is_owned_by = GER', script)
        self.assertIn('is_fully_controlled_by = GER', script)
        self.assertIn('is_capital = no', script)
        self.assertLess(script.rindex('is_owned_by = GER'), script.index('transfer_state ='))
        self.assertIn('28 = { is_owned_by = FRA is_fully_controlled_by = FRA }', script)
        self.assertNotIn('annex', script)
        self.assertNotIn('add_state_core', script)

    def test_disallowed_actions_and_bad_metadata_never_compile(self):
        value = dict(kind='create_faction', actor='GER', partner='FRA') | self.meta
        for changes in (dict(id='bad'), dict(player='ITA'), dict(day=True), dict(campaign='123456-654321 }')):
            with self.subTest(changes=changes), self.assertRaises(Rejected):
                compile_action(value | changes, self.profile)
        with self.assertRaises(Rejected):
            compile_action(value, Profile('native-probe-1.20.1', ()))
        with self.assertRaises(Rejected):
            self.compile(kind='select_focus', actor='FRA', partner='GER', focus='FRA_test')

    def test_transfer_ship_moves_existing_hulls_and_records_both_navy_counts(self):
        script = self.compile(kind='transfer_ships', donor='GER', recipient='FRA', ship_type='destroyer', quantity=2)
        self.assertEqual(script.count('transfer_ship ='), 2)
        self.assertIn('= num_ships }', script)
        self.assertNotIn('num_ships_with_type@', script)
        self.assertIn('has_navy_size = { size > 1 unit = destroyer }', script)
        self.assertIn('exclude_refitting = no', script)
        for token in ('create_ship', 'create_equipment', 'load_oob', 'send_equipment', 'transfer_navy'):
            self.assertNotIn(token, script)

    def test_legacy_delivery_flag_cannot_enable_wars_or_other_new_actions(self):
        from diplomatic_channel import local_probe
        from unittest.mock import patch
        for flags, enabled in (([], False), (['--enable-delivery'], False), (['--enable-actions'], True)):
            with self.subTest(flags=flags), patch.object(local_probe, 'run') as run:
                with patch('sys.argv', ['local_probe', '--userdir', 'profile', '--bundle', 'bundle', *flags]):
                    local_probe.main()
                self.assertEqual(run.call_args.kwargs['enable_actions'], enabled)
        with self.assertRaises(Rejected):
            local_probe.run('unused', 'unused', enable_delivery=True)

    def test_native_profile_fails_closed_on_discovered_version_mismatch(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'dlc_load.json').write_text(json.dumps({'enabled_mods': ['mod/dc_native_probe.mod']}))
            for found in ((None, 'unknown'), (Path(directory), '1.20.2.0')):
                with self.subTest(found=found), patch('diplomatic_channel.discovery.discover_install', return_value=found):
                    profile = Profile.native_probe(directory, '1.20.1')
                    self.assertFalse(profile.writable)
                    self.assertEqual(profile.actions, ())

    def test_native_profile_does_not_advertise_instant_equipment_as_delivery(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'dlc_load.json').write_text(json.dumps({'enabled_mods': ['mod/dc_native_probe.mod']}))
            with patch('diplomatic_channel.discovery.discover_install', return_value=(Path(directory), '1.20.1.0')):
                profile = Profile.native_probe(directory, '1.20.1')
        self.assertTrue(profile.writable)
        self.assertNotIn('direct_delivery', profile.actions)
        self.assertIn('transfer_ships', profile.actions)
        self.assertEqual(profile.equipment, ())
