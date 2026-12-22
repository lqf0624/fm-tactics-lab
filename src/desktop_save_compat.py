"""Observed FM27 save layouts; extends exact registrations, never disables checks.

Supported saves include the verified 27.0.x, 27.1 and 27.2 builds.
The later builds use summary/game/humans/tactics schemas 31/47/24/26 (tactics 27 on 27.2.x). Plan flag 2 also occurs
in native standalone FMF plans, and does not change the slot layout.
Nonempty counted secondary slot maps are walked without changing native bytes.
This adapter is installed only inside the private save-reader process.
"""
from dataclasses import replace
from pathlib import Path
import sys

PROFILE = 'fm27-save-2486695-2536568-v21'
TACTIC_REVISIONS = {
    '27.0.1+2494687': b'\x00\x01\x00',
    '27.0.1+2503222': b'\x00\x01\x00',
    '27.1.0+2505117': b'\x01\x00\x00',
    '27.1.1+2511875': b'\x01\x00\x01',
    '27.2.0+2531741': b'\x02\x00\x01',
    '27.2.1+2536568': b'\x02\x00\x01',
}
LATER_BUILDS = ('27.0.0+2493426', *TACTIC_REVISIONS)
FRAME_DECOMPRESSED_CAP = 768 * 1024**2
TOTAL_DECOMPRESSED_CAP = 1536 * 1024**2


