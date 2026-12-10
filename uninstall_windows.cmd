@echo off
rem Double-click to remove Grumpy Vet EXIF Inspector on Windows.
if not exist "%~dp0uninstall_grader.ps1" (
  echo Please unzip the download first: right-click the ZIP, choose Extract All,
  echo then double-click this file inside the unzipped folder.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall_grader.ps1"
if errorlevel 1 pause
