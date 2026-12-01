# telemetry.py — import this FIRST in your app.py or main.py
from azure.monitor.opentelemetry import configure_azure_monitor

def init_telemetry(connection_string):
    """Call this before any other setup in your application.
    Part I Track 2: the connection string is read from Azure Key Vault by app.py and passed in."""
    if not connection_string:
        raise ValueError("Application Insights connection string is missing")
    configure_azure_monitor(connection_string=connection_string)
    print("Application Insights initialized.")
