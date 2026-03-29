# PAL4 Real Compile Bridge

This directory contains the minimal native x86 bridge used to probe the original `launch.exe` process.

Components:

- `pal4_real_compile_bridge.cpp`
  - injected DLL that runs inside the game process
- `pal4_real_compile_host.cpp`
  - x86 launcher/injector that starts `launch.exe` suspended, injects the DLL, resumes the process, and waits for a response file

The first supported command is `probe`, which is enough to prove that we can:

- inject into the real game executable
- resolve internal PAL4 function/global addresses from the real module base
- call selected internal script functions

Future work should extend the request protocol with real `compile_module` and `execute_function` commands.
