@echo off
rem Account Radar launcher (Windows). Double-click to start the app and open it in your browser.
rem The app runs on this computer only (127.0.0.1) and reads the synced "Account Radar" Drive folder.
cd /d "%~dp0..\.."

where python >nul 2>nul
if errorlevel 1 (
  echo Python 3 is not installed. Ask the Radar team to finish your setup.
  pause & exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo First start: installing Account Radar, about a minute...
  python -m venv .venv && .venv\Scripts\pip install -q -r requirements.txt
  if errorlevel 1 ( echo Setup failed. Ask the Radar team. & pause & exit /b 1 )
)
if "%RADAR_HOME%"=="" if exist "%USERPROFILE%\.account_radar\home" set /p RADAR_HOME=<"%USERPROFILE%\.account_radar\home"
if not "%RADAR_HOME%"=="" if not exist "%RADAR_HOME%\out" (
  echo Cannot find the Account Radar folder at: %RADAR_HOME%
  echo Check that Google Drive for desktop is running and syncing it.
  pause & exit /b 1
)
".venv\Scripts\python.exe" -m radar.web %*
