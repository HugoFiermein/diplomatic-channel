import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1] / 'mod/diplomatic_channel'


class ModTests(unittest.TestCase):
    def test_scripts_balanced_and_do_not_replace_vanilla_or_add_economy(self):
        for path in ROOT.rglob('*.txt'):
            text = path.read_text(encoding='utf-8-sig')
            stripped = re.sub(r'"[^"\n]*"|#[^\n]*', '', text)
            self.assertEqual(stripped.count('{'), stripped.count('}'), str(path))
            for forbidden in ('add_equipment_to_stockpile', 'add_manpower', 'add_building_construction', 'create_unit', 'annex_country', 'replace_path'):
                self.assertNotIn(forbidden, stripped)

    def test_native_localization_has_bom_and_parity(self):
        keys = []
        for lang in ('english', 'russian'):
            path = ROOT / f'localisation/{lang}/dc_l_{lang}.yml'
            self.assertTrue(path.read_bytes().startswith(b'\xef\xbb\xbf'))
            keys.append(set(re.findall(r'^ (\w+):', path.read_text(encoding='utf-8-sig'), re.M)))
        self.assertEqual(*keys)
        self.assertEqual(keys[0], {'dc_category', 'dc_category_desc', 'dc_open', 'dc_open_desc'})


if __name__ == '__main__':
    unittest.main()
