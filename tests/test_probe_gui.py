import re
import unittest
from itertools import combinations

from diplomatic_channel.probe_gui import GUI


def block(name):
    match = re.search(r'\bname\s*=\s*"' + re.escape(name) + r'"', GUI)
    if not match:
        raise AssertionError(f'Missing GUI element: {name}')
    start = GUI.rfind('{', 0, match.start())
    depth = 1
    cursor = start + 1
    quoted = False
    while cursor < len(GUI):
        char = GUI[cursor]
        if char == '"':
            quoted = not quoted
        if not quoted:
            depth += (char == '{') - (char == '}')
            if depth == 0:
                return GUI[start + 1:cursor]
        cursor += 1
    raise AssertionError(f'Unbalanced block: {name}')


def rect(name):
    source = block(name)
    position = re.search(r'position\s*=\s*\{\s*x\s*=\s*(-?\d+)\s+y\s*=\s*(-?\d+)\s*}', source)
    size = re.search(r'size\s*=\s*\{\s*(?:width|x)\s*=\s*(\d+)\s+(?:height|y)\s*=\s*(\d+)\s*}', source)
    if not size:
        size = re.search(r'maxWidth\s*=\s*(\d+)\s+maxHeight\s*=\s*(\d+)', source)
    if not size and 'GFX_button_148x34' in source:
        width, height = 148, 34
    else:
        if not size:
            raise AssertionError(f'Missing dimensions: {name}')
        width, height = map(int, size.groups())
    if not position:
        raise AssertionError(f'Missing position: {name}')
    return (*map(int, position.groups()), width, height)


