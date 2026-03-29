# Real Compile Verification

## Goal

Use the original `launch.exe` script compiler/runtime path as the verifier, without manually clicking through the game UI.

The compile-back success criterion is now:

- the real `launch.exe` accepts the candidate source
- the real script system registers the compiled function/module
- later, module-level compile/export can be extended from the same bridge

## Current Bridge

This repo now contains a real `x86 host + x86 DLL` bridge:

- `native/real_compile_bridge/pal4_real_compile_bridge.cpp`
- `native/real_compile_bridge/pal4_real_compile_host.cpp`
- `tools/build_real_compile_bridge.ps1`
- `tools/real_compile_verify.py`

Currently implemented commands:

- `probe`
- `compile_cs_entry`
- `compile_cs_module`

Current status:

- `probe`: stable and verified
- `compile_cs_entry`: verified on a minimal real source file
- `compile_cs_module`: verified on a minimal real source file
- `real_compile_batch_verify.py`: new batch wrapper around the real module compile path

## Stable Addresses

Confirmed from IDA, image base `0x400000`:

- `g_IsCSBMode = 0x8C27FC` (RVA `0x4C27FC`)
- `palScriptExeGetInstance = 0x600110` (RVA `0x200110`)
- `scriptInitialize = 0x670000` (RVA `0x270000`)
- `PKFileManager_CleanupAllScripts = 0x6700E0` (RVA `0x2700E0`)
- `scriptObjectInitialize = 0x7DE7D0`
- `scriptCompileModuleAddSource = 0x7E5770`
- `scriptExecuteModule = 0x7E57E0`
- `scriptHandleExecutionException = 0x7DE860`
- `scriptGetFunctionCount = 0x7E59C0`
- `scriptFindFunctionByName = 0x7E59F0`

## Verified Capabilities

### `probe`

The bridge can now:

1. Start the original `launch.exe`.
2. Inject an x86 DLL into that process.
3. Resolve known PAL4 internal addresses relative to the module base.
4. Force `g_IsCSBMode = 0`.
5. Call:
   - `palScriptExeGetInstance`
   - `scriptInitialize`
   - `PKFileManager_CleanupAllScripts`
6. Write a result JSON back to disk.

Representative outputs:

- `.test_tmp\real_compile_bridge\probe_result.json`
- `.test_tmp\real_compile_bridge\smoke_probe_result.json`

Verified on `2026-03-29` against the real `I:\Games\PAL4_game\launch.exe`:

- injection succeeded
- `g_IsCSBMode` was read and forced to `0`
- `palScriptExeGetInstance()` returned a live singleton pointer
- `scriptInitialize()` completed without SEH
- `PKFileManager_CleanupAllScripts()` completed without SEH

### `compile_cs_entry`

The entry-based path now does more than “call interpreter and hope”:

1. Force CS mode.
2. Get `palScriptExe`.
3. Use the embedded script context at `palScriptExe + 0x54`.
4. If `script_context + 4` is still null, call `scriptObjectInitialize(context, 0, 0)` to populate the real engine object.
5. Call the text-script interpreter path.
6. Verify success by querying the real engine:
   - `scriptGetFunctionCount(engine, script_full_path)`
   - `scriptFindFunctionByName(engine, script_full_path, script_name)`

The success criterion is no longer `handle_execution_result == 0`.
`handle_execution_result == 1` may still occur on successful compile; the stronger signal is whether the real engine now contains the requested function.

Representative source and latest result:

- `.test_tmp\real_compile_bridge\compile_smoke.cs`
- `.test_tmp\real_compile_bridge\compile_smoke_result_latest.json`

Latest verified result for `void NewGame(){ return; }`:

- `compile_success = true`
- `function_count_full_path = 1`
- `find_function_index = 0`

That means the original PAL4 script system really accepted the source and registered `NewGame`.

### `compile_cs_module`

The module-based path now also works on the same minimal source.

It currently does:

1. Force CS mode.
2. Get `palScriptExe`.
3. Reuse the existing engine pointer when `script_context + 4` is already populated; otherwise initialize it with `scriptObjectInitialize(context, 0, 0)`.
4. Load source bytes from disk.
5. Call `scriptCompileModuleAddSource(engine, module_name, file_path, source, source_len, base_line, copy_flag)`.
6. Call `scriptExecuteModule(engine, module_name, error_mgr=null)`.
7. Verify success by querying the real engine:
   - `scriptGetFunctionCount(engine, module_name)`
   - optionally `scriptFindFunctionByName(engine, module_name, script_name)`

Representative result:

