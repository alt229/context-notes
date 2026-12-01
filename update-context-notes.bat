@echo off
rem update-context-notes.bat - one double-click to bring any copy of Context Notes up to date, from wherever this
rem file is. It finds the context-notes folder, downloads the latest version, puts the "Context Notes" and "Update
rem Context Notes" shortcuts on the desktop, sets the app up with Python 3.14 if it needs it, and starts it.
rem It's the file to send someone whose copy can't update itself: an old copy without the shortcuts, or one from
rem before the project's history was replaced (there, "Update Context Notes" stops with "Not possible to
rem fast-forward"). For everyday updates use the "Update Context Notes" shortcut (update.bat).
rem Put it in the context-notes folder (the one with app.py) and double-click it. It also works from anywhere when
rem that folder is in your user folder, Documents, Desktop or Downloads. It runs from a copy in your temporary
rem folder, because the update may replace this file. Created 2026-10-30, made general 2026-12-01.
setlocal
if "%~1"=="--from-copy" goto :update
copy /y "%~f0" "%TEMP%\context-notes-catch-up.bat" >nul
"%TEMP%\context-notes-catch-up.bat" --from-copy "%~dp0"
exit /b

:update
cd /d "%~2"
if exist "app.py" goto :found
for %%d in ("%USERPROFILE%\context-notes" "%USERPROFILE%\Documents\context-notes" "%USERPROFILE%\Desktop\context-notes" "%USERPROFILE%\Downloads\context-notes") do if exist "%%~d\app.py" cd /d "%%~d"
if exist "app.py" goto :found
echo Couldn't find Context Notes. Move this file into your context-notes folder (the one with app.py in it)
echo and double-click it again.
goto :fail

:found
echo Updating Context Notes in %CD%
echo.
where git >nul 2>&1
if errorlevel 1 echo Git isn't installed, so it can't update. Install it with: winget install Git.Git
if errorlevel 1 goto :fail
rem A copy of this file that came by message, not by git, would stop the update from adding the project's own copy.
if not exist "update-context-notes.bat" goto :pull
git ls-files --error-unmatch update-context-notes.bat >nul 2>&1
if errorlevel 1 del "update-context-notes.bat"

:pull
git pull --ff-only
if not errorlevel 1 goto :updated
rem The usual update failed. One cause this file can fix: the project's history was replaced, so this copy and the
rem new version have no commit in common. Then, and only when no file of the app was edited here, switch this copy
rem to the new version. Your settings, films, notes and .venv aren't part of the app's files and aren't touched.
git fetch origin
if errorlevel 1 goto :pull_failed
git merge-base HEAD origin/master >nul 2>&1
if not errorlevel 1 goto :pull_failed
git diff --quiet HEAD
if errorlevel 1 goto :edited
echo.
echo This copy is from before the project was re-published. Switching it to the new version...
git reset --hard origin/master
if errorlevel 1 goto :pull_failed

:updated
echo.
call make-shortcut.bat --no-pause
echo.
echo Starting Context Notes. The first time, it gets itself ready, which takes a few minutes:
echo leave this window open, and if it asks to install Python 3.14, press Y.
echo.
call context-notes.bat
exit /b 0

:edited
echo.
echo A file of the app was edited in this folder, so it wasn't replaced. The files are listed here:
git status --short --untracked-files=no
echo Undo those edits, or install again into a new folder.
goto :fail

:pull_failed
echo.
echo The update didn't download. The lines above say why. Send a photo of this window to whoever gave you the app,
echo or open an issue at github.com/alt229/context-notes/issues

:fail
echo.
echo Press any key to close this window.
pause >nul
exit /b 1
