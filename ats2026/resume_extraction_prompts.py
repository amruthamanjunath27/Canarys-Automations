"""
Optimized AI Prompts for Resume Extraction
Contains various prompt templates for different extraction scenarios
"""

class ResumeExtractionPrompts:
    
    @staticmethod
    def get_comprehensive_extraction_prompt(text: str) -> str:
        """Main prompt for comprehensive resume data extraction"""
        return f"""
You are an expert ATS (Applicant Tracking System) resume parser with 99.9% accuracy. 
Extract candidate information from this resume with maximum precision.

EXTRACTION REQUIREMENTS:

1. CANDIDATE NAME:
   - Extract full name (First + Last name)
   - Ignore company names, job titles, or headers
   - If multiple names found, pick the candidate's actual name
   - Format: "John Smith" or "Priya Sharma"

2. PHONE NUMBER:
   - Find phone number in any format
   - Clean and standardize format
   - Prefer mobile numbers over landlines
   - Format: "+91 98765 43210" or "555-123-4567"

3. EMAIL ADDRESS:
   - Extract valid email with @ symbol
   - Must have proper domain (.com, .org, etc.)
   - Pick professional email if multiple found

4. TOTAL EXPERIENCE:
   - Calculate total years of professional experience
   - Count all relevant work experience
   - If fresher/no experience mentioned = 0
   - Return as integer (e.g., 5 not "5 years")

5. TECHNICAL SKILLS:
   - List 8-12 most relevant technical skills
   - Include: Programming languages, frameworks, tools, technologies
   - Exclude: Soft skills, languages, hobbies
   - Prioritize by frequency/emphasis in resume

6. PRIMARY SKILL:
   - Identify the strongest/most emphasized technical skill
   - Usually the skill with most experience or projects
   - Should be from the skills list

7. SECONDARY SKILL:
   - Second most important technical skill
   - Complementary to primary skill
   - Should be from the skills list

8. JOB ROLES:
   - Extract current role and target roles
   - Include specific job titles mentioned
   - Format as list of distinct roles

9. CONFIDENCE SCORE:
   - Rate extraction confidence (0-100)
   - Based on text clarity and data availability

RETURN FORMAT - ONLY VALID JSON:
{{
    "name": "Full Name",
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
- Worked 2020-2024 → experience_years: 4
- Fresher/Graduate → experience_years: 0  
- Skills: Technical only (Python, AWS, React, not "Communication")
- Primary skill: Most mentioned/emphasized (e.g., "Python" if 5+ Python projects)

Resume Text:
{text[:6000]}
"""

    @staticmethod
    def get_skills_extraction_prompt(text: str) -> str:
        """Specialized prompt for extracting technical skills"""
        return f"""
Extract ONLY technical skills from this resume. Focus on:

INCLUDE:
- Programming languages (Python, Java, JavaScript, C++, etc.)
- Frameworks (React, Angular, Django, Spring, etc.)
- Databases (MySQL, MongoDB, PostgreSQL, etc.)
- Cloud platforms (AWS, Azure, GCP)
- Tools (Docker, Git, Jenkins, etc.)
- Technologies (REST API, GraphQL, etc.)

EXCLUDE:
- Soft skills (Communication, Leadership, etc.)
- Languages (English, Hindi, etc.)
- Hobbies or interests
- Certifications (unless technical)

Return as JSON array:
{{
    "technical_skills": ["Python", "React", "AWS", "Docker", "SQL"],
    "primary_skill": "Python",
    "secondary_skill": "React"
}}

Resume Text:
{text[:3000]}
"""

    @staticmethod
    def get_experience_calculation_prompt(text: str) -> str:
        """Specialized prompt for calculating work experience"""
        return f"""
Calculate the total years of professional work experience from this resume.

RULES:
1. Count only professional/paid work experience
2. Include internships if 6+ months
3. Exclude education, projects, or volunteer work
4. If overlapping jobs, don't double count
5. Round to nearest integer
6. If fresher/no experience = 0

Look for:
- Employment dates (2020-2024, Jan 2020 - Present, etc.)
- Job durations mentioned explicitly
- "X years of experience" statements

Return JSON:
{{
    "total_experience_years": 5,
    "calculation_method": "date_ranges",
    "confidence": 90
}}

Resume Text:
{text[:4000]}
"""

    @staticmethod
    def get_contact_extraction_prompt(text: str) -> str:
        """Specialized prompt for extracting contact information"""
        return f"""
Extract contact information with high accuracy:

1. NAME: Candidate's full name (not company/header)
2. EMAIL: Valid email address with @ and domain
3. PHONE: Phone number in any format, clean and standardize

Return JSON:
{{
    "name": "John Smith",
    "email": "john.smith@email.com",
    "phone": "+91 98765 43210"
}}

Resume Text:
{text[:2000]}
"""

    @staticmethod
    def get_role_extraction_prompt(text: str) -> str:
        """Specialized prompt for extracting job roles and titles"""
        return f"""
Extract job roles and career objectives:

FIND:
- Current job title/position
- Target roles mentioned
- Career objective roles
- Job titles from work history

Return JSON:
{{
    "current_role": "Software Engineer",
    "target_roles": ["Senior Software Engineer", "Full Stack Developer"],
    "all_roles": ["Software Engineer", "Developer", "Programmer"]
}}

Resume Text:
{text[:3000]}
"""

    @staticmethod
    def get_validation_prompt(extracted_data: dict, original_text: str) -> str:
        """Prompt to validate and improve extracted data"""
        return f"""
Validate and improve this extracted resume data:

EXTRACTED DATA:
{extracted_data}

ORIGINAL RESUME:
{original_text[:3000]}

VALIDATION TASKS:
1. Verify name is actually the candidate (not company/header)
2. Check email format is valid
3. Ensure phone number is properly formatted
4. Validate experience calculation makes sense
5. Confirm skills are technical and relevant
6. Check roles are actual job titles

Return improved JSON with same structure:
{{
    "name": "Corrected Name",
    "email": "corrected@email.com",
    "phone": "+91 12345 67890",
    "experience_years": 5,
    "skills": ["Skill1", "Skill2"],
    "primary_skill": "Primary",
    "secondary_skill": "Secondary", 
    "roles": ["Role1", "Role2"],
    "validation_score": 95,
    "corrections_made": ["Fixed name format", "Standardized phone"]
}}
"""

    @staticmethod
    def get_fallback_extraction_prompt(text: str) -> str:
        """Simple fallback prompt when main extraction fails"""
        return f"""
Extract basic resume information:

Name: [Candidate's full name]
Email: [Email address]
Phone: [Phone number]
Experience: [Years as number]
Skills: [Top 5 technical skills]
Role: [Job title/position]

Resume:
{text[:2000]}

Return JSON:
{{"name": "", "email": "", "phone": "", "experience_years": 0, "skills": [], "role": ""}}
"""

