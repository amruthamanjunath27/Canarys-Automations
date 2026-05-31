import pytesseract
from PyPDF2 import PdfReader
from PIL import Image
import io
import re
import json
from config import OPENAI_API_KEY, OPENAI_MODEL, OPENAI_API_TYPE, OPENAI_API_BASE, OPENAI_API_VERSION

# HTML parsing
from bs4 import BeautifulSoup

# Import new OpenAI client library
from openai import AzureOpenAI, OpenAI
import logging
import os
from PIL import ImageOps, ImageFilter

# Setup logger
LOG_DIR = os.path.join(os.path.dirname(__file__), 'logs')
os.makedirs(LOG_DIR, exist_ok=True)
logger = logging.getLogger('resume_parser')
logger.setLevel(logging.INFO)
fh = logging.FileHandler(os.path.join(LOG_DIR, 'parse_log.log'), encoding='utf-8')
fh.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
if not logger.handlers:
    logger.addHandler(fh)

def extract_text_from_pdf(file_bytes):
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        text = ''
        for page in reader.pages:
            text += page.extract_text() or ''
        return text.strip()
    except Exception as e:
        return ''

def extract_text_with_ocr(file_bytes):
    """Extract text from PDF using OCR with enhanced preprocessing."""
    try:
        images = convert_pdf_to_images(file_bytes)
        text = ''
        
        for i, img in enumerate(images):
            try:
                # Apply same preprocessing as image extraction
                if img.mode != 'L':
                    img = img.convert('L')
                
                # Resize for optimal OCR
                w, h = img.size
                if w < 1200 or h < 1200:
                    scale_factor = max(1200 / w, 1200 / h)
                    new_w = int(w * scale_factor)
                    new_h = int(h * scale_factor)
                    img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
                
                # Apply filters
                img = ImageOps.autocontrast(img, cutoff=2)
                img = img.filter(ImageFilter.SHARPEN)
                
                # OCR with custom config
                custom_config = r'--oem 3 --psm 6'
                page_text = pytesseract.image_to_string(img, config=custom_config)
                
                if page_text.strip():
                    text += f"\n--- Page {i+1} ---\n" + page_text
                    
            except Exception as e:
                print(f"OCR failed for page {i+1}: {e}")
                # Try basic OCR as fallback
                try:
                    page_text = pytesseract.image_to_string(img)
                    if page_text.strip():
                        text += f"\n--- Page {i+1} ---\n" + page_text
                except Exception:
                    continue
        
        return text.strip()
    except Exception as e:
        print(f"PDF OCR extraction failed: {e}")
        return ''


def extract_text_from_image(file_bytes):
    """Extract text from common image file bytes using pytesseract with enhanced preprocessing."""
    try:
        img = Image.open(io.BytesIO(file_bytes))
        
        # Enhanced preprocessing for better OCR
        try:
            # Convert to grayscale
            if img.mode != 'L':
                img = img.convert('L')
            
            # Resize image for better OCR (optimal size is around 300 DPI)
            w, h = img.size
            if w < 1200 or h < 1200:
                # Calculate scale factor to reach optimal size
                scale_factor = max(1200 / w, 1200 / h)
                new_w = int(w * scale_factor)
                new_h = int(h * scale_factor)
                img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            
            # Apply filters for better text recognition
            img = ImageOps.autocontrast(img, cutoff=2)
            img = img.filter(ImageFilter.SHARPEN)
            
            # Optional: Apply threshold for better contrast
            # Convert to binary image if needed
            threshold = 128
            img = img.point(lambda x: 0 if x < threshold else 255, '1')
            
        except Exception as e:
            print(f"Image preprocessing failed: {e}")
            pass
        
        # Use custom OCR config for better results
        custom_config = r'--oem 3 --psm 6 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789@.-+()[]{}|:;,!?\"\' '
        
        try:
            # Try with custom config first
            text = pytesseract.image_to_string(img, config=custom_config)
            if not text.strip():
                # Fallback to default config
                text = pytesseract.image_to_string(img)
        except Exception:
            # Final fallback
            text = pytesseract.image_to_string(img)
        
        return text.strip()
    except Exception as e:
        print(f"OCR extraction failed: {e}")
        return ''

