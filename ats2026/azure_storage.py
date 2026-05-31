import os
import hashlib
import pandas as pd
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from azure.storage.blob import BlobServiceClient, BlobClient, ContainerClient
from config import AZURE_STORAGE_CONNECTION_STRING, AZURE_STORAGE_CONTAINER_NAME

# Per-process TTL cache. Every page load used to re-download every HR JSON
# blob + re-list the container; cache lets repeat requests hit memory.
# Invalidated on writes (upload_hr_data).
_CACHE_TTL = float(os.getenv("ATS_AZURE_CACHE_TTL", "30"))
_cache_lock = threading.Lock()
_cache = {
    "hr_data": {"ts": 0.0, "value": None},       # dict: hr_name -> hr_data
    "blob_names": {"ts": 0.0, "value": None},    # set of blob names
    "all_candidates": {"ts": 0.0, "value": None},
    "last_reconcile": 0.0,                        # prune runs at most every 5 min
}

def _cache_get(key):
    entry = _cache.get(key)
    if not entry or entry["value"] is None:
        return None
    if (time.time() - entry["ts"]) > _CACHE_TTL:
        return None
    return entry["value"]

def _cache_set(key, value):
    _cache[key] = {"ts": time.time(), "value": value}

def _cache_invalidate(*keys):
    with _cache_lock:
        for k in (keys or ("hr_data", "blob_names", "all_candidates")):
            if k in _cache:
                _cache[k] = {"ts": 0.0, "value": None}

