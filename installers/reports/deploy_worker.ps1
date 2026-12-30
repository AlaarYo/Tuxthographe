param(
    [string]$WorkerDir = "",
    [string]$WorkerUrl = "",
    [switch]$TestOnly,
    [switch]$SkipSecret
)

$ErrorActionPreference = "Stop"

function Test-WorkerHealth {
    param([string]$BaseUrl)
    $clean = $BaseUrl.TrimEnd("/")
    if ($clean.EndsWith("/report")) {
        $clean = $clean.Substring(0, $clean.Length - 7)
    }
    $healthUrl = "$clean/health"
    Write-Host "Vérification santé : $healthUrl" -ForegroundColor Cyan
    $resp = Invoke-RestMethod -Method Get -Uri $healthUrl -TimeoutSec 10
    if (-not $resp.ok) {
        throw "Le Worker n'a pas renvoyé ok=true : $($resp | ConvertTo-Json -Compress)"
    }
    Write-Host "OK — service=$($resp.service), schema_version=$($resp.schema_version)" -ForegroundColor Green
    return $clean
}

function Test-WorkerReportE2E {
    param([string]$BaseUrl)
    $reportUrl = "$BaseUrl/report"
    $payload = @{
        schema_version = 2
        report_id      = "smoketest01"
        created_at     = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        app_version    = "0.5.0"
        platform       = "windows"
        os_detail      = "Windows smoke test deploy_worker.ps1"
        type           = "bug"
        severity       = "mineur"
        area           = "updater"
        error_code     = ""
        summary        = "Test automatique de vérification du relais Cloudflare Worker (à fermer)."
    } | ConvertTo-Json -Depth 5

    Write-Host "Envoi d'un rapport de test vers : $reportUrl" -ForegroundColor Cyan
    $resp = Invoke-RestMethod -Method Post -Uri $reportUrl -ContentType "application/json; charset=utf-8" -Body $payload -TimeoutSec 15
    if (-not $resp.ok) {
        throw "Échec POST /report : $($resp | ConvertTo-Json -Compress)"
    }
    Write-Host "Issue de test créée : #$($resp.issue_number)" -ForegroundColor Green

    if (Get-Command gh -ErrorAction SilentlyContinue) {
        try {
            gh issue close "$($resp.issue_number)" -R AlaarYo/Tuxthographe-reports --comment "Smoke test déploiement Worker validé — fermeture automatique." | Out-Null
            Write-Host "Issue de test #$($resp.issue_number) fermée automatiquement via gh." -ForegroundColor Green
        } catch {
            Write-Warning "Impossible de fermer automatiquement l'Issue #$($resp.issue_number) : fermez-la manuellement dans GitHub."
        }
    }
}

if (-not $TestOnly) {
    if (-not (Get-Command npx -ErrorAction SilentlyContinue)) {
        throw "Node.js / npx est requis pour déployer via wrangler."
    }

    $createdTmpDir = ""
    if (-not $WorkerDir) {
        $tmpDir = Join-Path $env:TEMP ("tuxthographe-reports-deploy-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
        $createdTmpDir = $tmpDir
        Write-Host "Clonage de AlaarYo/Tuxthographe-reports dans $tmpDir..." -ForegroundColor Cyan
        if (Get-Command git -ErrorAction SilentlyContinue) {
            git clone https://github.com/AlaarYo/Tuxthographe-reports.git $tmpDir
            if ($LASTEXITCODE -ne 0) {
                throw "Échec de 'git clone' (code $LASTEXITCODE)."
            }
        } elseif (Get-Command gh -ErrorAction SilentlyContinue) {
            gh repo clone AlaarYo/Tuxthographe-reports $tmpDir
            if ($LASTEXITCODE -ne 0) {
                throw "Échec de 'gh repo clone' (code $LASTEXITCODE)."
            }
        } else {
            throw "git (ou gh) est requis pour cloner AlaarYo/Tuxthographe-reports."
        }
        $WorkerDir = Join-Path $tmpDir "worker"
    }

    try {
        if (-not (Test-Path (Join-Path $WorkerDir "wrangler.toml"))) {
            throw "Fichier wrangler.toml introuvable dans '$WorkerDir'."
        }

        Push-Location $WorkerDir
        try {
            Write-Host "Étape 1/3 : Connexion Cloudflare (si nécessaire)..." -ForegroundColor Yellow
            npx wrangler login
            if ($LASTEXITCODE -ne 0) {
                throw "Échec de 'npx wrangler login' (code $LASTEXITCODE)."
            }

            if (-not $SkipSecret) {
                Write-Host "Étape 2/3 : Enregistrement du secret GITHUB_TOKEN (Fine-grained token limité à AlaarYo/Tuxthographe-reports, Issues: Read and write)..." -ForegroundColor Yellow
                npx wrangler secret put GITHUB_TOKEN
                if ($LASTEXITCODE -ne 0) {
                    throw "Échec de 'npx wrangler secret put GITHUB_TOKEN' (code $LASTEXITCODE)."
                }
            }

            Write-Host "Étape 3/3 : Déploiement du Worker..." -ForegroundColor Yellow
            npx wrangler deploy
            if ($LASTEXITCODE -ne 0) {
                throw "Échec de 'npx wrangler deploy' (code $LASTEXITCODE)."
            }
        } finally {
            Pop-Location
        }
    } finally {
        if ($createdTmpDir -and (Test-Path $createdTmpDir)) {
            Remove-Item -Recurse -Force $createdTmpDir -ErrorAction SilentlyContinue
        }
    }

    if (-not $WorkerUrl) {
        $WorkerUrl = Read-Host "Collez l'URL affichée par wrangler (ex. https://tuxthographe-reports.xxx.workers.dev)"
    }
}

if ($WorkerUrl) {
    $base = Test-WorkerHealth -BaseUrl $WorkerUrl
    Test-WorkerReportE2E -BaseUrl $base
    Write-Host ""
    Write-Host "Relais prêt ! URL à configurer dans Tuxthographe :" -ForegroundColor Green
    Write-Host "$base/report" -ForegroundColor White
}