def convert_pdf_to_images(file_bytes):
    from pdf2image import convert_from_bytes
    return convert_from_bytes(file_bytes)


def extract_text_from_html(file_bytes):
    """Extract visible text from an HTML resume (bytes)."""
    try:
        html = file_bytes.decode('utf-8', errors='ignore')
        soup = BeautifulSoup(html, 'html.parser')
        # Remove script/style
        for s in soup(['script', 'style']):
            s.decompose()
        text = soup.get_text(separator='\n')
        # Collapse multiple blank lines
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        return '\n'.join(lines)
    except Exception:
        return ''

def extract_email(text):
    # Enhanced email pattern to catch more variations
    email_patterns = [
        r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
        r'\b[\w\.-]+@[\w\.-]+\.[a-zA-Z]{2,}\b',
        r'Email\s*:?\s*([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,})'
    ]
    
    for pattern in email_patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            # Return the first valid email found
            for email in matches:
                if isinstance(email, tuple):
                    email = email[0] if email[0] else email[-1]
                if '@' in email and '.' in email.split('@')[-1]:
                    return email.lower().strip()
    
    return "unknown@example.com"

def extract_phone(text):
    # Enhanced phone patterns for Indian and international numbers
    phone_patterns = [
        r'Phone\s*:?\s*([+]?[\d\s\-\(\)]{10,15})',
        r'Mobile\s*:?\s*([+]?[\d\s\-\(\)]{10,15})',
        r'Contact\s*:?\s*([+]?[\d\s\-\(\)]{10,15})',
        r'\+91[\s\-]?[6-9]\d{9}',  # Indian mobile
        r'[6-9]\d{9}',  # Indian mobile without country code
        r'\+?\d[\d\s\-\(\)]{8,14}\d',  # General international
        r'\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{4}',  # US format
    ]
    
    for pattern in phone_patterns:
        matches = re.findall(pattern, text)
        if matches:
            for phone in matches:
                # Clean the phone number
                clean_phone = re.sub(r'[^\d+]', '', phone)
                if len(clean_phone) >= 10:
                    # Format the phone number
                    if clean_phone.startswith('+91'):
                        return f"+91 {clean_phone[3:8]} {clean_phone[8:]}"
                    elif len(clean_phone) == 10 and clean_phone[0] in '6789':
                        return f"+91 {clean_phone[:5]} {clean_phone[5:]}"
                    else:
                        return phone.strip()
    
    return "N/A"

def extract_name(text):
    # Try common label patterns first
    name = extract_field_label(text, r'Name')
    if name:
        # Split by pipe and find the part that looks like a name
        parts = name.split('|')
        name_candidates = []
        for part in parts:
            part = part.strip()
            # Skip if it's clearly phone/email/location
            if part and not re.match(r'^[+\d\-\(\) ]{7,}$', part) and '@' not in part:
                # Check if it's not just a location
                if not re.match(r'^(Karnataka|Delhi|Mumbai|Bangalore|Chennai|Hyderabad|Pune|Kolkata|India)$', part, re.IGNORECASE):
                    name_candidates.append(part)
        
        # Also handle comma-separated
        if name_candidates:
            name = name_candidates[0]
        else:
            name = name.split(',')[0].strip() if ',' in name else name
        
        # Final cleanup: remove any remaining email or phone patterns
        name = re.sub(r'[\w\.-]+@[\w\.-]+\.\w+', '', name).strip()
        name = re.sub(r'\+?\d[\d\-\(\) ]{7,}\d', '', name).strip()
        # Remove location keywords directly
        name = re.sub(r'\b(Karnataka|Delhi|Mumbai|Bangalore|Chennai|Hyderabad|Pune|Kolkata|India)\b', '', name, flags=re.IGNORECASE).strip()
        # Remove any remaining pipes and commas that are alone or with spaces
        name = re.sub(r'[|,\s]+', ' ', name).strip()
        
        # If nothing is left, try extracting name from email (e.g., "aswinak907" -> "Aswinak")
        if not name:
            email_match = re.search(r'([a-zA-Z]+)[\d\.]*@', text)
            if email_match:
                name = email_match.group(1).capitalize()
        
        if name:  # If something remains after cleanup
            return name

    # Enhanced name extraction from first few lines
    lines = text.strip().split('\n')
    for i, line in enumerate(lines[:5]):  # Check first 5 lines
        line = line.strip()
        if line and len(line) > 2:
            # Skip common headers
            skip_patterns = [
                r'^(resume|cv|curriculum vitae|professional summary|objective|profile)$',
                r'^[\d\-/\s]+$',  # dates
                r'^[+\d\-\(\) ]{7,}$',  # phone numbers
                r'@',  # email addresses
                r'^(address|location|city|state|country)\s*:',
                r'^(experience|education|skills|projects)\s*:?$'
            ]
            
            if not any(re.match(pattern, line, re.IGNORECASE) for pattern in skip_patterns):
                # Clean the line
                clean_line = re.sub(r'[^a-zA-Z\s]', ' ', line)
                clean_line = re.sub(r'\s+', ' ', clean_line).strip()
                
                # Check if it looks like a name (2-4 words, mostly alphabetic)
                words = clean_line.split()
                if 2 <= len(words) <= 4 and all(len(word) > 1 for word in words):
                    return clean_line.title()
                elif len(words) == 1 and len(words[0]) > 2:
                    return clean_line.title()
    
    return "Unknown"


