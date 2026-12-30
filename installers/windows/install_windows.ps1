# Tuxthographe — Installateur / Updater / Désinstalleur Windows 11 (sans droits admin)
[CmdletBinding()]
param(
    [ValidateSet("Install", "Update", "Uninstall")]
    [string]$Mode = "Install",
    [string]$SourceDir = "",
    [string]$InstallDir = "",
    [switch]$NoAutostart,
    [switch]$NoLaunch,
    [switch]$GitPull,
    [switch]$PurgeConfig,
    [switch]$SkipShortcuts
)

$ErrorActionPreference = "Stop"

if (-not $InstallDir) {
    $InstallDir = Join-Path $env:LOCALAPPDATA "Tuxthographe"
}

$AppDir = Join-Path $InstallDir "app"
$VenvDir = Join-Path $InstallDir ".venv"
$ReqHashFile = Join-Path $VenvDir ".req_hash"
$MetaFile = Join-Path $InstallDir "source.json"
$InstalledScript = Join-Path $InstallDir "install_windows.ps1"
$RegPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$RegName = "Tuxthographe"
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Tuxthographe"
$UserConfigDir = Join-Path $env:APPDATA "Tuxthographe"
$UserConfigFile = Join-Path $UserConfigDir "config.json"

function Write-Info([string]$Msg) {
    Write-Host "[Tuxthographe] $Msg" -ForegroundColor Cyan
}

function Write-Ok([string]$Msg) {
    Write-Host "[OK] $Msg" -ForegroundColor Green
}

function Write-Warn([string]$Msg) {
    Write-Host "[ATTENTION] $Msg" -ForegroundColor Yellow
}

function Stop-RunningTuxthographe {
    param([string]$TargetDir)
    try {
        $procs = Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue
        foreach ($p in $procs) {
            $cmd = [string]$p.CommandLine
            if (-not $cmd) { continue }
            $matchesApp = ($cmd -match "Tuxthographe") -and ($cmd -match "main\.py")
            if ($TargetDir -and $cmd.ToLower().Contains($TargetDir.ToLower())) {
                $matchesApp = $true
            }
            if ($matchesApp) {
                Write-Info "Arrêt de l'instance active (PID $($p.ProcessId))..."
                Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
            }
        }
        Start-Sleep -Milliseconds 400
    } catch {
        Write-Warn "Impossible de vérifier les processus actifs : $_"
    }
}

function Find-RealPython3 {
    param([string]$SrcDir)

    # 1. Lanceur officiel py -3 (évite le stub Microsoft Store WindowsApps)
    $pyCmd = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyCmd) {
        try {
            $found = (& $pyCmd.Source -3 -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1).Trim()
            if ($found -and (Test-Path $found) -and ($found -notmatch "WindowsApps")) {
                return $found
            }
        } catch {}
    }

    # 2. Lit l'exécutable de base dans .venv\pyvenv.cfg du dossier source
    if ($SrcDir) {
        $cfgFile = Join-Path $SrcDir ".venv\pyvenv.cfg"
        if (Test-Path $cfgFile) {
            foreach ($line in Get-Content $cfgFile) {
                if ($line -match "^\s*executable\s*=\s*(.+)$") {
                    $cand = $Matches[1].Trim()
                    if ($cand -and (Test-Path $cand) -and ($cand -notmatch "WindowsApps")) {
                        return $cand
                    }
                }
            }
        }
    }

    # 3. Teste python.exe dans PATH uniquement s'il ne s'agit pas du stub WindowsApps
    $pythonCmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonCmd -and ($pythonCmd.Source -notmatch "WindowsApps")) {
        return $pythonCmd.Source
    }

    return $null
}

function Read-VersionFromDir {
    param([string]$Dir)
    $initFile = Join-Path $Dir "tuxthographe\__init__.py"
    if (-not (Test-Path $initFile)) { return "" }
    $txt = Get-Content $initFile -Raw -Encoding UTF8
    if ($txt -match '__version__\s*=\s*["'']([^"'']+)["'']') {
        return $Matches[1].Trim()
    }
    return ""
}

