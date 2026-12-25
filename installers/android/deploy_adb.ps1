<#
.SYNOPSIS
    Installe (ou met à jour sans perdre les réglages/clés) Tuxthographe Android sur un téléphone branché en USB (ADB).
#>
[CmdletBinding()]
param(
    [switch]$Rebuild,
    [switch]$BumpVersion,
    [switch]$SkipTests,
    # Par USB (adb), Play Protect ne bloque pas : on installe l'édition avec bulle par défaut.
    [ValidateSet("standard", "bulle")]
    [string]$Edition = "bulle"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$OutName = if ($Edition -eq "bulle") { "Tuxthographe-android-bulle-debug.apk" } else { "Tuxthographe-android-debug.apk" }
$OutApk = Join-Path $RepoRoot "android\dist\$OutName"

if ($Rebuild -or -not (Test-Path $OutApk)) {
    $BuildArgs = @{ Edition = $Edition }
    if ($BumpVersion) { $BuildArgs["BumpVersion"] = $true }
    if ($SkipTests) { $BuildArgs["SkipTests"] = $true }
    & (Join-Path $PSScriptRoot "build_android.ps1") @BuildArgs
}

$Adb = Get-Command adb -ErrorAction SilentlyContinue
if (-not $Adb) {
    throw "adb introuvable dans le PATH. Installe Android Platform Tools (winget install Google.PlatformTools)."
}

Write-Host "Recherche d'un appareil Android..." -ForegroundColor Yellow
$DevicesOutput = & $Adb.Source devices
Write-Host ($DevicesOutput -join "`n")

$Connected = $DevicesOutput | Where-Object { $_ -match "\tdevice$" }
if (-not $Connected) {
    throw "Aucun téléphone autorisé détecté. Active le débogage USB, branche le câble et accepte la fenêtre sur le téléphone."
}

Write-Host "Installation/mise à jour (adb install -r)..." -ForegroundColor Cyan
& $Adb.Source install -r $OutApk
if ($LASTEXITCODE -ne 0) {
    throw "Échec de adb install ($LASTEXITCODE)."
}

Write-Host "Lancement de Tuxthographe..." -ForegroundColor Cyan
& $Adb.Source shell am start -n "fr.tuxthographe.android/.ui.MainActivity" | Out-Null
Write-Host "✅ Tuxthographe Android installé et lancé ! (tes clés et réglages sont conservés)" -ForegroundColor Green
