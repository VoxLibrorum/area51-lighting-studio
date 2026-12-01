"""Exercise isolated installation and CLI planning without touching hardware."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReleaseInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.prefix = self.folder / 'test prefix'
        self.env = {**os.environ, 'XDG_STATE_HOME': str(self.folder / 'state'),
                    'XDG_DATA_HOME': str(self.folder / 'data'), 'PYTHONDONTWRITEBYTECODE': '1'}

    def run_installer(self, *args):
        return subprocess.run(['/usr/bin/python3', '-B', str(ROOT / 'install.py'),
                               '--prefix', str(self.prefix), *args], cwd=self.folder,
                              env=self.env, capture_output=True, text=True, timeout=15)

    def test_installed_cli_runs_from_unrelated_directory_and_seeds_only_isolated_data(self):
        result = self.run_installer('--seed-themes')
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(result.stdout)
        self.assertFalse(manifest['system_permissions_changed'])
        self.assertEqual(len(manifest['themes']), 10)
        for theme in manifest['themes']:
            self.assertTrue(Path(theme).is_relative_to(self.folder / 'data'))
        result = subprocess.run([str(self.prefix / 'bin/area51-lighting-cli'), 'plan'],
                                cwd=self.folder, env=self.env, capture_output=True,
                                text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['ok'])
        self.assertFalse((self.folder / 'state').exists())
        self.assertEqual(len(list((self.prefix / 'lib/area51-lighting-studio').glob('*.py'))), 10)

    def test_existing_install_is_rejected_without_overwriting(self):
        self.assertEqual(self.run_installer().returncode, 0)
        wrapper = self.prefix / 'bin/area51-lighting-cli'
        wrapper.write_text('existing sentinel\n')
        result = self.run_installer()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Refusing to overwrite', result.stderr)
        self.assertEqual(wrapper.read_text(), 'existing sentinel\n')

    def test_dry_run_makes_no_install_or_data_directories(self):
        result = self.run_installer('--dry-run', '--seed-themes')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['dry_run'])
        self.assertFalse(self.prefix.exists())
        self.assertFalse((self.folder / 'data').exists())

    def test_data_and_state_paths_follow_absolute_xdg_overrides(self):
        result = subprocess.run(['/usr/bin/python3', '-B', '-c',
                                 'import paths; print(paths.STATE_DIR); print(paths.THEME_DIR); print(paths.MAP_DIR)'],
                                cwd=ROOT / 'src', env=self.env, capture_output=True,
                                text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            str(self.folder / 'state/area51-lighting-studio'),
            str(self.folder / 'data/area51-lighting-studio/themes'),
            str(self.folder / 'data/area51-lighting-studio/case-map')])

    def test_launchers_preserve_literal_special_characters_in_prefix(self):
        for index, literal in enumerate(('with space', 'with$dollar', 'with`tick',
                                         'with"quote', 'with%percent', 'with\\slash',
                                         'combined $`"%\\ chars')):
            with self.subTest(literal=literal):
                self.prefix = self.folder / str(index) / literal
                result = self.run_installer()
                self.assertEqual(result.returncode, 0, result.stderr)
                result = subprocess.run([str(self.prefix / 'bin/area51-lighting-cli'), 'plan'],
                                        cwd=self.folder, env=self.env, capture_output=True,
                                        text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(json.loads(result.stdout)['ok'])
                if shutil.which('desktop-file-validate'):
                    result = subprocess.run(['desktop-file-validate', str(self.prefix /
                                            'share/applications/area51-lighting-studio.desktop')],
                                            capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
