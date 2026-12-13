import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import prepare_release as prepare
from overlay_policy import HEADERS, PKG, OverlayPolicyError, updated_readme
from release_handoff import MANIFEST, archive_integrity, git
from test_release_handoff import dist_line

COMMIT = 'a' * 40
TAG_OBJECT = 'b' * 40


def source_evidence():
    return {'tag': 'v5.7.0', 'target_commit_sha': COMMIT, 'tag_object_sha': TAG_OBJECT,
            'previous_commit_sha': 'c' * 40}


def copy_overlay(root, versions=('5.5.0', '5.6.0')):
    package = root / PKG
    (package / 'files').mkdir(parents=True)
    manifest = b''
    for pv in versions:
        name = f'asus-numberpad-driver-{pv}'
        (package / (name + '.ebuild')).write_text('EAPI=8\n' +
            'SRC_URI="https://github.com/asus-linux-drivers/asus-numberpad-driver/archive/refs/tags/v${PV}.tar.gz -> ${P}.tar.gz"\n'
            'PATCHES=( "${FILESDIR}/${P}-shutdown.patch" )\n')
        (package / 'files' / (name + '-shutdown.patch')).write_text('patch ' + pv + '\n')
        manifest += dist_line(pv, {'size': 1, 'blake2b': 'a' * 128, 'sha512': 'b' * 128})
    (root / MANIFEST).write_bytes(manifest)
    for name in HEADERS:
        path = root / name
        path.write_text('<!-- numberpad-versions:start -->\n<!-- numberpad-versions:end -->\n')
        path.write_text(updated_readme(path, versions[-1], versions[0] if len(versions) == 2 else '—'))
    git(root, 'init', '--object-format=sha1', '-q')
    git(root, 'add', '-A')
    git(root, '-c', 'user.name=test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'base')
    return git(root, 'rev-parse', 'HEAD').decode().strip()


class PrepareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'base'
        self.env = {'GITHUB_SHA': copy_overlay(self.root), 'RUNNER_TEMP': tmp.name,
                    'GITHUB_STEP_SUMMARY': tmp.name + '/summary', 'GITHUB_RUN_ID': '1', 'GITHUB_RUN_ATTEMPT': '1'}

    def test_dry_run_and_downgrade(self):
        with patch.object(prepare, 'inspect_upstream', return_value=source_evidence()), \
             patch.object(prepare, 'download_source') as download:
            prepare.prepare(self.root, 'v5.7.0', COMMIT, TAG_OBJECT, True, self.env)
            with self.assertRaises(OverlayPolicyError):
                prepare.prepare(self.root, 'v5.6.0', COMMIT, TAG_OBJECT, False, self.env)
            download.assert_not_called()
        self.assertEqual(git(self.root, 'status', '--porcelain'), b'')
        self.assertFalse((self.root.parent / 'release-handoff').exists())

    def test_gentoo_failure_blocks_handoff(self):
        with patch.object(prepare, 'inspect_upstream', return_value=source_evidence()), \
             patch.object(prepare, 'download_source'), \
             patch.object(prepare, 'validate_candidate', side_effect=subprocess.CalledProcessError(1, 'pkgcheck')), \
             self.assertRaises(subprocess.CalledProcessError):
            prepare.prepare(self.root, 'v5.7.0', COMMIT, TAG_OBJECT, False, self.env)
        self.assertFalse((self.root.parent / 'release-handoff').exists())

    def test_gentoo_checks_are_isolated(self):
        with patch.dict(os.environ, GH_TOKEN='fixture'), patch.object(subprocess, 'check_output', return_value='volume'), \
             patch.object(subprocess, 'run') as run:
            prepare.validate_candidate(self.root, self.root.parent, '5.7.0')
        commands = [call.args[0] for call in run.call_args_list]
        for call in run.call_args_list:
            self.assertNotIn('GH_TOKEN', call.kwargs['env'])
            self.assertTrue(call.kwargs['check'])
        self.assertEqual(commands[1][:2], ['pkgdev', 'manifest'])
        self.assertEqual(commands[2][-2:], ['--exit=error,warning,-DuplicateFiles', str(PKG)])
        self.assertEqual(commands[3][-2:], ['--exit=error,warning', 'dev-python/python-periphery'])
        self.assertIn('--network=none', commands[4])
        self.assertIn('clean prepare', prepare.PORTAGE_CHECK)
        self.assertIn('python3 -m py_compile', prepare.PORTAGE_CHECK)