# Usage examples and prompt selection logic
class PromptSelector:
    
    @staticmethod
    def select_optimal_prompt(text_length: int, extraction_type: str = "comprehensive") -> str:
        """Select the best prompt based on text length and extraction needs"""
        
        if extraction_type == "comprehensive":
            return ResumeExtractionPrompts.get_comprehensive_extraction_prompt
        elif extraction_type == "skills_only":
            return ResumeExtractionPrompts.get_skills_extraction_prompt
        elif extraction_type == "experience_only":
            return ResumeExtractionPrompts.get_experience_calculation_prompt
        elif extraction_type == "contact_only":
            return ResumeExtractionPrompts.get_contact_extraction_prompt
        elif extraction_type == "roles_only":
            return ResumeExtractionPrompts.get_role_extraction_prompt
        elif extraction_type == "fallback":
            return ResumeExtractionPrompts.get_fallback_extraction_prompt
        else:
            return ResumeExtractionPrompts.get_comprehensive_extraction_prompt

    @staticmethod
    def get_prompt_chain(text: str) -> list:
        """Get a chain of prompts for multi-step extraction"""
        return [
            ("contact", ResumeExtractionPrompts.get_contact_extraction_prompt(text)),
            ("experience", ResumeExtractionPrompts.get_experience_calculation_prompt(text)),
            ("skills", ResumeExtractionPrompts.get_skills_extraction_prompt(text)),
            ("roles", ResumeExtractionPrompts.get_role_extraction_prompt(text))
        ]