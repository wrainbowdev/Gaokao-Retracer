param([string]$Output = "dist", [switch]$Console)
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$taskPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $taskPython)) { throw "请先按 README 创建项目环境。" }
$env:DISTILLR_BUILD_CONSOLE = if ($Console) { "1" } else { "0" }
& $taskPython -m PyInstaller --noconfirm --distpath $Output --workpath .codex-work/pyinstaller Distillr.spec
if ($LASTEXITCODE -ne 0) { throw "Windows 打包失败。" }
Copy-Item -LiteralPath "README.md" -Destination (Join-Path $Output "Gaokao-Retracer\使用说明.md")
Copy-Item -LiteralPath "skills\study-experience" -Destination (Join-Path $Output "Gaokao-Retracer\study-experience") -Recurse -Force
Write-Output "已生成 $Output\Gaokao-Retracer\Gaokao-Retracer.exe；整个 Gaokao-Retracer 文件夹一起分发。"
