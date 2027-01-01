# Building FM Tactics Lab

## Requirements

- Windows x64, full CPython 3.12 x64, MSVC C++17, the Windows SDK, Rust MSVC toolchain and WebView2.
- A local FM27 installation. References include [Steam 27.2.1](../native/steam_27_2_1_adapter_version.json), [Steam 27.2.0](../native/steam_27_2_0_adapter_version.json), [Steam 27.1.1](../native/steam_27_1_1_adapter_version.json), [Steam 27.1.0](../native/adapter_version.json), [Epic 27.1.0](../native/epic_27_1_adapter_version.json), [Epic 27.0.1](../native/epic_adapter_version.json), and [Xbox PC / Game Pass 27.1.1](../native/xbox_27_1_1_adapter_version.json).
- A verified v1108.5 EXE from this repository's Releases, used to supply the matching initial inputs.

Install the save reader and its compression dependency from requirements.txt in the build environment.

## Prepare local inputs

Run these commands from the repository root:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe scripts/prepare_private.py --release-exe "D:\Downloads\FM27-Tactics-Lab-v1108.5.exe"
```

The script checks the original EXE and embedded payload SHA256, then reads only the named input assets into ignored `private/` directories. It does not execute the EXE. An existing matching asset directory can alternatively be supplied with `--assets-root` and `--catalog`.

## Build the native adapter

Rebuild the included 27.1 and 27.2 hosts after changing shared native sources. Packaging checks their local build receipts and the Python dependency versions against `requirements.txt`. The receipts stay in the private build directories.

In an **x64 Native Tools Command Prompt for Visual Studio**:

```bat
.venv\Scripts\python.exe scripts\build_native.py --platform steam_27_1_1 --reference-dll "D:\Games\Football Manager 27\fm_Data\Plugins\x86_64\game_plugin.dll"
```

The public repository contains range metadata and digests. The script reconstructs comparison bytes from the exact reference DLL on your machine, verifies every range, then compiles the checked-in C++ host. Generated function bytes remain in ignored local outputs.

Use `--platform steam_27_2_1` for Steam 27.2.1, `--platform steam_27_2_0` for Steam 27.2.0, `--platform steam` for Steam 27.1.0, `--platform epic_27_1` for Epic 27.1.0, `--platform epic` for Epic 27.0.1, and `--platform xbox_27_1_1` for Xbox PC / Game Pass 27.1.1 (`...\Football Manager 27\Content`). The same option selects the adapter when using `scripts/run.py`.

Generate the Steam 27.1 personal instruction rules for the local catalog before running or packaging the desktop app. For Steam 27.2.0 or 27.2.1, run the same two commands with the corresponding `steam_27_2_0` or `steam_27_2_1` platform in place of `steam_27_1_1`. Both use the `1b020001` rules.

```powershell
$env:FM27_GAME_ROOT = "D:\Games\Football Manager 27"
$env:FM27_ENGINE_ROOT = (Resolve-Path private/engine).Path
.\private\steam_27_1_1-engine\fm27_native\FM27Simulator.exe --policy-audit --output build/steam-policies.jsonl
.venv\Scripts\python.exe scripts/update_steam_policy.py build/steam-policies.jsonl --adapter native/steam_27_1_1_adapter_version.json
```

### Locating the activation word on a new build

`scripts/rebase_profile.py` and `FM27Simulator.exe --find-activation` look for the protected section by its name, `.00cfg`. Steam 27.1.1 and later builds scramble section names, so for those builds run:

```powershell
.venv\Scripts\python.exe scripts/find_activation_flag.py "D:\Games\Football Manager 27\fm_Data\Plugins\x86_64\game_plugin.dll"
```

It finds the DLL's startup spin routine (`48 8d a4 24 d8 ff ff ff 83 3d <rel32> 00 74 04 f3 90 eb f3`) and prints the word it waits on. That routine is one of the 15 "native DLL startup" ranges, with the entry point and the 13 TLS callbacks. On Steam 27.1.1 it returns the published `0x17845538`; on Steam 27.2.0 it returns `0x17462718`.

### How the Steam 27.2.0 adapter was derived

- **References.** Each `steam_27_1_1_rvas.h` entry was located in the 27.2.0 DLL by matching the 27.1.1 function's instructions with call and RIP-relative displacements masked. Ambiguous functions, the jump stubs into the protected section and the data addresses were taken from aligned references in matched callers.
- **Object layouts.** The `native_layout.h` changes come from comparing the displacements of about 43,000 function pairs matched between the two builds. Each helper's valid range is stated next to it.
- **Profile.** `steam_27_2_0_profile_metadata.json` is read from the 27.2.0 DLL itself: sections, TLS, all import thunks, range digests, and the activation word from `scripts/find_activation_flag.py`.
- **Checks on 27.2.0.**
  - `--check-image` is verified with no warnings. This proves build identity (the digests come from the same DLL), not that each address means what the host assumes.
  - Matches are deterministic across repeats and worker counts.
  - Tactic files decode identically to 27.1.1.
  - Real-generation plans are byte-identical to 27.1.1 for the same career.
  - A tactic stored in a 27.2.0 save has the same mentality, team instructions, phases and extra team bits as the same `.fmf` imported directly.
  - Captain and execution-experiment receipts verify.
  - The 27.1.1 build from this tree reproduces the published host's results.
- **Not yet proven.** That match outcomes equal the game's own. 27.2.0 adds rules-version windows (`0x1b020001..0x1b02000a`, `>= 0x1b02000e`). The adapter stamps the game's own plan version `0x1b020001`, but the game's live-match setup writes `0x1c000000` (also on 27.1.x), and versions below `0x1b050001` take legacy branches in some engine paths on every build.

## Run from source

```powershell
.venv\Scripts\python.exe scripts/run.py --platform steam_27_1_1 --game-root "D:\Games\Football Manager 27"
```

Open the printed loopback URL to run the development server. Press `Ctrl+C` to stop it. The packaged Tauri app uses pipes for backend requests.

## Build a local desktop EXE

```powershell
.venv\Scripts\python.exe scripts/build_exe.py --python-home "D:\Python312"
```

Supply a full CPython 3.12 x64 distribution containing `Lib`, `DLLs`, `python312.dll`, the runtime libraries and `LICENSE.txt`. Prepare all required adapters (`REQUIRED_ADAPTERS` in `scripts/generate_profile.py`) with their matching game DLLs; optional adapters such as Steam 27.2.0 are bundled when built, and need their personal instruction rules in the catalog. The Tauri build outputs a single EXE in `dist/` with the Steam and Epic adapters. Use `--output` to choose a different path for a local build.

The build script packages the save reader from the active Python environment. The release EXE and a local build can have different hashes.

## Validate and export source

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/export_source.py
```

Tests that load the tactics server need the private inputs above (`private/engine` and `private/catalog.json`) and are skipped without them. The page tests need Node.js on `PATH`.

The exporter uses the `PUBLIC_DOCS` list in [scripts/export_source.py](../scripts/export_source.py) to select individual Markdown files. Keep maintainer materials in local storage. The archive includes file digests and checks for workstation paths, common credential formats and generated comparison bytes.

The EXE release is a separate asset authorized for distribution by the maintainer. Its embedded initial inputs and comparison data are outside the MIT grant for tool code. See [third-party notices](../THIRD_PARTY_NOTICES.md).
