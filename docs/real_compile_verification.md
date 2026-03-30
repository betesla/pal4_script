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

Supporting comparison tooling:

- `real_compile_batch_verify.py`
- `real_compile_compare.py`
- `real_compile_session.py`
- `real_compile_function_bisect.py`

Current status:

- `probe`: stable and verified
- `compile_cs_entry`: verified on a minimal real source file
- `compile_cs_module`: verified on a minimal real source file
- `real_compile_batch_verify.py`: new batch wrapper around the real module compile path
- batch verification now reuses a single injected `launch.exe` session instead of reopening the process for every file
- host and injected bridge now both set a quiet Windows error mode for batch runs, to reduce blocking crash dialogs such as `abnormal program termination`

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
2. starts one persistent injected `launch.exe` session
3. walks a source directory
4. sends repeated `compile_cs_module` requests into that same live process
5. relies on in-process `cleanup_scripts` between attempts instead of relaunching the game each time
6. writes per-file JSON results
7. emits:
   - `summary.json`
   - `SUMMARY.md`

It also supports chunked execution for long-running batches:

- `--offset N`: skip the first `N` sorted source files
- `--limit K`: only run the next `K` files

That means a large verification pass can safely be split into slices such as:

- files `1..5`: `--offset 0 --limit 5`
- files `6..10`: `--offset 5 --limit 5`
- files `11..15`: `--offset 10 --limit 5`

The session layer lives in:

- `tools/real_compile_session.py`

Representative smoke evidence now shows the same `pid` being reused across multiple module compiles in one batch run.
The host and bridge also suppress common Windows fault UI during batch execution, so module crashes are more likely to surface as JSON failures instead of modal desktop popups.

When a module attempt leaves the engine in a poisoned state, the batch wrapper now also restarts the persistent session before the next file.
Current restart triggers include:

- non-zero `add_source_seh / execute_module_seh / direct_compile_seh`
- negative `function_count_module_name`
- failed compile with `script_data_processed_flag_after == 0`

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

Current observed one-shot results were useful for bringing up the toolchain, but they are no longer the final truth for larger scripts.
The verifier now supports repeated sampling per file via `--attempt-count`, because the real module path can be non-deterministic across launches.

The newest comparison pass now uses:

- candidate: `.test_tmp\real_compile_batch\structured_samples`
- baseline: `I:\Games\PAL4_game\gamedata\editData\script`
- tool: `tools\real_compile_compare.py`
- samples: `--attempt-count 5`

Latest comparison result:

- `script`: matched pass, but the live baseline is unstable (`4 / 5` success)
- `Music`: stable improvement
- `Q01`: matched pass

Representative output:

- `.test_tmp\real_compile_compare\structured_vs_live_attempt5\summary.json`
- `.test_tmp\real_compile_compare\structured_vs_live_attempt5\SUMMARY.md`

Current repeated-sample summary:

- candidate structured samples:
  - `script`: `5 / 5` success, stable
  - `Q01`: `5 / 5` success, stable
  - `Music`: `5 / 5` success, stable
- baseline live scripts:
  - `script`: `4 / 5` success, unstable
  - `Q01`: `5 / 5` success, stable
  - `Music`: `0 / 5` success, stable fail

The first full repeated-sample batch over all `37` current structured outputs has now also been run:

- source set: `.test_tmp\real_compile_batch\structured_all_attempt2_sources`
- result: `.test_tmp\real_compile_batch\structured_all_attempt2_run\summary.json`
- sampling: `--attempt-count 2`

Current full-batch outcome:

- total: `37`
- compile_success: `10`
- compile_failed: `27`
- compile_unstable: `19`

Current stable passes:

- `M12`
- `M15`
- `M16`
- `Music`
- `Q05`
- `Q08`
- `script`
- `worldMap`

Current unstable passes:

- `M18`
- `Q12`

Current stable fails:

