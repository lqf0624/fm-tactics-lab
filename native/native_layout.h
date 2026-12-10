#pragma once

#include "engine_compat_profile.h"

#ifdef FM27_XBOX_27_1_1
#include "xbox_27_1_1_rvas.h"
#elif defined(FM27_STEAM_27_2)
#include "steam_27_2_rvas.h"
#elif defined(FM27_STEAM_27_1_1)
#include "steam_27_1_1_rvas.h"
#elif defined(FM27_STEAM_27_1)
#include "steam_27_1_rvas.h"
#endif

// Object offsets are independent of the absolute DLL locations above.
namespace native_layout {
#ifdef FM27_XBOX_27_1_1
constexpr bool xbox_27_1_1 = true;
#else
constexpr bool xbox_27_1_1 = false;
#endif
#ifdef FM27_STEAM_27_1_1
constexpr bool steam_27_1_1 = true;
#else
constexpr bool steam_27_1_1 = false;
#endif
// Steam 27.2.0: object offsets as 27.1.x (FM27_STEAM_27_1 is also defined), interfaces from steam_27_2_rvas.h.
#ifdef FM27_STEAM_27_2
constexpr bool steam_27_2 = true;
#else
constexpr bool steam_27_2 = false;
#endif
#ifdef FM27_STEAM_27_1
constexpr bool steam_27_1 = true;
#else
constexpr bool steam_27_1 = false;
#endif

constexpr uintptr_t rva(uintptr_t value) {
#ifdef FM27_XBOX_27_1_1
    return xbox_27_1_1_rva(value);
#elif defined(FM27_STEAM_27_2)
    return steam_27_2_rva(value);
#elif defined(FM27_STEAM_27_1_1)
    return steam_27_1_1_rva(value);
#elif defined(FM27_STEAM_27_1)
    return steam_27_1_rva(value);
#else
    return value;
#endif
}

// 27.2 (measured on aligned engine code and on the game's own callers): the manager/tactic object lost 0x18 bytes
// between 0x5d0 (unchanged) and 0x6f0 (now 0x6d8; also 0x8f0→0x8d8, 0x1925→0x190d, 0x34d4→0x34bc);
// player input fields (0x1150..0x1350) moved forward 0x18 and runtime fields (0x1ad0..0x2400) 0x10.
constexpr unsigned manager_offset(unsigned offset) { return offset - (steam_27_2 && offset >= 0x600 ? 0x18 : 0); }
constexpr unsigned manager(unsigned offset) { return manager_offset(offset + (steam_27_1 ? 8 : 0)); }
constexpr unsigned player_input(unsigned offset) { return offset + (steam_27_2 ? 0x5b0 : steam_27_1 ? 0x598 : 0); }
constexpr unsigned player_runtime(unsigned offset) { return offset + (steam_27_2 ? 0x5b0 : steam_27_1 ? 0x5a0 : 0); }
constexpr unsigned player_statistics(unsigned offset) { return offset + (steam_27_1 ? 4 : 0); }
// Match rules version the host stamps on the fixture. The game stamps 0x1b010001 in 27.1.x and 0x1b020001 in 27.2,
// whose engine gates its new behaviour on versions 0x1b01000e..0x1b01002e: 27.2 must use 0x1b020000 or it plays as 27.1.
constexpr unsigned tactic_version = steam_27_2 ? 0x1b020000u : steam_27_1 ? 0x1b010000u : 0x1b000000u;
constexpr unsigned execution_build_stack = xbox_27_1_1 ? 0x118 : 0x138;
constexpr unsigned execution_sample_stack = steam_27_1 ? 0x108 : 0x88;
// Match object (27.1.x offsets in, this build's out). 27.2 inserted 8 bytes before 0x12cb8 and 4 + 4 more before
// 0x12cdc and 0x12d40 (measured on aligned engine code: 0x12cb8 +8, 0x12cdc..0x12d3a +0xc, 0x12d40..0x155xx +0x10),
// so the object is 0x10 longer.
constexpr unsigned match_offset(unsigned offset) {
    return !steam_27_2 ? offset : offset >= 0x12d40 ? offset + 0x10 : offset >= 0x12cdc ? offset + 0xc : offset >= 0x12cb8 ? offset + 8 : offset;
}
// Team object: 27.2 inserted 8 bytes between 0x610 and 0x618 (0x618, 0x630, 0x718, 0x72d/0x72e +8; 0x5f8 and below
// unchanged), so it is 8 bytes longer.
constexpr unsigned team_offset(unsigned offset) { return offset + (steam_27_2 && offset >= 0x618 ? 8 : 0); }
}
#define LM(offset) native_layout::match_offset(offset)
#define LT(offset) native_layout::team_offset(offset)
#define MG(offset) native_layout::manager_offset(offset)
