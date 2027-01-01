"""The native host writes completion markers with exclusive access."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import tempfile
import threading
import unittest

import source_path
import desktop_warm_batch as batch


@unittest.skipUnless(os.name == 'nt', 'Windows file sharing')
class CompletionMarkerTests(unittest.TestCase):
    def locked(self, path):
        """Hold the file as the host does. Returns the function that lets it go."""
        api = ctypes.WinDLL('kernel32', use_last_error=True)
        api.CreateFileW.restype = wintypes.HANDLE
        api.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        api.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = api.CreateFileW(str(path), 0xC0000000, 0, None, 3, 0x80, None)
        self.assertNotEqual(handle, wintypes.HANDLE(-1).value)
        return lambda: api.CloseHandle(handle)

    def test_waits_for_the_host_to_release_the_marker(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'match.jsonl.worker_done'
            path.write_text('{"index":30,"released":true}\n', encoding='utf8')
            release = self.locked(path)
            with self.assertRaises(PermissionError):
                path.read_text(encoding='utf8')
            later = threading.Timer(.3, release)
            later.start()
            self.addCleanup(later.join)
            self.assertEqual(batch.read_marker(path)['index'], 30)

    def test_a_marker_that_stays_locked_is_still_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'match.jsonl.worker_done'
            path.write_text('{}', encoding='utf8')
            release = self.locked(path)
            try:
                with self.assertRaises(PermissionError):
                    batch.read_marker(path, timeout=.1)
            finally:
                release()


if __name__ == '__main__':
    unittest.main()
