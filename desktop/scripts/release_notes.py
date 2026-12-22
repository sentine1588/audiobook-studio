"""Validate the desktop release version and extract its changelog entry for CI."""
import json
from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]


def release_notes(changelog, version):
    # Each level-two heading delimits a release, including any Unreleased section.
    sections = re.split(r'^##[ \t]+', changelog, flags=re.MULTILINE)
    entries = []
    for section in sections[1:]:
        heading, _, body = section.partition('\n')
        if heading.strip() == f'[{version}]':
            entries.append(body.strip())
    if len(entries) != 1:
        raise ValueError(f'Expected one ## [{version}] entry in CHANGELOG.md')
    notes = entries[0]
    for heading in ('Install', 'Upgrade'):
        if not re.search(rf'^### {heading}\n\s*[^#\s]', notes, re.MULTILINE):
            raise ValueError(f'Provide ### {heading} instructions for {version}')
    return notes + '\n'


def prepare_release(tag, destination):
    cargo = tomllib.loads((ROOT / 'desktop/Cargo.toml').read_text(encoding='utf8'))
    frontend = json.loads((ROOT / 'frontend/package.json').read_text(encoding='utf8'))
    version = cargo['package']['version']
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version) or version != frontend['version']:
        raise ValueError('Use matching X.Y.Z versions in desktop/Cargo.toml and frontend/package.json')
    if tag and tag != f'v{version}':
        raise ValueError(f'Expected tag v{version}, received {tag!r}')
    notes = release_notes((ROOT / 'CHANGELOG.md').read_text(encoding='utf8'), version)
    if tag:
        (destination / 'notes.md').write_text(notes, encoding='utf8', newline='\n')
    return version


if __name__ == '__main__':
    print(prepare_release(sys.argv[1], Path(sys.argv[2])))