def extract_field_label(text, label_pattern):
    """Generic labelled-field extractor, e.g. 'Name: John Doe' or '<b>Name</b> John Doe'"""
    try:
        # Look for patterns like 'Name: John Doe' (case-insensitive)
        regex = rf'{label_pattern}\s*[:\-]\s*(.+)'
        m = re.search(regex, text, re.IGNORECASE)
        if m:
            value = m.group(1).strip().split('\n')[0].strip()
            # Remove HTML tags if present
            value = BeautifulSoup(value, 'html.parser').get_text().strip()
            return value

        # Some templates have 'Name' in table rows: look around the label
        regex2 = rf'{label_pattern}\s*</?\w*>\s*(.+)'
        m2 = re.search(regex2, text, re.IGNORECASE)
        if m2:
            value = m2.group(1).strip().split('\n')[0].strip()
            value = BeautifulSoup(value, 'html.parser').get_text().strip()
            return value
    except Exception:
        pass
    return None

def extract_skills(text):
    # Expanded list of technical skills
    known_skills = [
        # Programming Languages
        'Python', 'Java', 'JavaScript', 'C++', 'C#', 'PHP', 'Ruby', 'Go', 'Rust', 'Swift', 'Kotlin',
        'TypeScript', 'Scala', 'R', 'MATLAB', 'Perl', 'Shell', 'Bash',
        
        # Web Technologies
        'HTML', 'CSS', 'React', 'Angular', 'Vue.js', 'Node.js', 'Express', 'Django', 'Flask',
        'Spring', 'Laravel', 'Bootstrap', 'jQuery', 'SASS', 'LESS',
        
        # Databases
        'SQL', 'MySQL', 'PostgreSQL', 'MongoDB', 'Redis', 'Oracle', 'SQLite', 'Cassandra',
        'DynamoDB', 'Neo4j', 'Elasticsearch',
        
        # Cloud & DevOps
        'AWS', 'Azure', 'GCP', 'Docker', 'Kubernetes', 'Jenkins', 'Git', 'GitHub', 'GitLab',
        'Terraform', 'Ansible', 'Chef', 'Puppet', 'CI/CD', 'DevOps',
        
        # Data Science & ML
        'Machine Learning', 'Deep Learning', 'TensorFlow', 'PyTorch', 'Scikit-learn', 'Pandas',
        'NumPy', 'Matplotlib', 'Seaborn', 'Jupyter', 'Data Analysis', 'Statistics', 'NLP',
        'Computer Vision', 'AI', 'Artificial Intelligence',
        
        # Tools & Software
        'Excel', 'Power BI', 'Tableau', 'JIRA', 'Confluence', 'Slack', 'Trello', 'Figma',
        'Photoshop', 'Illustrator', 'InDesign', 'Sketch', 'Adobe XD',
        
        # Frameworks & Libraries
        'REST API', 'GraphQL', 'Microservices', 'Agile', 'Scrum', 'Kanban', 'Waterfall',
        'OOP', 'MVC', 'MVVM', 'Design Patterns'
    ]
    
    # Find skills in text (case-insensitive)
    found_skills = set()
    text_lower = text.lower()
    
    for skill in known_skills:
        # Check for exact matches and word boundaries
        if re.search(r'\b' + re.escape(skill.lower()) + r'\b', text_lower):
            found_skills.add(skill)
    
    # Also try to extract from skills section if labeled
    skills_section = extract_field_label(text, 'Skills') or extract_field_label(text, 'Technical Skills')
    if skills_section:
        # Split by common delimiters and clean
        skill_items = re.split(r'[,;|\n•·\-]+', skills_section)
        for item in skill_items:
            item = item.strip().title()
            if item and len(item) > 2 and not re.match(r'^\d+$', item):
                found_skills.add(item)
    
    return ', '.join(sorted(found_skills)) if found_skills else "N/A"


