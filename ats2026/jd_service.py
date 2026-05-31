import sqlite3
import json
import os
from datetime import datetime
from openai import AzureOpenAI
from dotenv import load_dotenv

load_dotenv()

# Resolve DB next to this file so the launcher's CWD doesn't move it.
DB_NAME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ats.db")


def init_jd_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS job_descriptions (
            jd_id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_title TEXT NOT NULL,
            jd_text TEXT NOT NULL,
            required_skills TEXT,
            min_experience INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS candidate_jd_mapping (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            candidate_id TEXT NOT NULL,
            jd_id INTEGER NOT NULL,
            match_score REAL DEFAULT 0,
            matched_skills TEXT,
            missing_skills TEXT,
            experience_match TEXT,
            status TEXT DEFAULT 'Auto-Tagged',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (jd_id) REFERENCES job_descriptions(jd_id)
        )
    ''')
    conn.commit()
    conn.close()


def create_jd(job_title, jd_text, required_skills="", min_experience=0):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO job_descriptions (job_title, jd_text, required_skills, min_experience) VALUES (?, ?, ?, ?)",
        (job_title, jd_text, required_skills, min_experience)
    )
    jd_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return jd_id


def get_all_jds():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT jd_id, job_title, jd_text, required_skills, min_experience, created_at FROM job_descriptions ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [{
        'jd_id': r[0], 'job_title': r[1], 'jd_text': r[2],
        'required_skills': r[3], 'min_experience': r[4], 'created_at': r[5]
    } for r in rows]


def get_jd(jd_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT jd_id, job_title, jd_text, required_skills, min_experience, created_at FROM job_descriptions WHERE jd_id = ?", (jd_id,))
    r = cursor.fetchone()
    conn.close()
    if not r:
        return None
    return {'jd_id': r[0], 'job_title': r[1], 'jd_text': r[2],
            'required_skills': r[3], 'min_experience': r[4], 'created_at': r[5]}


def update_jd(jd_id, job_title, jd_text, required_skills="", min_experience=0):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE job_descriptions SET job_title=?, jd_text=?, required_skills=?, min_experience=? WHERE jd_id=?",
        (job_title, jd_text, required_skills, min_experience, jd_id)
    )
    conn.commit()
    rows = cursor.rowcount
    conn.close()
    return rows > 0


def delete_jd(jd_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM job_descriptions WHERE jd_id = ?", (jd_id,))
    cursor.execute("DELETE FROM candidate_jd_mapping WHERE jd_id = ?", (jd_id,))
    conn.commit()
    conn.close()


def get_candidates_for_jd(jd_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT candidate_id, match_score, matched_skills, missing_skills, experience_match, status, created_at
        FROM candidate_jd_mapping WHERE jd_id = ? ORDER BY match_score DESC
    """, (jd_id,))
    rows = cursor.fetchall()
    conn.close()
    return [{
        'candidate_id': r[0], 'match_score': r[1],
        'matched_skills': json.loads(r[2]) if r[2] else [],
        'missing_skills': json.loads(r[3]) if r[3] else [],
        'experience_match': r[4], 'status': r[5], 'created_at': r[6]
    } for r in rows]


def get_mapping_for_candidate(candidate_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT m.jd_id, j.job_title, m.match_score, m.matched_skills, m.missing_skills, m.experience_match, m.status
        FROM candidate_jd_mapping m
        JOIN job_descriptions j ON m.jd_id = j.jd_id
        WHERE m.candidate_id = ?
        ORDER BY m.match_score DESC LIMIT 1
    """, (candidate_id,))
    r = cursor.fetchone()
    conn.close()
    if not r:
        return None
    return {
        'jd_id': r[0], 'job_title': r[1], 'match_score': r[2],
        'matched_skills': json.loads(r[3]) if r[3] else [],
        'missing_skills': json.loads(r[4]) if r[4] else [],
        'experience_match': r[5], 'status': r[6]
    }


def get_all_mappings():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT m.candidate_id, m.jd_id, j.job_title, m.match_score, m.matched_skills, m.experience_match
        FROM candidate_jd_mapping m
        JOIN job_descriptions j ON m.jd_id = j.jd_id
    """)
    rows = cursor.fetchall()
    conn.close()
    result = {}
    for r in rows:
        cid = r[0]
        if cid not in result or r[3] > result[cid]['match_score']:
            result[cid] = {
                'jd_id': r[1], 'job_title': r[2], 'match_score': r[3],
                'matched_skills': json.loads(r[4]) if r[4] else [],
                'experience_match': r[5]
            }
    return result


def _llm_compare(jd_text, resume_text):
    try:
        client = AzureOpenAI(
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            api_version=os.getenv("AZURE_OPENAI_API_VERSION"),
            azure_endpoint=os.getenv("AZURE_OPENAI_API_BASE")
        )
        deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")

        prompt = f"""You are an ATS engine.
Compare the Job Description and Resume.

Return ONLY valid JSON in this exact format:
{{
  "score": <number 0-100>,
  "matched_skills": [<strings>],
  "missing_skills": [<strings>],
  "experience_match": "Yes" or "No"
}}

JD:
{jd_text}

Resume:
{resume_text}
"""
        resp = client.chat.completions.create(
            model=deployment,
            messages=[
                {"role": "system", "content": "You are an ATS scoring engine. Return only valid JSON."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=500,
            temperature=0.2
        )
        content = resp.choices[0].message.content.strip()
        if content.startswith("```"):
            content = content.strip("`")
            if content.startswith("json"):
                content = content[4:]
        return json.loads(content)
    except Exception as e:
        print(f"[JD Compare] LLM error: {e}")
        return _fallback_compare(jd_text, resume_text)


def _fallback_compare(jd_text, resume_text):
    jd_words = set(w.lower().strip(",.;:()") for w in jd_text.split() if len(w) > 2)
    resume_words = set(w.lower().strip(",.;:()") for w in resume_text.split() if len(w) > 2)
    matched = list(jd_words & resume_words)[:15]
    missing = list(jd_words - resume_words)[:15]
    score = round(len(matched) / max(len(jd_words), 1) * 100, 1)
    return {
        "score": score,
        "matched_skills": matched,
        "missing_skills": missing,
        "experience_match": "Yes" if score >= 40 else "No"
    }


def tag_candidate_to_best_jd(resume_text, candidate_id):
    """Compare resume against all JDs and store the best match."""
    jds = get_all_jds()
    if not jds:
        return None

    best = None
    best_result = None
    for jd in jds:
        result = _llm_compare(jd['jd_text'], resume_text)
        score = float(result.get('score', 0) or 0)
        if best is None or score > best_result.get('score', 0):
            best = jd
            best_result = result

    if not best:
        return None

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM candidate_jd_mapping WHERE candidate_id = ?", (candidate_id,))
    cursor.execute("""
        INSERT INTO candidate_jd_mapping
        (candidate_id, jd_id, match_score, matched_skills, missing_skills, experience_match, status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        candidate_id, best['jd_id'], best_result.get('score', 0),
        json.dumps(best_result.get('matched_skills', [])),
        json.dumps(best_result.get('missing_skills', [])),
        best_result.get('experience_match', 'No'),
        'Auto-Tagged'
    ))
    conn.commit()
    conn.close()

    return {
        'jd_id': best['jd_id'],
        'job_title': best['job_title'],
        'match_score': best_result.get('score', 0),
        'matched_skills': best_result.get('matched_skills', []),
        'missing_skills': best_result.get('missing_skills', []),
        'experience_match': best_result.get('experience_match', 'No')
    }
