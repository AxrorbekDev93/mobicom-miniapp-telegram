"""Optional, read-only connection to the connector's existing database."""
import json
from pathlib import Path

def configure(databases):
    path = Path('/etc/mobicom/purchase-history-reader.json')
    if path.exists():
        databases['purchase_history'] = {
            'ENGINE': 'django.db.backends.postgresql',
            **json.loads(path.read_text()),
            'CONN_MAX_AGE': 60,
            'OPTIONS': {'connect_timeout': 2, 'options': '-c default_transaction_read_only=on -c statement_timeout=2000'},
        }
