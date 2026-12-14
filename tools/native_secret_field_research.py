"""Offline, pinned-EXE research only; not a secret field or a game client.

Reads an executable file, never a process, pipe, configuration, or credential store.
No game addresses or input/render contracts are inferred from string matches alone.
"""
import bisect
import hashlib
import re
import struct


PINNED_SHA256 = 'b6eac19f0ebf966a2bf2025c0fd1baa187468e4078ad15bcfbb712a26f65e432'


class PinnedImage:
    def __init__(self, data):
        if hashlib.sha256(data).hexdigest() != PINNED_SHA256:
            raise ValueError('unverified executable')
        self._load(data)

    def _load(self, data):
        pe = struct.unpack_from('<I', data, 0x3c)[0]
        if data[:2] != b'MZ' or data[pe:pe + 4] != b'PE\0\0':
            raise ValueError('invalid PE')
        optional = pe + 24
        if struct.unpack_from('<HH', data, pe + 4)[0] != 0x8664:
            raise ValueError('not AMD64')
        if struct.unpack_from('<H', data, optional)[0] != 0x20b:
            raise ValueError('not PE32+')
        self.base = struct.unpack_from('<Q', data, optional + 24)[0]
        count = struct.unpack_from('<H', data, pe + 6)[0]
        optional_size = struct.unpack_from('<H', data, pe + 20)[0]
        self.sections = {}
        for index in range(count):
            offset = optional + optional_size + 40 * index
            name = data[offset:offset + 8].rstrip(b'\0').decode('ascii')
            virtual_size, rva, raw_size, raw = struct.unpack_from('<IIII', data, offset + 8)
            if raw + raw_size > len(data):
                raise ValueError('invalid section')
            self.sections[name] = (rva, virtual_size, data[raw:raw + raw_size])
        exception_rva, exception_size = struct.unpack_from('<II', data, optional + 112 + 3 * 8)
        if exception_size % 12:
            raise ValueError('invalid runtime function table')
        table = self.read(exception_rva, exception_size)
        self.functions = sorted(struct.unpack_from('<III', table, offset)[:2]
                                for offset in range(0, exception_size, 12))
        self.starts = [start for start, _ in self.functions]

    def read(self, rva, size):
        if size < 0:
            raise ValueError('invalid size')
        for base, _, data in self.sections.values():
            offset = rva - base
            if 0 <= offset and offset + size <= len(data):
                return data[offset:offset + size]
        raise ValueError('RVA is not file-backed')

    def owner(self, rva):
        index = bisect.bisect_right(self.starts, rva) - 1
        if index >= 0:
            start, end = self.functions[index]
            if start <= rva < end:
                return start, end
        return None

    def pattern(self, pattern):
        if not pattern.split():
            raise ValueError('empty pattern')
        expression = b''.join(b'.' if token == '??' else re.escape(bytes.fromhex(token))
                              for token in pattern.split())
        base, size, code = self.sections['.text']
        return [base + match.start() for match in re.finditer(expression, code[:size], re.S)]

    def unique_pattern(self, pattern):
        matches = self.pattern(pattern)
        if len(matches) != 1:
            raise ValueError('pattern is not unique')
        return matches[0]

    def strings(self, literal):
        if not literal or b'\0' in literal:
            raise ValueError('expected nonempty literal without NUL')
        expression = re.escape(literal + b'\0')
        return [base + match.start()
                for base, _, data in self.sections.values()
                for match in re.finditer(expression, data)]

    def rip_candidates(self, targets):
        """Byte candidates, not verified instructions; disassemble the owner to confirm."""
        targets = set(targets)
        base, size, code = self.sections['.text']
        for match in re.finditer(rb'[\x48\x4c][\x8d\x8b][\x05\x0d\x15\x1d\x25\x2d\x35\x3d]', code[:size]):
            offset = match.start()
            if offset + 7 > min(size, len(code)):
                continue
            target = base + offset + 7 + struct.unpack_from('<i', code, offset + 3)[0]
            if target in targets:
                yield base + offset, target, self.owner(base + offset)

    def call_candidates(self, target):
        """E8 byte candidates only; instruction alignment requires separate verification."""
        base, size, code = self.sections['.text']
        for match in re.finditer(b'\xe8', code[:size]):
            offset = match.start()
            if offset + 5 > min(size, len(code)):
                continue
            destination = base + offset + 5 + struct.unpack_from('<i', code, offset + 1)[0]
            if destination == target:
                yield base + offset, self.owner(base + offset)

    def pointer_candidates(self, target):
        expression = re.escape(struct.pack('<Q', self.base + target))
        for base, _, data in self.sections.values():
            for match in re.finditer(expression, data):
                yield base + match.start()

    def disassemble(self, rva, count=160):
        """Decode one .pdata entry, which may be only part of a chained function."""
        if count <= 0:
            raise ValueError('invalid instruction limit')
        import capstone
        owner = self.owner(rva)
        if owner is None:
            raise ValueError('no runtime function entry')
        start, end = owner
        decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        instructions = decoder.disasm(self.read(start, end - start), start)
        result = []
        for instruction in instructions:
            if instruction.address >= rva:
                result.append((instruction.address, instruction.mnemonic, instruction.op_str))
                if len(result) >= count:
                    break
        return result