def install():
    vendor = Path(__file__).with_name('vendor')
    if vendor.is_dir() and str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    from fmsave import _container, _layouts, _save, _version
    from fmsave._layouts import ClubTableLayout, GameInfoLayout, HumansLayout, StadiumTableLayout, TacticsLayout
    if getattr(_layouts,'_fm27_desktop_profile',None)==PROFILE:
        return
    # fmsave now accepts absolute bounds on the container index.
    read_index = _save.read_index
    limits = _container.ContainerLimits(frame_decompressed_cap=FRAME_DECOMPRESSED_CAP,
                                        total_decompressed_cap=TOTAL_DECOMPRESSED_CAP)

    def read_desktop_index(path):
        return read_index(path, limits=limits)

    _save.read_index = read_desktop_index
    original = _layouts.registered_layouts()
    # Preserve the exact upstream overrides (including the 27.2 stadium table).
    upstream = {(e.build, e.region, e.schema, type(e.layout)) for e in original}
    entries = []
    for entry in original:
        if entry.build!='27.0.0+2486695':
            entries.append(entry)
            continue
        layout=entry.layout
        if isinstance(layout,TacticsLayout):
            # Keep user flag 0 and preset flag 1; add the observed user flag 2.
            # Named routines share the length-prefixed name field used in FM26.
            layout=replace(layout,alternate_signature=layout.user_signature[:-1]+b'\x02',
                           named_routines_supported=True)
        entries.append(replace(entry,layout=layout))
        for build in LATER_BUILDS:
            if (build, entry.region, entry.schema, type(layout)) in upstream:
                continue
            later=layout
            if isinstance(layout,ClubTableLayout) and build.startswith('27.2.'):
                # 27.2 uses the full finance tail already registered for 27.1.1.
                later = next(e.layout for e in original if e.build == '27.1.1+2511875'
                             and isinstance(e.layout, ClubTableLayout))
            if isinstance(layout, StadiumTableLayout) and build == '27.2.1+2536568':
                # The 27.2.1 stadium rows still use the 184-byte 27.2.0 layout.
                later = next(e.layout for e in original if e.build == '27.2.0+2531741'
                             and e.region == entry.region and e.schema == entry.schema
                             and isinstance(e.layout, StadiumTableLayout))
            if isinstance(layout,TacticsLayout) and build in TACTIC_REVISIONS:
                # Match all three build bytes, separately from the plan flags.
                revision = TACTIC_REVISIONS[build]
                def signature(value):
                    return value[:4] + revision + value[7:]
                later=replace(layout,user_signature=signature(layout.user_signature),
                              preset_signature=signature(layout.preset_signature),
                              alternate_signature=signature(layout.alternate_signature))
                if build.startswith(('27.1.', '27.2.')):
                    later = replace(later, routine_area_header_bytes=587)
            if isinstance(layout,TacticsLayout) and build.startswith('27.2.'):
                # 27.2 stores tactics_man as schema 27: the same block layout, the new build bytes
                # in each signature, and two more bytes in an area the block walk does not parse.
                entries.append(replace(entry,build=build,schema=27,layout=later))
                continue
            entries.append(replace(entry,build=build,layout=later))
    registered=tuple(entries)
    _layouts.registered_layouts=lambda:registered
    # fmsave can borrow another FM27 build's layout. Only accept the verified
    # schema for a known build, as the plan signatures differ between patches.
    from fmsave._errors import UnsupportedGameError
    from fmsave.readers import tactics
    schemas = {e.build: e.schema for e in registered
               if isinstance(e.layout, TacticsLayout) and e.build in ('27.0.0+2486695', *LATER_BUILDS)}
    find_tactics_layout = tactics.find_tactics_layout

    def checked_tactics_layout(schema, build):
        if build in schemas and schema is not None and schema != schemas[build]:
            raise UnsupportedGameError(f'tactics_man schema {schema} is unsupported for build {build}')
        return find_tactics_layout(schema, build)

    tactics.find_tactics_layout = checked_tactics_layout
    _save.find_tactics_layout = checked_tactics_layout
    _install_slot_map_reader(tuple(e.layout for e in registered
                                  if isinstance(e.layout,TacticsLayout)
                                  and e.build in ('27.0.0+2486695', *LATER_BUILDS)))
    _install_tactic_section_reader(tuple(e.layout for e in registered
                                       if isinstance(e.layout,TacticsLayout)
                                       and e.build in LATER_BUILDS))
    _install_calendar_reader()
    _install_person_reader()
    read_game_info_facts=_version.read_game_info_facts

    def read_registered_game_info(container, schemas, version, known_build):
        if version.build in LATER_BUILDS and schemas.get('game_info')==47:
            # The cross-build fallback sees two matches when the list is empty.
            # Select the observed build's layout and still check clock and tail.
            layout=_layouts.find_layout(GameInfoLayout,'game_info',47,version.build).layout
            data=_version.read_metadata_section(container,'game_info')
            return _version.checked_game_info_candidate(data,layout,version,container.file_name)
        return read_game_info_facts(container,schemas,version,known_build)

    _version.read_game_info_facts=read_registered_game_info
    from desktop_save_draft import read_summary
    from desktop_save_multiplayer import install_staff_reader
    install_staff_reader(tuple(entry.layout for entry in registered
                               if isinstance(entry.layout, HumansLayout)
                               and entry.schema == 24 and entry.build in LATER_BUILDS))
    # Upstream now reads the clock after all manager profiles.
    original_summary = _version.read_summary_facts

    def read_registered_summary(container):
        try:
            return original_summary(container)
        except _version.ReaderCheckError:
            draft = read_summary(container)
            if draft is None:
                raise
            return draft[0]

    _version.read_summary_facts = read_registered_summary
    _layouts._fm27_desktop_profile=PROFILE


def _install_person_reader():
    from fmsave.readers.players import PlayerDecoder
    from fmsave.readers.player_scan import closing_person_header

    decode_person = PlayerDecoder.decode_person

    def read_person(self, game_db, record_offset, record_window_end, closing_header, *, pindex, uid):
        person = decode_person(self, game_db, record_offset, record_window_end, closing_header,
                               pindex=pindex, uid=uid)
        if (person is not None or closing_header is None or closing_header.offset is not None
                or not self.person_decoder.require_unique_candidate):
            return person
        # fmsave recovered a generated UID but left the end of the object unknown.
        # A following type-4 object can add a second person to the search window.
        # Narrow only the person lookup, never the contract or the UID checks.
        following = closing_person_header(
            game_db, pindex, record_offset + self.layout.decode_extent, record_window_end,
            0, None, allocated_uid_minimum=self.layout.allocated_uid_minimum)
        if following is None or following.uid != closing_header.uid or following.offset is None:
            return None
        kind_at = following.offset + 12
        if kind_at >= record_window_end or game_db[kind_at] != 4:
            return None
        start = record_offset + self.person_window_start_offset
        return self.person_decoder.decode(game_db, start, following.offset)

    PlayerDecoder.decode_person = read_person


