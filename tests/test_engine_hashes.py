"""The game's files are hashed once and again only when their size or time changes."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import source_path
import desktop_engine as engine


class RememberedHashTests(unittest.TestCase):
    def test_a_file_is_read_again_only_when_its_size_or_time_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            data, game = Path(folder)/'data', Path(folder)/'game_plugin.dll'
            data.mkdir()
            game.write_bytes(b'one')
            with patch.dict(os.environ, {'FM27_DESKTOP_DATA': str(data)}), patch.object(engine, 'sha', wraps=engine.sha) as read:
                first = engine.remembered_sha(game)
                self.assertEqual(first, engine.hashlib.sha256(b'one').hexdigest())
                self.assertEqual(engine.remembered_sha(game), first)
                self.assertEqual(read.call_count, 1)
                # Another size.
                game.write_bytes(b'three')
                self.assertEqual(engine.remembered_sha(game), engine.hashlib.sha256(b'three').hexdigest())
                self.assertEqual(read.call_count, 2)
                # The same size at another time.
                game.write_bytes(b'seven')
                stat = game.stat()
                os.utime(game, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
                self.assertEqual(engine.remembered_sha(game), engine.hashlib.sha256(b'seven').hexdigest())
                self.assertEqual(read.call_count, 3)
                # A damaged record costs one more read and nothing else.
                (data/'engine_file_hashes.json').write_text('{not json', encoding='utf8')
                self.assertEqual(engine.remembered_sha(game), engine.hashlib.sha256(b'seven').hexdigest())
                self.assertEqual(read.call_count, 4)
                self.assertEqual(engine.remembered_sha(game), engine.hashlib.sha256(b'seven').hexdigest())
                self.assertEqual(read.call_count, 4)

    def test_without_a_data_folder_the_file_is_simply_read(self):
        with tempfile.TemporaryDirectory() as folder:
            game = Path(folder)/'a.bin'
            game.write_bytes(b'x')
            environment = {k: v for k, v in os.environ.items() if k != 'FM27_DESKTOP_DATA'}
            with patch.dict(os.environ, environment, clear=True):
                self.assertEqual(engine.remembered_sha(game), engine.hashlib.sha256(b'x').hexdigest())
            self.assertEqual(os.listdir(folder), ['a.bin'])


if __name__ == '__main__':
    unittest.main()
