@echo off
REM Unified AI Project Windows 设置脚本

echo Unified AI Project 设置脚本
echo ================================

REM 检查是否在项目根目录
if not exist "apps\backend" (
    echo 错误: 请在项目根目录运行此脚本
    pause
    exit /b 1
)

REM 检查Python
echo 检查Python环境...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo 错误: 未找到Python。请先安装Python 3.10或更高版本。
    pause
    exit /b 1
)

REM 自动建立/修复环境：.venv + pip + Python extras + Node/pnpm + Playwright + HF + ngspice(best effort)
REM 可选 profile：--profile base|standard|dev|full|custom；可选 extras：--extras ...；可选跳过：--no-node/--no-os/--no-playwright/...
echo 运行自动化设置...
python scripts\bootstrap.py --profile full %*
if %errorlevel% neq 0 (
    echo 错误: 自动化设置失败
    pause
    exit /b 1
)

REM 初始化配置（不覆盖已有用户配置）
if exist "scripts\utils\init_config.py" (
    .venv\Scripts\python scripts\utils\init_config.py
    if %errorlevel% neq 0 (
        echo 错误: 自动化设置失败
        pause
        exit /b 1
    )
)

echo.
echo 设置脚本执行完成!
echo.
echo 请按以下步骤继续:
echo 1. 检查并修改 apps\backend\.env 文件中的配置
echo 2. 启动开发服务器: pnpm dev
echo 3. 查看详细配置指南: PROJECT_CONFIGURATION_AND_SETUP_GUIDE.md
echo.
pause