def extract_job_role_label(text):
    """Extract job role from labeled fields with enhanced patterns"""
    # Try several common labels
    labels = [
        'Job Role', 'Role', 'Title', 'Position', 'Professional Title', 'Designation',
        'Current Role', 'Current Position', 'Job Title', 'Occupation', 'Career Objective'
    ]
    
    for label in labels:
        val = extract_field_label(text, label)
        if val:
            # Clean the extracted value
            val = val.strip()
            # Remove common prefixes/suffixes
            val = re.sub(r'^(seeking|looking for|interested in)\s+', '', val, flags=re.IGNORECASE)
            val = re.sub(r'\s+(position|role|job)$', '', val, flags=re.IGNORECASE)
            
            if val and len(val) > 2:
                return val
    
    # Try to find role in objective/summary sections
    objective_patterns = [
        r'objective\s*:?\s*([^\n]+(?:engineer|developer|manager|analyst|designer|consultant)[^\n]*)',
        r'summary\s*:?\s*([^\n]+(?:engineer|developer|manager|analyst|designer|consultant)[^\n]*)',
        r'seeking\s+(?:a\s+)?(?:position\s+as\s+)?([^\n]+)',
        r'looking\s+for\s+(?:a\s+)?(?:position\s+as\s+)?([^\n]+)'
    ]
    
    for pattern in objective_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            role = match.group(1).strip()
            # Clean up the role
            role = re.sub(r'^(a|an|the)\s+', '', role, flags=re.IGNORECASE)
            role = re.sub(r'\s+(position|role|job|opportunity).*$', '', role, flags=re.IGNORECASE)
            if role and len(role) > 3:
                return role.title()
    
    return None


def extract_experience_label(text):
    """Extract experience from labeled fields with enhanced patterns"""
    # Try multiple experience-related labels
    labels = [
        'Experience', 'Total Experience', 'Work Experience', 'Professional Experience',
        'Years of Experience', 'Experience Summary', 'Career Experience'
    ]
    
    for label in labels:
        val = extract_field_label(text, label)
        if val:
            # Extract numeric years with various patterns
            exp_patterns = [
                r'(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\s*(?:of\s*)?(?:experience)?',
                r'(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\s*(?:of\s*)?(?:experience|exp)',
                r'(?:over|more than|about|approximately)\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?)',
                r'(\d+(?:\.\d+)?)\+\s*(?:years?|yrs?)',
                r'\b(\d+(?:\.\d+)?)\b'  # fallback to any number
            ]
            
            for pattern in exp_patterns:
                matches = re.findall(pattern, val.lower())
                if matches:
                    for match in matches:
                        try:
                            num = float(match)
                            # Return first reasonable year count (0.5-50 years)
                            if 0.5 <= num <= 50:
                                return int(num) if num == int(num) else num
                        except (ValueError, TypeError):
                            continue
    
    # Look for experience patterns throughout the text
    exp_patterns = [
        r'(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\s*(?:of\s*)?(?:experience|exp)\b',
        r'(?:experience|exp)\s*:?\s*(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\b',
        r'\b(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\s*(?:of\s*)?(?:professional\s*)?(?:experience|exp)\b',
        r'(?:over|more than|about|approximately)\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\s*(?:of\s*)?(?:experience|exp)\b'
    ]
    
    for pattern in exp_patterns:
        matches = re.findall(pattern, text.lower())
        if matches:
            for match in matches:
                try:
                    num = float(match)
                    if 0.5 <= num <= 50:
                        return int(num) if num == int(num) else num
                except (ValueError, TypeError):
                    continue
    
    return None


