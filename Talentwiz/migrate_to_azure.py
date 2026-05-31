# Copyright (c) 2025 GradientM IT Consulting & Services Pvt Ltd
"""
One-shot migration: push existing users.json + admin_sessions.json
into Azure Table Storage (users) and Azure File Share (admin).

Usage:
  set AZURE_STORAGE_CONNECTION_STRING=...   (do NOT commit)
  python migrate_to_azure.py
"""

import json
import os
from dotenv import load_dotenv

load_dotenv()  # MUST load .env before importing azure_store (reads env at import time)

from utils import azure_store


def _load(path):
    try:
        with open(path, "r") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def main():
    if not azure_store.enabled():
        raise SystemExit("AZURE_STORAGE_CONNECTION_STRING not set or Azure SDK missing.")

    users = _load("users.json")
    if users:
        azure_store.save_users(users)
        print(f"Migrated {len(users)} users to Azure Table '{azure_store.USERS_TABLE}'.")
    else:
        print("No users.json found — skipped.")

    admin = _load("admin_sessions.json")
    if admin is not None:
        azure_store.save_admin_sessions(admin)
        print(f"Migrated {len(admin)} admin session rows to Azure Table '{azure_store.ADMIN_TABLE}'.")
    else:
        print("No admin_sessions.json found — skipped.")


if __name__ == "__main__":
    main()
