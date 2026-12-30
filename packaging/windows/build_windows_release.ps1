<#
.SYNOPSIS
    Construit les artefacts Windows légers de Tuxthographe :
      - PyInstaller --onedir (dist\Tuxthographe\Tuxthographe.exe)
      - Archive portable (release-dist\Tuxthographe-<ver>-windows-portable.zip)
      - Installateur sans droits admin Inno Setup (release-dist\Tuxthographe-Setup-<ver>.exe) si ISCC.exe est présent
      - Checksums (release-dist\SHA256SUMS.txt)
#>
[CmdletBinding()]
param(
    [string]$Version = "",
    [switch]$SkipTests,
    [switch]$SkipInno,
    [string]$OutputDir = "release-dist"
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$SpecFile = Join-Path $RepoRoot "packaging\tuxthographe.spec"
$IssFile = Join-Path $RepoRoot "packaging\windows\tuxthographe.iss"
$BuildReq = Join-Path $RepoRoot "requirements-build.txt"
$DistAppDir = Join-Path $RepoRoot "dist\Tuxthographe"
$ExePath = Join-Path $DistAppDir "Tuxthographe.exe"
$OutPath = if ([System.IO.Path]::IsPathRooted($OutputDir)) { $OutputDir } else { Join-Path $RepoRoot $OutputDir }

if (-not $Version) {
    $initTxt = Get-Content (Join-Path $RepoRoot "tuxthographe\__init__.py") -Raw -Encoding UTF8
    if ($initTxt -match '__version__\s*=\s*["'']([^"'']+)["'']') {
        $Version = $Matches[1].Trim()
    } else {
        throw "Impossible de lire __version__ depuis tuxthographe\__init__.py"
    }
}

$VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (Test-Path $VenvPy) {
    $PythonExe = $VenvPy
} else {
    $PythonCmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $PythonCmd) {
        throw "Python 3 introuvable."
    }
    $PythonExe = $PythonCmd.Source
}

Write-Host "=== Build Release Windows Tuxthographe v$Version ===" -ForegroundColor Cyan
Write-Host "Python : $PythonExe"
Write-Host "Sortie : $OutPath"

# 1. Installation / vérification PyInstaller
$hasPyInstaller = (& $PythonExe -c "import importlib.util; print('yes' if importlib.util.find_spec('PyInstaller') else 'no')" | Select-Object -First 1).Trim()
if ($hasPyInstaller -ne "yes") {
    Write-Host "Installation de PyInstaller depuis requirements-build.txt..." -ForegroundColor Yellow
    & $PythonExe -m pip install --disable-pip-version-check -r $BuildReq
    if ($LASTEXITCODE -ne 0) {
        throw "Échec de l'installation de PyInstaller."
    }
}

# 2. Build PyInstaller --onedir
Push-Location $RepoRoot
try {
    & $PythonExe -m PyInstaller --noconfirm --clean $SpecFile
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $ExePath)) {
        throw "Échec du build PyInstaller ($LASTEXITCODE)."
    }
} finally {
    Pop-Location
}

# 3. Tests smoke CLI sur l'exécutable packagé
if (-not $SkipTests) {
    Write-Host "Test smoke : Tuxthographe.exe --version & --diagnose..." -ForegroundColor Cyan
    $prevOutEnc = [Console]::OutputEncoding
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    try {
        $verOut = (& $ExePath --version 2>&1 | Out-String).Trim()
        if ($LASTEXITCODE -ne 0 -or ($verOut -notmatch [regex]::Escape($Version))) {
            throw "Échec smoke --version : code=$LASTEXITCODE sortie='$verOut'"
        }
        Write-Host "  --version OK : $verOut" -ForegroundColor Green

        $diagOutFile = Join-Path $env:TEMP ("tux-diag-smoke-" + [guid]::NewGuid().ToString("N").Substring(0, 8) + ".json")
        $diagErrFile = "$diagOutFile.err"
        try {
            $proc = Start-Process -FilePath $ExePath -ArgumentList "--diagnose" -NoNewWindow -Wait -PassThru -RedirectStandardOutput $diagOutFile -RedirectStandardError $diagErrFile
            $diagRaw = if (Test-Path $diagOutFile) { (Get-Content -Path $diagOutFile -Raw -Encoding UTF8).Trim() } else { "" }
            if ($proc.ExitCode -ne 0 -or -not $diagRaw) {
                $diagErr = if (Test-Path $diagErrFile) { (Get-Content -Path $diagErrFile -Raw -Encoding UTF8).Trim() } else { "" }
                throw "Échec smoke --diagnose : code=$($proc.ExitCode) stderr='$diagErr'"
            }
            $diagObj = $diagRaw | ConvertFrom-Json
            if (-not $diagObj.app_version) {
                throw "Sortie --diagnose invalide (champ app_version manquant)."
            }
            Write-Host "  --diagnose OK (app_version=$($diagObj.app_version))" -ForegroundColor Green
        } finally {
            Remove-Item -Force $diagOutFile, $diagErrFile -ErrorAction SilentlyContinue
        }
    } finally {
        [Console]::OutputEncoding = $prevOutEnc
    }
}

