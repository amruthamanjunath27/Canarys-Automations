import os
import sqlite3
from azure_storage import azure_storage, save_hr_candidate, get_all_candidates_from_azure
from datetime import datetime

# Resolve DB next to this file so the launcher's CWD doesn't move it.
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
def insert_candidate(name, email, phone, skills, experience, job_role, company, status, uploaded_by, blob_url):
    candidate_data = {
        'name': name, 'email': email, 'phone': phone, 'skills': skills,
        'experience': experience, 'job_role': job_role, 'company': company,
        'status': status, 'blob_url': blob_url, 'uploaded_at': datetime.now().isoformat()
    }
    save_hr_candidate(uploaded_by, candidate_data)


# Insert into uploaded_resumes table
def insert_uploaded_resume(email, name, company, status, uploaded_by, blob_url):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR IGNORE INTO uploaded_resumes 
        (email, name, company, status, uploaded_by, blob_url, uploaded_at)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    """, (email, name, company, status, uploaded_by, blob_url))
    conn.commit()
    conn.close()


# Check if a resume has already been uploaded (by email)
def check_resume_uploaded(email):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT uploaded_by FROM uploaded_resumes WHERE email = ?", (email,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None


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
    return [(c['name'], c['email'], c['phone'], c['skills'], c['experience'], 
             c['job_role'], c['company'], c['status'], c['uploaded_by'], 
             c['blob_url'], c['uploaded_at']) for c in candidates]


# Update HR dashboard stats
def update_hr_dashboard(hr_name):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Get current resume count for HR
    cursor.execute("SELECT COUNT(*) FROM candidates WHERE uploaded_by = ?", (hr_name,))
    resume_count = cursor.fetchone()[0]
    
    # Insert or update HR dashboard
    cursor.execute("""
        INSERT OR REPLACE INTO hr_dashboard 
        (hr_name, total_resumes, last_upload)
        VALUES (?, ?, CURRENT_TIMESTAMP)
    """, (hr_name, resume_count))
    
    conn.commit()
    conn.close()


# Get HR dashboard data
def get_hr_dashboard():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT hr_name, total_resumes, last_upload, created_at 
        FROM hr_dashboard 
        ORDER BY total_resumes DESC
    """)
    results = cursor.fetchall()
    conn.close()
    return results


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
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT 
            uploaded_by as hr_name,
            COUNT(*) as total_resumes,
            COUNT(DISTINCT company) as companies_count,
            GROUP_CONCAT(DISTINCT company) as companies,
            MAX(uploaded_at) as last_upload
        FROM candidates 
        GROUP BY uploaded_by
        ORDER BY total_resumes DESC
    """)
    
    results = cursor.fetchall()
    conn.close()
    return results

# Update candidate company and status (HR only)
def update_candidate_details(email, company, status, hr_name=None):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Update candidates table
    cursor.execute("""
        UPDATE candidates 
        SET company = ?, status = ?
        WHERE email = ? AND uploaded_by = ?
    """, (company, status, email, hr_name))
    
    # Update uploaded_resumes table
    cursor.execute("""
        UPDATE uploaded_resumes 
        SET company = ?, status = ?
        WHERE email = ? AND uploaded_by = ?
    """, (company, status, email, hr_name))
    
    conn.commit()
    affected_rows = cursor.rowcount
    conn.close()
    return affected_rows > 0


# Get candidate details by email
def get_candidate_by_email(email):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM candidates WHERE email = ?", (email,))
    result = cursor.fetchone()
    conn.close()
    return result

# Get weekly HR stats (past 7 days)
def get_weekly_hr_stats():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 
            uploaded_by as hr_name,
            COUNT(*) as total_resumes,
            GROUP_CONCAT(DISTINCT company) as companies,
            GROUP_CONCAT(DISTINCT status) as statuses,
            MAX(uploaded_at) as last_upload
        FROM candidates 
        WHERE date(uploaded_at) >= date('now', '-7 days')
        GROUP BY uploaded_by
        ORDER BY total_resumes DESC
    """)
    results = cursor.fetchall()
    conn.close()
    return results

# Get detailed HR data for Excel export
def get_hr_detailed_data(hr_name=None):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    query = """
        SELECT name, email, phone, job_role, experience, company, status, uploaded_by, uploaded_at
        FROM candidates 
        WHERE date(uploaded_at) >= date('now', '-7 days')
    """
    params = []
    
    if hr_name:
        query += " AND uploaded_by = ?"
        params.append(hr_name)
    
    query += " ORDER BY uploaded_at DESC"
    
    cursor.execute(query, params)
    results = cursor.fetchall()
    conn.close()
    return results