# runtime_cpp

Minimal C++ runtime to execute PAL4 `.csb` scripts with trace output.

## Build

```powershell
cmake -S runtime_cpp -B .test_tmp/cpp_build -DCMAKE_BUILD_TYPE=Release
cmake --build .test_tmp/cpp_build --config Release
```

## Usage

```powershell
.test_tmp/cpp_build/pal4_runtime.exe list-functions samples/script/script.csb
.test_tmp/cpp_build/pal4_runtime.exe run samples/script/script.csb --function-name NewGame --max-steps 3000 --trace .test_tmp/newgame_trace.json
.test_tmp/cpp_build/pal4_runtime.exe disasm samples/script/script.csb --function-name NewGame --max-instructions 300 --out .test_tmp/newgame_disasm.txt
.test_tmp/cpp_build/pal4_runtime.exe probe samples/script/script.csb
```

## Notes

- Current implementation focuses on getting `script.csb::NewGame` running with trace visibility.
- Unknown API calls are recorded in trace and do not crash the runtime.
- Implemented API whitelist includes `-19`, `-297`, `-237`, `-238`.
