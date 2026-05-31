# Copyright (c) 2025 GradientM IT Consulting & Services Pvt Ltd
# All rights reserved.
"""
Azure Table Storage persistence.

Two tables:
  users   — PartitionKey="user",  RowKey=email   (password, approved, counts, login times)
  admins  — PartitionKey="admin", RowKey=email   (login_count, current_login, last_logout, etc.)

Falls back to local JSON files (users.json, admin_sessions.json) when
AZURE_STORAGE_CONNECTION_STRING is not set, so dev still works.
"""

import os
import json
import threading

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

try:
    from azure.data.tables import TableServiceClient
    _SDK_OK = True
except ImportError:
    _SDK_OK = False

CONN_STR = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
USERS_TABLE = os.getenv("AZURE_USERS_TABLE", "users")
ADMIN_TABLE = os.getenv("AZURE_ADMIN_TABLE", "admins")
USERS_PK = "user"
ADMIN_PK = "admin"

_ENABLED = bool(CONN_STR) and _SDK_OK
_lock = threading.Lock()
_clients = {}

_INT_FIELDS = {"jd_count", "resume_count", "shortlist_count", "not_shortlist_count", "login_count"}


def enabled() -> bool:
    return _ENABLED


def _get_table(name: str):
    with _lock:
        key = f"table::{name}"
        if key not in _clients:
            svc = TableServiceClient.from_connection_string(CONN_STR)
            try:
                svc.create_table(name)
            except ResourceExistsError:
                pass
            _clients[key] = svc.get_table_client(name)
        return _clients[key]


def _entity_to_dict(entity: dict) -> dict:
    out = {}
    for k, v in entity.items():
        if k in ("PartitionKey", "RowKey", "Timestamp", "etag", "odata.etag"):
            continue
        if k in _INT_FIELDS and v is not None:
            try:
                v = int(v)
            except (TypeError, ValueError):
                v = 0
        out[k] = v
    return out


def _dict_to_entity(pk: str, rk: str, data: dict) -> dict:
    entity = {"PartitionKey": pk, "RowKey": rk}
    for k, v in data.items():
        if v is None:
            entity[k] = ""
        elif isinstance(v, (str, int, bool, float)):
            entity[k] = v
        else:
            entity[k] = json.dumps(v)
    return entity


# ---------- Users ----------

def load_users() -> dict:
    if not _ENABLED:
        return _json_load("users.json", {})
    client = _get_table(USERS_TABLE)
    users = {}
    for entity in client.query_entities(f"PartitionKey eq '{USERS_PK}'"):
        users[entity["RowKey"]] = _entity_to_dict(entity)
    return users


def save_users(users_data: dict) -> None:
    if not _ENABLED:
        _json_save("users.json", users_data)
        return
    client = _get_table(USERS_TABLE)
    existing = {e["RowKey"] for e in client.query_entities(
        f"PartitionKey eq '{USERS_PK}'", select=["RowKey"])}

    for email, user in users_data.items():
        client.upsert_entity(_dict_to_entity(USERS_PK, email, user))

    for stale in existing - set(users_data.keys()):
        try:
            client.delete_entity(partition_key=USERS_PK, row_key=stale)
        except ResourceNotFoundError:
            pass


# ---------- Users: single-row fast path ----------

def get_user(email: str):
    """Single-row lookup. Returns dict or None. O(1) instead of full table scan."""
    if not _ENABLED:
        return _json_load("users.json", {}).get(email)
    try:
        entity = _get_table(USERS_TABLE).get_entity(partition_key=USERS_PK, row_key=email)
        return _entity_to_dict(entity)
    except ResourceNotFoundError:
        return None


def upsert_user(email: str, user: dict) -> None:
    """Write a single user row. Avoids the full-table save_users() rewrite."""
    if not _ENABLED:
        data = _json_load("users.json", {})
        data[email] = user
        _json_save("users.json", data)
        return
    _get_table(USERS_TABLE).upsert_entity(_dict_to_entity(USERS_PK, email, user))


def delete_user(email: str) -> None:
    if not _ENABLED:
        data = _json_load("users.json", {})
        data.pop(email, None)
        _json_save("users.json", data)
        return
    try:
        _get_table(USERS_TABLE).delete_entity(partition_key=USERS_PK, row_key=email)
    except ResourceNotFoundError:
        pass


# ---------- Admin sessions ----------

def get_admin_session(email: str):
    if not _ENABLED:
        return _json_load("admin_sessions.json", {}).get(email)
    try:
        entity = _get_table(ADMIN_TABLE).get_entity(partition_key=ADMIN_PK, row_key=email)
        return _entity_to_dict(entity)
    except ResourceNotFoundError:
        return None


def upsert_admin_session(email: str, data: dict) -> None:
    if not _ENABLED:
        sessions = _json_load("admin_sessions.json", {})
        sessions[email] = data
        _json_save("admin_sessions.json", sessions)
        return
    _get_table(ADMIN_TABLE).upsert_entity(_dict_to_entity(ADMIN_PK, email, data))




def load_admin_sessions() -> dict:
    if not _ENABLED:
        return _json_load("admin_sessions.json", {})
    client = _get_table(ADMIN_TABLE)
    sessions = {}
    for entity in client.query_entities(f"PartitionKey eq '{ADMIN_PK}'"):
        sessions[entity["RowKey"]] = _entity_to_dict(entity)
    return sessions


def save_admin_sessions(sessions: dict) -> None:
    if not _ENABLED:
        _json_save("admin_sessions.json", sessions)
        return
    client = _get_table(ADMIN_TABLE)
    existing = {e["RowKey"] for e in client.query_entities(
        f"PartitionKey eq '{ADMIN_PK}'", select=["RowKey"])}

    for email, data in sessions.items():
        client.upsert_entity(_dict_to_entity(ADMIN_PK, email, data))

    for stale in existing - set(sessions.keys()):
        try:
            client.delete_entity(partition_key=ADMIN_PK, row_key=stale)
        except ResourceNotFoundError:
            pass


# ---------- Local JSON fallback ----------

def _json_load(path: str, default):
    try:
        with open(path, "r") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def _json_save(path: str, data) -> None:
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
