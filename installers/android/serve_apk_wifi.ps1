<#
.SYNOPSIS
    Partage l'APK Tuxthographe Android en Wi-Fi local pour l'installer ou le mettre à jour sans câble USB.
#>
[CmdletBinding()]
param(
    [int]$Port = 8765,
    [switch]$Rebuild,
    [switch]$BumpVersion,
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$DistDir = Join-Path $RepoRoot "android\dist"
$OutApk = Join-Path $DistDir "Tuxthographe-android-debug.apk"

if ($Rebuild -or -not (Test-Path $OutApk)) {
    $BuildArgs = @{}
    if ($BumpVersion) { $BuildArgs["BumpVersion"] = $true }
    if ($SkipTests) { $BuildArgs["SkipTests"] = $true }
    & (Join-Path $PSScriptRoot "build_android.ps1") @BuildArgs
}

$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PyCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PyCmd) {
        throw "Python 3 introuvable. Installe Python ou crée le .venv."
    }
    $PythonExe = $PyCmd.Source
}

$ServerScript = Join-Path $PSScriptRoot "_apk_server.py"
& $PythonExe $ServerScript --dist-dir $DistDir --port $Port