# 4. Archive portable ZIP
New-Item -ItemType Directory -Force -Path $OutPath | Out-Null
$ZipName = "Tuxthographe-$Version-windows-portable.zip"
$ZipPath = Join-Path $OutPath $ZipName
if (Test-Path $ZipPath) {
    Remove-Item -Force $ZipPath
}

$StageDir = Join-Path $env:TEMP ("tux-win-portable-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
try {
    $StageApp = Join-Path $StageDir "Tuxthographe"
    New-Item -ItemType Directory -Force -Path $StageApp | Out-Null
    Copy-Item -Recurse -Force (Join-Path $DistAppDir "*") $StageApp

    $ReadmePortable = @"
Tuxthographe v$Version — Edition Windows portable
==================================================

1. Extrais ce dossier ou tu veux (ex. Bureau, Cle USB, Documents).
2. Lance Tuxthographe.exe.
3. Aucun droit administrateur n'est necessaire.

Tes reglages, cles chiffrees et historique sont stockes dans %APPDATA%\Tuxthographe\.
Pour desinstaller : supprime simplement ce dossier.

Guide rapide : docs\GUIDE_PROCHES.md (ou https://github.com/AlaarYo/Tuxthographe)
"@
    [System.IO.File]::WriteAllText((Join-Path $StageApp "LISEZMOI_PORTABLE.txt"), $ReadmePortable, (New-Object System.Text.UTF8Encoding($false)))

    Compress-Archive -Path $StageApp -DestinationPath $ZipPath -CompressionLevel Optimal -Force
    $zipMb = [Math]::Round((Get-Item $ZipPath).Length / 1MB, 2)
    Write-Host "OK Portable ZIP : $ZipPath ($zipMb Mo)" -ForegroundColor Green
} finally {
    if (Test-Path $StageDir) {
        Remove-Item -Recurse -Force $StageDir -ErrorAction SilentlyContinue
    }
}

# 5. Installateur Inno Setup (si ISCC.exe est disponible)
if (-not $SkipInno) {
    $IsccExe = $null
    $cmdIscc = Get-Command iscc -ErrorAction SilentlyContinue
    if ($cmdIscc) {
        $IsccExe = $cmdIscc.Source
    } else {
        foreach ($cand in @(
            "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            "C:\Program Files\Inno Setup 6\ISCC.exe"
        )) {
            if (Test-Path $cand) {
                $IsccExe = $cand
                break
            }
        }
    }

    if ($IsccExe) {
        Write-Host "Compilation installateur Inno Setup via $IsccExe..." -ForegroundColor Cyan
        & $IsccExe "/DAppVersion=$Version" "/O$OutPath" $IssFile
        if ($LASTEXITCODE -ne 0) {
            throw "Échec de compilation Inno Setup ($LASTEXITCODE)."
        }
        $SetupPath = Join-Path $OutPath "Tuxthographe-Setup-$Version.exe"
        if (Test-Path $SetupPath) {
            $setupMb = [Math]::Round((Get-Item $SetupPath).Length / 1MB, 2)
            Write-Host "OK Installateur EXE : $SetupPath ($setupMb Mo)" -ForegroundColor Green
        }
    } else {
        Write-Warning "ISCC.exe (Inno Setup 6) absent sur ce poste — seul le ZIP portable a été généré. L'installateur .exe est compilé automatiquement en CI sur windows-latest."
    }
}

# 6. Checksums SHA-256
$ShaLines = @()
Get-ChildItem -Path $OutPath -File | Where-Object { $_.Name -ne "SHA256SUMS.txt" } | Sort-Object Name | ForEach-Object {
    $h = (Get-FileHash -Path $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $ShaLines += "$h  $($_.Name)"
}
$ShaFile = Join-Path $OutPath "SHA256SUMS.txt"
[System.IO.File]::WriteAllText($ShaFile, (($ShaLines -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding($false)))
Write-Host "OK Checksums : $ShaFile" -ForegroundColor Green