function Copy-AppSources {
    param([string]$Src, [string]$Dst)
    New-Item -ItemType Directory -Path $Dst -Force | Out-Null

    $singleFiles = @("main.py", "requirements.txt", "models_manifest.json", "CREDITS.md", "run_tuxthographe.bat", "run_tuxthographe_silent.vbs", "README.md")
    foreach ($f in $singleFiles) {
        $srcFile = Join-Path $Src $f
        if (Test-Path $srcFile) {
            Copy-Item -Path $srcFile -Destination (Join-Path $Dst $f) -Force
        }
    }

    $dirs = @("tuxthographe", "assets", "docs")
    foreach ($d in $dirs) {
        $srcSub = Join-Path $Src $d
        if (-not (Test-Path $srcSub)) { continue }
        $dstSub = Join-Path $Dst $d
        if (Test-Path $dstSub) {
            Remove-Item -Path $dstSub -Recurse -Force
        }
        Copy-Item -Path $srcSub -Destination $dstSub -Recurse -Force
        # Supprime les caches __pycache__ copiés éventuellement
        Get-ChildItem -Path $dstSub -Directory -Recurse -Filter "__pycache__" -ErrorAction SilentlyContinue |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Ensure-VenvAndDeps {
    param([string]$PythonExe, [string]$ReqFile)

    $venvPy = Join-Path $VenvDir "Scripts\python.exe"
    if (-not (Test-Path $venvPy)) {
        Write-Info "Création de l'environnement virtuel dans $VenvDir..."
        & $PythonExe -m venv $VenvDir
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPy)) {
            throw "Échec de la création du venv Python."
        }
    }

    if (-not (Test-Path $ReqFile)) {
        Write-Warn "requirements.txt introuvable, installation des dépendances ignorée."
        return
    }

    $currentHash = (Get-FileHash -Path $ReqFile -Algorithm SHA256).Hash
    $savedHash = ""
    if (Test-Path $ReqHashFile) {
        $savedHash = (Get-Content -Path $ReqHashFile -Raw).Trim()
    }

    if ($currentHash -eq $savedHash) {
        Write-Ok "Dépendances inchangées — mise à jour instantanée (pip ignoré)."
        return
    }

    Write-Info "Installation / mise à jour des dépendances Python..."
    & $venvPy -m pip install --disable-pip-version-check --upgrade pip
    & $venvPy -m pip install --disable-pip-version-check --upgrade -r $ReqFile
    if ($LASTEXITCODE -ne 0) {
        throw "Échec de pip install -r requirements.txt."
    }
    Set-Content -Path $ReqHashFile -Value $currentHash -Encoding ASCII -NoNewline
    Write-Ok "Dépendances installées."
}

function New-ShortcutFile {
    param(
        [string]$ShortcutPath,
        [string]$TargetPath,
        [string]$Arguments = "",
        [string]$WorkingDirectory = "",
        [string]$IconLocation = "",
        [string]$Description = ""
    )
    $wsh = New-Object -ComObject WScript.Shell
    $lnk = $wsh.CreateShortcut($ShortcutPath)
    $lnk.TargetPath = $TargetPath
    if ($Arguments) { $lnk.Arguments = $Arguments }
    if ($WorkingDirectory) { $lnk.WorkingDirectory = $WorkingDirectory }
    if ($IconLocation -and (Test-Path $IconLocation)) { $lnk.IconLocation = "$IconLocation,0" }
    if ($Description) { $lnk.Description = $Description }
    $lnk.Save()
}

