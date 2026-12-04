# Multilingual Help Desk (CSC 645 Azure AI Speech Semester Project)

A patient or family member with limited English speaks in their own language at a hospital
or clinic front desk. The app transcribes the audio (Azure AI Speech), detects which language
was spoken, translates it to English for staff (Azure AI Translator), analyzes it
(Azure AI Language: key phrases, entities, sentiment), and speaks a reply back in the
patient's language with a neural voice. It supports routine communication and does not
replace a certified medical interpreter.

Live app: https://cs345-speech-gaod26.azurewebsites.net

## Architecture

```
Browser (index.html)  --audio-->  Flask app on Azure App Service (Linux, F1, Python 3.11)
                                     |
   startup: managed identity ------> Azure Key Vault (cs345-kv-gaod26): 3 service keys
                                     |                                  + App Insights connection string
   /process pipeline:                |
     1. Speech-to-text + automatic language ID ----> Azure AI Speech (F0)
        (retry with an alternate locale when confidence < 0.85, logged to SQLite)
     2. Translate to English -----------------------> Azure AI Translator (F0)
     3. Key phrases, entities, sentiment -----------> Azure AI Language (F0)
     4. Translate the staff reply back -------------> Azure AI Translator
     5. Text-to-speech in the patient's language ---> Azure AI Speech (neural voices)
                                     |
   OpenTelemetry (telemetry.py) ---> Application Insights (cs345-insights) + Log Analytics (cs345-logs)
                                     spans per stage, custom metrics, alert rule on low STT confidence
```

All resources are in resource group `cs345-speech-rg` (group metadata in eastus), region `swedencentral`
(the student subscription only allows EU regions; approved by the instructor).

| File | Purpose |
|---|---|
| `app.py` | Flask backend: all endpoints, pipeline, telemetry spans and metrics, SQLite confidence log |
| `index.html` | Frontend: record or upload audio, language picker (Auto by default), results and reply audio |
| `telemetry.py` | `init_telemetry(connection_string)`: Azure Monitor OpenTelemetry setup |
| `keyvault_secrets.py` | Reads secrets from Key Vault (managed identity on Azure, `az login` locally) |
| `startup.sh` | App Service startup: activates the build environment and starts gunicorn (ffmpeg comes from the `imageio-ffmpeg` package, not apt-get, to stay inside the F1 CPU quota) |
| `requirements.txt` | Python dependencies |
| `.env.example` | The environment variables the app needs (placeholders only) |

## Endpoints

| Method and path | What it does |
|---|---|
| `GET /` | Web page |
| `GET /health` | `{"status":"ok","secrets_source":"key_vault"}` |
| `POST /transcribe` (form: `audio`, `language`) | Transcript, confidence, duration, word timings, detected language (`language=auto`) |
| `POST /analyze` (JSON: `text`, `language`) | Key phrases, entities, linked entities, sentiment |
| `GET /voices` | Neural voice for each supported language |
| `POST /process` (form: `audio`, `language`) | Full pipeline: transcription, English translation, analysis, staff summary, reply text and reply audio in the patient's language, per-stage timings |
| `GET /telemetry-summary` | Summary of the calls in this session (Part G8) |
| `GET /stats` | Confidence and retry statistics from the SQLite log (Part H) |

Unsupported audio returns HTTP 415. Errors return a fixed message; details go only to the server log.

## Part I extensions

**Track 1, distinctive feature: automatic spoken-language identification.** With `language=auto`
(the default in the web page), Azure AI Speech identifies which of 10 languages the patient is
speaking (en-US, zh-CN, es-ES, ja-JP, ko-KR, fr-FR, de-DE, pt-BR, ru-RU, it-IT) in the same
recognition pass, by majority vote over the recognized segments. Translation, the Part H retry
and the spoken reply then use the detected language. When recognition confidence is below 0.50
the page shows a warning so staff can pick the language by hand. Telemetry: span
`stage.language_id`, counter `language_detection_total`, histogram `language_detection_agreement`.

