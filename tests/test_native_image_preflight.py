import hashlib
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from native_image_preflight import PreflightError, Target, preflight


def fixture():
    image = bytearray(0x600)
    image[:2] = b'MZ'
    struct.pack_into('<I', image, 0x3C, 0x80)
    image[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HHIIIHH', image, 0x84, 0x8664, 1, 0, 0, 0, 0xF0, 2)
    struct.pack_into('<H', image, 0x98, 0x20B)
    struct.pack_into('<II', image, 0x98 + 32, 0x1000, 0x200)
    struct.pack_into('<II', image, 0x98 + 56, 0x2000, 0x200)
    section = 0x188
    struct.pack_into('<IIII', image, section + 8, 0x400, 0x1000, 0x400, 0x200)
    struct.pack_into('<I', image, section + 36, 0x60000020)
    targets = []
    for index, kind in enumerate(['factory', 'dtor', 'buffer', 'logger']):
        code = bytes([0x50 + index]) * 8
        image[0x220 + index * 16:0x228 + index * 16] = code
        targets.append(Target(kind, 0x1020 + index * 16, code))
    return image, targets


class ImagePreflightTests(unittest.TestCase):
    def verify(self, image, targets):
        snapshot = bytes(image)
        return preflight(snapshot, hashlib.sha256(snapshot).hexdigest(), targets)

    def test_complete_exact_set_maps_rvas_without_mutating_input(self):
        image, targets = fixture()
        before = bytes(image)
        result = self.verify(image, targets)
        self.assertEqual([t.file_offset for t in result], [0x220, 0x230, 0x240, 0x250])
        self.assertEqual([t.original for t in result], [t.expected for t in targets])
        self.assertEqual(bytes(image), before)

    def test_hash_mismatch_and_mutable_snapshot_rejected(self):
        image, targets = fixture()
        with self.assertRaises(PreflightError):
            preflight(bytes(image), '0' * 64, targets)
        with self.assertRaises(PreflightError):
            preflight(image, hashlib.sha256(image).hexdigest(), targets)

    def test_malformed_headers_rejected(self):
        for offset, fmt, value in [(0, '<H', 0), (0x3C, '<I', 0xFFFFFFF0),
                                   (0x84, '<H', 0x14C), (0x86, '<H', 0),
                                   (0x94, '<H', 10), (0x98, '<H', 0x10B),
                                   (0x98 + 60, '<I', 0x180)]:
            with self.subTest(offset=offset):
                image, targets = fixture()
                struct.pack_into(fmt, image, offset, value)
                with self.assertRaises(PreflightError):
                    self.verify(image, targets)

    def test_truncated_section_and_nonexecutable_or_discardable_rejected(self):
        for field, value in [(0x188 + 20, 0x580), (0x188 + 36, 0x40000040),
                             (0x188 + 36, 0x62000020)]:
            with self.subTest(value=value):
                image, targets = fixture()
                struct.pack_into('<I', image, field, value)
                with self.assertRaises(PreflightError):
                    self.verify(image, targets)

    def test_missing_duplicate_unknown_or_overlapping_targets_rejected(self):
        image, targets = fixture()
        for plan in [targets[:3], targets[:3] + [targets[0]],
                     targets[:3] + [Target('other', targets[3].rva, targets[3].expected)],
                     targets[:3] + [Target('logger', targets[0].rva, targets[0].expected)]]:
            with self.subTest(plan=plan):
                with self.assertRaises(PreflightError):
                    self.verify(image, plan)

    def test_last_target_bytes_and_zero_fill_or_cross_boundary_rejected(self):
        image, targets = fixture()
        for target in [Target('logger', targets[3].rva, b'wrong'),
                       Target('logger', 0x13FE, b'12345'),
                       Target('logger', 0x1500, b'12345'),
                       Target('logger', True, b'12345')]:
            with self.subTest(target=target):
                with self.assertRaises(PreflightError):
                    self.verify(image, targets[:3] + [target])

    def test_unsupported_or_inconsistent_alignment_rejected(self):
        for offset, value in [(32, 0), (36, 0), (32, 0x1800), (36, 0x300),
                              (32, 0x200), (36, 0x2000), (56, 0x2100), (60, 0x201)]:
            with self.subTest(offset=offset, value=value):
                image, targets = fixture()
                struct.pack_into('<I', image, 0x98 + offset, value)
                with self.assertRaises(PreflightError):
                    self.verify(image, targets)
        for offset, value in [(12, 0x1100), (16, 0x380), (20, 0x201)]:
            with self.subTest(section_offset=offset):
                image, targets = fixture()
                struct.pack_into('<I', image, 0x188 + offset, value)
                with self.assertRaises(PreflightError):
                    self.verify(image, targets)

    def test_virtual_zero_fill_tail_is_not_file_backed(self):
        image, targets = fixture()
        struct.pack_into('<I', image, 0x188 + 8, 0x800)
        self.assertEqual(len(self.verify(image, targets)), 4)
        targets[3] = Target('logger', 0x1500, b'\0' * 5)
        with self.assertRaises(PreflightError):
            self.verify(image, targets)

    def test_overlapping_sections_rejected(self):
        for rva, raw in [(0x1000, 0x600), (0x2000, 0x200)]:
            image, targets = fixture()
            image.extend(b'\0' * 0x200)
            struct.pack_into('<I', image, 0x98 + 56, 0x3000)
            struct.pack_into('<H', image, 0x86, 2)
            struct.pack_into('<IIII', image, 0x1B0 + 8, 0x200, rva, 0x200, raw)
            struct.pack_into('<I', image, 0x1B0 + 36, 0x60000020)
            with self.subTest(rva=rva, raw=raw):
                with self.assertRaises(PreflightError):
                    self.verify(image, targets)


if __name__ == '__main__':
    unittest.main()
