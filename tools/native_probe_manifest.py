"""Bounded manifest admission and file-only backend preflight command."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import re
import sys

from native_image_preflight import PreflightError, REQUIRED, Target, preflight

MAX_MANIFEST = 16384


def parse_manifest(data: bytes):
    if not isinstance(data, bytes) or len(data) > MAX_MANIFEST:
        raise PreflightError('manifest must be bounded UTF-8 bytes')

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise PreflightError('duplicate manifest key')
            result[key] = value
        return result

    try:
        document = json.loads(data.decode('utf-8'), object_pairs_hook=unique)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise PreflightError('invalid manifest JSON') from exc
    if not isinstance(document, dict) or set(document) != {'schema_version', 'image_sha256', 'targets'}:
        raise PreflightError('unexpected manifest fields')
    if type(document['schema_version']) is not int or document['schema_version'] != 1:
        raise PreflightError('unsupported manifest version')
    digest = document['image_sha256']
    if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
        raise PreflightError('canonical image SHA256 required')
    entries = document['targets']
    if not isinstance(entries, list) or len(entries) != 4:
        raise PreflightError('four manifest targets required')
    targets = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {'kind', 'rva', 'expected_hex'}:
            raise PreflightError('unexpected target fields')
        kind, rva, encoded = entry['kind'], entry['rva'], entry['expected_hex']
        if not isinstance(kind, str) or kind not in REQUIRED:
            raise PreflightError('unknown target kind')
        if type(rva) is not int or not 0 <= rva <= 0xFFFFFFFF:
            raise PreflightError('target RVA must be uint32')
        if not isinstance(encoded, str) or not re.fullmatch('(?:[0-9a-f]{2}){5,64}', encoded):
            raise PreflightError('bounded canonical expected_hex required')
        targets.append(Target(kind, rva, bytes.fromhex(encoded)))
    if {target.kind for target in targets} != REQUIRED:
        raise PreflightError('target kinds must be unique and complete')
    return digest, tuple(targets)


def verify_files(image_path, manifest_path):
    with Path(manifest_path).open('rb') as stream:
        digest, targets = parse_manifest(stream.read(MAX_MANIFEST + 1))
    image = Path(image_path).read_bytes()
    verified = preflight(image, digest, targets)
    return {
        'schema_version': 1,
        'image_sha256': digest,
        'file_preflight_passed': True,
        'runtime_allowed': False,
        'instruction_boundaries_proven': False,
        'targets': [dict(asdict(target), original=target.original.hex()) for target in verified],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = verify_files(args.image, args.manifest)
    except (PreflightError, OSError) as exc:
        # Do not echo paths, arbitrary JSON, file contents or exception payloads.
        print(json.dumps({'file_preflight_passed': False, 'runtime_allowed': False,
                          'error': 'invalid_input' if isinstance(exc, PreflightError) else 'file_unavailable'}),
              file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
