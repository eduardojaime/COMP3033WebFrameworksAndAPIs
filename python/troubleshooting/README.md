# PostgreSQL connection troubleshooting

## What the tests showed

From campus Wi-Fi with the VPN disconnected:

- DNS resolved `aws-1-ca-central-1.pooler.supabase.com`, and TCP connections to port 5432 succeeded from both PowerShell and Python.
- The normal SQLAlchemy/psycopg connection timed out. Setting `sslmode=require` also timed out.
- A diagnostic `SELECT 1` succeeded with `sslmode=disable`.

This narrows the observed difference to PostgreSQL TLS negotiation: the endpoint is reachable and accepted a database login without TLS, but the TLS-enabled connection did not complete. It does not establish whether the cause is campus network handling or the endpoint's TLS behavior. The VS Code extension's 15-second timeout is consistent with the TLS-enabled failure.

## Run the isolated test

All files and configuration for this test live in this folder. In PowerShell, change to `python\troubleshooting`, then create and activate a virtual environment and install its dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Set `DATABASE_URL` in a `.env` file beside `test_connection.py` (or in the process environment). Use the PostgreSQL URL format `postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE`; URL-encode special characters in the username or password.

Run the TLS-required test:

```powershell
python .\test_connection.py
```

To run both tests, including the unencrypted diagnostic:

```powershell
python .\test_connection.py --include-insecure
```

The script asks you to type `DISABLE SSL` before attempting the unencrypted connection. That connection does not protect database traffic in transit; use it only as a controlled diagnostic, never as the application's normal configuration. The script does not print the URL or password.

Keep TLS enabled for normal use. If the TLS-required test still times out while the TLS-disabled test succeeds, ask Georgian College IT or the database provider to investigate PostgreSQL TLS negotiation to the pooler on port 5432. Share error messages only after checking that they contain no credentials.

## Optional demo-app diagnostic

To check the demo app with TLS disabled, temporarily edit [the demo's `connection.py`](../lesson12/db/connection.py). Add `make_url` to the SQLAlchemy engine import:

```python
from sqlalchemy.engine import make_url
```

Replace:

```python
engine = create_engine(DATABASE_URL)
```

with:

```python
engine = create_engine(
    make_url(DATABASE_URL).update_query_dict({"sslmode": "disable"})
)
```

Restart the demo app and make one controlled connection attempt. This disables encryption for all database traffic from that app, not just the test query. Do not use this setting for normal development, commit it, or deploy it; revert the change immediately after the diagnostic.
