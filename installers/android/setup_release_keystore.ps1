<#
.SYNOPSIS
    Crée une seule fois la clé de signature Android Release (tux-release.jks),
    écrit android/keystore.properties (gitignoré) et affiche les 4 secrets à
    copier sur GitHub Actions.
#>
[CmdletBinding()]
param(
    [switch]$Force,
    [string]$Alias = "tuxthographe",
    [string]$Password = ""
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$AndroidDir = Join-Path $RepoRoot "android"
$KeystorePath = Join-Path $AndroidDir "tux-release.jks"
$PropsPath = Join-Path $AndroidDir "keystore.properties"

if ((Test-Path $KeystorePath) -and (-not $Force)) {
    throw "Un keystore existe déjà : $KeystorePath. Ajoutez -Force uniquement si vous êtes certain(e) de vouloir le remplacer (les anciennes installations Android ne pourront plus être mises à jour sans désinstallation)."
}

# Localiser keytool.exe (JDK 21 portable d'abord, puis PATH)
$PortableKeytool = Join-Path $env:LOCALAPPDATA "Android\jdk-21\bin\keytool.exe"
if (Test-Path $PortableKeytool) {
    $Keytool = $PortableKeytool
} elseif (Get-Command keytool.exe -ErrorAction SilentlyContinue) {
    $Keytool = (Get-Command keytool.exe).Source
} else {
    throw "keytool.exe introuvable. Lancez d'abord installers\android\setup_android_toolchain.ps1 ou installez un JDK 17/21."
}

# Mot de passe : fourni, saisi, ou généré aléatoirement (si Entrée)
if ([string]::IsNullOrWhiteSpace($Password)) {
    $SecureInput = Read-Host "Choisissez un mot de passe (ou appuyez sur Entrée pour en générer un automatiquement)" -AsSecureString
    $Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureInput)
    try {
        $Password = [Runtime.InteropServices.Marshal]::PtrToStringAuto($Bstr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}

if ([string]::IsNullOrWhiteSpace($Password)) {
    $Bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($Bytes)
    $Password = [Convert]::ToBase64String($Bytes).Replace("+", "A").Replace("/", "B").Replace("=", "")
    Write-Host "Mot de passe aléatoire généré automatiquement." -ForegroundColor Cyan
}

if (Test-Path $KeystorePath) {
    Remove-Item -Force $KeystorePath
}

Write-Host "=== Création du keystore Release Android ===" -ForegroundColor Yellow
& $Keytool -genkeypair `
    -v `
    -keystore $KeystorePath `
    -alias $Alias `
    -keyalg RSA `
    -keysize 4096 `
    -validity 10000 `
    -storepass $Password `
    -keypass $Password `
    -dname "CN=Tuxthographe, O=AlaarYo, C=FR"
if ($LASTEXITCODE -ne 0) {
    throw "Échec de keytool ($LASTEXITCODE)."
}

# Écriture de android/keystore.properties (gitignoré) pour les builds locaux
$PropsContent = @(
    "storeFile=tux-release.jks",
    "storePassword=$Password",
    "keyAlias=$Alias",
    "keyPassword=$Password"
) -join "`n"
[System.IO.File]::WriteAllText($PropsPath, $PropsContent + "`n", (New-Object System.Text.UTF8Encoding($false)))

# Encodage Base64 pour GitHub Actions
$KeystoreBytes = [System.IO.File]::ReadAllBytes($KeystorePath)
$KeystoreB64 = [Convert]::ToBase64String($KeystoreBytes)
$B64OutFile = Join-Path $env:TEMP "tux_keystore_b64.txt"
[System.IO.File]::WriteAllText($B64OutFile, $KeystoreB64, (New-Object System.Text.UTF8Encoding($false)))

$Copied = $false
try {
    Set-Clipboard -Value $KeystoreB64
    $Copied = $true
} catch {
    $Copied = $false
}

Write-Host ""
Write-Host "Keystore créé : $KeystorePath" -ForegroundColor Green
Write-Host "Config locale écrite (gitignorée) : $PropsPath" -ForegroundColor Green
Write-Host ""
Write-Host "=== 4 secrets à ajouter sur GitHub ===" -ForegroundColor Yellow
Write-Host "Page : Settings -> Secrets and variables -> Actions -> New repository secret"
Write-Host ""
Write-Host "  1. ANDROID_KEYSTORE_BASE64   : " -NoNewline
if ($Copied) {
    Write-Host "DÉJÀ COPIÉ dans votre presse-papier (et sauvé dans $B64OutFile)" -ForegroundColor Cyan
} else {
    Write-Host "contenu du fichier $B64OutFile" -ForegroundColor Cyan
}
Write-Host "  2. ANDROID_KEYSTORE_PASSWORD : $Password"
Write-Host "  3. ANDROID_KEY_ALIAS         : $Alias"
Write-Host "  4. ANDROID_KEY_PASSWORD      : $Password"
Write-Host ""
Write-Host "IMPORTANT :" -ForegroundColor Red
Write-Host "  - Sauvegardez android\tux-release.jks ET son mot de passe dans un endroit sûr (coffre-fort / gestionnaire de mots de passe)."
Write-Host "  - Supprimez $B64OutFile une fois collé sur GitHub."
Write-Host "  - Ne partagez et ne commitez JAMAIS ces fichiers."
