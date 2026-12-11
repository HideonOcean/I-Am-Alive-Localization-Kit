@echo off
rem Build the ASI plugin (x86).
rem Requirements:
rem   - Visual Studio with the x86 toolchain (vcvars32.bat)
rem   - MinHook sources in <repo>\..\tool\asi_hook\minhook  (override with MHDIR)
rem Set VSDIR to your VS install only if vswhere cannot find it.

set MHDIR=%~dp0..\..\..\tool\asi_hook\minhook
if not exist "%MHDIR%" set MHDIR=%ASI_MINHOOK_DIR%
if not exist "%MHDIR%" (
  echo [ERROR] MinHook not found. Set ASI_MINHOOK_DIR to its root.
  exit /b 1
)

if defined VSDIR (
  call "%VSDIR%\VC\Auxiliary\Build\vcvars32.bat" >nul 2>&1
) else (
  for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set VSDIR=%%i
  if defined VSDIR call "%VSDIR%\VC\Auxiliary\Build\vcvars32.bat" >nul 2>&1
)

where cl >nul 2>&1
if errorlevel 1 (
  echo [ERROR] cl.exe not found. Install the Visual Studio C++ toolchain.
  exit /b 1
)

cd /d "%~dp0"
cl /nologo /LD /O2 /W3 /MT IAA_Hide0n0cean_CHS.c user32.lib "%MHDIR%\src\buffer.c" "%MHDIR%\src\hook.c" "%MHDIR%\src\trampoline.c" "%MHDIR%\src\hde\hde32.c" /I"%MHDIR%\include" /I"%MHDIR%\src\hde" /Fe:IAA_Hide0n0cean_CHS.asi /link /MACHINE:X86
echo EXITCODE=%ERRORLEVEL%