class AzureBlobStorage:
    def __init__(self):
        self.connection_string = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
        self.container_name = os.getenv("AZURE_STORAGE_CONTAINER_NAME")
        self.blob_service_client = None
        self.container_client = None
        self._initialize_client()
    
    def _initialize_client(self):
        """Initialize Azure Blob Storage client and container."""
        try:
            self.blob_service_client = BlobServiceClient.from_connection_string(self.connection_string)
            self.container_client = self.blob_service_client.get_container_client(self.container_name)

            # Create container only if it doesn't exist
            if not self.container_client.exists():
                self.container_client.create_container()
                print(f"Container '{self.container_name}' created on account '{self.blob_service_client.account_name}'.")
            else:
                print(f"Container '{self.container_name}' already exists on account '{self.blob_service_client.account_name}'.")

            # Ensure the hr_data/ prefix is visible in the portal by dropping a
            # zero-byte marker blob. Safe to re-run; won't overwrite real data.
            try:
                marker = self.container_client.get_blob_client("hr_data/.keep")
                if not marker.exists():
                    marker.upload_blob(b"", overwrite=False)
                    print(f"Created marker blob 'hr_data/.keep' in '{self.container_name}'")
            except Exception as marker_err:
                print(f"(non-fatal) could not create hr_data marker: {marker_err}")
        except Exception as e:
            print(f"Error initializing Azure Blob Storage: {e}")
            raise

    def upload_resume(self, file_content: bytes, file_name: str) -> str:
        """Upload a resume file to Azure Blob Storage and return its URL.

        Blob name is content-addressed: `<md5>_<filename>`. Identical bytes
        always map to the same blob, so re-uploading the same resume (even
        from a different HR with different parsed email) does NOT create a
        duplicate in storage — we just return the existing URL.
        """
        try:
            digest = hashlib.md5(file_content).hexdigest()
            blob_name = f"{digest}_{file_name}"
            blob_client = self.container_client.get_blob_client(blob_name)
            if not blob_client.exists():
                blob_client.upload_blob(file_content, overwrite=False)
            blob_url = f"https://{self.blob_service_client.account_name}.blob.core.windows.net/{self.container_name}/{blob_name}"
            return blob_url
        except Exception as e:
            print(f"Error uploading resume: {e}")
            raise

    def download_resume(self, file_name: str) -> bytes:
        """Download a resume file from Azure Blob Storage."""
        try:
            blob_client = self.container_client.get_blob_client(file_name)
            blob_data = blob_client.download_blob()
            return blob_data.readall()
        except Exception as e:
            print(f"Error downloading resume: {e}")
            raise

    def delete_resume(self, file_name: str) -> bool:
        """Delete a resume file from Azure Blob Storage."""
        try:
            blob_client = self.container_client.get_blob_client(file_name)
            blob_client.delete_blob()
            return True
        except Exception as e:
            print(f"Error deleting resume: {e}")
            return False

    def list_resumes(self) -> list:
        """List all resumes in the Azure container."""
        try:
            blobs = self.container_client.list_blobs()
            return [blob.name for blob in blobs]
        except Exception as e:
            print(f"Error listing resumes: {e}")
            return []

    def resume_exists(self, file_name: str) -> bool:
        """Check if a specific resume file exists in Azure Blob Storage."""
        try:
            blob_client = self.container_client.get_blob_client(file_name)
            return blob_client.exists()
        except Exception as e:
            print(f"Error checking resume existence: {e}")
            return False

    def upload_excel_dataframe(self, df: pd.DataFrame, file_name: str) -> str:
        """Upload a pandas DataFrame as Excel file to Azure Blob Storage."""
        try:
            # Create Excel file in memory
            excel_buffer = BytesIO()
            with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
                df.to_excel(writer, index=False, sheet_name='Data')
            excel_buffer.seek(0)
            
            # Upload to Azure
            blob_client = self.container_client.get_blob_client(file_name)
            blob_client.upload_blob(excel_buffer.getvalue(), overwrite=True)
            
            blob_url = f"https://{self.blob_service_client.account_name}.blob.core.windows.net/{self.container_name}/{file_name}"
            return blob_url
        except Exception as e:
            print(f"Error uploading Excel file: {e}")
            raise

    def upload_excel_file(self, file_path: str, blob_name: str = None) -> str:
        """Upload an existing Excel file to Azure Blob Storage."""
        try:
            if blob_name is None:
                blob_name = os.path.basename(file_path)
            
            with open(file_path, 'rb') as file:
                blob_client = self.container_client.get_blob_client(blob_name)
                blob_client.upload_blob(file, overwrite=True)
            
            blob_url = f"https://{self.blob_service_client.account_name}.blob.core.windows.net/{self.container_name}/{blob_name}"
            return blob_url
        except Exception as e:
            print(f"Error uploading Excel file: {e}")
            raise

    def download_excel_as_dataframe(self, file_name: str) -> pd.DataFrame:
        """Download Excel file from Azure and return as pandas DataFrame."""
        try:
            blob_client = self.container_client.get_blob_client(file_name)
            blob_data = blob_client.download_blob()
            excel_buffer = BytesIO(blob_data.readall())
            df = pd.read_excel(excel_buffer)
            return df
        except Exception as e:
            print(f"Error downloading Excel file: {e}")
            raise

    def upload_hr_data(self, hr_data: dict, hr_name: str) -> str:
        """Upload HR data as JSON to Azure Blob Storage."""
        try:
            blob_name = f"hr_data/{hr_name}.json"
            json_data = json.dumps(hr_data, indent=2, default=str)
            blob_client = self.container_client.get_blob_client(blob_name)
            blob_client.upload_blob(json_data.encode('utf-8'), overwrite=True)
            _cache_invalidate()
            return f"https://{self.blob_service_client.account_name}.blob.core.windows.net/{self.container_name}/{blob_name}"
        except Exception as e:
            print(f"Error uploading HR data: {e}")
            raise

    def download_hr_data(self, hr_name: str) -> dict:
        """Download HR data from Azure Blob Storage."""
        try:
            blob_name = f"hr_data/{hr_name}.json"
            blob_client = self.container_client.get_blob_client(blob_name)
            blob_data = blob_client.download_blob()
            return json.loads(blob_data.readall().decode('utf-8'))
        except Exception as e:
            return {'candidates': [], 'stats': {'total_resumes': 0, 'last_upload': None}}

    def list_all_hr_data(self) -> dict:
        """List all HR data from Azure Blob Storage.

        Cached in-process for _CACHE_TTL seconds and fetched in parallel to
        cut page-load latency (every HR JSON used to be downloaded serially).
        """
        cached = _cache_get("hr_data")
        if cached is not None:
            return cached
        try:
            hr_blob_names = [
                b.name for b in self.container_client.list_blobs(name_starts_with="hr_data/")
                if b.name.endswith(".json")
            ]

            def _load(blob_name: str):
                try:
                    bc = self.container_client.get_blob_client(blob_name)
                    raw = bc.download_blob().readall().decode("utf-8").strip()
                    if not raw:
                        return None
                    hr_name = blob_name.replace("hr_data/", "").replace(".json", "")
                    return hr_name, json.loads(raw)
                except Exception as per_blob_err:
                    print(f"Error reading HR blob '{blob_name}': {per_blob_err}")
                    return None

            all_hr_data = {}
            if hr_blob_names:
                # Parallelize downloads; 8 concurrent is plenty for a typical tenant.
                max_workers = min(8, len(hr_blob_names))
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    for result in pool.map(_load, hr_blob_names):
                        if result is not None:
                            hr_name, data = result
                            all_hr_data[hr_name] = data

            with _cache_lock:
                _cache_set("hr_data", all_hr_data)
            return all_hr_data
        except Exception as e:
            print(f"Error listing HR data: {e}")
            return {}