**Track 2, platform improvement: secrets in Azure Key Vault through a managed identity.** No key
is in App Settings, `.env` or the code. The web app's system-assigned managed identity has the
`Key Vault Secrets User` role on the vault only, and the app reads the three service keys and the
Application Insights connection string from Key Vault at startup (fail closed: no fallback to
environment variables). Rotating a key only needs `az keyvault secret set` and an app restart;
this was tested by switching Speech to key2 and regenerating key1 with no code change.
Telemetry: span `startup.keyvault_load_secrets` (with the vault calls as child dependencies) and
histogram `keyvault_secret_load_ms`.

## Setup: provision the Azure resources (CLI)

Sign in and check the subscription:

```
az login
az account show --query "{name:name, state:state}" --output table
```

### Part A: resource group, AI services, monitoring

```
# The resource group itself is in eastus (the professor's command); every resource in it is in
# swedencentral because the student subscription policy only allows EU regions.
az group create --name cs345-speech-rg --location eastus

az cognitiveservices account create --name cs345-speech --resource-group cs345-speech-rg \
  --kind SpeechServices --sku F0 --location swedencentral --yes

az cognitiveservices account create --name cs345-language --resource-group cs345-speech-rg \
  --kind TextAnalytics --sku F0 --location swedencentral --yes

az cognitiveservices account create --name cs345-translator --resource-group cs345-speech-rg \
  --kind TextTranslation --sku F0 --location swedencentral --yes

# Language endpoint (not a secret)
az cognitiveservices account show --name cs345-language --resource-group cs345-speech-rg \
  --query properties.endpoint --output tsv

az monitor log-analytics workspace create --resource-group cs345-speech-rg \
  --workspace-name cs345-logs --location swedencentral

WORKSPACE_ID=$(az monitor log-analytics workspace show --resource-group cs345-speech-rg \
  --workspace-name cs345-logs --query id --output tsv)

az monitor app-insights component create --app cs345-insights --location swedencentral \
  --resource-group cs345-speech-rg --workspace "$WORKSPACE_ID"
```

### Part I Track 2: Key Vault and the secrets

```
# One-time: register the Key Vault resource provider on the subscription
az provider register --namespace Microsoft.KeyVault --wait

az keyvault create --name cs345-kv-gaod26 --resource-group cs345-speech-rg \
  --location swedencentral --enable-rbac-authorization true

KV=$(az keyvault show --name cs345-kv-gaod26 --query id --output tsv)

# Let your own account write secrets
ME=$(az ad signed-in-user show --query id --output tsv)
az role assignment create --role "Key Vault Secrets Officer" --assignee-object-id $ME \
  --assignee-principal-type User --scope $KV --output none

# Copy each key straight from the service into the vault (values are never printed)
az keyvault secret set --vault-name cs345-kv-gaod26 --name azure-speech-key --output none --value \
  "$(az cognitiveservices account keys list --name cs345-speech --resource-group cs345-speech-rg --query key1 --output tsv)"
az keyvault secret set --vault-name cs345-kv-gaod26 --name azure-language-key --output none --value \
  "$(az cognitiveservices account keys list --name cs345-language --resource-group cs345-speech-rg --query key1 --output tsv)"
az keyvault secret set --vault-name cs345-kv-gaod26 --name azure-translator-key --output none --value \
  "$(az cognitiveservices account keys list --name cs345-translator --resource-group cs345-speech-rg --query key1 --output tsv)"
az keyvault secret set --vault-name cs345-kv-gaod26 --name appinsights-connection-string --output none --value \
  "$(az monitor app-insights component show --app cs345-insights --resource-group cs345-speech-rg --query connectionString --output tsv)"
```

### Part F: App Service (and the managed identity for Track 2)

```
az appservice plan create --name cs345-speech-plan --resource-group cs345-speech-rg --sku F1 --is-linux

az webapp create --resource-group cs345-speech-rg --plan cs345-speech-plan \
  --name cs345-speech-gaod26 --runtime "PYTHON:3.11"

az webapp config set --resource-group cs345-speech-rg --name cs345-speech-gaod26 --startup-file "startup.sh"

# Only non-secret settings go in App Settings
az webapp config appsettings set --resource-group cs345-speech-rg --name cs345-speech-gaod26 --settings \
  AZURE_SPEECH_REGION=swedencentral \
  AZURE_LANGUAGE_ENDPOINT="<your Language endpoint>" \
  AZURE_TRANSLATOR_REGION=swedencentral \
  AZURE_KEY_VAULT_URL=https://cs345-kv-gaod26.vault.azure.net/ \
  SCM_DO_BUILD_DURING_DEPLOYMENT=true

# Track 2: give the web app an identity and let it read secrets from this vault only
APPID=$(az webapp identity assign --name cs345-speech-gaod26 --resource-group cs345-speech-rg \
  --query principalId --output tsv)
az role assignment create --role "Key Vault Secrets User" --assignee-object-id $APPID \
  --assignee-principal-type ServicePrincipal --scope $KV --output none

# Check: names only, no key or connection string
az webapp config appsettings list --resource-group cs345-speech-rg --name cs345-speech-gaod26 \
  --query "[].name" --output table
```