- `M09`
- `M13`
- `M19`
- `M20`
- `Q02`
- `Q03`
- `Q04`
- `Q09`
- `Q10`
- `Q14`

This means the real compile mainline has moved beyond “tooling bring-up”:

- some reconstructed modules are already stably accepted by the original compiler
- many larger modules still fail for real
- and a large middle band now needs to be treated as unstable rather than simply pass/fail

So the current repeated-sample conclusion is different from the earlier one-shot diagnosis:

- `Q01` is not presently a stable candidate-side regression
- `Music` remains a stable candidate-side improvement
- the live baseline itself can wobble on `script.cs`

The next narrowing pass is now also complete:

- a staged `diagnose_cs_module` run that explicitly does:
  - `ResetAndCleanupAll`
  - `BuildAndProcess`
  - `FinalizePreprocessing`
  - `ResetAndCleanup`
- shows that:
  - live `Q01.cs` passes this staged flow
  - structured `Q01.cs` fails specifically at `BuildAndProcess`

Representative outputs:

- `.test_tmp\real_compile_bridge\q01_live_diagnose_current.json`
- `.test_tmp\real_compile_bridge\q01_structured_diagnose_current.json`

The older function-level bisection on structured `Q01` was useful as a first probe, but it should now be treated as provisional only:

- first-half real bodies + second-half stubs: pass
- second-half real bodies + first-half stubs: pass
- mixed bisect once narrowed the failing region to:
  - `func2005`
  - `func2006`
  - `func2007`
  - `func2008`

Representative outputs:

- `.test_tmp\real_compile_bisect\Q01_q31_result.json`
- `.test_tmp\real_compile_bisect\Q01_q32_result.json`
- `.test_tmp\real_compile_bisect\Q01_func2005_result.json`
- `.test_tmp\real_compile_bisect\Q01_func2006_result.json`
- `.test_tmp\real_compile_bisect\Q01_func2007_result.json`
- `.test_tmp\real_compile_bisect\Q01_func2008_result.json`

However, later repeated runs on identical-byte `Q01` variants showed pass/fail flips across launches.
That means the one-shot `func2005..func2008` narrowing is not yet reliable enough to treat as a final regression root cause.

Quick eliminations already checked:

- UTF-8 BOM noise was fixed in compare smoke inputs and is not the current Q01 issue
- line-end comments are not the immediate trigger
- simplifying the obvious rich-text `giTalk(...)` string in `func2006` did not remove the crash

An extra narrowing result is now confirmed:

- even when the bridge bypasses `scriptExecuteModule(...)` and falls back to:
  - `scriptGetOrCreateScriptData(...)`
  - `CSB_ScriptData_CompileAndExecute(...)`
- the structured `Q01` sample still hits `0xC0000005`

That lower-level staged diagnostic remains valuable as a source of engine evidence, but it should now be interpreted alongside repeated-sample batch results instead of overriding them.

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

Run a large batch in five-file chunks:

```powershell
python .\tools\real_compile_batch_verify.py --skip-build --attempt-count 2 --game-exe I:\Games\PAL4_game\launch.exe --source-dir .\.test_tmp\real_compile_batch\structured_all_attempt2_sources --offset 0 --limit 5 --out-dir .\.test_tmp\real_compile_batch\structured_all_attempt2_chunk01
python .\tools\real_compile_batch_verify.py --skip-build --attempt-count 2 --game-exe I:\Games\PAL4_game\launch.exe --source-dir .\.test_tmp\real_compile_batch\structured_all_attempt2_sources --offset 5 --limit 5 --out-dir .\.test_tmp\real_compile_batch\structured_all_attempt2_chunk02
```

The current full `37`-file source set has now also been replayed this way as eight chunked runs:

