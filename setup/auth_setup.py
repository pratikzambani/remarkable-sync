#!/usr/bin/env python3
"""One-time OAuth setup: opens browser for consent, stores credentials in Secret Manager."""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google.cloud import secretmanager
from google_auth_oauthlib.flow import InstalledAppFlow

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

PROJECT_ID = os.environ.get("GCP_PROJECT_ID")
SECRET_ID = os.environ.get("SECRET_ID", "remarkable-sync-oauth")

if not PROJECT_ID:
    print("ERROR: GCP_PROJECT_ID not set. Add it to .env file.")
    sys.exit(1)

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/drive.file",
]


def main():
    client_secret_path = Path("client_secret.json")
    if not client_secret_path.exists():
        print("ERROR: client_secret.json not found in current directory.")
        print("Download it from Cloud Console → APIs & Services → Credentials")
        sys.exit(1)

    # Run OAuth consent flow
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_path), SCOPES)
    creds = flow.run_local_server(port=8080)

    # Read client secret to extract client_id and client_secret
    with open(client_secret_path) as f:
        client_config = json.load(f)
    installed = client_config["installed"]

    # Bundle everything into one secret
    secret_data = json.dumps({
        "client_id": installed["client_id"],
        "client_secret": installed["client_secret"],
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
    })

    # Store in Secret Manager
    sm = secretmanager.SecretManagerServiceClient()
    secret_path = f"projects/{PROJECT_ID}/secrets/{SECRET_ID}"

    # Create secret if it doesn't exist
    try:
        sm.get_secret(request={"name": secret_path})
    except Exception:
        sm.create_secret(request={
            "parent": f"projects/{PROJECT_ID}",
            "secret_id": SECRET_ID,
            "secret": {"replication": {"automatic": {}}},
        })

    # Add secret version
    sm.add_secret_version(request={
        "parent": secret_path,
        "payload": {"data": secret_data.encode("utf-8")},
    })

    print("OAuth credentials stored in Secret Manager successfully.")
    print(f"Secret: {secret_path}")


if __name__ == "__main__":
    main()
