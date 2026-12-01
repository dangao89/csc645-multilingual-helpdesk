# keyvault_secrets.py — Part I Track 2: read the app's secrets from Azure Key Vault.
# On Azure App Service the web app's system-assigned managed identity is used;
# on a laptop, DefaultAzureCredential uses the account signed in with `az login`.
# Every key comes ONLY from the vault: there is no fallback to .env or App Settings.
# Secret values are returned to the caller, never printed, logged or put in os.environ.
import os
from urllib.parse import urlparse
from azure.core.pipeline.policies import RetryPolicy
from azure.identity import DefaultAzureCredential, ManagedIdentityCredential
from azure.keyvault.secrets import SecretClient

_client = None


def key_vault_url():
    """The vault address (not a secret) from App Settings / .env. Required."""
    url = os.environ.get("AZURE_KEY_VAULT_URL")
    if not url:
        raise RuntimeError("AZURE_KEY_VAULT_URL is required (keys are only read from Azure Key Vault)")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith(".vault.azure.net"):
        raise RuntimeError("AZURE_KEY_VAULT_URL must look like https://<name>.vault.azure.net/")
    return url


def key_vault_host():
    """Just the host name, e.g. cs345-kv-gaod26.vault.azure.net (safe to log)."""
    return urlparse(key_vault_url()).hostname


def _credential():
    # WEBSITE_SITE_NAME exists only on App Service: use its managed identity explicitly there.
    if os.environ.get("WEBSITE_SITE_NAME"):
        return ManagedIdentityCredential()
    return DefaultAzureCredential()


def _get_client():
    global _client
    if _client is None:
        # Bounded retries and timeouts, so an unreachable vault fails in seconds
        # instead of hanging past App Service's startup time limit.
        retry_policy = RetryPolicy(retry_total=3, retry_connect=3, retry_read=2, retry_status=3,
                                   retry_backoff_factor=0.5, retry_backoff_max=5)
        _client = SecretClient(vault_url=key_vault_url(), credential=_credential(),
                               retry_policy=retry_policy, connection_timeout=5, read_timeout=10)
    return _client


def get_secret_value(secret_name):
    """Return one secret's value from Key Vault. On failure, print only the secret NAME,
    the exception type and the HTTP status (never Azure's raw message), then stop."""
    try:
        client = _get_client()
        # timeout=60: overall ceiling for this call, including retries and any Retry-After wait
        value = client.get_secret(secret_name, timeout=60).value
    except Exception as e:
        status = getattr(e, "status_code", None)
        print(f"KEY VAULT ERROR: secret={secret_name} type={type(e).__name__} status={status}", flush=True)
        raise RuntimeError("Key Vault startup failed") from None
    if not value:
        print(f"KEY VAULT ERROR: secret={secret_name} is empty", flush=True)
        raise RuntimeError("Key Vault startup failed")
    return value
