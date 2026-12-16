#Requires -Version 5.1
# 启动全屏 TUI（等价于 python -m omni tui）。
# 用法：.\omni-tui.ps1       .\omni-tui.ps1 --workspace D:\code\demo
$ErrorActionPreference = "Stop"

$All = @()
$All += $args
$All += "tui"
& (Join-Path $PSScriptRoot "omni.ps1") @All
exit $LASTEXITCODE