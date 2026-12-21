@echo off
rem Builds the Rust engine. Jarvis works without it too, in Python.
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.cargo\bin;%PATH%"
where cargo >nul 2>&1 || (echo Rust is not installed. Get it free from https://rustup.rs & exit /b 1)
cargo build --release || exit /b 1
if not exist ..\bin mkdir ..\bin
copy /y target\release\jarvis_engine.dll ..\bin\ >nul || (echo Close Jarvis first, then run this again. & exit /b 1)
echo Done: bin\jarvis_engine.dll
