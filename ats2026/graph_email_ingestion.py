"""Microsoft Graph API based email ingestion (replaces basic-auth IMAP).
Uses OAuth2 client credentials flow with an Azure AD App Registration that has
the application permission `Mail.ReadWrite` granted by an admin.

Required .env vars:
    GRAPH_TENANT_ID       — your Azure AD tenant id (or 'common')
    GRAPH_CLIENT_ID       — App registration client id
    GRAPH_CLIENT_SECRET   — App registration client secret
    GRAPH_MAILBOX         — mailbox to read (e.g. talent.aligner@gradientm.com)
"""
import os
import base64
import requests
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()

ALLOWED_EXT = ('.pdf', '.docx', '.doc', '.txt', '.html', '.htm', '.rtf', '.odt')
GRAPH_BASE = "https://graph.microsoft.com/v1.0"


def _log(msg):
    print(f"[Graph Ingestion] {msg}", flush=True)


def _get_token():
    tenant = os.getenv("GRAPH_TENANT_ID")
    client_id = os.getenv("GRAPH_CLIENT_ID")
    secret = os.getenv("GRAPH_CLIENT_SECRET")
    _log(f"Requesting OAuth token (tenant={tenant}, client_id={client_id[:8] + '...' if client_id else 'MISSING'})")
    if not (tenant and client_id and secret):
        _log("❌ GRAPH credentials missing in .env")
        return None, "GRAPH_TENANT_ID / GRAPH_CLIENT_ID / GRAPH_CLIENT_SECRET not set in .env"
    url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
    data = {
        "client_id": client_id,
        "scope": "https://graph.microsoft.com/.default",
        "client_secret": secret,
        "grant_type": "client_credentials",
    }
    try:
        r = requests.post(url, data=data, timeout=15)
        if r.status_code != 200:
            _log(f"❌ Token request failed ({r.status_code}): {r.text[:300]}")
            return None, f"Token request failed ({r.status_code}): {r.text[:300]}"
        _log("✅ Token acquired")
        return r.json().get("access_token"), None
    except Exception as e:
        _log(f"❌ Token exception: {e}")
        return None, f"Token request exception: {e}"


def fetch_resume_attachments_graph(scan_all=False, max_messages=25):
    """Pull resume attachments via Graph API. Returns (results, diag)."""
    diag = {
        'host': 'graph.microsoft.com', 'connected': False, 'logged_in': False,
        'mailbox': None, 'total_msgs': 0, 'matched_msgs': 0,
        'attachments_found': 0, 'attachments_skipped_ext': 0, 'error': None
    }

    _log("=" * 60)
    _log(f"START email ingestion via Microsoft Graph (scan_all={scan_all})")
    mailbox = os.getenv("GRAPH_MAILBOX") or os.getenv("EMAIL_USER")
    if not mailbox:
        diag['error'] = "GRAPH_MAILBOX (or EMAIL_USER) not set"
        _log("❌ " + diag['error'])
        return [], diag
    diag['mailbox'] = mailbox
    _log(f"Mailbox: {mailbox}")

    token, err = _get_token()
    if err:
        diag['error'] = err
        return [], diag
    diag['connected'] = True
    diag['logged_in'] = True

    headers = {"Authorization": f"Bearer {token}"}

    # Build filter
    filt = "hasAttachments eq true"
    if not scan_all:
        filt = "isRead eq false and " + filt

    list_url = (f"{GRAPH_BASE}/users/{mailbox}/mailFolders/Inbox/messages"
                f"?$filter={filt}&$top={max_messages}&$select=id,subject,from,isRead,hasAttachments")

    _log(f"Listing messages: filter='{filt}' top={max_messages}")
    try:
        r = requests.get(list_url, headers=headers, timeout=20)
        if r.status_code != 200:
            diag['error'] = f"List messages failed ({r.status_code}): {r.text[:400]}"
            _log(f"❌ {diag['error']}")
            return [], diag
        messages = r.json().get("value", [])
        diag['total_msgs'] = len(messages)
        _log(f"✅ Found {len(messages)} message(s) matching filter")
    except Exception as e:
        diag['error'] = f"List exception: {e}"
        _log(f"❌ {diag['error']}")
        return [], diag

    results = []
    for idx, m in enumerate(messages, 1):
        msg_id = m.get("id")
        sender = (m.get("from", {}) or {}).get("emailAddress", {}).get("address", "")
        subject = m.get("subject", "")
        _log(f"  [{idx}/{len(messages)}] from={sender} | subject={subject[:60]}")

        try:
            ar = requests.get(
                f"{GRAPH_BASE}/users/{mailbox}/messages/{msg_id}/attachments",
                headers=headers, timeout=20
            )
            if ar.status_code != 200:
                _log(f"    ❌ attachments fetch failed ({ar.status_code})")
                continue
            attachments = ar.json().get("value", [])
            _log(f"    📎 {len(attachments)} attachment(s)")
        except Exception as e:
            _log(f"    ❌ attachment exception: {e}")
            continue

        had = False
        for a in attachments:
            if a.get("@odata.type", "").lower() != "#microsoft.graph.fileattachment":
                _log(f"      · skipping non-file attachment ({a.get('@odata.type')})")
                continue
            name = a.get("name") or "attachment.bin"
            if not name.lower().endswith(ALLOWED_EXT):
                diag['attachments_skipped_ext'] += 1
                _log(f"      · skipping {name} (unsupported extension)")
                continue
            content_b64 = a.get("contentBytes")
            if not content_b64:
                _log(f"      · skipping {name} (no content)")
                continue
            try:
                payload = base64.b64decode(content_b64)
            except Exception as e:
                _log(f"      · skipping {name} (decode failed: {e})")
                continue
            had = True
            diag['attachments_found'] += 1
            _log(f"      ✅ accepted {name} ({len(payload)} bytes)")
            results.append({
                'filename': secure_filename(name),
                'file_bytes': payload,
                'sender': sender,
                'subject': subject,
            })

        if had:
            diag['matched_msgs'] += 1
            try:
                pr = requests.patch(
                    f"{GRAPH_BASE}/users/{mailbox}/messages/{msg_id}",
                    headers={**headers, "Content-Type": "application/json"},
                    json={"isRead": True},
                    timeout=10
                )
                _log(f"    📬 marked as read ({pr.status_code})")
            except Exception as e:
                _log(f"    ⚠️  could not mark as read: {e}")

    _log(f"DONE — accepted {diag['attachments_found']} attachment(s) from {diag['matched_msgs']} message(s)")
    _log("=" * 60)
    return results, diag


def process_email_resumes_graph(upload_handler, scan_all=False):
    items, diag = fetch_resume_attachments_graph(scan_all=scan_all)
    processed = []
    for item in items:
        try:
            res = upload_handler(item['file_bytes'], item['filename'], item['sender'])
            processed.append({'filename': item['filename'], 'sender': item['sender'], 'result': res})
        except Exception as e:
            processed.append({'filename': item['filename'], 'sender': item['sender'], 'error': str(e)})
    return processed, diag