def extract_skills_label(text):
    # Try to pull skills listed after a label
    val = extract_field_label(text, 'Skills') or extract_field_label(text, 'Technical Skills')
    if val:
        # Split by commas or pipes
        parts = re.split(r'[;,|\n]+', val)
        parts = [p.strip() for p in parts if p.strip()]
        return ', '.join(parts)
    return None

def extract_all_with_gpt4(text, name_from_text="Unknown"):
    """Use GPT-4 to extract name, experience, job role, and skills from resume text"""
    if not OPENAI_API_KEY:
        return name_from_text, extract_experience_fallback(text), extract_job_role_fallback(text), extract_skills(text)

    try:
        # Initialize OpenAI / Azure OpenAI client
        if OPENAI_API_TYPE == 'azure':
            client = AzureOpenAI(
                api_key=OPENAI_API_KEY,
                api_version=OPENAI_API_VERSION,
                azure_endpoint=OPENAI_API_BASE
            )
        else:
            client = OpenAI(api_key=OPENAI_API_KEY)

        prompt = f"""
You are an expert resume parser. Analyze this resume text and extract the candidate's information with high accuracy.

IMPORTANT INSTRUCTIONS:
1. Extract the FULL NAME (first and last name) - look for the candidate's actual name, not company names or headers
2. Calculate TOTAL EXPERIENCE in years as an integer (0 if fresher/no experience mentioned)
3. Identify the PRIMARY/CURRENT job role or the role they're seeking
4. List the TOP 8-10 most relevant technical skills mentioned
5. Return ONLY valid JSON, no markdown or extra text

JSON Format:
{{
    "name": "<Full Name>",
    "total_experience": <years as integer>,
    "job_role": "<Primary Job Title/Role>",
    "skills": ["skill1", "skill2", "skill3", "skill4", "skill5", "skill6", "skill7", "skill8"]
}}

Examples:
- If someone worked 2020-2024, total_experience = 4
- If fresher/no experience, total_experience = 0
- Skills should be technical (Python, Java, AWS, etc.) not soft skills
- Job role should be specific ("Software Engineer" not just "Engineer")

Resume Text:
{text[:4000]}
"""

        # Call the API using the new client library
        response = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": "You are an expert resume parser with 99% accuracy. Extract candidate information precisely. Return ONLY valid JSON with no markdown formatting or extra text. Focus on accuracy over completeness."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=800,
            temperature=0.0
        )

        # Extract assistant content
        assistant_content = response.choices[0].message.content

        # Parse JSON, handling potential markdown code blocks
        content_clean = assistant_content.strip()
        if content_clean.startswith("```"):
            content_clean = content_clean.split("```")[1]
            if content_clean.startswith("json"):
                content_clean = content_clean[4:]
            content_clean = content_clean.strip()

        result = json.loads(content_clean)
        
        # Validate and clean extracted data
        extracted_name = result.get('name', name_from_text).strip() or name_from_text
        total_exp = result.get('total_experience', 0)
        job_role = result.get('job_role', 'Unknown').strip()
        skills_list = result.get('skills', [])
        
        # Clean name - remove common prefixes/suffixes and validate
        if extracted_name and extracted_name != 'Unknown':
            # Remove common resume headers that might be mistaken for names
            name_clean = re.sub(r'^(resume|cv|curriculum vitae|profile|about|contact)\s*:?\s*', '', extracted_name, flags=re.IGNORECASE)
            # Remove email addresses that might be in name field
            name_clean = re.sub(r'[\w\.-]+@[\w\.-]+\.\w+', '', name_clean).strip()
            # Remove phone numbers
            name_clean = re.sub(r'[+\d\-\(\)\s]{8,}', '', name_clean).strip()
            # Clean up extra spaces and punctuation
            name_clean = re.sub(r'[^a-zA-Z\s]', ' ', name_clean)
            name_clean = re.sub(r'\s+', ' ', name_clean).strip()
            
            if name_clean and len(name_clean) > 2:
                extracted_name = name_clean.title()
        
        # Validate experience
        try:
            total_exp = int(float(total_exp))
            if total_exp < 0 or total_exp > 50:
                total_exp = 0
        except (ValueError, TypeError):
            total_exp = 0
        
        # Clean job role
        if job_role and job_role != 'Unknown':
            job_role = re.sub(r'^(seeking|looking for|interested in)\s+', '', job_role, flags=re.IGNORECASE)
            job_role = job_role.strip()
        
        # Validate and clean skills
        if isinstance(skills_list, list):
            clean_skills = []
            for skill in skills_list:
                if isinstance(skill, str):
                    skill_clean = skill.strip()
                    # Remove very short or very long skills
                    if 2 <= len(skill_clean) <= 30 and not re.match(r'^\d+$', skill_clean):
                        clean_skills.append(skill_clean)
            skills_str = ', '.join(clean_skills[:10])  # Limit to top 10 skills
        else:
            skills_str = ''
        
        print(f"[GPT Parse] Name: {extracted_name}, Exp: {total_exp}, Role: {job_role}, Skills: {skills_str}")
        logger.info(f"GPT extraction successful: name={extracted_name}, exp={total_exp}, role={job_role}, skills_count={len(skills_str.split(',')) if skills_str else 0}")
        return extracted_name, total_exp, job_role, skills_str

    except json.JSONDecodeError as e:
        print(f"GPT JSON parsing failed: {e}")
        logger.error(f"GPT JSON decode error: {e}, content: {assistant_content[:200] if 'assistant_content' in locals() else 'N/A'}")
        return name_from_text, extract_experience_fallback(text), extract_job_role_fallback(text), extract_skills(text)
    except Exception as e:
        print(f"GPT parsing failed: {e}")
        logger.error(f"GPT extraction error: {e}")
        return name_from_text, extract_experience_fallback(text), extract_job_role_fallback(text), extract_skills(text)

