"""Every store's folder layout and every shipped adapter through the real selection code.

The game files are made up. A game library "contains" the fingerprint it stands for, and the
stand-in for the native check accepts a library only with the adapter made for it.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import source_path
import desktop_engine as engine

NATIVE = Path(__file__).resolve().parents[1]/'native'
LIBRARIES = {
    'steam': ('icuuc65.dll', 'icuin65.dll', 'icudt65.dll', 'EOSSDK-Win64-Shipping.dll', 'PartyWin.dll',
              'PlayFabMultiplayerWin.dll', 'steam_api64.dll'),
    'xbox': ('icuuc65.dll', 'icuin65.dll', 'icudt65.dll', 'PlayFabMultiplayerGDK.dll', 'Party.dll',
             'libHttpClient.GDK.dll', 'XCurl.dll')}
LIBRARIES['epic'] = LIBRARIES['steam']
ADAPTERS = {'fm27_native': ('steam', ''), 'steam_27_1_1': ('steam', 'steam_27_1_1_'), 'steam_27_2_0': ('steam', 'steam_27_2_0_'),
            'steam_27_2_1': ('steam', 'steam_27_2_1_'), 'epic': ('epic', 'epic_'), 'epic_27_1': ('epic', 'epic_27_1_'),
            'xbox_27_1_1': ('xbox', 'xbox_27_1_1_')}


def reference(prefix):
    return json.loads((NATIVE/f'{prefix}profile_metadata.json').read_text(encoding='utf8'))


class StoreInstallations(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(engine.close_leases)
        self.home, self.root, self.data = (Path(folder.name)/name for name in ('Spiele Größe 游戏', 'engine', 'data'))
        self.data.mkdir()
        for name, (_, prefix) in ADAPTERS.items():
            adapter = self.root/'fm27_native'/('' if name == 'fm27_native' else name)
            adapter.mkdir(parents=True, exist_ok=True)
            profile = reference(prefix)
            (adapter/'engine_compat_profile.json').write_text(json.dumps(
                {key: profile[key] for key in ('reference_sha256', 'native_layout') if key in profile}), encoding='utf8')
            (adapter/'adapter_version.json').write_bytes((NATIVE/f'{prefix}adapter_version.json').read_bytes())
            (adapter/'FM27Simulator.exe').write_bytes(b'')
        self.read = []
        for context in (patch.dict(os.environ, {'FM27_DESKTOP_DATA': str(self.data)}), patch.object(engine, 'sha', self.sha),
                        patch.object(engine.subprocess, 'run', self.check)):
            context.start()
            self.addCleanup(context.stop)

    def sha(self, path):
        self.read.append(Path(path).name)
        return Path(path).read_text(encoding='utf8') if Path(path).name == 'game_plugin.dll' else 'a'*64

    def check(self, command, env, **_):
        """The native check: it reads the library itself."""
        adapter, actual = Path(command[0]).parent, Path(command[2]).read_text(encoding='utf8')
        wanted = json.loads((adapter/'engine_compat_profile.json').read_text(encoding='utf8'))['reference_sha256']
        passed = actual == env['FM27_EXPECTED_DLL_SHA256'] == wanted
        row = {'event': 'native_engine_compatibility', 'compatible': passed, 'trial_allowed': False, 'reason': None if passed else 'changed'}
        return subprocess.CompletedProcess(command, 0 if passed else 99, json.dumps(row).encode(), b'')

    def install(self, name, store, digest, content=False):
        game = self.home/name/('Content' if content else '')
        plugins = game/'fm_Data/Plugins/x86_64'
        plugins.mkdir(parents=True)
        (game/'shared/data').mkdir(parents=True)
        for path in ('icudt65l.dat', 'shared/data/simatch.fmf', 'shared/data/simatchshared.fmf'):
            (game/path).write_bytes(b'made up')
        for library in LIBRARIES[store]:
            (plugins/library).write_bytes(b'made up')
        (plugins/'game_plugin.dll').write_text(digest, encoding='utf8')
        if store == 'xbox':
            (game/'MicrosoftGame.config').write_text(
                '<Game configVersion="1"><Identity Name="SportsInteractive.FootballManager27"/></Game>', encoding='utf8')
        return game

    def test_every_adapter_is_chosen_for_its_own_game(self):
        for name, (store, prefix) in ADAPTERS.items():
            for content in ((False, True) if store == 'xbox' else (False,)):
                with self.subTest(name, content=content):
                    game = self.install(f'{name} {content}', store, reference(prefix)['reference_sha256'], content)
                    # An Xbox installation is found from its own folder and from the Content folder in it.
                    status = engine.initialize(self.root, game.parent if content else game)
                    self.assertTrue(status['can_simulate'], status)
                    self.assertEqual((status['adapter'], status['disposition']), (store, 'verified'))
                    self.assertEqual(Path(os.environ['FM27_GAME_ROOT']), game)
                    folder = self.root/'fm27_native'/('' if name == 'fm27_native' else name)
                    self.assertEqual(engine.host_for(self.root, status), folder/'FM27Simulator.exe')
                    # The next start reads no game file again.
                    count = len(self.read)
                    again = engine.initialize(self.root, game)
                    self.assertEqual((again, len(self.read)), (status, count))

    def test_an_update_with_the_old_size_and_time_is_found_after_one_failed_check(self):
        for old, new, store in (('epic', 'epic_27_1', 'epic'), ('steam_27_2_0', 'steam_27_2_1', 'steam')):
            with self.subTest(store):
                game = self.install(store, store, reference(ADAPTERS[old][1])['reference_sha256'])
                self.assertTrue(engine.initialize(self.root, game)['can_simulate'])
                engine.close_leases()
                library = game/'fm_Data/Plugins/x86_64/game_plugin.dll'
                stat = library.stat()
                library.write_text(reference(ADAPTERS[new][1])['reference_sha256'], encoding='utf8')
                os.utime(library, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                self.assertFalse(engine.initialize(self.root, game)['can_simulate'])
                status = engine.initialize(self.root, game)
                self.assertTrue(status['can_simulate'])
                self.assertEqual(status['adapter_variant'], new)

    def test_an_unknown_xbox_build_is_reported_and_read_again_next_time(self):
        game = self.install('xbox', 'xbox', 'b'*64)
        for _ in range(2):
            self.assertEqual(engine.initialize(self.root, game)['reason'], 'xbox_build_unverified')
        self.assertEqual(self.read.count('game_plugin.dll'), 2)


if __name__ == '__main__':
    unittest.main()
