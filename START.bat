@echo off
chcp 65001 >nul
title HR Yordamchisi - Kadrlar Bo'limi Avtomatlashtirish Tizimi
color 0A

echo ================================================================
echo               HR YORDAMCHISI TIZIMI ISHGA TUSHMOQDA
echo               Kadrlar Bo'limi Avtomatlashtirish Tizimi
echo ================================================================
echo.

cd /d "%~dp0"

:: 1. Python virtual muhitini tekshirish
if not exist "venv\Scripts\python.exe" goto no_venv

echo [1/3] Virtual muhit aniqlandi...

:: 2. Ma'lumotlar bazasi migratsiyalarini tekshirish
echo [2/3] Baza migratsiyalari tekshirilmoqda...
"venv\Scripts\python.exe" manage.py migrate --noinput

:: 3. Brauzerda ochish (2 soniyadan so'ng)
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000/"

:: 4. Serverni ishga tushirish
echo [3/3] Veb-server ishga tushirildi!
echo.
echo ================================================================
echo   Sayt manzili:  http://127.0.0.1:8000/
echo   Login:         admin
echo   Parol:         admin12345Password!
echo.
echo   Serverni to'xtatish uchun: Ctrl+C tugmalarini bosing
echo ================================================================
echo.

"venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000

goto end

:no_venv
color 0C
echo [XATO] Virtual muhit papkasi topilmadi!
echo venv\Scripts\python.exe mavjud emas.
echo Iltimos, administratorga murojaat qiling.
pause

:end
pause