def extract_experience_with_gpt4(text):
    """Legacy wrapper for backward compatibility"""
    _, experience, job_role, skills = extract_all_with_gpt4(text)
    return experience, job_role, skills

def extract_experience_fallback(text):
    """Enhanced fallback method for experience extraction"""
    # More comprehensive patterns for experience extraction
    patterns = [
        # Direct patterns
        r'(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\s*(?:of\s*)?(?:experience|exp)\b',
        r'(?:experience|exp)\s*:?\s*(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\b',
        r'(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\s*(?:in|of|with)\s*(?:experience|exp)\b',
        
        # Context-aware patterns
        r'(?:over|more than|about|approximately)\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\s*(?:of\s*)?(?:experience|exp)\b',
        r'(\d+(?:\.\d+)?)\+\s*(?:years?|yrs?)\s*(?:of\s*)?(?:professional\s*)?(?:experience|exp)\b',
        
        # Work history patterns
        r'(?:worked|working)\s*(?:for|as)\s*(?:over|more than)?\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\b',
        r'(\d+(?:\.\d+)?)\s*(?:years?|yrs?)\s*(?:of\s*)?(?:professional|work|industry)\s*(?:experience|exp)\b',
        
        # Career span calculation (if we find employment dates)
        r'(\d{4})\s*[-–—]\s*(?:present|current|now|\d{4})',  # Date ranges
    ]
    
    found_experiences = []
    
    for pattern in patterns[:-1]:  # Skip date range pattern for now
        matches = re.findall(pattern, text.lower())
        for match in matches:
            try:
                num = float(match)
                if 0.5 <= num <= 50:  # Reasonable experience range
                    found_experiences.append(num)
            except (ValueError, TypeError):
                continue
    
    # Try to calculate experience from date ranges
    date_ranges = re.findall(r'(\d{4})\s*[-–—]\s*(?:present|current|now|(\d{4}))', text)
    current_year = 2024  # You might want to use datetime.now().year
    
    for start_year, end_year in date_ranges:
        try:
            start = int(start_year)
            end = int(end_year) if end_year else current_year
            
            # Only consider reasonable employment periods
            if 1990 <= start <= current_year and start <= end <= current_year:
                years_exp = end - start
                if 0 <= years_exp <= 50:
                    found_experiences.append(years_exp)
        except (ValueError, TypeError):
            continue
    
    # Return the maximum experience found (most likely to be total experience)
    if found_experiences:
        max_exp = max(found_experiences)
        return int(max_exp) if max_exp == int(max_exp) else max_exp
    
    return 0

