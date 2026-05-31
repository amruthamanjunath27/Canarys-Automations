"""Bootstrap everything the ATS needs inside a fresh Azure Storage account.

Creates (idempotently — safe to re-run):
  Blob containers: <AZURE_STORAGE_CONTAINER_NAME>, resumes, reports
  Tables:          users, candidates, jobs, mappings
  Placeholder blobs: hr_data/.keep so the virtual folder shows in the portal

Usage (standalone):
    python bootstrap_storage.py

Usage (automatic): imported and run from app.py on startup.
"""
from __future__ import annotations

import os
import logging
from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("bootstrap_storage")
if not log.handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


# What we want to exist in the storage account on first boot.
BLOB_CONTAINERS = [
    os.getenv("AZURE_STORAGE_CONTAINER_NAME", "hourlyrecruit1"),
    "resumes",
    "reports",
]
TABLES = [
    "users",
    "candidates",
    "jobs",
    "mappings",
]
MARKER_BLOBS = [
    # (container, blob_name) — zero-byte placeholders so virtual folders show
    # up in the Azure Portal blob browser.
    (os.getenv("AZURE_STORAGE_CONTAINER_NAME", "hourlyrecruit1"), "hr_data/.keep"),
    ("reports", ".keep"),
    ("resumes", ".keep"),
]


def _connection_string() -> str:
    cs = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
    if not cs:
        raise RuntimeError("AZURE_STORAGE_CONNECTION_STRING is not set")
    return cs


def _account_name(cs: str) -> str:
    try:
        return cs.split("AccountName=", 1)[1].split(";", 1)[0]
    except Exception:
        return "<unknown>"


def ensure_blob_containers(cs: str) -> dict:
    """Create each container in BLOB_CONTAINERS if missing."""
    from azure.storage.blob import BlobServiceClient
    from azure.core.exceptions import ResourceExistsError

    svc = BlobServiceClient.from_connection_string(cs)
    result = {}
    for name in BLOB_CONTAINERS:
        try:
            svc.create_container(name)
            log.info("Created blob container '%s'", name)
            result[name] = "created"
        except ResourceExistsError:
            log.info("Blob container '%s' already exists", name)
            result[name] = "exists"
        except Exception as e:
            log.warning("Failed to create container '%s': %s", name, e)
            result[name] = f"error: {e}"
    return result


def ensure_marker_blobs(cs: str) -> dict:
    """Drop zero-byte marker blobs so virtual folders show in the portal."""
    from azure.storage.blob import BlobServiceClient

    svc = BlobServiceClient.from_connection_string(cs)
    result = {}
    for container, blob_name in MARKER_BLOBS:
        key = f"{container}/{blob_name}"
        try:
            bc = svc.get_blob_client(container=container, blob=blob_name)
            if bc.exists():
                result[key] = "exists"
                continue
            bc.upload_blob(b"", overwrite=False)
            log.info("Created marker blob '%s'", key)
            result[key] = "created"
        except Exception as e:
            log.warning("Failed to create marker blob '%s': %s", key, e)
            result[key] = f"error: {e}"
    return result


def ensure_tables(cs: str) -> dict:
    """Create each table in TABLES if missing."""
    from azure.data.tables import TableServiceClient
    from azure.core.exceptions import ResourceExistsError

    svc = TableServiceClient.from_connection_string(cs)
    result = {}
    for name in TABLES:
        try:
            svc.create_table(name)
            log.info("Created table '%s'", name)
            result[name] = "created"
        except ResourceExistsError:
            log.info("Table '%s' already exists", name)
            result[name] = "exists"
        except Exception as e:
            log.warning("Failed to create table '%s': %s", name, e)
            result[name] = f"error: {e}"
    return result


def bootstrap() -> dict:
    """Idempotent one-shot bootstrap. Returns a summary dict."""
    cs = _connection_string()
    account = _account_name(cs)
    log.info("Bootstrapping Azure Storage on account '%s'", account)
    summary = {
        "account": account,
        "containers": ensure_blob_containers(cs),
        "tables": ensure_tables(cs),
        "markers": ensure_marker_blobs(cs),
    }
    log.info("Bootstrap complete for '%s'", account)
    return summary


if __name__ == "__main__":
    import json
    print(json.dumps(bootstrap(), indent=2))
