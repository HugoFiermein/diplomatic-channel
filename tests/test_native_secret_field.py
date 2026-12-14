import hashlib
import struct
import unittest
from unittest.mock import patch

from tools.native_secret_field_research import PinnedImage


DUMMY = b'DC_DUMMY_NOT_A_KEY_42'


def fixture():
    data = bytearray(0x800)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 0x3c, 0x80)
    data[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HH', data, 0x84, 0x8664, 3)
    struct.pack_into('<H', data, 0x94, 0xf0)
    optional = 0x98
    struct.pack_into('<H', data, optional, 0x20b)
    struct.pack_into('<Q', data, optional + 24, 0x140000000)
    struct.pack_into('<II', data, optional + 112 + 24, 0x3000, 24)
    for index, (name, rva, raw) in enumerate(((b'.text', 0x1000, 0x200),
                                            (b'.rdata', 0x2000, 0x400),
                                            (b'.pdata', 0x3000, 0x600))):
        offset = optional + 0xf0 + 40 * index
        data[offset:offset + len(name)] = name
        struct.pack_into('<IIII', data, offset + 8, 0x100, rva, 0x100, raw)
    data[0x200:0x300] = b'\x90' * 0x100
    data[0x200:0x207] = b'\x48\x8d\x0d' + struct.pack('<i', 0x2000 - 0x1007)
    data[0x208:0x20d] = b'\xe8' + struct.pack('<i', 0x1040 - 0x100d)
    data[0x2ff] = 0xe8
    data[0x400:0x400 + len(DUMMY) + 1] = DUMMY + b'\0'
    struct.pack_into('<Q', data, 0x440, 0x140001040)
    struct.pack_into('<IIIIII', data, 0x600, 0x1000, 0x1020, 0, 0x1040, 0x1080, 0)
    return bytes(data)


def synthetic_image(data=None):
    data = fixture() if data is None else bytes(data)
    with patch('tools.native_secret_field_research.PINNED_SHA256', hashlib.sha256(data).hexdigest()):
        return PinnedImage(data)


class NativeSecretResearchTests(unittest.TestCase):
    def test_unpinned_input_is_rejected_before_pe_parsing(self):
        with self.assertRaisesRegex(ValueError, '^unverified executable$'):
            PinnedImage(DUMMY)

    def test_modified_file_is_rejected(self):
        data = fixture()
        with patch('tools.native_secret_field_research.PINNED_SHA256', hashlib.sha256(data).hexdigest()):
            with self.assertRaisesRegex(ValueError, '^unverified executable$'):
                PinnedImage(data + b'\0')

    def test_rva_reads_are_file_backed_and_bounded(self):
        image = synthetic_image()
        self.assertEqual(image.read(0x2000, len(DUMMY)), DUMMY)
        for rva, size in ((0x1fff, 1), (0x20ff, 2), (0x2000, -1), (0x5000, 1)):
            with self.subTest(rva=rva, size=size), self.assertRaises(ValueError):
                image.read(rva, size)

    def test_runtime_entries_are_not_treated_as_complete_functions(self):
        image = synthetic_image()
        self.assertEqual(image.owner(0x101f), (0x1000, 0x1020))
        self.assertIsNone(image.owner(0x1020))
        self.assertIsNone(image.owner(0xfff))
        self.assertIsNone(image.owner(0x1080))

    def test_wildcards_and_unique_match(self):
        image = synthetic_image()
        self.assertEqual(image.unique_pattern('48 8D ??'), 0x1000)
        for pattern in ('DE AD BE EF', '00 00'):
            with self.subTest(pattern=pattern), self.assertRaises(ValueError):
                image.unique_pattern(pattern)

    def test_empty_pattern_is_rejected(self):
        with self.assertRaises(ValueError):
            synthetic_image().pattern('')

    def test_literal_match_is_not_a_password_contract(self):
        image = synthetic_image()
        self.assertEqual(image.strings(DUMMY), [0x2000])
        self.assertEqual(image.strings(b'absent'), [])
        for literal in (b'', DUMMY + b'\0'):
            with self.subTest(literal=literal), self.assertRaises(ValueError):
                image.strings(literal)

    def test_reference_candidates_have_precise_rvas(self):
        image = synthetic_image()
        self.assertEqual(list(image.rip_candidates([0x2000])),
                         [(0x1000, 0x2000, (0x1000, 0x1020))])
        self.assertEqual(list(image.call_candidates(0x1040)), [(0x1008, (0x1000, 0x1020))])
        self.assertEqual(list(image.pointer_candidates(0x1040)), [0x2040])
        self.assertEqual(list(image.call_candidates(0)), [])

    def test_wrong_machine_is_rejected_even_with_matching_test_pin(self):
        data = bytearray(fixture())
        struct.pack_into('<H', data, 0x84, 0x14c)
        with self.assertRaisesRegex(ValueError, 'not AMD64'):
            synthetic_image(data)

    def test_truncated_section_is_rejected_even_with_matching_test_pin(self):
        with self.assertRaisesRegex(ValueError, 'invalid section'):
            synthetic_image(fixture()[:0x6ff])

    def test_disassembly_cannot_silently_use_nonpositive_limit(self):
        for count in (0, -1):
            with self.subTest(count=count), self.assertRaises(ValueError):
                synthetic_image().disassemble(0x1000, count=count)


def verify_pinned_evidence(executable):
    """Explicit opt-in static check, NOT proof of safe secret input or live rendering."""
    from pathlib import Path
    import capstone

    image = PinnedImage(Path(executable).read_bytes())
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)

    def span(start, end):
        return {ins.address: (ins.mnemonic, ins.op_str)
                for ins in decoder.disasm(image.read(start, end - start), start)}

    def entry(start):
        return {address: (mnemonic, operands)
                for address, mnemonic, operands in image.disassemble(start, 400)}

    spans = {
        'full': span(0x2375800, 0x2375830),
        'partial': span(0x2375830, 0x2375860),
        'refresh': entry(0x2375d90),
        'position': entry(0x23756a0),
        'raw': entry(0x2370f30),
        'insert': span(0x2373d30, 0x2373f95),
    }
    checks = (
        ('full', 0x2375819, 'shl', 'dl, 2'),
        ('full', 0x237581f, 'mov', 'byte ptr [rcx + 0x281], r8b'),
        ('full', 0x237582a, 'jmp', '0x2372670'),
        ('partial', 0x2375849, 'shl', 'dl, 3'),
        ('partial', 0x237585a, 'jmp', '0x2372670'),
        ('refresh', 0x2375e2d, 'call', '0x141c6b0'),
        ('refresh', 0x2375e3a, 'test', 'al, 0xc'),
        ('refresh', 0x2375e58, 'cmp', 'rcx, 2'),
        ('refresh', 0x2375e6c, 'mov', 'dword ptr [rax + rcx*4], 0x2a'),
        ('position', 0x23756fc, 'lea', 'rdx, [rbx + 0xb0]'),
        ('position', 0x2375708, 'call', '0x141c6b0'),
        ('position', 0x2375748, 'mov', 'dword ptr [rcx + rax*4], 0x2a'),
        ('raw', 0x2370f54, 'lea', 'rdx, [rcx + 0x30]'),
        ('raw', 0x2370f67, 'call', '0x25873d0'),
        ('raw', 0x2370fad, 'call', '0x11f0c0'),
        ('insert', 0x2373f56, 'call', 'qword ptr [rax + 0x20]'),
        ('insert', 0x2373f73, 'mov', 'rdx, rdi'),
        ('insert', 0x2373f79, 'call', 'qword ptr [rax + 0x18]'),
    )
    for label, address, mnemonic, operands in checks:
        if spans[label].get(address) != (mnemonic, operands):
            raise AssertionError('static instruction mismatch')
    if image.owner(0x2373d30) != (0x2373d30, 0x2373d7c):
        raise AssertionError('runtime entry mismatch')
    if image.unique_pattern('48 89 74 24 18 57 48 83 EC 40 83 7A 10 01 48 8B F2 48 8B F9') != 0x2373d30:
        raise AssertionError('Insert pattern mismatch')
    lea = 0x23749a0 + 0x12
    if lea + 7 + struct.unpack('<i', image.read(lea + 3, 4))[0] != 0x2bc4c08:
        raise AssertionError('vtable reference mismatch')
    return len(checks) + 3


if __name__ == '__main__':
    unittest.main()
