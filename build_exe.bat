@echo off
setlocal
pushd "%~dp0"
where pythonw >nul 2>nul && (start "" pythonw.exe "%~dp0build_gui.py" & exit /b 0)
where pyw >nul 2>nul && (start "" pyw.exe "%~dp0build_gui.py" & exit /b 0)
where python >nul 2>nul && (start "" python.exe "%~dp0build_gui.py" & exit /b 0)
where py >nul 2>nul && (start "" py.exe "%~dp0build_gui.py" & exit /b 0)
mshta "javascript:var sh=new ActiveXObject('WScript.Shell');sh.Popup('Python 3.10+ not found. Please install Python and check Add Python to PATH.',0,'Kacha Deploy',16);close()"
popd
endlocal
