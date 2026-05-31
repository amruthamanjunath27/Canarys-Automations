# Quick diagnostic for Azure Table persistence.
import os
from dotenv import load_dotenv

load_dotenv()

from utils import azure_store

print("AZURE_STORAGE_CONNECTION_STRING set?:", bool(os.getenv("AZURE_STORAGE_CONNECTION_STRING")))
print("azure_store.enabled():", azure_store.enabled())
print("USERS_TABLE :", azure_store.USERS_TABLE)
print("ADMIN_TABLE :", azure_store.ADMIN_TABLE)

if not azure_store.enabled():
    raise SystemExit("Azure disabled — env var missing or azure-data-tables not installed.")

users = azure_store.load_users()
print(f"\nUsers in Azure Table '{azure_store.USERS_TABLE}': {len(users)}")
for email, u in list(users.items())[:5]:
    print(f"  {email}  login_count={u.get('login_count', 0)}  approved={u.get('approved')}")

admins = azure_store.load_admin_sessions()
print(f"\nAdmins in Azure Table '{azure_store.ADMIN_TABLE}': {len(admins)}")
for email, a in admins.items():
    print(f"  {email}  login_count={a.get('login_count', 0)}  last_login={a.get('last_login')}")
