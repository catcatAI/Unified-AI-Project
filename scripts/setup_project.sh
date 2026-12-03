#!/bin/bash
set -e

# Unified AI Project Linux/Mac 设置脚本

echo "Unified AI Project 设置脚本"
echo "================================"

# 检查是否在项目根目录
if [ ! -d "apps/backend" ]; then
    echo "错误: 请在项目根目录运行此脚本"
    exit 1
fi

# 检查Python
echo "检查Python环境..."
if ! command -v python3 &> /dev/null; then
    echo "错误: 未找到Python。请先安装Python 3.10或更高版本。"
    exit 1
fi

# 自动建立/修复环境：.venv + pip + Python extras + Node/pnpm + Playwright + HF + ngspice(best effort)
# 可选 profile：--profile base|standard|dev|full|custom；可选 extras：--extras ...；可选跳过：--no-node/--no-os/--no-playwright/...
echo "运行自动化设置..."
python3 scripts/bootstrap.py --profile full "$@"

# 初始化配置（不覆盖已有用户配置）
if [ -f scripts/utils/init_config.py ]; then
    .venv/bin/python scripts/utils/init_config.py || { echo "错误: 自动化设置失败"; exit 1; }
fi

echo ""
echo "设置脚本执行完成!"
echo ""
echo "请按以下步骤继续:"
echo "1. 检查并修改 apps/backend/.env 文件中的配置"
echo "2. 启动开发服务器: pnpm dev"
echo "3. 查看详细配置指南: PROJECT_CONFIGURATION_AND_SETUP_GUIDE.md"