- `.test_tmp\real_compile_batch\structured_all_attempt2_chunk01`
- `.test_tmp\real_compile_batch\structured_all_attempt2_chunk02`
- `.test_tmp\real_compile_batch\structured_all_attempt2_chunk03`
- `.test_tmp\real_compile_batch\structured_all_attempt2_chunk04`
- `.test_tmp\real_compile_batch\structured_all_attempt2_chunk05`
- `.test_tmp\real_compile_batch\structured_all_attempt2_chunk06`
- `.test_tmp\real_compile_batch\structured_all_attempt2_chunk07`
- `.test_tmp\real_compile_batch\structured_all_attempt2_chunk08`

One important follow-up from chunked replay:

- the original `chunk05` run (`Music / Q01 / Q02 / Q03 / Q04`) failed as a whole
- after adding restart-on-failure, a partial rerun recovered:
  - `Music`: pass
  - `Q01`: pass
  - `Q02 / Q03 / Q04`: still fail even in fresh sessions

So that block is now split into:

- contamination-sensitive: `Music`, `Q01`
- genuine remaining failures: `Q02`, `Q03`, `Q04`

### Function-Level Bisect

The repo now also contains a function-level bisect helper:

- `tools/real_compile_function_bisect.py`

It:

1. parses top-level C-style PAL4 script functions
2. preserves existing generated stubs
3. splits only the currently-real functions into two halves
4. emits two variant `.cs` files with the other half stubbed out
5. can immediately feed those variants back into `real_compile_batch_verify.py`

This is now the mainline tool for shrinking large real-compile failures such as `Q02`.

### Current `Q02` Findings

The current structured `Q02` candidate has now been bisected several rounds deep.

Current high-confidence findings:

- the first half of the module passes
- the failing region starts in the later function group beginning around `func4002`
- `func4002..func4009`: pass
- `func4010..func4017`: pass
- `func4018 / func4020 / func4021 / func4022`: the four-function group fails together, but the two halves `func4018+func4020` and `func4021+func4022` each pass on their own, so this cluster currently looks interaction-sensitive rather than single-function-bad
- `func5001 / func5002`: pass
- `func5003 / Buiness_Q02_5001 / Buiness_Q02_5003`: this cluster was narrowed further

Inside `func5003`:

- keeping only the trade callback path passes
- keeping only the no-callback trade path passes
- a simplified pack-check / reward path still fails
- `func5003` alone remains a primary suspect
- `Buiness_Q02_5001 / Buiness_Q02_5003` together pass when `func5003` is stubbed

So the strongest current `Q02` lead is:

- `func5003` itself, especially the `giCheckPackProperty(...)` / reward-branch shape

Compare a candidate source set against a baseline source set:

```powershell
python .\tools\real_compile_compare.py --skip-build --attempt-count 5 --game-exe I:\Games\PAL4_game\launch.exe --candidate-dir .\.test_tmp\real_compile_batch\structured_samples --baseline-dir I:\Games\PAL4_game\gamedata\editData\script --out-dir .\.test_tmp\real_compile_compare\structured_vs_live_attempt5
```

## Current Blockers

### Batch-scale verification

What is still missing is not the minimal module call itself, but the next layer up:

- directory-to-module naming policy for real PAL4 source sets
- large-scale batch execution over reconstructed outputs
- later, compiled-output comparison against original `.csb`
- clear interpretation rules for unstable files, now that repeated sampling has shown the live baseline itself can wobble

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
- `tests/smoke_real_compile_compare.ps1`

## Next Step

The next implementation step is no longer “prove injection works”; that part is done.

The next real milestone is:

1. keep using `real_compile_compare.py --attempt-count N` to separate stable regressions from unstable harness behavior
2. expand repeated-sample compare beyond `script / Music / Q01`
3. only reopen `Q01` source-shape minimization after repeated-sample runs reproduce a stable failure again
4. then refine module-name / function-name mapping and compare compiled outputs or runtime registration state against expectations

If later module execution proves unstable on larger scripts, the fallback direction is still:

1. `scriptGetOrCreateScriptData`
2. `CSB_ScriptData_CompileAndExecute`

That route remains the preferred lower-level fallback for deeper module diagnostics.