def overlaps(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


class ProbeGuiTests(unittest.TestCase):
    def test_gui_has_no_instruction_labels_or_help_tooltips(self):
        for name in ('dc_enter_hint', 'dc_local_config_blank_label'):
            self.assertNotIn(f'name = "{name}"', GUI)
        self.assertNotIn('dc_local_config_help', GUI)
        self.assertEqual(set(re.findall(r'pdx_tooltip\s*=\s*"([^"]+)"', GUI)),
                         {'dc_local_country_full_name', 'dc_local_offer_details'})

    def test_settings_are_in_a_separate_window_opened_by_the_vanilla_gear(self):
        main = block('dc_local_window')
        self.assertIn('spriteType = "GFX_theater_group_settings_btn"', block('dc_local_settings'))
        self.assertNotIn('name = "dc_local_settings_window"', main)
        self.assertNotIn('name = "dc_local_config_url"', main)
        self.assertNotIn('name = "dc_technical_panel"', GUI)
        self.assertIn('name = "dc_local_config_favorability"', block('dc_local_settings_window'))
        self.assertNotRegex(GUI, r'(?i)temperature|температур')
        x, y, width, height = rect('dc_local_settings_window')
        self.assertGreaterEqual(x, 0)
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(x + width, rect('dc_local_window')[2])
        self.assertLessEqual(y + height, rect('dc_local_window')[3])

    def test_preserves_effect_and_bridge_ids_once(self):
        for name in ('dc_local_window', 'dc_local_choose', 'dc_local_input',
                     'dc_send', 'dc_confirm', 'dc_close', 'dc_reply'):
            with self.subTest(name=name):
                self.assertEqual(len(re.findall(r'\bname\s*=\s*"' + name + '"', GUI)), 1)
        for name, key in (('dc_title', 'TITLE'), ('dc_hint', 'HINT'), ('dc_reply', 'REPLY')):
            self.assertIn(f'text = "[DC_LOCAL_{key}]"', block(name))

    def test_panels_and_content_have_real_gutters(self):
        panels = ('dc_recipient_panel', 'dc_conversation_panel',
                  'dc_composer_panel', 'dc_offer_panel')
        for left, right in combinations(panels, 2):
            with self.subTest(left=left, right=right):
                self.assertFalse(overlaps(rect(left), rect(right)))
        for panel in panels:
            x, y, width, height = rect(panel)
            self.assertGreaterEqual(x, 24)
            self.assertGreaterEqual(y, 120)
            self.assertLessEqual(x + width, 1036)
            self.assertLessEqual(y + height, 676)

    def test_interactive_widgets_do_not_overlap_each_other_or_transcript(self):
        names = ('dc_local_choose', 'dc_local_selected_grid', 'dc_local_input',
                 'dc_send', 'dc_confirm', 'dc_close', 'dc_reply')
        for left, right in combinations(names, 2):
            with self.subTest(left=left, right=right):
                self.assertFalse(overlaps(rect(left), rect(right)))
        self.assertLessEqual(rect('dc_send')[1] + 34 + 32, rect('dc_confirm')[1])
        self.assertGreaterEqual(rect('dc_reply')[2], 700)
        self.assertGreaterEqual(rect('dc_reply')[3], 200)

    def test_inputs_have_separate_click_through_frames_padding_and_caret(self):
        fields = (('dc_local_input', 'dc_input_frame', 'dc_composer_panel', 8),
                  ('dc_local_config_url', 'dc_local_config_url_frame', 'dc_local_settings_window', 4),
                  ('dc_local_config_model', 'dc_local_config_model_frame', 'dc_local_settings_window', 4),
                  ('dc_local_config_favorability', 'dc_local_config_favorability_frame', 'dc_local_settings_window', 4))
        for name, frame, panel, padding in fields:
            source = block(name)
            with self.subTest(name=name):
                frame_source = block(frame)
                self.assertRegex(frame_source, r'background\s*=\s*\{')
                self.assertIn('spriteType = "console_background"', frame_source)
                self.assertIn('alwaystransparent = yes', frame_source)
                self.assertEqual(rect(frame), rect(name))
                self.assertLess(GUI.index(f'name = "{panel}"'), GUI.index(f'name = "{frame}"'))
                self.assertLess(GUI.index(f'name = "{frame}"'), GUI.index(f'name = "{name}"'))
                px, py, pw, ph = rect(panel)
                if panel == 'dc_local_settings_window':
                    px = py = 0
                x, y, width, height = rect(frame)
                self.assertGreater(x, px)
                self.assertGreater(y, py)
                self.assertLess(x + width, px + pw)
                self.assertLess(y + height, py + ph)
                self.assertIn(f'borderSize = {{ x = {padding} y = {padding} }}', source)
                self.assertGreater(width - 2 * padding, 0)
                self.assertGreaterEqual(height - 2 * padding, 18)
                self.assertIn('cursor = { x = 0 y = 0 }', source)
                self.assertIn('text = ""', source)
        self.assertNotIn('name = "dc_local_config_blank_label"', GUI)

    def test_tracked_instant_editboxes_have_no_unsupported_texture_and_stay_at_root(self):
        names = re.findall(r'editBoxType\s*=\s*\{\s*name\s*=\s*"([^"]+)"', GUI)
        self.assertCountEqual(names, ['dc_local_input', 'dc_local_config_url', 'dc_local_config_model', 'dc_local_config_favorability'])
        for name in names:
            with self.subTest(name=name):
                source = block(name)
                self.assertRegex(source, r'\binstantTextBoxType\s*=\s*yes\b')
                self.assertNotRegex(source, r'(?i)\btextureFile\s*=')
                prefix = GUI[:GUI.index(f'name = "{name}"')]
                prefix = re.sub(r'"[^"]*"', '', prefix)
                self.assertEqual(prefix.count('{') - prefix.count('}'), 3)

    def test_country_name_is_bounded_below_flag_with_full_tooltip(self):
        for kind in ('country', 'selected'):
            flag = block(f'dc_local_{kind}_flag')
            name = block(f'dc_local_{kind}_name')
            self.assertIn('pdx_tooltip = "dc_local_country_full_name"', flag)
            self.assertIn('pdx_tooltip = "dc_local_country_full_name"', name)
            self.assertIn('truncate = yes', name)
            self.assertIn('text = "[THIS.GetName]"', name)
            self.assertIn('maxWidth = 116 maxHeight = 18', name)
            self.assertGreaterEqual(rect(f'dc_local_{kind}_name')[1], 28)
        self.assertNotIn('name = "dc_local_target"', GUI)
        self.assertIn('verticalScrollbar = "right_vertical_slider"', block('dc_local_picker'))
        self.assertLessEqual(sum(rect('dc_local_picker')[::2]), 1036)

    def test_picker_is_an_independent_window_with_scripted_visibility(self):
        from diplomatic_channel import probe_countries as countries
        from diplomatic_channel.local_probe import SCRIPTED_GUI

        prefix = GUI[:GUI.index('name = "dc_local_picker"')]
        prefix = re.sub(r'"[^"]*"', '', prefix)
        self.assertEqual(prefix.count('{') - prefix.count('}'), 2)
        self.assertNotIn('name = "dc_local_picker"', block('dc_local_window'))
        self.assertIn('name = "dc_local_country_grid"', block('dc_local_picker'))
        main, picker = SCRIPTED_GUI.split(' dc_local_picker_panel = {', 1)
        self.assertIn('context_type = player_context', picker)
        self.assertIn('window_name = "dc_local_picker"', picker)
        self.assertIn('parent_scripted_gui = "dc_local_panel"', picker)
        self.assertIn('dirty = dc_local_dirty', picker)
        self.assertIn('visible = { has_country_flag = dc_local_open has_country_flag = dc_local_picker_open }', picker)
        self.assertNotIn('dc_local_picker_visible', SCRIPTED_GUI)
        for fragment in (countries.PICKER_DYNAMIC_LISTS, countries.PICKER_PROPERTIES,
                         countries.PICKER_TRIGGERS, countries.PICKER_EFFECTS):
            self.assertIn(fragment, picker)
            self.assertNotIn(fragment, main)
        self.assertIn('clr_country_flag = dc_local_picker_open', picker)
        self.assertIn('add_to_variable = { dc_local_dirty = 1 }', picker)
        self.assertIn('dc_reply_visible = { NOT = { has_country_flag = dc_local_picker_open } }', main)
        self.assertEqual(SCRIPTED_GUI.count('{'), SCRIPTED_GUI.count('}'))

    def test_offer_details_are_dynamic_not_a_permanent_no_offer_claim(self):
        self.assertIn('text = "[DC_LOCAL_OFFER]"', block('dc_offer_details'))
        self.assertNotIn('text = "dc_local_no_offer"', GUI)
        self.assertIn('text = "dc_local_offer"', block('dc_offer_label'))
        self.assertIn('text = "dc_local_confirm"', block('dc_confirm'))

    def test_no_unsafe_global_enter_fake_focus_api_or_secret_editbox(self):
        self.assertNotRegex(GUI, r'(?i)\bshortcut\s*=')
        self.assertNotRegex(GUI, r'(?i)on_?enter|shift\+enter|multiline|password|api_key')
        self.assertNotIn('name = "dc_enter_hint"', GUI)
        editboxes = re.findall(r'editBoxType\s*=\s*\{\s*name\s*=\s*"([^"]+)"', GUI)
        self.assertCountEqual(editboxes, ['dc_local_input', 'dc_local_config_url', 'dc_local_config_model', 'dc_local_config_favorability'])
        buttons = re.findall(r'buttonType\s*=\s*\{\s*name\s*=\s*"([^"]+)"', GUI)
        self.assertCountEqual(buttons, ['dc_send', 'dc_confirm', 'dc_close', 'dc_local_choose',
                                      'dc_local_selected_flag', 'dc_local_country_flag', 'dc_local_settings',
                                      'dc_local_config_save', 'dc_local_config_close',
                                      'dc_local_config_format_openai', 'dc_local_config_format_anthropic',
                                      'dc_local_config_openai', 'dc_local_config_anthropic'])

    def test_static_geometry_fits_the_target_viewport_at_proposed_scales(self):
        x, y, width, height = rect('dc_local_window')
        for scale in (1.0, 1.25, 1.5):
            with self.subTest(scale=scale):
                self.assertLessEqual((x + width) * scale, 2560)
                # An explicit 120 physical pixel top-bar allowance, not a measured game origin.
                self.assertLessEqual((y + height) * scale + 120, 1440)

    def test_sprite_allowlist_contains_only_locally_verified_vanilla_assets(self):
        sprites = set(re.findall(r'(?:quadTextureSprite|spriteType)\s*=\s*"([^"]+)"', GUI))
        self.assertEqual(sprites, {'GFX_tiled_window_1b_border', 'GFX_tiled_window_thin_border',
                                  'GFX_tiled_window2_1b_border', 'GFX_button_148x34',
                                  'console_background', 'GFX_flag_small2', 'GFX_theater_group_settings_btn'})
        self.assertEqual(GUI.count('{'), GUI.count('}'))


if __name__ == '__main__':
    unittest.main()
