"""ASUS driver retention, shared shutdown patches and localized version tables."""

import re
import shutil
from pathlib import Path

PKG = Path('sys-apps/asus-numberpad-driver')
NAME = 'asus-numberpad-driver'
TAG = re.compile(r'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z')
EBUILD = re.compile(r'asus-numberpad-driver-((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))(?:-r([0-9]+))?\.ebuild\Z')
BEGIN = '<!-- numberpad-versions:start -->'
END = '<!-- numberpad-versions:end -->'


class OverlayPolicyError(RuntimeError):
    pass


def parse_version(value):
    match = TAG.fullmatch('v' + value)
    if not match:
        raise OverlayPolicyError(f'Unsupported driver version: {value!r}')
    return tuple(map(int, match.groups()))


def packages(root):
    result = []
    for path in (root / PKG).glob('*.ebuild'):
        match = EBUILD.fullmatch(path.name)
        if not match:
            raise OverlayPolicyError(f'Unsupported ebuild name: {path.name}')
        result.append((tuple(map(int, match.group(1).split('.'))), int(match.group(2) or 0), match.group(1), path))
    result.sort()
    if not 1 <= len(result) <= 2:
        raise OverlayPolicyError('Expected one or two packaged ebuilds')
    return result


def patch(root, pv):
    # ${P} excludes Gentoo's -rN revision.
    return root / PKG / 'files' / f'{NAME}-{pv}-shutdown.patch'


HEADERS = {'README.md': '| Пакет | Текущая версия | Резервная версия |',
           'README.en.md': '| Package | Current | Fallback |'}
SOURCE_URI = 'SRC_URI="https://github.com/asus-linux-drivers/asus-numberpad-driver/archive/refs/tags/v${PV}.tar.gz -> ${P}.tar.gz"'


def display(path):
    return path.name.removeprefix(NAME + '-').removesuffix('.ebuild')


def updated_readme(path, current, fallback):
    text = path.read_text(encoding='utf-8')
    if text.count(BEGIN) != 1 or text.count(END) != 1 or text.index(BEGIN) >= text.index(END):
        raise OverlayPolicyError(f'Invalid version markers in {path.name}')
    table = f'{BEGIN}\n{HEADERS[path.name]}\n| --- | --- | --- |\n| {PKG} | {current} | {fallback} |\n{END}'
    return text.split(BEGIN)[0] + table + text.split(END)[1]


def validate_overlay(root):
    entries = packages(root)
    for _, _, pv, path in entries:
        for item in (path, patch(root, pv)):
            if item.is_symlink() or not item.is_file():
                raise OverlayPolicyError(f'Missing or unsafe driver file: {item}')
        lines = path.read_text().splitlines()
        if SOURCE_URI not in lines or 'PATCHES=( "${FILESDIR}/${P}-shutdown.patch" )' not in lines:
            raise OverlayPolicyError(f'Unexpected driver source or patch: {path.name}')
    # pkgcheck reports DuplicateFiles for the required per-PV copies. Only
    # those two patches may share content; unrelated duplicates still fail.
    patches = {patch(root, entry[2]) for entry in entries}
    seen = {}
    for item in (root / PKG / 'files').rglob('*'):
        if item.is_symlink():
            raise OverlayPolicyError(f'Unexpected symlink: {item}')
        if item.is_file():
            previous = seen.setdefault(item.read_bytes(), item)
            if previous != item and {previous, item} != patches:
                raise OverlayPolicyError(f'Unexpected duplicate driver files: {previous}, {item}')
    current = display(entries[-1][3])
    fallback = display(entries[0][3]) if len(entries) == 2 else '—'
    for name in HEADERS:
        path = root / name
        if path.is_symlink() or path.read_text() != updated_readme(path, current, fallback):
            raise OverlayPolicyError(f'{name} does not match packaged driver versions')
    return entries


def rotate(root, tag):
    entries = validate_overlay(root)
    current = entries[-1]
    if not tag.startswith('v'):
        raise OverlayPolicyError('Expected vX.Y.Z')
    new_pv = tag[1:]
    if parse_version(new_pv) <= current[0]:
        raise OverlayPolicyError('Release is already packaged or would downgrade')
    new_ebuild = root / PKG / f'{NAME}-{new_pv}.ebuild'
    new_patch = patch(root, new_pv)
    if any(p.exists() or p.is_symlink() for p in (new_ebuild, new_patch)):
        raise OverlayPolicyError('Candidate file already exists')
    shutil.copyfile(current[3], new_ebuild)
    shutil.copyfile(patch(root, current[2]), new_patch)
    for name in HEADERS:
        path = root / name
        path.write_text(updated_readme(path, new_pv, display(current[3])), encoding='utf-8')
    if len(entries) == 2:
        old = entries[0]
        old[3].unlink()
        if old[2] != current[2]:
            patch(root, old[2]).unlink()
