"""Locate the activation word the native host waits on, for builds whose protected section is not named .00cfg.

Steam 27.1.1 and later builds scramble section names, so `FM27Simulator.exe --find-activation` and `rebase_profile.py`
(both look for `.00cfg`) cannot find it. The DLL's startup spin routine waits on that word:

    48 8d a4 24 d8 ff ff ff   lea  rsp, [rsp-0x28]
    83 3d <rel32> 00          cmp  dword ptr [rip+rel32], 0
    74 04 f3 90 eb f3         je +4 ; pause ; jmp back

The routine is unique in Steam 27.1.1 (flag 0x17845538, the value in steam_27_1_1_profile_metadata.json) and in
Steam 27.2.0 (flag 0x17462718). The script prints the routine, the flag RVA and the section that holds it; the
section is the protected one (characteristics 0xe0000020).

  python scripts/find_activation_flag.py "...\\fm_Data\\Plugins\\x86_64\\game_plugin.dll"
"""
import argparse
import json
from pathlib import Path
import re
import struct

from rebase_profile import Pe

SPIN = re.compile(rb'\x48\x8d\xa4\x24\xd8\xff\xff\xff\x83\x3d(....)\x00\x74\x04\xf3\x90\xeb\xf3', re.S)


def find(raw):
    pe = Pe(raw)
    hits = []
    for name, rva, vsize, rsize, roff, flags in pe.sections:
        for match in SPIN.finditer(raw, roff, roff + rsize):
            spin = rva + match.start() - roff
            displacement = struct.unpack('<i', match.group(1))[0]
            flag = spin + 8 + 7 + displacement  # rip after the 7-byte cmp at spin+8
            section = pe.section(flag)
            hits.append({'spin_rva': spin, 'activation_flag_rva': flag,
                         'flag_section': section[0] if section else None,
                         'flag_section_flags': section[5] if section else None})
    if len(hits) != 1:
        raise ValueError(f'Expected exactly one startup spin routine, found {len(hits)}')
    hit = hits[0]
    if hit['activation_flag_rva'] % 4 or hit['flag_section_flags'] is None or hit['flag_section_flags'] & 0xe0000020 != 0xe0000020:
        raise ValueError('The activation word must be 4-aligned and inside the protected (RWX) section')
    return hit


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('dll', type=Path)
    hit = find(parser.parse_args().dll.read_bytes())
    print(json.dumps({**hit, 'spin_rva': hex(hit['spin_rva']), 'activation_flag_rva': hex(hit['activation_flag_rva']),
                      'flag_section_flags': hex(hit['flag_section_flags'])}))


if __name__ == '__main__':
    main()
