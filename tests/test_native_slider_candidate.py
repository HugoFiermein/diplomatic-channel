import sys
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import local_env  # noqa: E402


class NativeSliderCandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which('g++')
        if compiler is None:
            raise unittest.SkipTest('slider candidate harness requires g++')
        cls.temp = tempfile.TemporaryDirectory(
            prefix='dc-slider-candidate-',
            dir=local_env.work_temp())
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name) / 'slider_candidate_test.exe'
        other = Path(cls.temp.name) / 'other.cpp'
        other.write_text(
            '#include "native_slider_candidate.h"\n'
            'dc_slider_candidate::Snapshot ReadOther(dc_slider_candidate::Core& c) '
            '{ return c.Read(); }\n', encoding='utf-8')
        result = subprocess.run(
            [compiler, '-std=c++17', '-O2', '-Wall', '-Wextra', '-Werror', '-pthread',
             '-I', str(ROOT / 'tools'), str(ROOT / 'tools/native_slider_candidate_harness.cpp'),
             str(other), '-o', str(cls.exe)],
            capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def check_case(self, case):
        result = subprocess.run([str(self.exe), case], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_soft_snap_thresholds_and_extreme_int64(self):
        self.check_case('snap')

    def test_all_integers_including_76_and_92_remain_available(self):
        self.check_case('integers')

    def test_original_called_once_with_local_candidate_and_unchanged_arguments(self):
        self.check_case('forward')

    def test_initial_unknown_and_snapshot_is_a_value_copy_across_translation_units(self):
        self.check_case('snapshot')

    def test_failed_factory_registration_poison_prevents_false_uniqueness(self):
        self.check_case('factory_race')

    def test_duplicate_names_and_capacity_are_fail_closed(self):
        self.check_case('duplicates')

    def test_registry_membership_change_invalidates_pending_publication(self):
        self.check_case('membership')

    def test_destruction_reuse_and_duplicate_publication_rejected(self):
        self.check_case('reuse')

    def test_nested_updates_fail_closed_for_both_invalid_and_valid_inner_results(self):
        self.check_case('nested')

    def test_only_exact_integer_engine_output_becomes_ready(self):
        self.check_case('output')

    def test_output_copy_precedes_fake_notifications_and_destroy(self):
        self.check_case('notifications')

    def test_counter_exhaustion_never_rearms_stale_tickets(self):
        self.check_case('exhaustion')

    def test_concurrent_snapshot_reads_never_observe_torn_values(self):
        self.check_case('concurrent')

    def test_untracked_null_and_mismatched_output_forward_once_without_ready(self):
        self.check_case('forward_failures')

    def test_nested_normalizers_cannot_publish_ready_before_outer_caller_commit(self):
        self.check_case('nested_commit')

    def test_two_overlapping_writers_fail_closed(self):
        self.check_case('writers')


if __name__ == '__main__':
    unittest.main()
