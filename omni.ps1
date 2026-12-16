#Requires -Version 5.1
# 通用入口：把参数原样传给 python -m omni。
# 用法：.\omni.ps1 config      .\omni.ps1 --workspace . run "列出目录"
$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$PyArgs = @()

if (-not (Test-Path -LiteralPath $Python)) {
    $Python = $null
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        $Python = $py.Source
        $PyArgs = @("-3")
    } else {
        $py = Get-Command python -ErrorAction SilentlyContinue
        if ($py) { $Python = $py.Source }
    }
}

if (-not $Python) {
    Write-Host "[omni] 找不到 Python：请先安装 Python 3.11+，或运行 .\omni-setup.ps1 创建虚拟环境。"
    exit 1
}

$env:PYTHONUTF8 = "1"
if ($env:PYTHONPATH) {
    $env:PYTHONPATH = "$Root;$env:PYTHONPATH"
} else {
    $env:PYTHONPATH = $Root
}

$All = @()
$All += $PyArgs
$All += @("-m", "omni")
$All += $args
& $Python @All
exit $LASTEXITCODE