def _install_calendar_reader():
    from fmsave import _container, _context

    decode_span = _context.SaveContext._build_span_records

    def build_span_records(context):
        info = context.info
        if info.game != 'FM27' or info.game_date is None:
            return decode_span(context)
        index = context._container_index
        limits = index.limits
        # The named entries have already passed their separate budget. fmsave
        # now counts them again even for bounded reads. Keep the fingerprint,
        # regions and all absolute/relative limits for this calendar-only pass.
        calendar_index = replace(index, entries=())
        frames = _container.read_region_frames_bounded(
            calendar_index, _context.SPAN_REGION,
            maximum_compressed_bytes=limits.total_decompressed_cap,
            maximum_compressed_frame_bytes=limits.frame_decompressed_cap,
            maximum_frames=_container.MAX_FRAMES_PER_REGION,
            maximum_decompressed_bytes=limits.total_decompressed_cap,
            maximum_frame_output_bytes=limits.frame_decompressed_cap,
        )
        return _context.scan_span(frames, _context.find_span_layouts(info.build), info.game_date, info.file_name)

    _context.SaveContext._build_span_records = build_span_records


def _install_tactic_section_reader(layouts):
    from fmsave.readers import tactics
    from desktop_save_setpieces import routine_header_bytes

    find_signature = tactics._next_signature
    find_starts = tactics._stored_block_starts
    find_club_starts = tactics._block_starts
    read_selection = tactics._read_selection_part
    read_routine_groups = tactics._read_routine_groups

    def signature(section, cursor, end, layout):
        offset, is_user = find_signature(section, cursor, end, layout)
        if layout in layouts:
            # The in-save alternate flags are 2 and 3. Both retain the same
            # team instructions, slot grammar and native boundary validation.
            extra = section.find(layout.user_signature[:-1] + b'\x03', cursor, end)
            if extra >= 0 and (offset is None or extra < offset):
                return extra, True
        return offset, is_user

    def selection(section, start, end, layout, filename):
        try:
            return read_selection(section, start, end, layout, filename)
        except tactics.ReaderCheckError:
            if layout not in layouts:
                raise
            return _extended_tactic_selection(tactics, read_selection, section, start, end, layout, filename)

    def routines(section, area, end, layout):
        size = routine_header_bytes(section, area, end, layout) if layout in layouts else layout.routine_area_header_bytes
        return read_routine_groups(section, area + size - layout.routine_area_header_bytes, end, layout)

    def starts(section, layout, filename):
        offsets = find_starts(section, layout, filename)
        if layout not in layouts or not offsets or offsets[0] != layout.first_block_offset:
            return offsets
        selector, count = tactics.read_tactics_header(section, layout, filename)
        if not count or len(offsets) != count * 2:
            return offsets
        # Some saves append a second selection table after the AI preset area.
        # Its repeated manager/count header and team IDs identify the second table.
        duplicate_header = b'\x01\x00\x01\x0d' + selector.to_bytes(4, 'little') + count.to_bytes(4, 'little')
        second = offsets[count]
        if section[second-len(duplicate_header):second] != duplicate_header:
            return offsets
        primary, secondary = offsets[:count], offsets[count:]
        team_ids = lambda rows: [section[start:start+4] for start in rows]
        if team_ids(primary) != team_ids(secondary) or len(set(team_ids(primary))) != count:
            return offsets
        return primary

    def club_starts(section, team_ids, layout):
        result = find_club_starts(section, team_ids, layout)
        if layout in layouts and len(result) < len(team_ids):
            structural = starts(section, layout, 'tactics_man')
            for team_id in team_ids:
                hits = [offset for offset in structural if int.from_bytes(section[offset:offset+4], 'little') == team_id]
                if len(hits) == 1:
                    result[team_id] = hits[0]
        return result

    tactics._next_signature = signature
    tactics._read_selection_part = selection
    tactics._read_routine_groups = routines
    tactics._stored_block_starts = starts
    tactics._block_starts = club_starts


