@echo off
rem Renders one picture with Cycles and with Tambora and shows how long each takes. Drop a .blend file onto this file to use that one instead of the built-in room.
setlocal
set "HERE=%~dp0"
set "OUT=%HERE%speed-test-results"
set "TAMBORA_COMPILED_MATERIALS=wait"
echo Rendering the same picture with Cycles and with Tambora. The first renders prepare shaders and can take several minutes.
echo Please do not use the graphics card for anything else meanwhile.
if "%~1"=="" (
  "%HERE%blender.exe" --background --python-exit-code 1 --python "%HERE%tambora-speed-test.py" -- "%OUT%"
) else (
  "%HERE%blender.exe" --background "%~1" --python-exit-code 1 --python "%HERE%tambora-speed-test.py" -- "%OUT%"
)
if exist "%OUT%\results.txt" start "" notepad.exe "%OUT%\results.txt"
pause
