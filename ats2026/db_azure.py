import os
import sqlite3
from azure_storage import get_azure_storage, save_hr_candidate, get_all_candidates_from_azure

azure_storage = get_azure_storage()
from datetime import datetime

# Resolve DB next to this file so the path is stable regardless of the
# launcher's CWD (merged_app.py runs from the parent dir, which would
# otherwise create an empty ats.db there and lose all the tables).
DB_NAME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ats.db")

# Initialize DB and create tables if not exist
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    # Create candidates table with company and status fields
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS candidates (
            name TEXT,
            email TEXT,
            phone TEXT,
            skills TEXT,
            experience INTEGER,
            job_role TEXT,
            company TEXT,
            status TEXT DEFAULT 'Applied',
            uploaded_by TEXT,
            blob_url TEXT,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Create uploaded_resumes tracking table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS uploaded_resumes (
            email TEXT PRIMARY KEY,
            name TEXT,
            company TEXT,
            status TEXT DEFAULT 'Applied',
            uploaded_by TEXT,
            blob_url TEXT,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create HR dashboard table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS hr_dashboard (
            hr_name TEXT PRIMARY KEY,
            total_resumes INTEGER DEFAULT 0,
            last_upload TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create daily tasks table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS daily_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hr_name TEXT,
            candidate_name TEXT,
            candidate_email TEXT,
            company TEXT,
            job_role TEXT,
            action TEXT,
            task_date DATE DEFAULT (date('now')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    conn.commit()
    conn.close()


# Insert a new candidate into Azure storage
def insert_candidate(name, email, phone, skills, experience, job_role, company, status, uploaded_by, blob_url, extraction_source=None):
    candidate_data = {
        'name': name, 'email': email, 'phone': phone, 'skills': skills,
        'experience': experience, 'job_role': job_role, 'company': company,
        'status': status, 'blob_url': blob_url, 'uploaded_at': datetime.now().isoformat(),
        'extraction_source': extraction_source or {}
    }
    save_hr_candidate(uploaded_by, candidate_data)


# Insert into uploaded_resumes table
def insert_uploaded_resume(email, name, company, status, uploaded_by, blob_url):
    pass  # Handled by Azure storage


# Check if a resume has already been uploaded (by email)
def check_resume_uploaded(email):
    candidates = get_all_candidates_from_azure()
    for candidate in candidates:
        if candidate['email'] == email:
            return candidate['uploaded_by']
    return None


# Get existing resume details by email from Azure
def get_existing_resume(email):
    candidates = get_all_candidates_from_azure()
    for candidate in candidates:
        if candidate['email'] == email:
            return (candidate['name'], candidate['uploaded_by'], candidate['blob_url'])
    return None


# Fetch all candidates from Azure storage
def fetch_all_candidates():
    candidates = get_all_candidates_from_azure()
    return [(c['name'], c['email'], c.get('phone',''), c.get('skills',''), c.get('experience',0), 
             c.get('job_role',''), c.get('company',''), c.get('status',''), c.get('uploaded_by',''), 
             c.get('blob_url',''), c.get('uploaded_at',''), c.get('extraction_source', {})) for c in candidates]


# Update HR dashboard stats
def update_hr_dashboard(hr_name):
    pass  # Handled by Azure storage


# Get HR dashboard data
def get_hr_dashboard():
    all_hr_data = azure_storage.list_all_hr_data()
    results = []
    for hr_name, hr_data in all_hr_data.items():
        candidates = hr_data.get('candidates', [])
        total_resumes = len(candidates)
        last_upload = max((c['uploaded_at'] for c in candidates), default=None)
        results.append((hr_name, total_resumes, last_upload, None))
    return sorted(results, key=lambda x: x[1], reverse=True)


# Insert daily task
def insert_daily_task(hr_name, candidate_name, candidate_email, company, job_role, action):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO daily_tasks 
        (hr_name, candidate_name, candidate_email, company, job_role, action)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (hr_name, candidate_name, candidate_email, company, job_role, action))
    conn.commit()
    conn.close()


# Get daily tasks for a specific date and HR
def get_daily_tasks(date=None, hr_name=None):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    query = "SELECT * FROM daily_tasks WHERE 1=1"
    params = []
    
    if date:
        query += " AND task_date = ?"
        params.append(date)
    
    if hr_name:
        query += " AND hr_name = ?"
        params.append(hr_name)
    
    query += " ORDER BY created_at DESC"
    
    cursor.execute(query, params)
    results = cursor.fetchall()
    conn.close()
    return results


# Get HR performance stats
def get_hr_stats():
    all_hr_data = azure_storage.list_all_hr_data()
    results = []
    for hr_name, hr_data in all_hr_data.items():
        candidates = hr_data.get('candidates', [])
        companies = list(set(c['company'] for c in candidates))
        last_upload = max((c['uploaded_at'] for c in candidates), default=None)
        results.append((hr_name, len(candidates), len(companies), ','.join(companies), last_upload))
    return sorted(results, key=lambda x: x[1], reverse=True)

# Update candidate company, status, and experience (HR only)
def update_candidate_details(email, company, status, hr_name=None, experience=None):
    # If hr_name is not provided, find which HR uploaded this candidate
    if not hr_name:
        all_hr_data = azure_storage.list_all_hr_data()
        for hr, hr_data in all_hr_data.items():
            for candidate in hr_data.get('candidates', []):
                if candidate['email'] == email:
                    hr_name = hr
                    break
            if hr_name:
                break
    
    if not hr_name:
        return False
    
    # Update the candidate data
    hr_data = azure_storage.download_hr_data(hr_name)
    for candidate in hr_data.get('candidates', []):
        if candidate['email'] == email:
            candidate['company'] = company
            candidate['status'] = status
            if experience is not None:
                candidate['experience'] = experience
            azure_storage.upload_hr_data(hr_data, hr_name)
            return True
    return False


# Get candidate details by email
def get_candidate_by_email(email):
    candidates = get_all_candidates_from_azure()
    for candidate in candidates:
        if candidate['email'] == email:
            return (candidate['name'], candidate['email'], candidate['phone'], candidate['skills'], 
                   candidate['experience'], candidate['job_role'], candidate['company'], 
                   candidate['status'], candidate['uploaded_by'], candidate['blob_url'], candidate['uploaded_at'])
    return None

# Get weekly HR stats from Azure
def get_weekly_hr_stats():
    all_hr_data = azure_storage.list_all_hr_data()
    stats = []
    for hr_name, hr_data in all_hr_data.items():
        candidates = hr_data.get('candidates', [])
        companies = list(set(c['company'] for c in candidates))
        statuses = list(set(c['status'] for c in candidates))
        last_upload = max((c['uploaded_at'] for c in candidates), default=None)
        stats.append((hr_name, len(candidates), ','.join(companies), ','.join(statuses), last_upload))
    return sorted(stats, key=lambda x: x[1], reverse=True)

# Get detailed HR data from Azure for Excel export
def get_hr_detailed_data(hr_name=None):
    if hr_name:
        hr_data = azure_storage.download_hr_data(hr_name)
        candidates = hr_data.get('candidates', [])
        return [(c['name'], c['email'], c['phone'], c['job_role'], c['experience'], 
                c['company'], c['status'], hr_name, c['uploaded_at']) for c in candidates]
    else:
        candidates = get_all_candidates_from_azure()
        return [(c['name'], c['email'], c['phone'], c['job_role'], c['experience'], 
                c['company'], c['status'], c['uploaded_by'], c['uploaded_at']) for c in candidates]
