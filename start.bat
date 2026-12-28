@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY="
if exist "..\gamejack-protocol\.venv\Scripts\python.exe" (
    set "PY=..\gamejack-protocol\.venv\Scripts\python.exe"
) else if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo [错误] 未检测到 Python，请先安装 Python 3.10+ 或直接下载免安装 WordGame-AI.exe 发行版。
        pause
        exit /b 1
    )
    echo [首次运行] 正在创建本地虚拟环境并安装 websockets 依赖...
    python -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败。
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络连接。
        pause
        exit /b 1
    )
    set "PY=.venv\Scripts\python.exe"
)

"%PY%" "wordgame_spectator_web.py" --sample --port 8782 --auto-install --open-browser
pause
