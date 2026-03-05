# runtime_cpp

用于执行 PAL4 `.csb` 脚本并输出跟踪信息的最小化 C++ 运行时。

## 构建

```powershell
cmake -S runtime_cpp -B .test_tmp/cpp_build -DCMAKE_BUILD_TYPE=Release
cmake --build .test_tmp/cpp_build --config Release
```

## 使用方法

```powershell
.test_tmp/cpp_build/pal4_runtime.exe list-functions samples/script/script.csb
.test_tmp/cpp_build/pal4_runtime.exe run samples/script/script.csb --function-name NewGame --max-steps 3000 --trace .test_tmp/newgame_trace.json
.test_tmp/cpp_build/pal4_runtime.exe disasm samples/script/script.csb --function-name NewGame --max-instructions 300 --out .test_tmp/newgame_disasm.txt
.test_tmp/cpp_build/pal4_runtime.exe probe samples/script/script.csb
```