function Install-StartMenuShortcuts {
    $venvPyW = Join-Path $VenvDir "Scripts\pythonw.exe"
    $mainPy = Join-Path $AppDir "main.py"
    $icoPath = Join-Path $AppDir "assets\tux_professor.ico"
    $psExe = (Get-Command powershell.exe).Source

    New-Item -ItemType Directory -Path $StartMenuDir -Force | Out-Null

    New-ShortcutFile `
        -ShortcutPath (Join-Path $StartMenuDir "Tuxthographe.lnk") `
        -TargetPath $venvPyW `
        -Arguments "`"$mainPy`"" `
        -WorkingDirectory $AppDir `
        -IconLocation $icoPath `
        -Description "Ouvrir Tuxthographe"

    New-ShortcutFile `
        -ShortcutPath (Join-Path $StartMenuDir "Tuxthographe (Arrière-plan).lnk") `
        -TargetPath $venvPyW `
        -Arguments "`"$mainPy`" --minimized" `
        -WorkingDirectory $AppDir `
        -IconLocation $icoPath `
        -Description "Lancer Tuxthographe réduit dans la zone de notification"

    New-ShortcutFile `
        -ShortcutPath (Join-Path $StartMenuDir "Mettre à jour Tuxthographe.lnk") `
        -TargetPath $psExe `
        -Arguments "-NoProfile -ExecutionPolicy Bypass -File `"$InstalledScript`" -Mode Update" `
        -WorkingDirectory $InstallDir `
        -IconLocation $icoPath `
        -Description "Mettre à jour Tuxthographe depuis le dossier source"

    New-ShortcutFile `
        -ShortcutPath (Join-Path $StartMenuDir "Désinstaller Tuxthographe.lnk") `
        -TargetPath $psExe `
        -Arguments "-NoProfile -ExecutionPolicy Bypass -File `"$InstalledScript`" -Mode Uninstall" `
        -WorkingDirectory $InstallDir `
        -IconLocation $icoPath `
        -Description "Désinstaller Tuxthographe"

    Write-Ok "Raccourcis ajoutés au Menu Démarrer."
}

function Set-WindowsAutostart {
    $venvPyW = Join-Path $VenvDir "Scripts\pythonw.exe"
    $mainPy = Join-Path $AppDir "main.py"
    $cmd = "`"$venvPyW`" `"$mainPy`" --minimized"
    if (-not (Test-Path $RegPath)) {
        New-Item -Path $RegPath -Force | Out-Null
    }
    Set-ItemProperty -Path $RegPath -Name $RegName -Value $cmd -Type String
    Write-Ok "Démarrage automatique Windows activé."
}

function Remove-WindowsAutostart {
    if (Test-Path $RegPath) {
        Remove-ItemProperty -Path $RegPath -Name $RegName -ErrorAction SilentlyContinue
    }
}

# ─── MODE DÉSINSTALLATION ────────────────────────────────────────────────────