# Global instance to import in app.py
azure_storage = AzureBlobStorage()

def get_azure_storage():
    """Get the global Azure storage instance."""
    return azure_storage

# Helper functions for HR data management
def save_hr_candidate(hr_name: str, candidate_data: dict) -> str:
    """Save candidate data to HR's Azure blob."""
    try:
        hr_data = azure_storage.download_hr_data(hr_name)
        hr_data['candidates'].append(candidate_data)
        hr_data['stats']['total_resumes'] = len(hr_data['candidates'])
        hr_data['stats']['last_upload'] = candidate_data.get('uploaded_at')
        return azure_storage.upload_hr_data(hr_data, hr_name)
    except Exception as e:
        print(f"Error saving HR candidate: {e}")
        raise

def _blob_name_from_url(url: str, container_name: str) -> str:
    """Extract the blob name from a full blob URL, or '' if it can't be parsed."""
    if not url or not container_name:
        return ''
    marker = f"/{container_name}/"
    idx = url.find(marker)
    if idx < 0:
        return ''
    return url[idx + len(marker):]


def get_all_candidates_from_azure() -> list:
    """Get all candidates from all HR data in Azure.

    Cached in-process (TTL) so the many endpoints that call this per page
    load don't re-download every HR JSON blob from Azure every time.

    Reconciles each HR's JSON index against the actual blobs in the
    container: if a candidate's resume blob has been deleted directly from
    Azure, drop the candidate from the list AND persist the pruned index
    back. Reconcile runs at most every 5 minutes since it's purely
    self-healing — no correctness impact on steady-state reads.
    """
    cached = _cache_get("all_candidates")
    if cached is not None:
        return cached

    try:
        all_hr_data = azure_storage.list_all_hr_data()

        now = time.time()
        should_reconcile = (now - _cache.get("last_reconcile", 0.0)) > 300  # 5 min

        existing_blobs = None
        if should_reconcile:
            cached_names = _cache_get("blob_names")
            if cached_names is not None:
                existing_blobs = cached_names
            else:
                try:
                    existing_blobs = {b.name for b in azure_storage.container_client.list_blobs()}
                    with _cache_lock:
                        _cache_set("blob_names", existing_blobs)
                except Exception as list_err:
                    print(f"Reconcile: could not list blobs, skipping prune: {list_err}")
                    existing_blobs = None

        all_candidates = []
        for hr_name, hr_data in all_hr_data.items():
            original = hr_data.get('candidates', []) or []

            if existing_blobs is None:
                kept = original
            else:
                kept = []
                for c in original:
                    name = _blob_name_from_url(c.get('blob_url') or '', azure_storage.container_name)
                    if name and name not in existing_blobs:
                        continue
                    kept.append(c)

            if existing_blobs is not None and len(kept) != len(original):
                try:
                    hr_data['candidates'] = kept
                    hr_data.setdefault('stats', {})['total_resumes'] = len(kept)
                    azure_storage.upload_hr_data(hr_data, hr_name)
                except Exception as write_err:
                    print(f"Reconcile: could not persist pruned HR data for '{hr_name}': {write_err}")

            for candidate in kept:
                candidate['uploaded_by'] = hr_name
                all_candidates.append(candidate)

        if should_reconcile:
            _cache["last_reconcile"] = now
        with _cache_lock:
            _cache_set("all_candidates", all_candidates)
        return all_candidates
    except Exception as e:
        print(f"Error getting candidates from Azure: {e}")
        return []
