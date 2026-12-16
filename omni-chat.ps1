#Requires -Version 5.1
# 启动交互式 CLI 会话（等价于 python -m omni chat）。
# 用法：.\omni-chat.ps1       .\omni-chat.ps1 --workspace D:\code\demo
$ErrorActionPreference = "Stop"

$All = @()
$All += $args
$All += "chat"
& (Join-Path $PSScriptRoot "omni.ps1") @All
exit $LASTEXITCODE