### Deploy

```
mv .env ../env_backup
az webapp up --resource-group cs345-speech-rg --name cs345-speech-gaod26 --runtime "PYTHON:3.11" --sku F1
mv ../env_backup .env
```

On F1 the first start after a deploy can be slow, and the first requests may return 504 until
it finishes. Check with:

```
curl https://cs345-speech-gaod26.azurewebsites.net/health
az webapp log tail --resource-group cs345-speech-rg --name cs345-speech-gaod26
```

### Part G7: alert rule

Created in the Azure Portal (Application Insights cs345-insights > Alerts > Create alert rule):
rule `low-stt-confidence`, signal custom metric `stt_confidence`, condition Average < 0.8 over
5 minutes, severity 2, action group `cs345-alerts` sending an email.

### Key rotation (Track 2)

```
# Put the other key in the vault, then restart: no code change, no redeploy
az keyvault secret set --vault-name cs345-kv-gaod26 --name azure-speech-key --output none --value \
  "$(az cognitiveservices account keys list --name cs345-speech --resource-group cs345-speech-rg --query key2 --output tsv)"
az webapp restart --name cs345-speech-gaod26 --resource-group cs345-speech-rg

# Then invalidate the old key
az cognitiveservices account keys regenerate --name cs345-speech --resource-group cs345-speech-rg \
  --key-name key1 --output none
```

### Clean up (after grading)

```
az group delete --name cs345-speech-rg --yes --no-wait
```

## Run locally

1. `pip install -r requirements.txt` (non-WAV audio uses the ffmpeg binary bundled in `imageio-ffmpeg`, installed from requirements.txt).
2. `az login` with an account that has `Key Vault Secrets User` or `Key Vault Secrets Officer` on the vault.
3. Copy `.env.example` to `.env` and fill in the non-secret values. No keys go in `.env`.
4. `python app.py` (runs on http://127.0.0.1:8000).

## Try it

```
curl https://cs345-speech-gaod26.azurewebsites.net/health
curl -X POST -F "audio=@hospital_zh.m4a" -F "language=auto" https://cs345-speech-gaod26.azurewebsites.net/process
curl -X POST -F "audio=@hospital_en.m4a" -F "language=en-US" https://cs345-speech-gaod26.azurewebsites.net/transcribe
curl -X POST -H "Content-Type: application/json" \
  -d '{"text":"I have had a fever since last night and I took two ibuprofen."}' \
  https://cs345-speech-gaod26.azurewebsites.net/analyze
curl https://cs345-speech-gaod26.azurewebsites.net/telemetry-summary
curl https://cs345-speech-gaod26.azurewebsites.net/stats
```

## Test recordings

`hospital_*.m4a` were recorded by me (the Spanish and Japanese ones read by a non-native
speaker). `native_*.mp3` were generated with Azure neural voices by `make_test_audio.py` to test
language identification with native pronunciation.

| File | Language | Confidence | Result |
|---|---|---|---|
| hospital_zh.m4a | zh-CN | 0.90 | Correct (fever 39°C, ibuprofen) |
| hospital_en.m4a | en-US | 0.79 | Correct (reschedule, December 3rd) |
| hospital_ko.m4a | ko-KR | 0.83 | Partly correct ("stomach" misheard) |
| hospital_es.m4a | es-ES | 0.56 | Partial (non-native speaker) |
| hospital_ja.m4a | ja-JP | 0.55 | Partial (non-native speaker) |

## Security

No Azure credentials or API keys are in this repository. `.env` is in `.gitignore`, and since
Track 2 it holds no keys at all.
