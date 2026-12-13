import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from overlay_policy import HEADERS, PKG, OverlayPolicyError, patch, rotate, updated_readme, validate_overlay
from release_handoff import MANIFEST, distfile, ebuild, manifest_entries
from test_prepare_release import copy_overlay


class OverlayPolicyTests(unittest.TestCase):
    def test_checked_in_overlay_policy(self):
        entries = validate_overlay(ROOT)
        self.assertEqual(set(manifest_entries((ROOT / MANIFEST).read_bytes())), {distfile(e[2]) for e in entries})
        self.assertEqual(set((ROOT / PKG / 'files').glob('*-shutdown.patch')), {patch(ROOT, e[2]) for e in entries})
        dependency = ROOT / 'dev-python/python-periphery'
        names = {path.stem.split('-r')[0] + '.tar.gz' for path in dependency.glob('*.ebuild')}
        self.assertTrue(names)
        self.assertEqual(set(manifest_entries((dependency / 'Manifest').read_bytes())), names)

    def test_first_and_subsequent_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copy_overlay(root, ('7.3.0',))
            for version in ('7.4.0', '7.5.0'):
                rotate(root, 'v' + version)
                previous, current = validate_overlay(root)
                self.assertEqual(previous[3].read_bytes(), current[3].read_bytes())
                self.assertEqual(patch(root, previous[2]).read_bytes(), patch(root, version).read_bytes())
            self.assertFalse(patch(root, '7.3.0').exists())
            self.assertFalse((root / ebuild('7.3.0')).exists())

    def test_only_retained_shutdown_patches_may_duplicate_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copy_overlay(root, ('7.3.0',))
            rotate(root, 'v7.4.0')
            validate_overlay(root)
            (root / PKG / 'files' / 'other').write_bytes(patch(root, '7.3.0').read_bytes())
            with self.assertRaisesRegex(OverlayPolicyError, 'duplicate driver files'):
                validate_overlay(root)

    def test_retains_exact_revision_and_shared_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copy_overlay(root, ('7.3.0',))
            (root / ebuild('7.3.0-r2')).write_bytes((root / ebuild('7.3.0')).read_bytes())
            for name in HEADERS:
                (root / name).write_text(updated_readme(root / name, '7.3.0-r2', '7.3.0'))
            rotate(root, 'v7.4.0')
            self.assertFalse((root / ebuild('7.3.0')).exists())
            self.assertTrue((root / ebuild('7.3.0-r2')).is_file())
            self.assertTrue(patch(root, '7.3.0').is_file())
            validate_overlay(root)

    def test_missing_patch_or_wrong_readme_blocks_rotation(self):
        for name in HEADERS:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                copy_overlay(root)
                text = (root / name).read_text()
                (root / name).write_text(text.replace('5.6.0', '5.7.0'))
                with self.assertRaises(OverlayPolicyError):
                    rotate(root, 'v5.7.0')
                (root / name).write_text(text)
                patch(root, '5.6.0').unlink()
                with self.assertRaises(OverlayPolicyError):
                    rotate(root, 'v5.7.0')