def extract_job_role_fallback(text):
    """Enhanced fallback method for job role extraction"""
    # Expanded list of common job roles and titles
    common_roles = [
        # Engineering roles
        'software engineer', 'software developer', 'full stack developer', 'frontend developer', 
        'backend developer', 'web developer', 'mobile developer', 'devops engineer', 'sre',
        'system administrator', 'network engineer', 'security engineer', 'cloud engineer',
        
        # Data roles
        'data scientist', 'data analyst', 'data engineer', 'machine learning engineer',
        'ai engineer', 'business analyst', 'research analyst', 'quantitative analyst',
        
        # Management roles
        'product manager', 'project manager', 'program manager', 'engineering manager',
        'technical lead', 'team lead', 'scrum master', 'agile coach',
        
        # Design roles
        'ui designer', 'ux designer', 'graphic designer', 'web designer', 'product designer',
        
        # Other roles
        'consultant', 'architect', 'specialist', 'coordinator', 'administrator',
        'director', 'senior', 'lead', 'principal', 'staff', 'associate', 'junior'
    ]
    
    # Look for role patterns in first 15 lines
    lines = text.split('\n')[:15]
    
    for line in lines:
        line_lower = line.lower().strip()
        
        # Skip empty lines and common headers
        if not line_lower or line_lower in ['resume', 'cv', 'curriculum vitae']:
            continue
            
        # Check for exact role matches
        for role in common_roles:
            if role in line_lower:
                # Extract the full title from the line
                # Look for the role and surrounding context
                role_match = re.search(rf'([^\n]*{re.escape(role)}[^\n]*)', line_lower)
                if role_match:
                    full_title = role_match.group(1).strip()
                    # Clean up the title
                    full_title = re.sub(r'^[\-\|\•\*\s]+', '', full_title)
                    full_title = re.sub(r'[\-\|\•\*\s]+$', '', full_title)
                    if full_title and len(full_title) > 3:
                        return full_title.title()
        
        # Look for patterns like "Position: Software Engineer" or "Role: Developer"
        role_pattern = re.search(r'(?:position|role|title|designation|job)\s*:?\s*(.+)', line_lower)
        if role_pattern:
            role_text = role_pattern.group(1).strip()
            if role_text and len(role_text) > 3:
                return role_text.title()
    
    # Final fallback: look for common title patterns anywhere in text
    title_patterns = [
        r'\b(senior|lead|principal|staff)\s+(software|data|product|project)\s+(engineer|developer|manager|analyst)\b',
        r'\b(software|web|mobile|frontend|backend|fullstack|full\s*stack)\s+(engineer|developer)\b',
        r'\b(data|business|research)\s+(scientist|analyst|engineer)\b',
        r'\b(product|project|program)\s+manager\b',
        r'\b(ui|ux|graphic|web)\s+designer\b'
    ]
    
    for pattern in title_patterns:
        match = re.search(pattern, text.lower())
        if match:
            return match.group(0).title()
    
    return 'Unknown'

def extract_experience(text):
    """Legacy function for backward compatibility"""
    return extract_experience_fallback(text)

# ---------------------- Main Entry ---------------------- #

