@echo off
setlocal

cd /d "%~dp0"
title PokerMaster Cockpit

REM Cockpit natif (Rust / egui) — supervision en lecture seule du runtime.
REM Il lit /runtime-snapshot sur 127.0.0.1:8005 ; le runtime doit tourner.

set "BIN=cockpit\target\release\poker-cockpit.exe"

if exist "%BIN%" goto :run

echo Construction du cockpit (premiere fois uniquement)...
cargo build --release --manifest-path cockpit\Cargo.toml
if errorlevel 1 goto :error

:run
start "" "%BIN%"
exit /b 0

:error
echo.
echo Echec de construction du cockpit.
pause
exit /b 1
