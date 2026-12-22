import io
import struct
import sys
import unittest
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import desktop_save_compat
from desktop_save_setpieces import routine_header_bytes
from desktop_save_multiplayer import read_career_summary
from desktop_save_worker import selected_plan_index
from fmsave import _container, _context
from fmsave._errors import CorruptSaveError
from fmsave._layouts import SaveSummaryLayout, find_layout
from fmsave.readers import tactics


class SaveLayoutVariantTests(unittest.TestCase):
    def test_2721_reuses_verified_2720_stadium_and_tactic_layouts(self):
        from fmsave._layouts import StadiumTableLayout

        previous, current = '27.2.0+2531741', '27.2.1+2536568'
        expected = find_layout(StadiumTableLayout, 'game_db', 4000, previous).layout
        self.assertEqual(find_layout(StadiumTableLayout, 'game_db', 4000, current).layout, expected)
        self.assertEqual(tactics.find_tactics_layout(27, current), tactics.find_tactics_layout(27, previous))

    def test_active_tactic_is_local_to_the_team_and_requires_complete_records(self):
        selection = SimpleNamespace(end=9, tactic_count=2)
        def selected(slot, count=2, indexes=(0, 1)):
            section = b'abc' + struct.pack('<IH', slot, count)
            return selected_plan_index(section, selection, indexes)
        self.assertEqual(selected(1), 1)
        self.assertEqual(selected(0), 0)
        self.assertIsNone(selected(2))
        self.assertIsNone(selected(0xffffffff))
        self.assertIsNone(selected(0, count=3))
        self.assertIsNone(selected(1, indexes=(1,)))
        self.assertIsNone(selected(0, indexes=(0, 0)))

    @classmethod
    def setUpClass(cls):
        desktop_save_compat.install()
        cls.layout = tactics.find_tactics_layout(26, '27.0.1+2503222')

    def test_counted_career_summary_reads_clock_after_all_managers(self):
        build = '27.1.0+2505117'
        layout = find_layout(SaveSummaryLayout, 'save_game_summary', 31, build).layout

        def field(value):
            encoded = value.encode('utf8')
            return struct.pack('<I', len(encoded)) + encoded

        header = bytes(layout.structured_strings_offset) + field('setup') + field(build)
        header += struct.pack('<I', 1) + field('Division')
        header += bytes(layout.manager_header_bytes - 1) + b'\x03'
        rows = (
            field('Same Name') + field('Newcastle') + struct.pack('<I', 688)
            + field('Same Name') + field('Hertha') + struct.pack('<I', 2247)
            + field('Another Name') + field('Aberdeen') + struct.pack('<I', 1536)
        )
        packed_date = struct.pack('<HH', (25 << 9) | 210, 2026)
        result = read_career_summary(header + rows + packed_date, layout, build)
        self.assertEqual(result.clock, (date(2026, 7, 29), 25))
        self.assertEqual(result.managers, ((688, 'Same Name'), (2247, 'Same Name'), (1536, 'Another Name')))
        with self.assertRaises(tactics.ReaderCheckError):
            read_career_summary(header + rows[:-1], layout, build)
        self.assertIsNone(read_career_summary(header[:-1] + b'\x01' + rows, layout, build))

    def test_out_of_order_career_uid_is_an_identity_not_a_contract_boundary(self):
        from fmsave.readers.player_scan import closing_person_header

        def identify(*uids):
            data = b''.join(struct.pack('<III', 48, uid, uid) for uid in uids)
            return closing_person_header(data, 47, 0, len(data), 2_000_007_000, 2_000_009_000,
                                         allocated_uid_minimum=2_000_000_000)

        self.assertEqual(identify(2_000_006_158), (None, 2_000_006_158))
        self.assertEqual(identify(2_000_008_000), (0, 2_000_008_000))
        self.assertIsNone(identify(2_000_006_158, 2_000_006_159))
        self.assertIsNone(identify(2_000_007_000))
        self.assertIsNone(identify(9_900))

    def test_generated_player_person_window_excludes_next_type_four_object(self):
        from fmsave.readers.player_scan import ClosingPersonHeader
        from fmsave.readers.players import PlayerDecoder

        class PersonDecoder:
            require_unique_candidate = True

            def decode(self, data, start, end):
                return 'single person' if data[start:end] == b'person' else None

        decoder = SimpleNamespace(layout=SimpleNamespace(decode_extent=1, allocated_uid_minimum=2_000_000_000),
                                  person_decoder=PersonDecoder(), person_window_start_offset=1)
        uid = 2_000_001_234
        recovered = ClosingPersonHeader(None, uid)
        boundary = struct.pack('<III', 48, uid, uid)

        def decode(tail, closing=recovered):
            data = b'!person' + tail
            return PlayerDecoder.decode_person(decoder, data, 0, len(data), closing,
                                               pindex=47, uid=2_000_007_000)

        self.assertEqual(decode(boundary + b'\x04person'), 'single person')
        self.assertIsNone(decode(boundary + b'\x04person', None))
        self.assertIsNone(decode(boundary + b'\x04person', ClosingPersonHeader(None, uid + 1)))
        self.assertIsNone(decode(boundary + b'\x04person' + boundary))
        self.assertIsNone(decode(boundary + b'\x03person'))
        self.assertIsNone(decode(boundary))

    def test_fm27_calendar_budget_does_not_count_unread_directory_entries(self):
        region = _context.SPAN_REGION
        frame = _container.zstd.compress(bytes(64))
        entry = _container.DirectoryEntry('unread', '.dat', 0, 1, 64, (0, 0))
        index = _container.ContainerIndex(Path('test.fm'), _container.Fingerprint(0, 0, ''),
                                          'test.fm', 0, (entry,), {}, {},
                                          _container.ContainerLimits(80, 80))
        info = SimpleNamespace(game='FM27', build='27.1.0+2505117',
                               game_date=date(2029, 2, 6), file_name=index.file_name)
        context = SimpleNamespace(info=info, _container_index=index)
        index.regions[region] = _container.Region(region, 0, len(frame), None)
        with patch.object(_container, 'open_verified', side_effect=lambda _: nullcontext(io.BytesIO(frame))):
            with self.assertRaisesRegex(CorruptSaveError, 'limit of 80 bytes set for a whole save'):
                list(_container.read_region_frames(index, region))
            records = _context.SaveContext._build_span_records(context)
            self.assertEqual((records.span_bytes, records.frame_count), (64, 1))
        index.regions[region] = _container.Region(region, 0, len(frame) * 2, None)
        with (
            patch.object(_container, 'open_verified', side_effect=lambda _: nullcontext(io.BytesIO(frame * 2))),
            patch.object(_container, 'changed_since_index', return_value=False),
        ):
            with self.assertRaisesRegex(CorruptSaveError, 'limit of 16 bytes set for one part'):
                _context.SaveContext._build_span_records(context)

    def selection(self, footer, following):
        layout = self.layout
        empty_lists = struct.pack('<I', 0)
        header = struct.pack('<I', 42) + layout.block_marker
        header += struct.pack('<I', 2) + b'XI'
        header += struct.pack('<I', 123) * layout.selection_slot_count
        header += layout.selection_end_marker + empty_lists * 2
        header += bytes([layout.list_item_lead_byte]) + struct.pack('<I', 123)
        header += layout.taker_markers[0] + empty_lists * layout.taker_list_count
        header += layout.order_marker + empty_lists * layout.order_list_count
        return header + footer + following

    def test_extended_selection_requires_tactic_at_declared_boundary(self):
        footer = bytes.fromhex('01 05 01 00 00 00 00 01 00')
        signature = self.layout.alternate_signature
        data = self.selection(footer, signature)
        part = tactics._read_selection_part(data, 0, len(data), self.layout, 'test.fm')
        self.assertEqual(part.tactic_count, 1)
        self.assertEqual(data[part.end:], signature)
        self.assertEqual(part.slots[0], 123)

        bad_footer = self.selection(bytes.fromhex('01 05 02') + footer[3:], signature)
        displaced_tactic = self.selection(footer, b'\0' + signature)
        for data in (bad_footer, displaced_tactic):
            with self.subTest(data=data[-20:]), self.assertRaises(tactics.ReaderCheckError):
                tactics._read_selection_part(data, 0, len(data), self.layout, 'test.fm')

    def test_empty_and_counted_set_piece_headers(self):
        marker = self.layout.routine_area_marker
        prefix = marker + bytes(578 - len(marker))
        record = bytes(24) + b'\x01\x01'
        trailer = b'\0\0\0\0\x3c\0\1\0\0\0'
        zero = prefix + b'\0\0' + trailer
        extended = prefix + b'\x02\0' + record * 2 + trailer
        self.assertEqual(routine_header_bytes(zero, 0, len(zero), self.layout), 590)
        self.assertEqual(routine_header_bytes(extended, 0, len(extended), self.layout), 642)
        bad = bytearray(extended)
        bad[604] = 2
        self.assertEqual(routine_header_bytes(bad, 0, len(bad), self.layout), 590)

    def test_steam_27_2_tactic_schema_stadium_rows_and_finance(self):
        from fmsave._errors import UnsupportedGameError
        from fmsave._layouts import ClubTableLayout
        from fmsave.readers import stadiums
        build = '27.2.0+2531741'
        layout = tactics.find_tactics_layout(27, build)
        previous = tactics.find_tactics_layout(26, '27.1.1+2511875')
        self.assertEqual(layout.user_signature, bytes.fromhex('22 44 00 1b 02 00 01 00'))
        self.assertEqual(layout.preset_signature[4:7], bytes.fromhex('02 00 01'))
        self.assertEqual(layout.alternate_signature[-1], 2)
        self.assertEqual(layout.routine_area_header_bytes, previous.routine_area_header_bytes)
        with self.assertRaises(UnsupportedGameError):
            tactics.find_tactics_layout(26, build)
        rows = stadiums.find_stadium_layout(4000, build)
        older = stadiums.find_stadium_layout(4000, '27.1.1+2511875')
        self.assertEqual((older.row_bytes, rows.row_bytes), (181, 184))
        for name in ('ordinal_offset', 'uid_offset', 'capacity_offset', 'built_offset', 'rebuilt_offset', 'date_58_offset'):
            self.assertEqual(getattr(rows, name), getattr(older, name), name)
        for name in ('pitch_min_length_offset', 'pitch_min_width_offset', 'pitch_max_length_offset',
                     'pitch_max_width_offset', 'flags_offset', 'name_length_offset', 'name_offset'):
            self.assertEqual(getattr(rows, name), getattr(older, name) + 3, name)
        finance = [e.layout.full_finance for e in __import__('fmsave')._layouts.registered_layouts()
                   if isinstance(e.layout, ClubTableLayout) and e.build in (build, '27.1.1+2511875')]
        self.assertTrue(finance and all(f == finance[0] for f in finance))

    def test_steam_27_2_real_header_and_stadium_row_bytes(self):
        import struct as st
        from fmsave import _version
        from fmsave.readers import stadiums
        # The 27.2.0 tactics_man section header as written by the game.
        head = bytes.fromhex('03 01 74 61 64 2e 1b 00') + bytes(24)
        schema = _version.section_schema(head, '.dat', 'tactics_man', 'test')
        self.assertEqual(schema, 27)
        self.assertEqual(tactics.find_tactics_layout(schema, '27.2.0+2531741').user_signature[4:7],
                         bytes.fromhex('02 00 01'))
        # A 27.1.1 row (181 bytes) decoded with the 27.1.1 layout must decode identically with the 27.2.0
        # layout after inserting the three bytes 27.2.0 adds at row offset 62.
        older = stadiums.find_stadium_layout(4000, '27.1.1+2511875')
        layout = stadiums.find_stadium_layout(4000, '27.2.0+2531741')
        row = bytearray(older.row_bytes)
        for offset, fmt, value in ((older.uid_offset, '<I', 0x1234), (older.capacity_offset, '<I', 32000),
                                   (older.pitch_length_offset, '<H', 1050), (older.pitch_width_offset, '<H', 680),
                                   (older.pitch_min_length_offset, '<H', 1000), (older.pitch_min_width_offset, '<H', 640),
                                   (older.pitch_max_length_offset, '<H', 1200), (older.pitch_max_width_offset, '<H', 750)):
            st.pack_into(fmt, row, offset, value)
        row[older.flags_offset] = 0x10
        newer = bytes(row[:62]) + b'\xaa\xbb\xcc' + bytes(row[62:])
        self.assertEqual(len(newer), layout.row_bytes)
        old_values = stadiums._stadium_table_scan(older).row_struct.unpack_from(bytes(row), 0)
        new_values = stadiums._stadium_table_scan(layout).row_struct.unpack_from(newer, 0)
        self.assertEqual(old_values, new_values)
        self.assertEqual(layout.name_offset, older.name_offset + 3)

    def test_steam_27_1_tactic_signature_and_set_piece_header(self):
        current = tactics.find_tactics_layout(26, '27.1.0+2505117')
        updated = tactics.find_tactics_layout(26, '27.1.1+2511875')
        self.assertEqual(current.user_signature, bytes.fromhex('22 44 00 1b 01 00 00 00'))
        self.assertEqual(updated.user_signature, bytes.fromhex('22 44 00 1b 01 00 01 00'))
        self.assertEqual(updated.alternate_signature[-1], 2)
        self.assertEqual(self.layout.user_signature, bytes.fromhex('22 44 00 1b 00 01 00 00'))
        marker = current.routine_area_marker
        prefix = marker + bytes(578 - len(marker))
        record = bytes(24) + b'\x01\x01'
        footer = bytes.fromhex('00 00 00 00 3d 00 01')
        for count in (0, 2):
            data = prefix + struct.pack('<H', count) + record * count + footer
            self.assertEqual(routine_header_bytes(data, 0, len(data), current), 587 + 26 * count)
            self.assertEqual(routine_header_bytes(data, 0, len(data), updated), 587 + 26 * count)
