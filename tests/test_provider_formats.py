import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from diplomatic_channel.api_configuration import configure
from diplomatic_channel.core import Rejected
from diplomatic_channel.provider import Provider, http_post, http_post_anthropic
from diplomatic_channel.settings import Settings


class ProviderFormatTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings(self.temp.name)
        self.settings.values.update(base_url='https://example.com/v1', model='fixture',
                                    requests_per_minute=100)
        self.reply = dict(message='Fixture reply', proposal=None, accept=[])
        self.openai = Mock(return_value={'choices': [{'finish_reason': 'stop',
                           'message': {'content': json.dumps(self.reply)}}]})
        self.anthropic = Mock(return_value={'stop_reason': 'end_turn',
                              'content': [{'type': 'text', 'text': json.dumps(self.reply)}],
                              'usage': {'input_tokens': 4, 'output_tokens': 5}})
        self.key = Mock(return_value='fixture-key')
        self.provider = Provider(self.settings, self.key, self.openai,
                                 anthropic_transport=self.anthropic)

    def test_both_formats_use_favorability_without_sampling_parameters(self):
        for api_format, transport, suffix in (
            ('openai', self.openai, '/chat/completions'),
            ('anthropic', self.anthropic, '/messages'),
        ):
            with self.subTest(api_format=api_format):
                self.settings.values.update(api_format=api_format, favorability=70)
                self.assertEqual(self.provider.chat({'history': []}), self.reply)
                url, body, key, timeout = transport.call_args.args
                payload = json.loads(body)
                self.assertEqual(url, 'https://example.com/v1' + suffix)
                for sampling in ('temperature', 'top_p', 'top_k', 'favorability'):
                    self.assertNotIn(sampling, payload)
                system = payload.get('system') or payload['messages'][0]['content']
                self.assertIn('Diplomatic favorability: 70', system)
                self.assertIn("country's interests", system)
                self.assertNotIn('fixture-key', body.decode())
                if api_format == 'anthropic':
                    self.assertEqual([m['role'] for m in payload['messages']], ['user'])
                    self.assertEqual(self.provider.usage['total_tokens'], 9)
        self.assertEqual(self.openai.call_count, 1)
        self.assertEqual(self.anthropic.call_count, 1)

    def test_bad_config_fails_before_key_budget_or_transport(self):
        for changes in ({'api_format': 'other'}, {'api_format': []},
                        *({'favorability': v} for v in (True, '70', -0.1, 100.1, float('nan'), float('inf')))):
            with self.subTest(changes=changes):
                self.settings.values.update(api_format='openai', favorability=50)
                self.settings.values.update(changes)
                with self.assertRaises(Rejected):
                    self.provider.chat({})
        self.key.assert_not_called()
        self.openai.assert_not_called()
        self.anthropic.assert_not_called()
        self.assertFalse(self.provider.budget_path.exists())

    def test_anthropic_rejects_incomplete_or_nontext_response_without_retry(self):
        self.settings.values['api_format'] = 'anthropic'
        for response in ({}, {'stop_reason': 'max_tokens', 'content': []},
                         {'stop_reason': 'end_turn', 'content': []},
                         {'stop_reason': 'end_turn', 'content': [{'type': 'tool_use'}]},
                         {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'NaN'}]},
                         {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': '{"a":1,"a":2}'}]}):
            with self.subTest(response=response):
                self.anthropic.return_value = response
                before = self.anthropic.call_count
                with self.assertRaises(Rejected):
                    self.provider.chat({})
                self.assertEqual(self.anthropic.call_count, before + 1)
        self.openai.assert_not_called()

    def test_transport_headers_are_protocol_specific_without_network(self):
        for transport, anthropic in ((http_post, False), (http_post_anthropic, True)):
            opener = Mock()
            opener.open.return_value.__enter__ = Mock(return_value=Mock(read=Mock(return_value=b'{}')))
            opener.open.return_value.__exit__ = Mock(return_value=False)
            with patch('urllib.request.build_opener', return_value=opener):
                transport('https://example.com/v1', b'{}', 'fixture-key', 4)
            headers = {k.lower(): v for k, v in opener.open.call_args.args[0].header_items()}
            self.assertEqual(headers.get('x-api-key'), 'fixture-key' if anthropic else None)
            self.assertEqual(headers.get('authorization'), None if anthropic else 'Bearer fixture-key')
            if anthropic:
                self.assertEqual(headers['anthropic-version'], '2023-06-01')

    def test_configuration_normalizes_favorability_and_preserves_legacy_values(self):
        result = configure(self.settings, 'https://example.com/v1', 'fixture',
                           api_format='anthropic', favorability='80', key_loader=lambda _: 'fixture')
        self.assertEqual(result, dict(base_url='https://example.com/v1', model='fixture'))
        reloaded = Settings(self.temp.name)
        self.assertEqual(reloaded.values['api_format'], 'anthropic')
        self.assertEqual(reloaded.values['favorability'], 80)
        configure(reloaded, 'https://example.com/v2', 'fixture', key_loader=lambda _: 'fixture')
        self.assertEqual(reloaded.values['api_format'], 'anthropic')
        self.assertEqual(reloaded.values['favorability'], 80)

    def test_bad_favorability_or_format_does_not_access_key_or_save(self):
        loader = Mock()
        for changes in ({'api_format': 'wrong'}, *({'favorability': v} for v in
                        (True, 'nan', 'inf', '-0.1', '100.1', [], 10 ** 1000))):
            with self.subTest(changes=str(changes)[:60]):
                with self.assertRaises(Rejected):
                    configure(self.settings, 'https://example.com/v1', 'fixture',
                              key_loader=loader, **changes)
        loader.assert_not_called()
        self.assertFalse(self.settings.path.exists())

    def test_favorability_boundaries_change_only_the_negotiation_instruction(self):
        for value in (0, 50, 100):
            with self.subTest(value=value):
                self.settings.values['favorability'] = value
                self.provider.chat({})
                payload = json.loads(self.openai.call_args.args[1])
                self.assertNotIn('temperature', payload)
                self.assertNotIn('top_p', payload)
                self.assertIn(f'Diplomatic favorability: {value}', payload['messages'][0]['content'])
                self.assertIn('not randomness or model sampling', payload['messages'][0]['content'])

    def test_legacy_settings_do_not_load_or_resave_removed_temperature(self):
        self.settings.path.write_text(json.dumps(dict(base_url='https://example.com/v1',
                                                    model='legacy', temperature=0.9)), encoding='utf-8')
        before = self.settings.path.read_bytes()
        loaded = Settings(self.temp.name)
        self.assertEqual(loaded.values['api_format'], 'openai')
        self.assertEqual(loaded.values['favorability'], 50)
        self.assertNotIn('temperature', loaded.values)
        self.assertEqual(loaded.path.read_bytes(), before)
        loaded.save()
        self.assertNotIn('temperature', json.loads(loaded.path.read_text(encoding='utf-8')))

    def test_deeply_nested_output_is_rejected_without_crashing_or_retrying(self):
        text = '{"a":' + '[' * 1200 + '0' + ']' * 1200 + '}'
        for api_format, transport in (('openai', self.openai), ('anthropic', self.anthropic)):
            with self.subTest(api_format=api_format):
                self.settings.values['api_format'] = api_format
                transport.return_value = ({'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': text}]}
                    if api_format == 'anthropic' else
                    {'choices': [{'finish_reason': 'stop', 'message': {'content': text}}]})
                before = transport.call_count
                with self.assertRaises(Rejected) as error:
                    self.provider.chat({})
                self.assertEqual(error.exception.key, 'api_error')
                self.assertEqual(transport.call_count, before + 1)

    def test_transport_error_has_no_retry_or_protocol_fallback(self):
        self.settings.values['api_format'] = 'anthropic'
        self.anthropic.side_effect = OSError('fixture transport error')
        with self.assertRaises(Rejected):
            self.provider.chat({})
        self.anthropic.assert_called_once()
        self.openai.assert_not_called()

    def test_new_defaults_are_neutral_and_legacy_url_is_preserved(self):
        self.assertEqual(Settings(Path(self.temp.name) / 'new').values['base_url'], '')
        self.settings.values['base_url'] = 'https://example.com:8443/v1'
        self.settings.save()
        self.assertEqual(Settings(self.temp.name).values['base_url'], 'https://example.com:8443/v1')


if __name__ == '__main__':
    unittest.main()
