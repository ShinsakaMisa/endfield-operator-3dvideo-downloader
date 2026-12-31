@echo off
chcp 65001 >nul
setlocal

echo ============================================================
echo   《明日方舟：终末地》官网干员资源提取工具 - 一键打包脚本
echo ============================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到 python，请先激活正确的 Python 环境。
    pause
    exit /b 1
)

python -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo [提示] 未检测到 PyInstaller，正在自动安装...
    pip install pyinstaller
    if errorlevel 1 (
        echo [错误] PyInstaller 安装失败。
        pause
        exit /b 1
    )
)

echo [1/2] 正在执行 PyInstaller 打包（已内置 FFmpeg，无黑框模式）...
pyinstaller --clean --noconfirm endfield_downloader.spec
if errorlevel 1 (
    echo.
    echo [错误] 打包失败，请检查上方日志。
    pause
    exit /b 1
)

echo.
echo [2/2] 打包成功！产物路径：
echo   %CD%\dist\EndfieldOperatorDownloader.exe
echo.
pause
endlocal
