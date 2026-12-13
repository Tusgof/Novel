import subprocess
import tempfile
import unittest
from pathlib import Path


class PathScanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        subprocess.run(['git', 'init', '-q'], cwd=self.root, check=True)

    def track(self, name, body):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        subprocess.run(['git', 'add', '--', name], cwd=self.root, check=True)
        return path

    def test_tracked_text_including_content_and_new_history(self):
        from scripts.verify import path_errors

        for name, value in [('MoonRead/content/a.md', b'C:' + b'/sample'),
                            ('Novel/07_Reports/a', b'X:' + b'\\sample'),
                            ('01_Research_Log/a', b'/home/' + b'example'),
                            ('file name', b'/Users/' + b'example')]:
            self.track(name, b'OK\n' + value)
        self.assertCountEqual(path_errors(self.root), [
            'MoonRead/content/a.md:2', 'Novel/07_Reports/a:2',
            '01_Research_Log/a:2', 'file name:2',
        ])

    def test_untracked_binary_and_symlink_targets_are_not_scanned(self):
        from scripts.verify import path_errors

        value = b'/home/' + b'example'
        self.track('image', b'\0' + value)
        self.track('example', b'HTTPS://example.org')
        target = self.root / 'local'
        target.write_bytes(value)
        link = self.track('pointer', b'')
        link.unlink()
        link.symlink_to(target)
        nested = self.track('nested/local', b'')
        nested.unlink()
        nested.parent.rmdir()
        nested.parent.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(path_errors(self.root), [])

    def test_protected_names_are_filtered_before_io(self):
        from scripts.verify import protected

        for name in ['.env', '.env.example', '.secrets.zsh', '.ssh', '.clasprc.json',
                     'vault', 'private-data', 'private_data', 'data']:
            self.assertTrue(protected(Path('nested', name, 'item')))