def parse_resume(file_bytes, file_name):
    # First try direct text extraction for PDF
    text = ""
    
    if file_name.lower().endswith('.pdf'):
        text = extract_text_from_pdf(file_bytes)
    elif file_name.lower().endswith('.html') or file_name.lower().endswith('.htm'):
        text = extract_text_from_html(file_bytes)
    elif any(file_name.lower().endswith(ext) for ext in ['.png', '.jpg', '.jpeg', '.tiff', '.tif', '.bmp']):
        text = extract_text_from_image(file_bytes)
    elif file_name.lower().endswith('.txt'):
        # For plain text files
        try:
            text = file_bytes.decode('utf-8')
        except Exception:
            pass
    elif file_name.lower().endswith('.docx'):
        # For DOCX files - try to extract
        try:
            from docx import Document
            doc = Document(io.BytesIO(file_bytes))
            text = '\n'.join([para.text for para in doc.paragraphs])
        except Exception:
            pass

    if not text or len(text) < 50:
        # Try OCR fallback for images/scanned PDFs
        if file_name.lower().endswith('.pdf'):
            text = extract_text_with_ocr(file_bytes)
            # If OCR returned nothing or pdf2image not available, ensure we don't decode raw PDF bytes as text
            if text and text.strip().startswith('%PDF'):
                text = ''

    # Fallback: if still no text, try decoding as UTF-8 for non-PDF files only
    if (not text or len(text) < 50) and not file_name.lower().endswith('.pdf'):
        try:
            text = file_bytes.decode('utf-8', errors='ignore')
        except Exception:
            pass

    # Extract basic info (name from text, email, phone)
    name_from_text = extract_name(text)
    email = extract_email(text)
    phone = extract_phone(text)

    # Try label-based extraction for role/experience/skills first
    job_role_label = extract_job_role_label(text)
    experience_label = extract_experience_label(text)
    skills_label = extract_skills_label(text)

    name = name_from_text
    job_role = job_role_label or None
    experience = experience_label if experience_label is not None else None
    skills = skills_label or None

    # Keep track of extraction sources for logging
    sources = {
        'name': 'heuristic' if name_from_text and name_from_text != 'Unknown' else None,
        'email': 'regex' if extract_email(text) != 'unknown@example.com' else None,
        'phone': 'regex' if extract_phone(text) != 'N/A' else None,
        'job_role': 'label' if job_role_label else None,
        'experience': 'label' if experience_label is not None else None,
        'skills': 'label' if skills_label else None
    }

    # If any core field missing, use GPT to extract the missing pieces (passing known values)
    missing = []
    if not name or name == 'Unknown':
        missing.append('name')
    if not job_role:
        missing.append('job_role')
    if experience is None or experience == 0:
        missing.append('experience')
    if not skills or skills == 'N/A':
        missing.append('skills')

    if missing and OPENAI_API_KEY and len(text) > 50:
        try:
            # Let GPT extract all fields then prefer labeled values when available
            g_name, g_experience, g_job_role, g_skills = extract_all_with_gpt4(text, name_from_text)
            if 'name' in missing and g_name:
                name = g_name
                sources['name'] = 'gpt'
            if 'job_role' in missing and g_job_role:
                job_role = g_job_role
                sources['job_role'] = 'gpt'
            if 'experience' in missing and g_experience:
                experience = g_experience
                sources['experience'] = 'gpt'
            if 'skills' in missing and g_skills:
                skills = g_skills
                sources['skills'] = 'gpt'
        except Exception as e:
            logger.exception(f"GPT extraction failed: {e}")

    # Final fallbacks for any remaining missing fields
    if not job_role:
        job_role = extract_job_role_fallback(text)
        sources['job_role'] = sources.get('job_role') or 'fallback'
    if experience is None:
        experience = extract_experience(text)
        sources['experience'] = sources.get('experience') or ('label' if experience_label is not None else 'fallback')
    if not skills or skills == 'N/A':
        skills = extract_skills(text)
        sources['skills'] = sources.get('skills') or ('label' if skills_label else 'fallback')

    # Ensure email/phone sources set
    if sources.get('email') is None and extract_email(text) != 'unknown@example.com':
        sources['email'] = 'regex'
    if sources.get('phone') is None and extract_phone(text) != 'N/A':
        sources['phone'] = 'regex'

    # Log the extraction result
    logger.info(f"Parsed resume: name={name}, email={email}, phone={phone}, role={job_role}, exp={experience}, skills={skills}, sources={sources}")

    return name, email, phone, skills, experience, job_role, sources
