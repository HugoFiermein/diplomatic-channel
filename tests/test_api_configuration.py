import json
import tempfile
import traceback
import unittest
from unittest.mock import Mock, patch

from diplomatic_channel.api_configuration import configure
from diplomatic_channel.core import Rejected
from diplomatic_channel.settings import Settings


class APIConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings(self.temp.name)
        self.settings.values.update(base_url='https://example.com/v1', model='old-model')
        self.settings.save()
        self.before = dict(self.settings.values)
        self.disk_before = self.settings.path.read_bytes()
        self.loader = Mock(return_value='fixture-existing-key')
        self.saver = Mock()

    def configure(self, url='https://example.com/v1', model='new-model', key=None):
        return configure(self.settings, url, model, key,
                         key_loader=self.loader, key_saver=self.saver)

    def assert_rejected(self, callback):
        with self.assertRaises(Rejected) as caught:
            callback()
        self.assertEqual(caught.exception.key, 'api_config')
        return caught.exception

    def assert_unchanged(self):
        self.assertEqual(self.settings.values, self.before)
        self.assertEqual(self.settings.path.read_bytes(), self.disk_before)
        self.saver.assert_not_called()

    def test_existing_key_is_preserved_and_only_public_configuration_returned(self):
        for key in (None, ''):
            with self.subTest(key=key):
                result = self.configure('https://example.com/v2/', '  new-model  ', key)
                self.assertEqual(result, dict(base_url='https://example.com/v2', model='new-model'))
                self.assertEqual(Settings(self.temp.name).values['model'], 'new-model')
                self.assertEqual(self.settings.values['requests_per_day'], self.before['requests_per_day'])
                self.assertNotIn('fixture-existing-key', json.dumps(result))
                self.assertNotIn('fixture-existing-key', self.settings.path.read_text())
        self.saver.assert_not_called()
        self.loader.assert_called_with(self.settings)

    def test_new_key_uses_existing_secret_store_without_loading_or_http(self):
        with patch('diplomatic_channel.api_configuration.secrets.save_key') as saver, \
                patch('diplomatic_channel.api_configuration.secrets.load_key') as loader, \
                patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('HTTP forbidden')):
            result = configure(self.settings, 'https://example.com/v1', 'model', 'fixture-new-key')
        saver.assert_called_once_with(self.settings, 'fixture-new-key')
        loader.assert_not_called()
        self.assertEqual(result, dict(base_url='https://example.com/v1', model='model'))
        self.assertNotIn('fixture-new-key', self.settings.path.read_text())

    def test_all_input_is_validated_before_any_write(self):
        invalid = [
            (url, 'model', 'fixture-new-key') for url in (
                None, 10, '', 'http://example.com/v1', 'https:///v1',
                'https://user:pass@example.com/v1', 'https://@example.com/v1',
                'https://example.com/v1?x=1', 'https://example.com/v1?',
                'https://example.com/v1#x', 'https://example.com/v1#',
                'https://example.com:0/v1', 'https://example.com:65536/v1',
                'https://example.com:bad/v1', 'https://example.com/\npath',
                '\thttps://example.com/v1', 'https://example.com/\x00',
                'https://example.com/\x7f', 'https://example.com/\u0085',
                'https://exam\u200bple.com/v1', 'https://example.com/a b',
                'https://example.com\\@other.example/v1', 'https://example.com/' + 'x' * 2048,
            )
        ]
        invalid += [('https://example.com/v1', model, 'fixture-new-key')
                    for model in (None, 12, '', '  ', 'x' * 201, 'a\nb', 'a\x7fb', 'a\u200bb')]
        invalid += [('https://example.com/v1', 'model', key)
                    for key in (False, 12, [], ' ', 'a b', 'a\tb', 'a\nb', 'a\x00b',
                                'a\x7fb', 'a\u0085b', 'a\u200bb', 'x' * 4097)]
        for url, model, key in invalid:
            with self.subTest(url=url, model=model, key=key):
                self.assert_rejected(lambda: self.configure(url, model, key))
                self.assert_unchanged()
        self.loader.assert_not_called()

    def test_boundary_lengths_are_accepted(self):
        self.configure(model='m' * 200, key='k' * 4096)
        self.assertEqual(len(self.settings.values['model']), 200)
        self.saver.assert_called_once_with(self.settings, 'k' * 4096)

    def test_origin_change_requires_new_key_without_reading_old_key(self):
        for url in ('https://other.example/v1', 'https://example.com:8443/v1'):
            for key in (None, ''):
                with self.subTest(url=url, key=key):
                    self.assert_rejected(lambda: self.configure(url, key=key))
                    self.assert_unchanged()
        self.loader.assert_not_called()

    def test_origin_compares_case_and_effective_https_port_not_path(self):
        self.configure('https://EXAMPLE.com:443/v2')
        self.saver.assert_not_called()

    def test_invalid_old_origin_requires_a_new_key(self):
        self.settings.values['base_url'] = 'not-a-url'
        self.assert_rejected(lambda: self.configure())
        self.saver.assert_not_called()
        self.loader.assert_not_called()

    def test_missing_or_invalid_existing_key_fails_without_writes(self):
        for key in (None, '', 'a b', 'a\nb', 10):
            with self.subTest(key=key):
                self.loader.return_value = key
                self.assert_rejected(lambda: self.configure())
                self.assert_unchanged()

    def test_loader_failure_is_sanitized(self):
        self.loader.side_effect = RuntimeError('fixture-secret-error')
        with self.assertRaises(Rejected) as caught:
            self.configure()
        self.assertEqual(caught.exception.key, 'api_config')
        rendered = ''.join(traceback.format_exception(caught.exception))
        self.assertNotIn('fixture-secret-error', rendered)
        self.assert_unchanged()

    def test_origin_change_disables_requests_before_key_and_final_configuration(self):
        observed = []

        def save_key(settings, key):
            observed.append((dict(settings.values), Settings(self.temp.name).values))

        self.saver.side_effect = save_key
        self.configure('https://other.example/v1', key='fixture-new-key')
        memory, disk = observed[0]
        self.assertEqual(memory['model'], '')
        self.assertEqual(disk['model'], '')
        self.assertEqual(disk['base_url'], '')
        self.assertEqual(Settings(self.temp.name).values['base_url'], 'https://other.example/v1')
        self.assertEqual(self.settings.values['model'], 'new-model')
        self.loader.assert_not_called()

    def test_disable_failure_does_not_attempt_to_replace_key(self):
        with patch.object(self.settings, 'save', side_effect=OSError('fixture-secret-error')):
            self.assert_rejected(lambda: self.configure('https://other.example/v1', key='fixture-new-key'))
        self.assert_unchanged()

    def test_key_failure_on_origin_change_leaves_requests_disabled(self):
        self.saver.side_effect = RuntimeError('fixture-secret-error')
        self.assert_rejected(lambda: self.configure('https://other.example/v1', key='fixture-new-key'))
        self.assertEqual(self.settings.values['model'], '')
        self.assertEqual(Settings(self.temp.name).values['model'], '')
        self.assertEqual(Settings(self.temp.name).values['base_url'], '')
        for url in (self.before['base_url'], 'https://other.example/v1'):
            self.assert_rejected(lambda: self.configure(url))

    def test_final_settings_failure_on_origin_change_leaves_requests_disabled(self):
        real_save = self.settings.save
        calls = []

        def save():
            calls.append(True)
            if len(calls) == 2:
                raise OSError('fixture-secret-error')
            real_save()

        with patch.object(self.settings, 'save', side_effect=save):
            self.assert_rejected(lambda: self.configure('https://other.example/v1', key='fixture-new-key'))
        self.assertEqual(self.settings.values['model'], '')
        self.assertEqual(Settings(self.temp.name).values['model'], '')
        self.saver.assert_called_once()

    def test_same_origin_key_failure_preserves_settings_and_sanitizes_exception(self):
        self.saver.side_effect = Rejected('fixture-secret-error')
        with self.assertRaises(Rejected) as caught:
            self.configure(key='fixture-new-key')
        self.assertEqual(caught.exception.key, 'api_config')
        self.assertNotIn('fixture-secret-error', ''.join(traceback.format_exception(caught.exception)))
        self.assertEqual(self.settings.values, self.before)
        self.assertEqual(self.settings.path.read_bytes(), self.disk_before)

    def test_same_origin_settings_failure_restores_memory_but_not_key(self):
        with patch.object(self.settings, 'save', side_effect=OSError('fixture-secret-error')):
            self.assert_rejected(lambda: self.configure(key='fixture-new-key'))
        self.saver.assert_called_once_with(self.settings, 'fixture-new-key')
        self.assertEqual(self.settings.values, self.before)
        self.assertEqual(self.settings.path.read_bytes(), self.disk_before)


if __name__ == '__main__':
    unittest.main()
