@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt pyinstaller || goto fail
py -m PyInstaller --noconfirm --clean --onefile --windowed --name page-capture --icon icon.ico --add-data "icon.ico;." page_capture_gui.py || goto fail
echo.
echo DONE: dist\page-capture.exe
explorer dist
pause
exit /b 0
:fail
echo.
echo FAILED. Please copy the message above.
pause
exit /b 1
