@echo off
rem Builds RiotAccountSwitcher.exe (a single file that runs without Python installed).
cd /d "%~dp0"

rem Prefer the real install: "python" on PATH may be the Microsoft Store stub.
set PY=python
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"

%PY% -m pip install -q -r requirements.txt pyinstaller pillow || goto :fail
%PY% make_icon.py || goto :fail
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name RiotAccountSwitcher --icon icon.ico --add-data "icon.ico;." ^
    --hidden-import win32timezone ^
    riot_switcher.py || goto :fail

copy /y dist\RiotAccountSwitcher.exe RiotAccountSwitcher.exe >nul
rmdir /s /q build dist 2>nul
del /q RiotAccountSwitcher.spec 2>nul
echo.
echo Built RiotAccountSwitcher.exe
exit /b 0

:fail
echo Build failed.
exit /b 1
