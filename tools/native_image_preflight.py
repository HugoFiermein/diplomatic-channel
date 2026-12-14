"""Strict file-only preflight for diagnostic backend targets; never scans or patches."""
import hashlib
import struct
from dataclasses import dataclass


class PreflightError(ValueError):
    pass


@dataclass(frozen=True)
class Target:
    kind: str
    rva: int
    expected: bytes


@dataclass(frozen=True)
class VerifiedTarget:
    kind: str
    rva: int
    file_offset: int
    original: bytes


REQUIRED = frozenset({'factory', 'dtor', 'buffer', 'logger'})


def preflight(image: bytes, expected_sha256: str, targets) -> tuple[VerifiedTarget, ...]:
    """Verify a complete exact target set against an immutable file snapshot.

    No first-match search, RVA discovery, instruction decoding or runtime permission.
    Only page-aligned PE32+ sections with standard power-of-two file alignment
    are supported. This is not a complete Windows loader validation.
    The manifest must already contain proven whole-instruction spans.
    """
    if (not isinstance(expected_sha256, str) or len(expected_sha256) != 64 or
            any(c not in '0123456789abcdef' for c in expected_sha256)):
        raise PreflightError('canonical SHA256 required')
    if not isinstance(image, bytes):
        raise PreflightError('immutable file bytes required')
    if hashlib.sha256(image).hexdigest() != expected_sha256:
        raise PreflightError('image SHA256 mismatch')

    def unpack(fmt, offset):
        size = struct.calcsize(fmt)
        if offset < 0 or offset > len(image) - size:
            raise PreflightError('truncated PE')
        return struct.unpack_from(fmt, image, offset)

    if image[:2] != b'MZ':
        raise PreflightError('DOS signature missing')
    pe, = unpack('<I', 0x3C)
    if pe < 0x40 or image[pe:pe + 4] != b'PE\0\0':
        raise PreflightError('PE signature missing')
    machine, count, _, _, _, optional_size, characteristics = unpack('<HHIIIHH', pe + 4)
    if machine != 0x8664 or not 1 <= count <= 96 or not characteristics & 2:
        raise PreflightError('AMD64 executable required')
    optional = pe + 24
    if optional_size < 112:
        raise PreflightError('short PE32+ optional header')
    unpack(f'<{optional_size}s', optional)
    magic, = unpack('<H', optional)
    section_alignment, file_alignment = unpack('<II', optional + 32)
    size_image, size_headers = unpack('<II', optional + 56)
    if (section_alignment < 0x1000 or section_alignment & (section_alignment - 1) or
            not 0x200 <= file_alignment <= 0x10000 or file_alignment & (file_alignment - 1) or
            section_alignment < file_alignment):
        raise PreflightError('unsupported section/file alignment')
    if (magic != 0x20B or not 0 < size_headers <= len(image) or not size_headers < size_image or
            size_headers % file_alignment or size_image % section_alignment):
        raise PreflightError('invalid PE32+ image geometry')
    table = optional + optional_size
    if table + count * 40 > size_headers:
        raise PreflightError('section table outside headers')
    sections = []
    for index in range(count):
        start = table + index * 40
        virtual_size, rva, raw_size, raw = unpack('<IIII', start + 8)
        flags, = unpack('<I', start + 36)
        extent = max(virtual_size, raw_size)
        if not extent:
            continue
        if (rva % section_alignment or raw_size % file_alignment or
                raw_size and raw % file_alignment):
            raise PreflightError('misaligned section')
        if (rva < size_headers or rva + extent > size_image or
                raw_size and (raw < size_headers or raw + raw_size > len(image))):
            raise PreflightError('section outside image/file')
        for old_rva, old_extent, old_raw, old_size, _ in sections:
            if rva < old_rva + old_extent and old_rva < rva + extent:
                raise PreflightError('overlapping virtual sections')
            if raw_size and old_size and raw < old_raw + old_size and old_raw < raw + raw_size:
                raise PreflightError('overlapping raw sections')
        sections.append((rva, extent, raw, raw_size, flags))

    targets = tuple(targets)
    if len(targets) != 4 or any(not isinstance(t, Target) for t in targets):
        raise PreflightError('exactly four typed targets required')
    if {t.kind for t in targets} != REQUIRED:
        raise PreflightError('mandatory target kinds must be unique and complete')
    verified = []
    for target in targets:
        if (type(target.rva) is not int or not 0 <= target.rva <= 0xFFFFFFFF or
                not isinstance(target.expected, bytes) or not 5 <= len(target.expected) <= 64):
            raise PreflightError('bounded exact instruction span required')
        end = target.rva + len(target.expected)
        candidates = [s for s in sections if s[0] <= target.rva and end <= s[0] + s[3]]
        if len(candidates) != 1:
            raise PreflightError('target not wholly file-backed in one section')
        rva, _, raw, _, flags = candidates[0]
        if not flags & 0x20000000 or flags & 0x02000000:
            raise PreflightError('non-discardable executable section required')
        for old in verified:
            if target.rva < old.rva + len(old.original) and old.rva < end:
                raise PreflightError('overlapping target spans')
        offset = raw + target.rva - rva
        original = image[offset:offset + len(target.expected)]
        if original != target.expected:
            raise PreflightError(f'exact bytes mismatch: {target.kind}')
        verified.append(VerifiedTarget(target.kind, target.rva, offset, original))
    return tuple(verified)