def _extended_tactic_selection(reader, read_selection, section, start, end, layout, filename):
    # Schema 26 also stores an extended footer: 01 05 01, then the same
    # uint32 value and uint16 count. The meaning of the extra word is unconfirmed.
    # The existing walker locates the footer after validating the selector lists.
    candidate = read_selection(section, start, end, replace(layout, tactic_count_lead_byte=1), filename)
    footer = candidate.end - 7
    record_start = candidate.end + 2
    extended_tag = b'\x01\x05\x01'
    if section[footer:footer+3] != extended_tag or record_start + len(layout.user_signature) > end:
        raise reader.layout_mismatch(filename, 'unrecognized tactic selection footer', reader.TACTICS_SECTION)
    count = int.from_bytes(section[record_start-2:record_start], 'little')
    signature_at, _ = reader._next_signature(section, record_start, record_start + len(layout.user_signature), layout)
    if not count or count > (end - record_start) // len(layout.user_signature) or signature_at != record_start:
        raise reader.layout_mismatch(filename, 'extended selection footer has no matching tactic records', reader.TACTICS_SECTION)
    # Normalize the header for the descriptive reader only. Native plan and
    # routine bytes keep their offsets and are read directly from the save.
    header = section[start:footer] + bytes([layout.tactic_count_lead_byte]) + section[footer+3:record_start]
    part = read_selection(header, 0, len(header), layout, filename)
    if part.tactic_count != count:
        raise reader.layout_mismatch(filename, 'inconsistent extended tactic count', reader.TACTICS_SECTION)
    return replace(part, end=record_start)


def _install_slot_map_reader(layouts):
    """Walk the counted secondary map before the final eight-byte role flags.

    Native fm27_tactic_player_slot_read reads a uint32 count,
    then count * (uint32 key + uint64 value), after the setting entries.
    The dependency's fixed walk covers only the zero-count form. Keep its
    existing descriptive model and checks; raw native plans retain every map
    entry, and are the sole source of simulated instructions and role flags.
    """
    from fmsave.readers import tactics
    original=getattr(tactics._read_slot_block,'_fm27_original',tactics._read_slot_block)

    def read_slot(section,cursor,record_end,layout,*,with_index_byte,any_separator=False):
        if layout not in layouts:
            return original(section,cursor,record_end,layout,with_index_byte=with_index_byte,any_separator=any_separator)
        header=len(layout.slot_tag)+4+len(layout.slot_constant)+4
        if cursor<0 or record_end>len(section) or cursor+header>record_end:
            return None
        count=int.from_bytes(section[cursor+header-4:cursor+header],'little')
        if not layout.unit_count_range[0]<=count<=layout.unit_count_range[1]:
            return None
        map_at=cursor+header+count*layout.unit_bytes
        fixed_end=map_at+4+8+int(with_index_byte)
        if fixed_end>record_end:
            return None
        extra=int.from_bytes(section[map_at:map_at+4],'little',signed=True)
        if extra<0 or extra>(record_end-fixed_end)//12:
            return None
        if not extra:
            return original(section,cursor,record_end,layout,with_index_byte=with_index_byte,any_separator=any_separator)
        map_end=map_at+4+extra*12
        block_end=fixed_end+extra*12
        # Normalize only this bounded slot for the legacy descriptive decoder;
        # never alter the saved raw plan handed to the native TAC reader.
        normalized=section[cursor:map_at+4]+section[map_end:block_end]
        slot=original(normalized,0,len(normalized),layout,with_index_byte=with_index_byte,any_separator=any_separator)
        if slot is None or slot.end!=len(normalized):
            return None
        return replace(slot,end=block_end)

    read_slot._fm27_original=original
    tactics._read_slot_block=read_slot
