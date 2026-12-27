# Guide rapide — Déployer le relais de rapports (Cloudflare Worker)

Ce relais gratuit (jusqu'à **100 000 requêtes / jour**) permet à vos proches d'envoyer un rapport de bug ou de crash **sans avoir de compte GitHub**, vers votre dépôt privé **`AlaarYo/Tuxthographe-reports`**.

Aucune clé GitHub n'est jamais présente dans l'application Tuxthographe.

---

## Étape 1 — Créer un token GitHub ultra-limité (1 minute)

1. Allez sur **GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Paramètres exacts :
   - **Token name :** `tuxthographe-reports-worker`
   - **Expiration :** 1 an (ou personnalisée)
   - **Repository access :** `Only select repositories` → **`AlaarYo/Tuxthographe-reports`**
   - **Repository permissions :** **`Issues` → `Read and write`** *(laisser tout le reste à `No access`)*.
3. Cliquez sur **Generate token** et copiez le token (`github_pat_...`).

---

## Étape 2 — Déployer le Worker (1 minute)

### Option A — Script assisté (Windows PowerShell)
```powershell
.\installers\reports\deploy_worker.ps1 -WorkerDir "C:\chemin\vers\Tuxthographe-reports\worker"
```

### Option B — En 3 commandes manuelles
```bash
git clone https://github.com/AlaarYo/Tuxthographe-reports.git
cd Tuxthographe-reports/worker
npx wrangler login
npx wrangler secret put GITHUB_TOKEN
npx wrangler deploy
```

Notez l'URL affichée à la fin, par exemple :
`https://tuxthographe-reports.<votre-compte>.workers.dev`

---

## Étape 3 — Vérifier & brancher dans Tuxthographe

1. **Test santé :**
   ```bash
   curl https://tuxthographe-reports.<votre-compte>.workers.dev/health
   ```
   Réponse attendue : `{"ok":true,"service":"tuxthographe-reports","schema_version":2}`.

2. **Test de bout en bout (avec création + fermeture de l'Issue de test) :**
   ```powershell
   .\installers\reports\deploy_worker.ps1 -WorkerUrl "https://tuxthographe-reports.<votre-compte>.workers.dev" -TestOnly
   ```

3. **Branchement dans Tuxthographe :**
   - Renseigner `bug_report_worker_url` dans `config.json` (ou la variable d'environnement `TUXTHOGRAPHE_REPORTS_URL`) avec :
     `https://tuxthographe-reports.<votre-compte>.workers.dev/report`
