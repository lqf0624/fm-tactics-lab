#pragma once

#include "engine_compat_profile.h"

#ifdef FM27_STEAM_27_2_1
#include "steam_27_2_1_rvas.h"
#elif defined(FM27_STEAM_27_2_0)
#include "steam_27_2_0_rvas.h"
#elif defined(FM27_XBOX_27_1_1)
#include "xbox_27_1_1_rvas.h"
#elif defined(FM27_STEAM_27_1_1)
#include "steam_27_1_1_rvas.h"
#elif defined(FM27_STEAM_27_1)
#include "steam_27_1_rvas.h"
#endif

// Object offsets are independent of the absolute DLL locations above.
namespace native_layout {
// Steam 27.2.1 is a 27.2.0 hotfix: it builds with FM27_STEAM_27_2_0 as well and only overrides what moved.
#ifdef FM27_STEAM_27_2_1
constexpr bool steam_27_2_1 = true;
#else
constexpr bool steam_27_2_1 = false;
#endif
#ifdef FM27_STEAM_27_2_0
constexpr bool steam_27_2_0 = true;
#else
constexpr bool steam_27_2_0 = false;
#endif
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
#ifdef FM27_STEAM_27_1
constexpr bool steam_27_1 = true;
#else
constexpr bool steam_27_1 = false;
#endif

constexpr uintptr_t rva(uintptr_t value) {
#ifdef FM27_STEAM_27_2_1
    return steam_27_2_1_rva(value);
#elif defined(FM27_STEAM_27_2_0)
    return steam_27_2_0_rva(value);
#elif defined(FM27_XBOX_27_1_1)
    return xbox_27_1_1_rva(value);
#elif defined(FM27_STEAM_27_1_1)
    return steam_27_1_1_rva(value);
#elif defined(FM27_STEAM_27_1)
    return steam_27_1_rva(value);
#else
    return value;
#endif
}

// manager()/player_input()/player_runtime() take Epic 27.0.1 coordinates. Steam 27.2.0 relative to 27.1.1:
// manager fields at and above the 27.1 shift point move back 0x18 (so base - 0x10); the player input region
// (27.1.1 0x10f1..) moves forward 0x18; the runtime region moves 0x10 up to 27.1.1 ~0x2368 (27.0.1 ~0x1dc8;
// the tail with morale and the active slot moves 0xc from ~0x2394); statistics records are
// unchanged.
// Steam 27.2.1 moves the whole player input and runtime region back 0x20 against 27.2.0 (measured on ~170 player
// fields across 1,100 aligned functions); manager, team, match and statistics records are unchanged.
constexpr unsigned player_shift_27_2_1 = steam_27_2_1 ? 0x20 : 0;
constexpr unsigned manager(unsigned offset) { return steam_27_2_0 ? offset - 0x10 : offset + (steam_27_1 ? 8 : 0); }
constexpr unsigned player_input(unsigned offset) {
    return offset + (steam_27_2_0 ? 0x5b0 - player_shift_27_2_1 : (steam_27_1 ? 0x598 : 0));
}
constexpr unsigned player_runtime(unsigned offset) {
    if (steam_27_2_0) return offset + (offset >= 0x1df4 ? 0x5ac : 0x5b0) - player_shift_27_2_1;
    return offset + (steam_27_1 ? 0x5a0 : 0);
}
constexpr unsigned player_statistics(unsigned offset) { return offset + (steam_27_1 ? 4 : 0); }
// Steam 27.2.0 uses the game's own plan version: 27.2.0 adds version windows that send 0x1b020000 down legacy branches.
constexpr unsigned tactic_version = steam_27_2_0 ? 0x1b020001u : (steam_27_1 ? 0x1b010000u : 0x1b000000u);
// Raw offsets (identical on every earlier build) of objects whose layout changed in Steam 27.2.0; identity on
// every other build. Valid domains, measured against both DLLs:
//   match(): the top-level match object from 0x12d40 (+0x10); the sub-object at 0x12a40 shifts differently.
//   team():  the team object from 0x618 (+8); the object is 0x748 bytes on 27.2.0.
//   mgr():   raw manager offsets 0x670 up to the 27.1 shift point (27.0.1 ~0x16f0); above it use manager().
constexpr unsigned match(unsigned offset) { return offset + (steam_27_2_0 && offset >= 0x12d40 ? 0x10 : 0); }
constexpr unsigned team(unsigned offset) { return offset + (steam_27_2_0 && offset >= 0x618 ? 8 : 0); }
constexpr unsigned mgr(unsigned offset) { return offset - (steam_27_2_0 && offset >= 0x670 ? 0x18 : 0); }
constexpr unsigned tls_flag() { return steam_27_2_0 ? 0x49c : 0x4b8; }
constexpr unsigned execution_build_stack = xbox_27_1_1 ? 0x118 : 0x138;
constexpr unsigned execution_sample_stack = steam_27_1 ? 0x108 : 0x88;
}
