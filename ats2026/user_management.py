from azure.data.tables import TableServiceClient, TableEntity
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
import os
import hashlib
import threading
import time
import uuid
from datetime import datetime, date
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Short-lived per-process cache of the users table. Auth/admin pages all
# scanned the full table on every request; this collapses repeat reads into
# one network round-trip within the TTL window.
_USERS_CACHE_TTL = float(os.getenv("ATS_USERS_CACHE_TTL", "15"))
_users_cache_lock = threading.Lock()
_users_cache = {"ts": 0.0, "rows": None}  # rows: list[dict] of _entity_to_dict


def _to_json_safe(value):
    """Coerce an Azure-SDK value into something json.dumps can handle."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    try:
        return str(value)
    except Exception:
        return None


def _entity_to_dict(entity) -> dict:
    """Flatten an Azure TableEntity into a plain dict of JSON-safe values."""
    if entity is None:
        return {}
    out = {}
    try:
        for k, v in entity.items():
            out[k] = _to_json_safe(v)
    except Exception:
        pass
    # Preserve PartitionKey/RowKey explicitly in case .items() skipped system fields
    try:
        if "PartitionKey" not in out and getattr(entity, "partition_key", None) is not None:
            out["PartitionKey"] = entity.partition_key
        if "RowKey" not in out and getattr(entity, "row_key", None) is not None:
            out["RowKey"] = entity.row_key
    except Exception:
        pass
    return out

class UserManager:
    def __init__(self):
        self.connection_string = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
        if not self.connection_string:
            raise RuntimeError("AZURE_STORAGE_CONNECTION_STRING is not set")
        self.table_service = TableServiceClient.from_connection_string(self.connection_string)
        self.table_name = "users"
        # Log which account we're bound to so it's easy to confirm register vs.
        # admin-panel are pointed at the same storage.
        try:
            acct = self.connection_string.split("AccountName=", 1)[1].split(";", 1)[0]
            logger.info(f"UserManager bound to Azure Table '{self.table_name}' on account '{acct}'")
        except Exception:
            pass
        self._create_table_if_not_exists()
        self._seed_super_admin_if_missing()

    def _create_table_if_not_exists(self):
        try:
            self.table_service.create_table(self.table_name)
            logger.info(f"Created table: {self.table_name}")
        except ResourceExistsError:
            logger.info(f"Table {self.table_name} already exists")

    def _seed_super_admin_if_missing(self):
        """Ensure a bootstrap super-admin row exists in the users table.

        Runs on every start. Credentials come from SUPER_ADMIN_USERNAME /
        SUPER_ADMIN_PASSWORD (defaults: admin / admin123). Idempotent —
        does nothing if a row for that username already exists.
        """
        username = os.getenv("SUPER_ADMIN_USERNAME", "admin")
        password = os.getenv("SUPER_ADMIN_PASSWORD", "admin123")
        email = os.getenv("SUPER_ADMIN_EMAIL", f"{username}@hourlyrecruit.local")
        try:
            if self.get_user_by_username(username):
                return
            seed = TableEntity()
            seed["PartitionKey"] = "user"
            seed["RowKey"] = str(uuid.uuid4())
            seed["username"] = username
            seed["email"] = email
            seed["password_hash"] = self._hash_password(password)
            seed["full_name"] = "Super Administrator"
            seed["status"] = "approved"
            seed["role"] = "super_admin"
            seed["product"] = "ats"
            seed["created_at"] = datetime.utcnow().isoformat()
            seed["approved_at"] = datetime.utcnow().isoformat()
            seed["approved_by"] = "system"
            self.table_service.get_table_client(self.table_name).create_entity(seed)
            logger.info(f"Seeded super_admin user '{username}' into '{self.table_name}'")
        except Exception as e:
            logger.warning(f"Could not seed super_admin user: {e}")
    
    def _hash_password(self, password):
        return hashlib.sha256(password.encode()).hexdigest()

    def _all_users_cached(self, force_refresh=False):
        """Return every user row as a list of dicts, served from cache.

        Any write path (register/approve/reject/role/password) must call
        `_invalidate_users_cache()` so the next read picks up the change.
        """
        with _users_cache_lock:
            if (not force_refresh
                    and _users_cache["rows"] is not None
                    and (time.time() - _users_cache["ts"]) < _USERS_CACHE_TTL):
                return _users_cache["rows"]
        try:
            table_client = self.table_service.get_table_client(self.table_name)
            rows = [_entity_to_dict(e) for e in table_client.list_entities()]
        except Exception as e:
            logger.error(f"Error listing users (cache refresh): {e}")
            return _users_cache["rows"] or []
        with _users_cache_lock:
            _users_cache["rows"] = rows
            _users_cache["ts"] = time.time()
        return rows

    def _invalidate_users_cache(self):
        with _users_cache_lock:
            _users_cache["rows"] = None
            _users_cache["ts"] = 0.0
    
    def register_user(self, username, email, password, full_name):
        """Register a new user (pending approval)"""
        try:
            # Check if user already exists
            if self.get_user_by_username(username) or self.get_user_by_email(email):
                return False, "User already exists"
            
            user_entity = TableEntity()
            user_entity["PartitionKey"] = "user"
            user_entity["RowKey"] = str(uuid.uuid4())
            user_entity["username"] = username
            user_entity["email"] = email
            user_entity["password_hash"] = self._hash_password(password)
            user_entity["full_name"] = full_name
            user_entity["status"] = "pending"  # pending, approved, rejected
            user_entity["role"] = "recruiter"  # recruiter, hiring_manager, super_admin
            user_entity["product"] = "ats"
            user_entity["created_at"] = datetime.utcnow().isoformat()
            user_entity["approved_at"] = None
            user_entity["approved_by"] = None
            
            self.table_service.get_table_client(self.table_name).create_entity(user_entity)
            self._invalidate_users_cache()
            logger.info(f"Registered user '{username}' <{email}> with status=pending")
            return True, "Registration successful. Awaiting admin approval."

        except Exception as e:
            logger.exception("Registration error")
            return False, f"Registration failed: {e}"

    def get_user_by_username(self, username):
        """Get user by username (served from cached users list)."""
        if not username:
            return None
        for row in self._all_users_cached():
            if row.get("username") == username:
                return row
        return None

    def get_user_by_email(self, email):
        """Get user by email (served from cached users list)."""
        if not email:
            return None
        for row in self._all_users_cached():
            if row.get("email") == email:
                return row
        return None
    
    def authenticate_user(self, username, password):
        """Authenticate user login"""
        user = self.get_user_by_username(username)
        if user and user["status"] == "approved":
            if user["password_hash"] == self._hash_password(password):
                return True, user
        return False, None
    
    def get_pending_users(self):
        """Get ATS pending users for admin approval (served from cache).

        Only returns rows that belong to the ATS product. Rows without an
        explicit `product` tag are inferred: a `status` field means ATS
        (legacy ATS row); an `approved` field with no `status` means TalentWiz
        and is excluded.
        """
        try:
            all_rows = self._all_users_cached()
            pending = []
            for row in all_rows:
                product = (row.get("product") or "").lower()
                status = row.get("status")
                if product == "talentwiz":
                    continue
                if not product and status is None and "approved" in row:
                    continue
                if status == "pending":
                    pending.append(row)
            logger.info(f"get_pending_users: {len(pending)} pending of {len(all_rows)} total")
            return pending
        except Exception as e:
            logger.exception("Error getting pending users")
            return []

    def approve_user(self, user_id, admin_username):
        """Approve a pending user"""
        try:
            table_client = self.table_service.get_table_client(self.table_name)
            entity = table_client.get_entity("user", user_id)
            entity["status"] = "approved"
            entity["approved_at"] = datetime.utcnow().isoformat()
            entity["approved_by"] = admin_username
            table_client.update_entity(entity)
            self._invalidate_users_cache()
            return True
        except Exception as e:
            logger.error(f"Error approving user: {e}")
            return False

    def update_password(self, email, new_password):
        try:
            user = self.get_user_by_email(email)
            if not user:
                return False
            table_client = self.table_service.get_table_client(self.table_name)
            entity = table_client.get_entity(user["PartitionKey"], user["RowKey"])
            entity["password_hash"] = self._hash_password(new_password)
            table_client.update_entity(entity)
            self._invalidate_users_cache()
            return True
        except Exception as e:
            logger.error(f"Error updating password: {e}")
            return False

    def set_user_role(self, user_id, role):
        """Set role for an existing user. role: recruiter | hiring_manager | super_admin"""
        if role not in ("recruiter", "hiring_manager", "super_admin"):
            return False
        try:
            table_client = self.table_service.get_table_client(self.table_name)
            entity = table_client.get_entity("user", user_id)
            entity["role"] = role
            table_client.update_entity(entity)
            self._invalidate_users_cache()
            return True
        except Exception as e:
            logger.error(f"Error setting role: {e}")
            return False

    def list_all_users(self):
        return list(self._all_users_cached())

    def reject_user(self, user_id, admin_username):
        """Reject a pending user"""
        try:
            table_client = self.table_service.get_table_client(self.table_name)
            entity = table_client.get_entity("user", user_id)
            entity["status"] = "rejected"
            entity["approved_at"] = datetime.utcnow().isoformat()
            entity["approved_by"] = admin_username
            table_client.update_entity(entity)
            self._invalidate_users_cache()
            return True
        except Exception as e:
            logger.error(f"Error rejecting user: {e}")
            return False

# Initialize user manager
user_manager = UserManager()