- `.test_tmp\real_compile_bridge\compile_module_smoke_result_latest.json`

Latest verified result for the same `void NewGame(){ return; }` sample:

- `compile_success = true`
- `add_source_ok = true`
- `execute_module_ok = true`
- `function_count_module_name = 1`
- `find_function_index = 0`

So the real module compile path is no longer just a scaffold; it is now proven on a minimal module.

### Batch Verification

The repo now also contains a batch wrapper:

- `tools/real_compile_batch_verify.py`

It:

1. builds the bridge once
2. walks a source directory
3. calls `real_compile_verify.py --command compile-cs-module --skip-build` for each file
4. writes per-file JSON results
5. emits:
   - `summary.json`
   - `SUMMARY.md`

Current module naming rule is intentionally simple:

- `module_name = source file stem`

This is enough for smoke/batch infrastructure, and can later be extended if PAL4 source naming needs more precise mapping.

### Current Real-World Sanity Runs

Two small real-world batch checks were already run:

1. Against the current live script directory:
   - `I:\Games\PAL4_game\gamedata\editData\script`
2. Against copied current `pal4-structured` candidates:
   - `script`
   - `Music`
   - `Q01`

Current observed results:

- real live script directory: `2 / 3` success
  - `script.cs`: pass
  - `Q01.cs`: pass
  - `Music.cs`: fail
- current `pal4-structured` sample set: `2 / 3` success
  - `script`: pass
  - `Music`: pass
  - `Q01`: fail during `execute_module`

The most valuable current diagnostic is the `Q01` case:

- `execute_module_ok = false`
- `execute_module_seh = 0xC0000005`
- but `function_count_module_name = 31`

This strongly suggests the large module gets at least partially compiled/registered before the failure, so the next debugging focus should stay on module execution/runtime wrapper behavior, not on basic source loading.

## Run

Build only:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\build_real_compile_bridge.ps1
```

Probe the real process:

```powershell
python .\tools\real_compile_verify.py --force-cs-mode --call-script-initialize --cleanup-scripts
```

Compile a minimal entry script through the real EXE:

```powershell
python .\tools\real_compile_verify.py --command compile-cs-entry --game-exe I:\Games\PAL4_game\launch.exe --file-path .\.test_tmp\real_compile_bridge\compile_smoke.cs --script-path PAL4-CompileSmoke --script-full-path PAL4-CompileSmoke[NewGame] --script-name NewGame --out .\.test_tmp\real_compile_bridge\compile_smoke_result_latest.json
```

Compile a minimal module through the real EXE:

```powershell
python .\tools\real_compile_verify.py --command compile-cs-module --game-exe I:\Games\PAL4_game\launch.exe --file-path .\.test_tmp\real_compile_bridge\compile_smoke.cs --module-name PAL4-CompileSmoke --script-name NewGame --out .\.test_tmp\real_compile_bridge\compile_module_smoke_result_latest.json
```

Run a batch verification over a source directory:

```powershell
python .\tools\real_compile_batch_verify.py --game-exe I:\Games\PAL4_game\launch.exe --source-dir .\.test_tmp\real_compile_batch\smoke_sources --script-name NewGame --out-dir .\.test_tmp\real_compile_batch\smoke_run
```

## Current Blockers

### Batch-scale verification

What is still missing is not the minimal module call itself, but the next layer up:

- directory-to-module naming policy for real PAL4 source sets
- large-scale batch execution over reconstructed outputs
- later, compiled-output comparison against original `.csb`

## Why This Matters

The previous automation in `pal4_geminicli` was still UI-driven. This bridge removes the need to click through menus just to prove we can:

- start the original executable
- inject controlled code
- read/write script-engine state
- initialize the real script system
- compile a real text script entry without touching the UI

## Tests

Current smoke coverage:

- `tests/smoke_real_compile_bridge_build.ps1`
- `tests/smoke_real_compile_bridge_probe.ps1`
- `tests/smoke_real_compile_bridge_compile_entry.ps1`
- `tests/smoke_real_compile_bridge_compile_module.ps1`
- `tests/smoke_real_compile_batch_verify.ps1`

## Next Step

The next implementation step is no longer “prove injection works”; that part is done.

The next real milestone is:

1. start feeding real reconstructed sources into the module batch verifier
2. refine module-name / function-name mapping where PAL4 source layout needs it
3. then compare compiled outputs or runtime registration state against expectations

If later module execution proves unstable on larger scripts, the fallback direction is still:

1. `scriptGetOrCreateScriptData`
2. `CSB_ScriptData_CompileAndExecute`

That route remains the preferred lower-level fallback for deeper module diagnostics.
