<#
.SYNOPSIS
    Compile et teste Tuxthographe Android, puis génère android/dist/Tuxthographe-android-debug.apk
    et android/dist/manifest.json (utilisé pour la mise à jour rapide en Wi-Fi).
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$BumpVersion,
    [switch]$Release,
    # standard = installable en Wi-Fi (sans accessibilité) ; bulle = avec bulle flottante (USB uniquement)
    [ValidateSet("standard", "bulle")]
    [string]$Edition = "standard"
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$AndroidDir = Join-Path $RepoRoot "android"
$DistDir = Join-Path $AndroidDir "dist"
$VersionFile = Join-Path $AndroidDir "version.properties"

$BaseDir = Join-Path $env:LOCALAPPDATA "Android"
$JdkDir = Join-Path $BaseDir "jdk-21"
$SdkDir = Join-Path $BaseDir "Sdk"
if (-not (Test-Path (Join-Path $JdkDir "bin\java.exe")) -or -not (Test-Path (Join-Path $SdkDir "platforms\android-35\android.jar"))) {
    Write-Host "Chaîne Android absente — lancement de setup_android_toolchain.ps1..." -ForegroundColor Yellow
    & (Join-Path $PSScriptRoot "setup_android_toolchain.ps1")
}

# Lit (et incrémente optionnellement) version.properties
$Props = @{}
foreach ($line in Get-Content $VersionFile -Encoding UTF8) {
    if ($line -match "^\s*([^#=]+?)\s*=\s*(.*?)\s*$") {
        $Props[$matches[1]] = $matches[2]
    }
}
$VersionCode = [int]($Props["VERSION_CODE"])
$VersionName = [string]($Props["VERSION_NAME"])
if ($BumpVersion) {
    $VersionCode += 1
    $NewContent = "VERSION_CODE=$VersionCode`nVERSION_NAME=$VersionName`n"
    [System.IO.File]::WriteAllText($VersionFile, $NewContent, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "VERSION_CODE incrémenté -> $VersionCode ($VersionName)" -ForegroundColor Cyan
}

# S'assure que local.properties pointe vers le SDK portable
$EscSdk = $SdkDir -replace "\\", "\\"
[System.IO.File]::WriteAllText((Join-Path $AndroidDir "local.properties"), "sdk.dir=$EscSdk`n", (New-Object System.Text.UTF8Encoding($false)))

$env:JAVA_HOME = $JdkDir
$env:ANDROID_HOME = $SdkDir
$env:ANDROID_SDK_ROOT = $SdkDir
$env:Path = "$JdkDir\bin;$env:Path"

$EditionCap = $Edition.Substring(0, 1).ToUpperInvariant() + $Edition.Substring(1)
$Tasks = @()
if (-not $SkipTests) {
    $Tasks += if ($Release) { "test${EditionCap}DebugUnitTest" } else { "testStandardDebugUnitTest" }
}
$BuildVariant = if ($Release) { "Release" } else { "Debug" }
$BuildTypeDir = if ($Release) { "release" } else { "debug" }
$Tasks += "assemble${EditionCap}${BuildVariant}"

Write-Host "=== Build Tuxthographe Android v$VersionName (#$VersionCode) — édition $Edition ($BuildTypeDir) ===" -ForegroundColor Yellow
Push-Location $AndroidDir
try {
    & ".\gradlew.bat" @Tasks --no-daemon
    if ($LASTEXITCODE -ne 0) {
        throw "Échec de Gradle ($LASTEXITCODE)."
    }
} finally {
    Pop-Location
}

$BuiltApk = Join-Path $AndroidDir "app\build\outputs\apk\$Edition\$BuildTypeDir\app-$Edition-$BuildTypeDir.apk"
if (-not (Test-Path $BuiltApk)) {
    throw "APK introuvable : $BuiltApk"
}

New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
if ($Release) {
    $OutName = if ($Edition -eq "bulle") { "Tuxthographe-$VersionName-bulle.apk" } else { "Tuxthographe-$VersionName-standard.apk" }
} else {
    $OutName = if ($Edition -eq "bulle") { "Tuxthographe-android-bulle-debug.apk" } else { "Tuxthographe-android-debug.apk" }
}
$OutApk = Join-Path $DistDir $OutName
Copy-Item -Force -Path $BuiltApk -Destination $OutApk

$Hash = (Get-FileHash -Path $OutApk -Algorithm SHA256).Hash.ToLowerInvariant()
$SizeBytes = (Get-Item $OutApk).Length
$BuiltAt = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")

if ($Release) {
    $ShaFile = Join-Path $DistDir "SHA256SUMS.txt"
    $Existing = @()
    if (Test-Path $ShaFile) {
        $Existing = @(Get-Content $ShaFile -Encoding UTF8 | Where-Object { $_ -and ($_ -notmatch [regex]::Escape($OutName)) })
    }
    $Existing += "$Hash  $OutName"
    [System.IO.File]::WriteAllText($ShaFile, (($Existing | Sort-Object) -join "`n") + "`n", (New-Object System.Text.UTF8Encoding($false)))
    Write-Host ""
    Write-Host "OK APK Release prêt : $OutApk ($([Math]::Round($SizeBytes / 1MB, 2)) Mo)" -ForegroundColor Green
    Write-Host "   SHA-256 : $Hash"
    return
}

if ($Edition -eq "bulle") {
    Write-Host ""
    Write-Host "✅ APK édition Bulle prêt : $OutApk ($([Math]::Round($SizeBytes / 1MB, 2)) Mo) — à installer via USB uniquement" -ForegroundColor Green
    return
}

$Manifest = [ordered]@{
    versionCode = $VersionCode
    versionName = $VersionName
    apkUrl      = "tuxthographe-android.apk"
    sha256      = $Hash
    sizeBytes   = $SizeBytes
    builtAt     = $BuiltAt
    changelog   = "Build local Tuxthographe Android v$VersionName (#$VersionCode)"
}
$ManifestPath = Join-Path $DistDir "manifest.json"
$ManifestJson = $Manifest | ConvertTo-Json -Depth 3
[System.IO.File]::WriteAllText($ManifestPath, $ManifestJson + "`n", (New-Object System.Text.UTF8Encoding($false)))

Write-Host ""
Write-Host "✅ APK prêt : $OutApk ($([Math]::Round($SizeBytes / 1MB, 2)) Mo)" -ForegroundColor Green
Write-Host "   Manifest : $ManifestPath"
Write-Host "   SHA-256  : $Hash"
