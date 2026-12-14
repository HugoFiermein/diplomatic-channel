@echo off
rem Builds early_harness.exe and version.dll (counter-only stage 1) into build\. Installs nothing.
setlocal
if not defined DC_VCVARS for /f "usebackq delims=" %%i in (`python "%~dp0..\local_env.py" vcvars`) do set "DC_VCVARS=%%i"
call "%DC_VCVARS%" >nul || exit /b 1
cd /d "%~dp0"
if not exist build mkdir build
cl /nologo /utf-8 /O2 /MT /EHa /std:c++17 /W4 /WX early_harness.cpp /Fo:build\ /Fe:build\early_harness.exe || exit /b 1
build\early_harness.exe || exit /b 1
cl /nologo /utf-8 /O2 /MT /LD /EHa /std:c++17 /W4 /WX dc_early.cpp /Fo:build\ /Fe:build\version.dll || exit /b 1
echo build: OK
