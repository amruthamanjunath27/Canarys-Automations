import os
import imaplib
import email
from email.header import decode_header
import threading
import time
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()

ALLOWED_EXT = ('.pdf', '.docx', '.doc', '.txt', '.html', '.htm')


def _decode(s):
    if not s:
        return ""
    parts = decode_header(s)
    out = ""
    for txt, enc in parts:
        if isinstance(txt, bytes):
            try:
                out += txt.decode(enc or 'utf-8', errors='ignore')
            except Exception:
                out += txt.decode('utf-8', errors='ignore')
        else:
            out += txt
    return out


def fetch_resume_attachments(scan_all=False):
    """Connect to IMAP, fetch emails with resume attachments.
    Returns (results, diagnostics) where diagnostics describes what happened.
    """
    diag = {'host': None, 'connected': False, 'logged_in': False,
            'mailbox': None, 'total_msgs': 0, 'matched_msgs': 0,
            'attachments_found': 0, 'attachments_skipped_ext': 0,
            'error': None}

    host = os.getenv("EMAIL_IMAP_HOST", "outlook.office365.com")
    port = int(os.getenv("EMAIL_IMAP_PORT", "993"))
    user = os.getenv("EMAIL_USER")
    password = os.getenv("EMAIL_PASSWORD")
    folder = os.getenv("EMAIL_FOLDER", "INBOX")
    diag['host'] = f"{host}:{port}"
    diag['mailbox'] = folder

    if not user or not password:
        diag['error'] = "EMAIL_USER / EMAIL_PASSWORD not configured in .env"
        print(f"[Email Ingestion] {diag['error']}")
        return [], diag

    results = []
    mail = None
    try:
        mail = imaplib.IMAP4_SSL(host, port)
        diag['connected'] = True
        mail.login(user, password)
        diag['logged_in'] = True
        mail.select(folder)

        criterion = 'ALL' if scan_all else 'UNSEEN'
        status, data = mail.search(None, criterion)
        if status != 'OK':
            diag['error'] = f"IMAP search failed: {status}"
            return [], diag

        nums = data[0].split() if data and data[0] else []
        diag['total_msgs'] = len(nums)

        for num in nums:
            status, msg_data = mail.fetch(num, '(RFC822)')
            if status != 'OK' or not msg_data or not msg_data[0]:
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            sender = _decode(msg.get('From'))
            subject = _decode(msg.get('Subject'))

            had_attachment = False
            for part in msg.walk():
                if part.get_content_maintype() == 'multipart':
                    continue
                disp = (part.get('Content-Disposition') or '')
                filename = part.get_filename()
                # Office365 sometimes omits Content-Disposition; trust filename if present
                if not filename:
                    continue
                filename = _decode(filename)
                if not filename.lower().endswith(ALLOWED_EXT):
                    diag['attachments_skipped_ext'] += 1
                    continue
                payload = part.get_payload(decode=True)
                if not payload:
                    continue
                had_attachment = True
                diag['attachments_found'] += 1
                results.append({
                    'filename': secure_filename(filename),
                    'file_bytes': payload,
                    'sender': sender,
                    'subject': subject
                })

            if had_attachment:
                diag['matched_msgs'] += 1
                try:
                    mail.store(num, '+FLAGS', '\\Seen')
                except Exception:
                    pass

    except imaplib.IMAP4.error as e:
        diag['error'] = f"IMAP error: {e}. Likely cause: app password wrong, or Authenticated SMTP/IMAP disabled at the tenant level for this mailbox."
        print(f"[Email Ingestion] {diag['error']}")
    except Exception as e:
        diag['error'] = f"{type(e).__name__}: {e}"
        print(f"[Email Ingestion] {diag['error']}")
    finally:
        try:
            if mail: mail.logout()
        except Exception:
            pass

    return results, diag


def process_email_resumes(upload_handler, scan_all=False):
    """Fetch resumes from email and pass each to upload_handler(file_bytes, filename, sender).
    Returns (processed_list, diagnostics)."""
    items, diag = fetch_resume_attachments(scan_all=scan_all)
    processed = []
    for item in items:
        try:
            res = upload_handler(item['file_bytes'], item['filename'], item['sender'])
            processed.append({'filename': item['filename'], 'sender': item['sender'], 'result': res})
        except Exception as e:
            processed.append({'filename': item['filename'], 'sender': item['sender'], 'error': str(e)})
    return processed, diag


def start_email_poller(upload_handler, interval_seconds=300):
    """Start background thread that polls inbox at interval."""
    def _loop():
        while True:
            try:
                process_email_resumes(upload_handler)
            except Exception as e:
                print(f"[Email Poller] {e}")
            time.sleep(interval_seconds)

    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    return t
