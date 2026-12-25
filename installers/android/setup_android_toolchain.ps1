<#
.SYNOPSIS
    Installe une chaîne de compilation Android portable (sans droits administrateur) dans %LOCALAPPDATA%\Android.
    - Adoptium Temurin JDK 21
    - Android SDK Command-line Tools + platforms;android-35 + build-tools;35.0.0
    - Gradle 8.11.1 (pour générer le wrapper officiel gradlew)
#>
[CmdletBinding()]
param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = "SilentlyContinue"

$BaseDir = Join-Path $env:LOCALAPPDATA "Android"
$JdkDir = Join-Path $BaseDir "jdk-21"
$SdkDir = Join-Path $BaseDir "Sdk"
$CmdlineLatestDir = Join-Path $SdkDir "cmdline-tools\latest"
$GradleVersion = "8.11.1"
$GradleDir = Join-Path $BaseDir "gradle-$GradleVersion"
$TempDir = Join-Path $BaseDir "_downloads"

New-Item -ItemType Directory -Force -Path $BaseDir, $SdkDir, $TempDir | Out-Null

function Invoke-DownloadFile {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [Parameter(Mandatory = $true)][string]$Destination
    )
    Write-Host "Téléchargement : $Url" -ForegroundColor Cyan
    if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
        & curl.exe -L --fail --retry 3 --silent --show-error -o $Destination $Url
        if ($LASTEXITCODE -ne 0) {
            throw "Échec du téléchargement via curl.exe ($LASTEXITCODE) : $Url"
        }
    } else {
        Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing
    }
}

# 1. Adoptium Temurin JDK 21 (via GitHub Releases API, fallback direct URL)
$JavaExe = Join-Path $JdkDir "bin\java.exe"
if ($Force -or -not (Test-Path $JavaExe)) {
    Write-Host "=== [1/4] Installation d'Adoptium Temurin JDK 21 ===" -ForegroundColor Yellow
    $JdkZip = Join-Path $TempDir "temurin-jdk-21.zip"
    $JdkUrl = "https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jdk_x64_windows_hotspot_21.0.13.1_2.zip"
    try {
        $Headers = @{ "User-Agent" = "Tuxthographe-Android-Setup" }
        $Latest = Invoke-RestMethod -Uri "https://api.github.com/repos/adoptium/temurin21-binaries/releases/latest" -Headers $Headers -UseBasicParsing
        $Asset = $Latest.assets | Where-Object { $_.name -match "^OpenJDK21U-jdk_x64_windows_hotspot_.*\.zip$" } | Select-Object -First 1
        if ($Asset -and $Asset.browser_download_url) {
            $JdkUrl = $Asset.browser_download_url
        }
    } catch {
        Write-Host "GitHub API indisponible, utilisation de l'URL directe JDK 21..." -ForegroundColor DarkYellow
    }
    Invoke-DownloadFile -Url $JdkUrl -Destination $JdkZip

    $JdkExtract = Join-Path $TempDir "jdk-extract"
    if (Test-Path $JdkExtract) { Remove-Item -Recurse -Force $JdkExtract }
    Expand-Archive -Path $JdkZip -DestinationPath $JdkExtract -Force

    $ExtractedRoot = Get-ChildItem -Path $JdkExtract -Directory | Select-Object -First 1
    if (-not $ExtractedRoot) {
        throw "Archive JDK 21 invalide : aucun dossier racine trouvé."
    }
    if (Test-Path $JdkDir) { Remove-Item -Recurse -Force $JdkDir }
    Move-Item -Path $ExtractedRoot.FullName -Destination $JdkDir
    Remove-Item -Force $JdkZip -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $JdkExtract -ErrorAction SilentlyContinue
    Write-Host "JDK 21 installé dans $JdkDir" -ForegroundColor Green
} else {
    Write-Host "=== [1/4] JDK 21 déjà présent : $JdkDir ===" -ForegroundColor Green
}

# 2. Android SDK Command-line Tools
$SdkManagerBat = Join-Path $CmdlineLatestDir "bin\sdkmanager.bat"
if ($Force -or -not (Test-Path $SdkManagerBat)) {
    Write-Host "=== [2/4] Installation d'Android SDK Command-line Tools ===" -ForegroundColor Yellow
    $CmdZip = Join-Path $TempDir "commandlinetools-win_latest.zip"
    $CmdUrl = "https://dl.google.com/android/repository/commandlinetools-win_latest.zip"
    Invoke-DownloadFile -Url $CmdUrl -Destination $CmdZip

    $CmdExtract = Join-Path $TempDir "cmdline-extract"
    if (Test-Path $CmdExtract) { Remove-Item -Recurse -Force $CmdExtract }
    Expand-Archive -Path $CmdZip -DestinationPath $CmdExtract -Force

    $Nested = Join-Path $CmdExtract "cmdline-tools"
    if (-not (Test-Path $Nested)) {
        throw "Archive cmdline-tools invalide : dossier cmdline-tools introuvable."
    }
    $CmdParent = Split-Path -Parent $CmdlineLatestDir
    New-Item -ItemType Directory -Force -Path $CmdParent | Out-Null
    if (Test-Path $CmdlineLatestDir) { Remove-Item -Recurse -Force $CmdlineLatestDir }
    Move-Item -Path $Nested -Destination $CmdlineLatestDir
    Remove-Item -Force $CmdZip -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $CmdExtract -ErrorAction SilentlyContinue
    Write-Host "Android Command-line Tools installés dans $CmdlineLatestDir" -ForegroundColor Green
} else {
    Write-Host "=== [2/4] Android Command-line Tools déjà présents : $CmdlineLatestDir ===" -ForegroundColor Green
}

