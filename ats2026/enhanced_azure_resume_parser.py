"""
Enhanced Resume Parser using Azure Form Recognizer + AI Prompts
Combines structured document analysis with intelligent text extraction
"""

import os
import json
import re
import logging
from typing import Dict, Any, Optional, Tuple
from azure.ai.formrecognizer import DocumentAnalysisClient
from azure.core.credentials import AzureKeyCredential
from openai import AzureOpenAI
from config import (
    AZURE_FORM_RECOGNIZER_ENDPOINT, 
    AZURE_FORM_RECOGNIZER_KEY,
    OPENAI_API_KEY, 
    OPENAI_MODEL, 
    OPENAI_API_BASE, 
    OPENAI_API_VERSION
)

# Setup logging
logger = logging.getLogger('enhanced_resume_parser')
logger.setLevel(logging.INFO)

class EnhancedResumeParser:
    def __init__(self):
        """Initialize Azure Form Recognizer and OpenAI clients"""
        # Azure Form Recognizer client
        self.form_client = DocumentAnalysisClient(
            endpoint=AZURE_FORM_RECOGNIZER_ENDPOINT,
            credential=AzureKeyCredential(AZURE_FORM_RECOGNIZER_KEY)
        )
        
        # Azure OpenAI client
        self.openai_client = AzureOpenAI(
            api_key=OPENAI_API_KEY,
            api_version=OPENAI_API_VERSION,
            azure_endpoint=OPENAI_API_BASE
        ) if OPENAI_API_KEY else None
        
    def extract_with_form_recognizer(self, file_bytes: bytes) -> Dict[str, Any]:
        """Extract structured data using Azure Form Recognizer"""
        try:
            # Use prebuilt-document model for general document analysis
            poller = self.form_client.begin_analyze_document(
                "prebuilt-document", 
                document=file_bytes
            )
            result = poller.result()
            
            extracted_data = {
                'content': result.content,
                'key_value_pairs': {},
                'tables': [],
                'entities': []
            }
            
            # Extract key-value pairs
            if result.key_value_pairs:
                for kv_pair in result.key_value_pairs:
                    if kv_pair.key and kv_pair.value:
                        key_text = kv_pair.key.content.lower().strip()
                        value_text = kv_pair.value.content.strip()
                        extracted_data['key_value_pairs'][key_text] = value_text
            
            # Extract tables
            if result.tables:
                for table in result.tables:
                    table_data = []
                    for cell in table.cells:
                        table_data.append({
                            'content': cell.content,
                            'row_index': cell.row_index,
                            'column_index': cell.column_index
                        })
                    extracted_data['tables'].append(table_data)
            
            logger.info(f"Form Recognizer extracted {len(extracted_data['key_value_pairs'])} key-value pairs")
            return extracted_data
            
        except Exception as e:
            logger.error(f"Form Recognizer extraction failed: {e}")
            return {'content': '', 'key_value_pairs': {}, 'tables': [], 'entities': []}
    
    def extract_with_ai_prompt(self, text: str) -> Dict[str, Any]:
        """Extract resume details using AI with optimized prompts"""
        if not self.openai_client or not text.strip():
            return {}
            
        try:
            prompt = f"""
You are an expert ATS resume parser. Extract candidate information with 99% accuracy from this resume text.

CRITICAL REQUIREMENTS:
1. NAME: Extract the candidate's full name (first + last name). Ignore company names, headers, or titles.
2. PHONE: Find phone number in any format (international/local). Clean and format properly.
3. EMAIL: Extract valid email address. Must contain @ and valid domain.
4. EXPERIENCE: Calculate total years of experience as integer. If fresher/no experience = 0.
5. SKILLS: List 8-12 most relevant technical skills (programming languages, frameworks, tools).
6. PRIMARY_SKILL: Identify the main/strongest technical skill.
7. SECONDARY_SKILL: Identify the second most important technical skill.
8. ROLES: Extract current/target job roles or positions.

Return ONLY valid JSON with this exact structure:
{{
    "name": "Full Name Here",
    "phone": "+91 12345 67890",
    "email": "email@domain.com",
    "experience_years": 5,
    "skills": ["Python", "Java", "React", "AWS", "Docker", "SQL", "Git", "Linux"],
    "primary_skill": "Python",
    "secondary_skill": "Java", 
    "roles": ["Software Engineer", "Full Stack Developer"],
    "confidence_score": 95
}}

EXAMPLES:
- If worked 2020-2024 → experience_years: 4
- If fresher → experience_years: 0
- Skills should be technical (Python, AWS, React) not soft skills
- Primary skill = most mentioned/emphasized skill
- Roles should be specific job titles

Resume Text:
{text[:6000]}
"""

            response = self.openai_client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[
                    {
                        "role": "system", 
                        "content": "You are an expert ATS resume parser with 99% accuracy. Extract information precisely and return ONLY valid JSON with no markdown or extra text."
                    },
                    {"role": "user", "content": prompt}
                ],
                max_tokens=1000,
                temperature=0.0
            )
            
            content = response.choices[0].message.content.strip()
            
            # Clean JSON response
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
                content = content.strip()
            
            result = json.loads(content)
            logger.info(f"AI extraction successful with confidence: {result.get('confidence_score', 'N/A')}")
            return result
            
        except Exception as e:
            logger.error(f"AI extraction failed: {e}")
            return {}
    
    def merge_extraction_results(self, form_data: Dict, ai_data: Dict, text: str) -> Tuple[str, str, str, str, int, str, str]:
        """Intelligently merge results from Form Recognizer and AI"""
        
        # Helper function to clean and validate data
        def clean_name(name):
            if not name or name.lower() in ['unknown', 'n/a', '']:
                return None
            # Remove common prefixes and clean
            name = re.sub(r'^(resume|cv|profile|about|contact)\s*:?\s*', '', name, flags=re.IGNORECASE)
            name = re.sub(r'[^\w\s]', ' ', name)
            name = re.sub(r'\s+', ' ', name).strip().title()
            return name if len(name) > 2 else None
        
        def clean_email(email):
            if not email or '@' not in email:
                return self._extract_email_fallback(text)
            return email.lower().strip()
        
        def clean_phone(phone):
            if not phone or phone == 'N/A':
                return self._extract_phone_fallback(text)
            # Clean and format phone
            clean = re.sub(r'[^\d+]', '', phone)
            if len(clean) >= 10:
                if clean.startswith('+91'):
                    return f"+91 {clean[3:8]} {clean[8:]}"
                elif len(clean) == 10 and clean[0] in '6789':
                    return f"+91 {clean[:5]} {clean[5:]}"
            return phone
        
        def clean_skills(skills):
            if isinstance(skills, list):
                return ', '.join([s.strip() for s in skills if s.strip()])
            elif isinstance(skills, str):
                return skills
            return "N/A"
        
        # Priority: AI data > Form Recognizer > Fallback
        
        # Name extraction
        name = None
        if ai_data.get('name'):
            name = clean_name(ai_data['name'])
        if not name and form_data.get('key_value_pairs'):
            for key, value in form_data['key_value_pairs'].items():
                if any(keyword in key for keyword in ['name', 'candidate', 'applicant']):
                    name = clean_name(value)
                    break
        if not name:
            name = self._extract_name_fallback(text)
        
        # Email extraction
        email = clean_email(ai_data.get('email')) or clean_email(
            self._find_in_form_data(form_data, ['email', 'mail'])
        )
        
        # Phone extraction
        phone = clean_phone(ai_data.get('phone')) or clean_phone(
            self._find_in_form_data(form_data, ['phone', 'mobile', 'contact'])
        )
        
        # Experience extraction
        experience = ai_data.get('experience_years', 0)
        if not experience:
            exp_text = self._find_in_form_data(form_data, ['experience', 'years'])
            if exp_text:
                experience = self._extract_years_from_text(exp_text)
        
        # Skills extraction
        skills = clean_skills(ai_data.get('skills'))
        if not skills or skills == "N/A":
            skills_text = self._find_in_form_data(form_data, ['skills', 'technical'])
            skills = skills_text or self._extract_skills_fallback(text)
        
        # Primary and Secondary skills
        primary_skill = ai_data.get('primary_skill', 'N/A')
        secondary_skill = ai_data.get('secondary_skill', 'N/A')
        
        # Job roles
        roles = ai_data.get('roles', [])
        if isinstance(roles, list):
            job_role = roles[0] if roles else 'Unknown'
        else:
            job_role = str(roles) if roles else 'Unknown'
        
        if job_role == 'Unknown':
            role_text = self._find_in_form_data(form_data, ['role', 'position', 'title', 'designation'])
            job_role = role_text or self._extract_role_fallback(text)
        
        logger.info(f"Merged results: name={name}, email={email}, phone={phone}, exp={experience}, role={job_role}")
        
        return (
            name or "Unknown",
            email or "unknown@example.com", 
            phone or "N/A",
            skills or "N/A",
            int(experience) if experience else 0,
            job_role or "Unknown",
            f"{primary_skill}|{secondary_skill}" if primary_skill != 'N/A' else "N/A"
        )
    
    def _find_in_form_data(self, form_data: Dict, keywords: list) -> Optional[str]:
        """Find value in form data by keywords"""
        kv_pairs = form_data.get('key_value_pairs', {})
        for key, value in kv_pairs.items():
            if any(keyword in key.lower() for keyword in keywords):
                return value
        return None
    
    def _extract_years_from_text(self, text: str) -> int:
        """Extract years from text"""
        matches = re.findall(r'(\d+(?:\.\d+)?)\s*(?:years?|yrs?)', text.lower())
        if matches:
            try:
                return int(float(matches[0]))
            except:
                pass
        return 0
    
    def _extract_email_fallback(self, text: str) -> str:
        """Fallback email extraction"""
        pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        matches = re.findall(pattern, text)
        return matches[0].lower() if matches else "unknown@example.com"
    
    def _extract_phone_fallback(self, text: str) -> str:
        """Fallback phone extraction"""
        patterns = [
            r'\+91[\s\-]?[6-9]\d{9}',
            r'[6-9]\d{9}',
            r'\+?\d[\d\s\-\(\)]{8,14}\d'
        ]
        for pattern in patterns:
            matches = re.findall(pattern, text)
            if matches:
                return matches[0]
        return "N/A"
    
    def _extract_name_fallback(self, text: str) -> str:
        """Fallback name extraction"""
        lines = text.strip().split('\n')[:5]
        for line in lines:
            line = line.strip()
            if line and len(line) > 2:
                # Skip common headers and patterns
                if not re.match(r'^(resume|cv|email|phone|\d)', line, re.IGNORECASE):
                    clean_line = re.sub(r'[^a-zA-Z\s]', ' ', line)
                    clean_line = re.sub(r'\s+', ' ', clean_line).strip()
                    words = clean_line.split()
                    if 2 <= len(words) <= 4:
                        return clean_line.title()
        return "Unknown"
    
    def _extract_skills_fallback(self, text: str) -> str:
        """Fallback skills extraction"""
        common_skills = [
            'Python', 'Java', 'JavaScript', 'React', 'Angular', 'Node.js', 'AWS', 'Azure',
            'Docker', 'Kubernetes', 'SQL', 'MongoDB', 'Git', 'Linux', 'HTML', 'CSS',
            'Machine Learning', 'Data Science', 'TensorFlow', 'Django', 'Flask', 'Spring'
        ]
        
        found_skills = []
        text_lower = text.lower()
        for skill in common_skills:
            if re.search(r'\b' + re.escape(skill.lower()) + r'\b', text_lower):
                found_skills.append(skill)
        
        return ', '.join(found_skills[:10]) if found_skills else "N/A"
    
    def _extract_role_fallback(self, text: str) -> str:
        """Fallback role extraction"""
        common_roles = [
            'software engineer', 'developer', 'data scientist', 'analyst', 'manager',
            'consultant', 'architect', 'designer', 'administrator', 'specialist'
        ]
        
        text_lower = text.lower()
        for role in common_roles:
            if role in text_lower:
                return role.title()
        
        return "Unknown"
    
    def parse_resume(self, file_bytes: bytes, filename: str) -> Tuple[str, str, str, str, int, str, str]:
        """
        Main parsing function that combines Form Recognizer and AI
        Returns: (name, email, phone, skills, experience, job_role, specialized_skills)
        """
        try:
            logger.info(f"Starting enhanced parsing for {filename}")
            
            # Step 1: Extract with Azure Form Recognizer
            form_data = self.extract_with_form_recognizer(file_bytes)
            
            # Step 2: Extract with AI using the text content
            ai_data = self.extract_with_ai_prompt(form_data.get('content', ''))
            
            # Step 3: Merge and validate results
            result = self.merge_extraction_results(
                form_data, 
                ai_data, 
                form_data.get('content', '')
            )
            
            logger.info(f"Enhanced parsing completed successfully for {filename}")
            return result
            
        except Exception as e:
            logger.error(f"Enhanced parsing failed for {filename}: {e}")
            # Fallback to basic text extraction
            try:
                text = file_bytes.decode('utf-8', errors='ignore')
                return (
                    self._extract_name_fallback(text),
                    self._extract_email_fallback(text),
                    self._extract_phone_fallback(text),
                    self._extract_skills_fallback(text),
                    0,
                    self._extract_role_fallback(text),
                    "N/A"
                )
            except:
                return ("Unknown", "unknown@example.com", "N/A", "N/A", 0, "Unknown", "N/A")

# Global instance
enhanced_parser = EnhancedResumeParser()

def parse_resume_enhanced(file_bytes: bytes, filename: str) -> Tuple[str, str, str, str, int, str, dict]:
    """
    Enhanced resume parsing function for integration with existing code
    Returns: (name, email, phone, skills, experience, job_role, extraction_sources)
    """
    name, email, phone, skills, experience, job_role, specialized_skills = enhanced_parser.parse_resume(file_bytes, filename)
    
    # Create extraction sources info
    extraction_sources = {
        'method': 'azure_form_recognizer_ai',
        'form_recognizer': True,
        'ai_prompt': True,
        'specialized_skills': specialized_skills
    }
    
    return name, email, phone, skills, experience, job_role, extraction_sources