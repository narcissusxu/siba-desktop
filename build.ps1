<#
.SYNOPSIS
    使用 sd310 环境将「丝芭热点播报」打包为单个免安装的 Windows 可执行文件。

.DESCRIPTION
    - 默认输出 dist\SibaNewsDesk.exe（x64 单文件、无控制台窗口）。
    - 所有运行依赖、Qt 平台插件与离线种子/头像均嵌入 exe，目标电脑无需安装 Python 或任何依赖。
    - 每次构建使用全新的工作目录，不运行 --clean；绝不删除已有的构建或产物。
    - 如果 dist 中已有同名 exe，会先把它改名归档到 dist\_archive 下，再生成新版本。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\build.ps1
#>
[CmdletBinding()]
param(
    [string]$PythonPath = 'D:\code\miniforge\pac\envs\sd310\python.exe',
    [string]$DistDir = 'dist',
    [string]$OutputName = 'SibaNewsDesk'
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    throw '无法定位项目目录（PSScriptRoot 为空）；请用 -File 方式运行 build.ps1。'
}
if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "未找到指定的 Python 环境：$PythonPath"
}
if (-not $PythonPath.StartsWith('D:\code\miniforge\pac\envs\sd310\', [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "按项目要求，只能使用 D:\code\miniforge\pac\envs\sd310 环境构建；收到：$PythonPath"
}

$Stamp = Get-Date -Format 'yyyyMMdd_HHmmss_fff'
$DistAbs = if ([System.IO.Path]::IsPathRooted($DistDir)) { $DistDir } else { Join-Path $ProjectRoot $DistDir }
$WorkRoot = Join-Path $ProjectRoot '_dev\build_runs'
$WorkAbs = Join-Path $WorkRoot "pyinstaller_$Stamp"
$LogAbs = Join-Path $WorkRoot "build_$Stamp.log"
foreach ($dir in @($DistAbs, $WorkRoot)) {
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
}
if (Test-Path -LiteralPath $WorkAbs) { throw "工作目录意外已存在：$WorkAbs" }

# 绝不删除旧产物：若已有同名 exe，先移动到 _archive 保留。
$Existing = Join-Path $DistAbs "$OutputName.exe"
if (Test-Path -LiteralPath $Existing) {
    $ArchiveDir = Join-Path $DistAbs "_archive\$Stamp"
    New-Item -ItemType Directory -Path $ArchiveDir -Force | Out-Null
    Move-Item -LiteralPath $Existing -Destination (Join-Path $ArchiveDir "$OutputName.exe")
    Write-Host "已归档旧版本到 $ArchiveDir"
}

$entry = Join-Path $ProjectRoot 'main.py'
$icon = Join-Path $ProjectRoot 'packaging\app.ico'
$version = Join-Path $ProjectRoot 'packaging\version_info.txt'
$assets = Join-Path $ProjectRoot 'assets'
foreach ($required in @($entry, $icon, $version, $assets)) {
    if (-not (Test-Path -LiteralPath $required)) { throw "缺少构建输入：$required" }
}

Write-Host "Python : $PythonPath"
Write-Host "Entry  : $entry"
Write-Host "Dist   : $DistAbs"
Write-Host "Work   : $WorkAbs"
Write-Host "Started: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"

$pyiArgs = @(
    '-m', 'PyInstaller',
    '--noconfirm',
    '--onefile',
    '--windowed',
    '--name', $OutputName,
    '--icon', $icon,
    '--version-file', $version,
    '--distpath', $DistAbs,
    '--workpath', $WorkAbs,
    '--specpath', $WorkAbs,
    '--paths', $ProjectRoot,
    '--add-data', "${assets};assets",
    '--hidden-import', 'PySide6.QtSvg',
    '--exclude-module', 'tkinter',
    '--exclude-module', '_tkinter',
    '--exclude-module', 'PIL',
    '--exclude-module', 'numpy',
    '--exclude-module', 'pandas',
    '--exclude-module', 'matplotlib',
    '--exclude-module', 'pytest',
    '--exclude-module', 'IPython',
    '--exclude-module', 'unittest',
    '--exclude-module', 'pydoc',
    '--exclude-module', 'doctest',
    $entry
)

Push-Location -LiteralPath $ProjectRoot
$SavedPath = $env:PATH
$EnvRoot = Split-Path -Parent $PythonPath
# conda 环境的 OpenSSL / SQLite / libffi / liblzma 等原生 DLL 位于 Library\bin。
# 直接调用 python.exe 时它们不在 PATH 中，PyInstaller 会漏打包；构建期间临时前置。
$env:PATH = "$EnvRoot\Library\bin;$EnvRoot\Library\usr\bin;$EnvRoot\Scripts;$EnvRoot;$SavedPath"
try {
    # Windows PowerShell 5 treats native stderr as a terminating error when
    # ErrorActionPreference is Stop. PyInstaller writes progress to stderr,
    # so temporarily let its redirected output reach the log and judge the
    # build by the real process exit code below.
    $NativeErrorPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $PythonPath -X utf8 @pyiArgs *> $LogAbs
    $code = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $NativeErrorPreference
    $env:PATH = $SavedPath
    Pop-Location
}
if ($code -ne 0) {
    Write-Host "构建失败（exit $code）。完整日志：$LogAbs"
    Get-Content -LiteralPath $LogAbs -Tail 30 -Encoding UTF8
    exit $code
}
if (-not (Test-Path -LiteralPath $Existing -PathType Leaf)) {
    Write-Host "构建脚本结束但未找到输出：$Existing；日志：$LogAbs"
    exit 1
}
$f = Get-Item -LiteralPath $Existing
Write-Host "构建成功：$($f.FullName)  ($([math]::Round($f.Length / 1MB, 2)) MB)  用时至 $(Get-Date -Format 'HH:mm:ss')"
Write-Host "构建日志：$LogAbs"