# 3. Licences SDK + platforms;android-35 + build-tools;35.0.0
$env:JAVA_HOME = $JdkDir
$env:ANDROID_HOME = $SdkDir
$env:ANDROID_SDK_ROOT = $SdkDir
$env:Path = "$JdkDir\bin;$CmdlineLatestDir\bin;$env:Path"

$PlatformJar = Join-Path $SdkDir "platforms\android-35\android.jar"
$BuildToolsDir = Join-Path $SdkDir "build-tools\35.0.0"
$AndroidCliExe = Join-Path $CmdlineLatestDir "bin\android.exe"
if ($Force -or -not (Test-Path $PlatformJar) -or -not (Test-Path $BuildToolsDir)) {
    Write-Host "=== [3/4] Acceptation des licences & installation Android SDK 35 ===" -ForegroundColor Yellow
    if (Test-Path $AndroidCliExe) {
        & $AndroidCliExe --no-metrics --sdk="$SdkDir" sdk install "platforms;android-35" "build-tools;35.0.0"
        if ($LASTEXITCODE -ne 0) {
            throw "Échec de android sdk install ($LASTEXITCODE)."
        }
    } else {
        $YesLines = ("y`n" * 30)
        $YesLines | & $SdkManagerBat "--sdk_root=$SdkDir" --licenses | Out-Host
        & $SdkManagerBat "--sdk_root=$SdkDir" "platforms;android-35" "build-tools;35.0.0"
        if ($LASTEXITCODE -ne 0) {
            throw "Échec de sdkmanager ($LASTEXITCODE)."
        }
    }
    if (-not (Test-Path $PlatformJar) -or -not (Test-Path $BuildToolsDir)) {
        throw "Installation SDK incomplète : platforms\android-35 ou build-tools\35.0.0 introuvable."
    }
    Write-Host "Android SDK 35 et Build-Tools 35.0.0 installés." -ForegroundColor Green
} else {
    Write-Host "=== [3/4] Android SDK 35 & Build-Tools 35.0.0 déjà présents ===" -ForegroundColor Green
}

# 4. Gradle portable (pour initialiser le Gradle Wrapper)
$GradleBat = Join-Path $GradleDir "bin\gradle.bat"
if ($Force -or -not (Test-Path $GradleBat)) {
    Write-Host "=== [4/4] Installation de Gradle $GradleVersion ===" -ForegroundColor Yellow
    $GradleZip = Join-Path $TempDir "gradle-$GradleVersion-bin.zip"
    $GradleUrl = "https://services.gradle.org/distributions/gradle-$GradleVersion-bin.zip"
    Invoke-DownloadFile -Url $GradleUrl -Destination $GradleZip

    $GradleExtract = Join-Path $TempDir "gradle-extract"
    if (Test-Path $GradleExtract) { Remove-Item -Recurse -Force $GradleExtract }
    Expand-Archive -Path $GradleZip -DestinationPath $GradleExtract -Force

    $ExtractedGradle = Join-Path $GradleExtract "gradle-$GradleVersion"
    if (-not (Test-Path $ExtractedGradle)) {
        $ExtractedGradle = Get-ChildItem -Path $GradleExtract -Directory | Select-Object -First 1 | ForEach-Object { $_.FullName }
    }
    if (Test-Path $GradleDir) { Remove-Item -Recurse -Force $GradleDir }
    Move-Item -Path $ExtractedGradle -Destination $GradleDir
    Remove-Item -Force $GradleZip -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $GradleExtract -ErrorAction SilentlyContinue
    Write-Host "Gradle $GradleVersion installé dans $GradleDir" -ForegroundColor Green
} else {
    Write-Host "=== [4/4] Gradle $GradleVersion déjà présent : $GradleDir ===" -ForegroundColor Green
}

Remove-Item -Recurse -Force $TempDir -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "Chaîne de compilation Android prête !" -ForegroundColor Green
Write-Host "  JDK    : $JdkDir"
Write-Host "  SDK    : $SdkDir"
Write-Host "  Gradle : $GradleDir"
