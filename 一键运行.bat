@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [错误] 未检测到 Python 3，请先安装 Python 3.8+ 并勾选 Add to PATH。
    pause
    exit /b 1
)
python -m session_bridge
pause