if ($Mode -eq "Uninstall") {
    Write-Info "Désinstallation de Tuxthographe..."
    Stop-RunningTuxthographe -TargetDir $InstallDir
    Remove-WindowsAutostart
    if (Test-Path $StartMenuDir) {
        Remove-Item -Path $StartMenuDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path $InstallDir) {
        Remove-Item -Path $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($PurgeConfig -and (Test-Path $UserConfigDir)) {
        Remove-Item -Path $UserConfigDir -Recurse -Force -ErrorAction SilentlyContinue
        Write-Ok "Configuration utilisateur supprimée (-PurgeConfig)."
    } else {
        Write-Info "Tes paramètres, clés API et rapports sont conservés dans : $UserConfigDir"
    }
    Write-Ok "Tuxthographe a été désinstallé proprement."
    exit 0
}

# ─── RÉSOLUTION DU DOSSIER SOURCE ────────────────────────────────────────────

if (-not $SourceDir) {
    if ($Mode -eq "Update" -and (Test-Path $MetaFile)) {
        try {
            $meta = Get-Content -Path $MetaFile -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($meta.source_dir -and (Test-Path ([string]$meta.source_dir))) {
                $SourceDir = [string]$meta.source_dir
            }
        } catch {}
    }
    if (-not $SourceDir) {
        $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
        $candidateRoot = Split-Path -Parent (Split-Path -Parent $scriptDir)
        if (Test-Path (Join-Path $candidateRoot "main.py")) {
            $SourceDir = $candidateRoot
        }
    }
}

if (-not $SourceDir -or -not (Test-Path (Join-Path $SourceDir "main.py"))) {
    throw "Dossier source Tuxthographe invalide (main.py introuvable) : '$SourceDir'. Passe -SourceDir <chemin>."
}

$SourceDir = (Resolve-Path $SourceDir).Path

# Mise à jour Git optionnelle (ou automatique si -GitPull)
if ($GitPull -and (Test-Path (Join-Path $SourceDir ".git"))) {
    $gitCmd = Get-Command git.exe -ErrorAction SilentlyContinue
    if ($gitCmd) {
        Write-Info "Récupération des dernières modifications Git (pull --ff-only)..."
        $dirty = & $gitCmd.Source -C $SourceDir status --porcelain
        if (-not $dirty) {
            & $gitCmd.Source -C $SourceDir pull --ff-only
            if ($LASTEXITCODE -ne 0) {
                Write-Warn "git pull --ff-only a échoué — poursuite avec les fichiers locaux."
            }
        } else {
            Write-Warn "Modifications locales non commitées détectées — git pull ignoré."
        }
    }
}

# ─── INSTALLATION / MISE À JOUR ──────────────────────────────────────────────

Write-Info "Mode : $Mode"
Write-Info "Source : $SourceDir"
Write-Info "Destination : $InstallDir"

$pythonExe = Find-RealPython3 -SrcDir $SourceDir
if (-not $pythonExe) {
    Write-Host ""
    Write-Host "Python 3 n'a pas été trouvé sur ce PC (hors stub Microsoft Store)." -ForegroundColor Red
    Write-Host "Installe-le puis relance ce script :" -ForegroundColor Yellow
    Write-Host "    winget install Python.Python.3.13" -ForegroundColor White
    exit 1
}
Write-Info "Python détecté : $pythonExe"

Stop-RunningTuxthographe -TargetDir $InstallDir

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
Write-Info "Copie des fichiers de l'application..."
Copy-AppSources -Src $SourceDir -Dst $AppDir

# Copie ce script dans $InstallDir pour les futures mises à jour / désinstallation
$selfPath = $MyInvocation.MyCommand.Path
if ($selfPath -and (Resolve-Path $selfPath).Path -ne $InstalledScript) {
    Copy-Item -Path $selfPath -Destination $InstalledScript -Force
} elseif ((Test-Path (Join-Path $SourceDir "installers\windows\install_windows.ps1"))) {
    $srcPs = Join-Path $SourceDir "installers\windows\install_windows.ps1"
    if ((Resolve-Path $srcPs).Path -ne $InstalledScript) {
        Copy-Item -Path $srcPs -Destination $InstalledScript -Force
    }
}

Ensure-VenvAndDeps -PythonExe $pythonExe -ReqFile (Join-Path $AppDir "requirements.txt")

# Métadonnées source.json pour les futures mises à jour 1-clic
$version = Read-VersionFromDir -Dir $AppDir
$metaObj = [ordered]@{
    source_dir        = $SourceDir
    install_dir       = $InstallDir
    installed_version = $version
    installed_at      = (Get-Date -Format "yyyy-MM-ddTHH:mm:ssK")
    mode              = "windows_venv"
}
$metaJson = $metaObj | ConvertTo-Json -Depth 3
[System.IO.File]::WriteAllText($MetaFile, $metaJson, (New-Object System.Text.UTF8Encoding($false)))

if (-not $NoAutostart) {
    Set-WindowsAutostart
}

if (-not $SkipShortcuts) {
    Install-StartMenuShortcuts
}

Write-Ok "Tuxthographe v$version est prêt dans $InstallDir !"

if (-not $NoLaunch) {
    $venvPyW = Join-Path $VenvDir "Scripts\pythonw.exe"
    $mainPy = Join-Path $AppDir "main.py"
    $launchArgs = @("`"$mainPy`"")
    if ($Mode -eq "Update" -or (Test-Path $UserConfigFile)) {
        $launchArgs += "--minimized"
    }
    Write-Info "Lancement de Tuxthographe..."
    Start-Process -FilePath $venvPyW -ArgumentList $launchArgs -WorkingDirectory $AppDir
}
