import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from export_source import export, source_files, validate
from generate_profile import read_rva, restore_profile


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_root = ROOT / 'build/test-temp'
        cls.temp_root.mkdir(parents=True, exist_ok=True)

    def test_packaging_rejects_wrong_save_reader(self):
        import build_exe
        with patch.object(build_exe, 'distribution') as package:
            package.return_value.version = '0.9.0'
            with self.assertRaisesRegex(ValueError, 'Unexpected fmsave'):
                build_exe.checked_dependency('fmsave')

    def test_detailed_logging_hosts_must_match_current_sources_and_binary(self):
        import build_native
        with tempfile.TemporaryDirectory(dir=self.temp_root) as folder:
            root = Path(folder)
            sources = root / 'native'
            sources.mkdir()
            host = root / 'FM27Simulator.exe'
            header = sources / 'native_statistics.h'
            for path in (host, header, root / 'engine_compat_profile.json', root / 'adapter_version.json'):
                path.write_bytes(b'original')
            receipt = root / 'host-build.json'
            with patch.object(build_native, 'ROOT', root):
                for platform in ('steam', 'steam_27_1_1', 'steam_27_2_0', 'epic_27_1', 'xbox_27_1_1'):
                    receipt.write_text(json.dumps(build_native.host_hashes(sources, root)), encoding='utf8')
                    build_native.check_host_build(platform, root)
                    for path in (header, host):
                        path.write_bytes(b'changed')
                        with self.assertRaisesRegex(ValueError, platform):
                            build_native.check_host_build(platform, root)
                        path.write_bytes(b'original')

    def test_public_profile_contains_only_fingerprints(self):
        profile = json.loads((ROOT / 'native/profile_metadata.json').read_text(encoding='utf8'))
        self.assertTrue(profile['ranges'])
        for item in profile['ranges']:
            self.assertNotIn('hex', item)
            self.assertGreater(item['size'], 0)
            self.assertEqual(len(item['sha256']), 64)
        with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
            restore_profile(profile, b'Not the original supported DLL')

    def test_every_public_adapter_profile_contains_only_fingerprints(self):
        for path in sorted((ROOT / 'native').glob('*profile_metadata.json')):
            profile = json.loads(path.read_text(encoding='utf8'))
            with self.subTest(profile=path.name):
                self.assertTrue(profile['ranges'])
                for item in profile['ranges']:
                    self.assertNotIn('hex', item)
                    self.assertGreater(item['size'], 0)
                    self.assertEqual(len(item['sha256']), 64)

    def test_reconstructs_mapped_bytes_and_rejects_tampering(self):
        # Small synthetic PE: a file-backed section at RVA 0x1000.
        raw = bytearray(0x300)
        raw[:2] = b'MZ'
        struct.pack_into('<I', raw, 0x3c, 0x80)
        raw[0x80:0x84] = b'PE\0\0'
        struct.pack_into('<HH', raw, 0x84, 0x8664, 1)
        struct.pack_into('<H', raw, 0x94, 0xf0)
        struct.pack_into('<IIII', raw, 0x188 + 8, 0x100, 0x1000, 0x100, 0x200)
        raw[0x210:0x214] = b'test'
        metadata = {'reference_sha256': hashlib.sha256(raw).hexdigest(),
                    'ranges': [{'rva': 0x1010, 'size': 4, 'sha256': hashlib.sha256(b'test').hexdigest()}]}
        self.assertEqual(restore_profile(metadata, raw)['ranges'][0]['hex'], b'test'.hex())
        self.assertNotIn('hex', metadata['ranges'][0])
        metadata['ranges'][0]['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'Range checksum'):
            restore_profile(metadata, raw)
        with self.assertRaisesRegex(ValueError, 'Unmapped'):
            read_rva(raw, [(0x1000, 0x100, 0x200)], 0x10ff, 2)

    def test_public_validation_and_archive_boundary(self):
        paths = validate()
        from run import runtime_sources
        staged = {relative.as_posix(): path for path, relative in runtime_sources()}
        for filename in ('simulate_season.py', 'season_report.py', 'season_desktop.ps1',
                         'fm27_recovery_models.json', 'tactics_ui/role_duties.json', 'fm27_schedule_roster.py',
                         'fm27_schedule_recovery.py', 'fm27_player_state.py'):
            with self.subTest(filename=filename):
                self.assertIn(staged[filename], paths)
        self.assertGreater(len(paths), 40)
        self.assertFalse(any(p.suffix in {'.exe', '.dll', '.pkm', '.fmf', '.pyd'} for p in paths))
        with tempfile.TemporaryDirectory(dir=self.temp_root) as folder:
            output = Path(folder) / 'source.zip'
            export(output)
            with zipfile.ZipFile(output) as archive:
                manifest = json.loads(archive.read('fm-tactics-lab/SOURCE_MANIFEST.json'))
                self.assertEqual(len(archive.namelist()), len(manifest) + 1)
                for name, expected in manifest.items():
                    self.assertEqual(hashlib.sha256(archive.read('fm-tactics-lab/' + name)).hexdigest(), expected)
                    self.assertFalse({'private', 'build', 'data', 'vendor', '__pycache__'} & set(Path(name).parts))
                self.assertNotIn('fm-tactics-lab/src/tactics_ui/catalog.json', archive.namelist())

    def test_local_private_files_cannot_enter_allowlist(self):
        with tempfile.TemporaryDirectory(dir=self.temp_root) as folder:
            root = Path(folder)
            private_files = {'private/secret.py', 'build/derived.cpp', 'data/career.fm',
                             'src/tactics_ui/catalog.json', 'native/engine_compat_profile.h',
                             'AGENTS.md', 'PRD.md', 'PROJECT_INDEX.md', 'docs/new-notes.md',
                             'docs/tasks/unreviewed.md', 'docs/screenshots/README.md'}
            for name in private_files:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('private', encoding='utf8')
            selected = {p.relative_to(root).as_posix() for p in source_files(root)}
            self.assertFalse(private_files & selected)
            self.assertEqual({name for name in selected if name.endswith('.md')},
                             {'README.md', 'README.en.md', 'CHANGELOG.md', 'CONTRIBUTING.md',
                              'THIRD_PARTY_NOTICES.md', 'docs/DEVELOPMENT.md',
                              'docs/SIMULATION_FIDELITY.md', 'docs/STATISTICS.md',
                              'docs/STATISTICS.en.md', 'docs/TROUBLESHOOTING.md'})

    @unittest.skipUnless(os.name == 'nt', 'desktop adapters use Win32')
    def test_supported_builds_select_distinct_hosts(self):
        sys.path.insert(0, str(ROOT / 'src'))
        from desktop_engine import adapter_for, host_for

        with tempfile.TemporaryDirectory(dir=self.temp_root) as folder:
            root = Path(folder)
            native = root / 'fm27_native'
            for variant, platform in (('epic', 'epic'), ('epic_27_1', 'epic'),
                                      ('steam_27_1_1', 'steam'), ('steam_27_2_0', 'steam'),
                                      ('xbox_27_1_1', 'xbox')):
                profile = ROOT / 'native' / f'{variant}_profile_metadata.json'
                adapter = native / variant
                adapter.mkdir(parents=True)
                (adapter / 'engine_compat_profile.json').write_bytes(profile.read_bytes())
                digest = json.loads(profile.read_text(encoding='utf8'))['reference_sha256']
                self.assertEqual(adapter_for(native, digest), (platform, adapter))
                status = {'adapter': platform, 'adapter_variant': variant}
                self.assertEqual(host_for(root, status), adapter / 'FM27Simulator.exe')
            standalone = root / 'standalone_xbox'
            standalone.mkdir(parents=True)
            xbox_profile = ROOT / 'native/xbox_27_1_1_profile_metadata.json'
            (standalone / 'engine_compat_profile.json').write_bytes(xbox_profile.read_bytes())
            xbox_digest = json.loads(xbox_profile.read_text(encoding='utf8'))['reference_sha256']
            self.assertEqual(adapter_for(standalone, xbox_digest), ('xbox', standalone))
            self.assertEqual(adapter_for(native, '0' * 64), ('steam', native))
            self.assertEqual(host_for(root, {'adapter': 'epic'}), native / 'epic/FM27Simulator.exe')


if __name__ == '__main__':
    unittest.main()
