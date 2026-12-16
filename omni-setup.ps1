#Requires -Version 5.1
# 首次使用或换机器：在仓库内创建 .venv 并安装（含 TUI 可选依赖）。
# 用法：.\omni-setup.ps1
$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$Venv = Join-Path $Root ".venv"
$VenvPy = Join-Path $Venv "Scripts\python.exe"

if (-not (Test-Path -LiteralPath $VenvPy)) {
    $Base = $null
    $BaseArgs = @()
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        $Base = $py.Source
        $BaseArgs = @("-3")
    } else {
        $py = Get-Command python -ErrorAction SilentlyContinue
        if ($py) { $Base = $py.Source }
    }
    if (-not $Base) {
        Write-Host "[omni] 找不到 Python：请先安装 Python 3.11+。"
        exit 1
    }
    Write-Host "[omni] 创建虚拟环境：$Venv"
    $All = @()
    $All += $BaseArgs
    $All += @("-m", "venv", $Venv)
    & $Base @All
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Push-Location $Root
& $VenvPy -m pip install -e ".[tui]"
$Code = $LASTEXITCODE
Pop-Location
if ($Code -eq 0) { Write-Host "[omni] 安装完成。试着运行 .\omni.ps1 config" }
exit $Code