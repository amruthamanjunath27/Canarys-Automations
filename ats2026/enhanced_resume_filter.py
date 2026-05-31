"""
Enhanced Resume Filter System
Validates resumes for essential information including email, phone, and other criteria
"""

import re
import logging
from typing import Dict, List, Tuple, Optional
from difflib import SequenceMatcher
from db_azure import get_all_candidates_from_azure

# Setup logging
logger = logging.getLogger(__name__)

class ResumeFilter:
    def __init__(self):
        self.validation_rules = {
            'email_required': True,
            'phone_required': True,
            'name_required': True,
            'min_name_length': 2,
            'max_name_length': 50,
            'allow_duplicate_email': False,
            'allow_duplicate_phone': False,
            'require_valid_email_domain': True,
            'require_valid_phone_format': True
        }
        
        # Common invalid/placeholder values
        self.invalid_emails = {
            'unknown@example.com', 'test@test.com', 'email@email.com',
            'noemail@domain.com', 'placeholder@email.com', 'temp@temp.com'
        }
        
        self.invalid_phones = {
            'N/A', 'Not Available', '0000000000', '1234567890',
            '9999999999', '0123456789', 'Unknown'
        }
        
        self.invalid_names = {
            'Unknown', 'N/A', 'Not Available', 'Candidate', 'Resume',
            'CV', 'Name', 'Applicant', 'User'
        }

    def validate_resume(self, name: str, email: str, phone: str, 
                       skills: str = None, experience: int = None, 
                       job_role: str = None) -> Dict:
        """
        Comprehensive resume validation
        Returns: {
            'is_valid': bool,
            'errors': List[str],
            'warnings': List[str],
            'score': float (0-1),
            'duplicate_info': Dict or None
        }
        """
        errors = []
        warnings = []
        score = 0.0
        duplicate_info = None
        
        # 1. Name validation
        name_result = self._validate_name(name)
        if not name_result['valid']:
            errors.extend(name_result['errors'])
        else:
            score += 0.2
            if name_result['warnings']:
                warnings.extend(name_result['warnings'])
        
        # 2. Email validation
        email_result = self._validate_email(email)
        if not email_result['valid']:
            errors.extend(email_result['errors'])
        else:
            score += 0.3
            if email_result['warnings']:
                warnings.extend(email_result['warnings'])
        
        # 3. Phone validation
        phone_result = self._validate_phone(phone)
        if not phone_result['valid']:
            errors.extend(phone_result['errors'])
        else:
            score += 0.2
            if phone_result['warnings']:
                warnings.extend(phone_result['warnings'])
        
        # 4. Duplicate check
        duplicate_result = self._check_duplicates(name, email, phone)
        if duplicate_result['found']:
            if duplicate_result['exact_match']:
                errors.append(f"Duplicate resume found: {duplicate_result['message']}")
            else:
                warnings.append(f"Potential duplicate: {duplicate_result['message']}")
            duplicate_info = duplicate_result
        else:
            score += 0.1
        
        # 5. Additional field validation
        additional_score = self._validate_additional_fields(skills, experience, job_role)
        score += additional_score['score']
        warnings.extend(additional_score['warnings'])
        
        is_valid = len(errors) == 0
        
        return {
            'is_valid': is_valid,
            'errors': errors,
            'warnings': warnings,
            'score': min(score, 1.0),
            'duplicate_info': duplicate_info,
            'validation_details': {
                'name': name_result,
                'email': email_result,
                'phone': phone_result,
                'duplicates': duplicate_result,
                'additional': additional_score
            }
        }

    def _validate_name(self, name: str) -> Dict:
        """Validate candidate name"""
        errors = []
        warnings = []
        
        if not name or name.strip() == '':
            errors.append("Name is required")
            return {'valid': False, 'errors': errors, 'warnings': warnings}
        
        name = name.strip()
        
        # Check for invalid placeholder names
        if name in self.invalid_names:
            errors.append(f"Invalid name: '{name}' appears to be a placeholder")
        
        # Length validation
        if len(name) < self.validation_rules['min_name_length']:
            errors.append(f"Name too short (minimum {self.validation_rules['min_name_length']} characters)")
        
        if len(name) > self.validation_rules['max_name_length']:
            warnings.append(f"Name very long ({len(name)} characters)")
        
        # Check for suspicious patterns
        if re.match(r'^[A-Z]+$', name):
            warnings.append("Name is all uppercase - may need formatting")
        
        if re.search(r'\d', name):
            warnings.append("Name contains numbers - please verify")
        
        if re.search(r'[^\w\s\-\.]', name):
            warnings.append("Name contains special characters - please verify")
        
        # Check for email or phone in name field
        if '@' in name:
            errors.append("Name field contains email address")
        
        if re.search(r'[\+\d\-\(\)\s]{8,}', name):
            warnings.append("Name field may contain phone number")
        
        return {
            'valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings
        }

    def _validate_email(self, email: str) -> Dict:
        """Validate email address"""
        errors = []
        warnings = []
        
        if not email or email.strip() == '':
            if self.validation_rules['email_required']:
                errors.append("Email is required")
            return {'valid': not self.validation_rules['email_required'], 'errors': errors, 'warnings': warnings}
        
        email = email.strip().lower()
        
        # Check for invalid placeholder emails
        if email in self.invalid_emails:
            errors.append(f"Invalid email: '{email}' is a placeholder")
        
        # Basic email format validation
        email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        if not re.match(email_pattern, email):
            errors.append("Invalid email format")
        
        # Domain validation
        if self.validation_rules['require_valid_email_domain'] and '@' in email:
            domain = email.split('@')[1]
            
            # Check for suspicious domains
            suspicious_domains = ['test.com', 'example.com', 'temp.com', 'fake.com']
            if domain in suspicious_domains:
                warnings.append(f"Suspicious email domain: {domain}")
            
            # Check for missing TLD
            if '.' not in domain:
                errors.append("Email domain missing top-level domain")
        
        # Check for common typos
        common_domains = {
            'gmial.com': 'gmail.com',
            'gmai.com': 'gmail.com',
            'yahooo.com': 'yahoo.com',
            'hotmial.com': 'hotmail.com'
        }
        
        if '@' in email:
            domain = email.split('@')[1]
            if domain in common_domains:
                warnings.append(f"Possible typo in email domain. Did you mean {common_domains[domain]}?")
        
        return {
            'valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings
        }

    def _validate_phone(self, phone: str) -> Dict:
        """Validate phone number"""
        errors = []
        warnings = []
        
        if not phone or phone.strip() == '':
            if self.validation_rules['phone_required']:
                errors.append("Phone number is required")
            return {'valid': not self.validation_rules['phone_required'], 'errors': errors, 'warnings': warnings}
        
        phone = phone.strip()
        
        # Check for invalid placeholder phones
        if phone in self.invalid_phones:
            errors.append(f"Invalid phone: '{phone}' is a placeholder")
        
        # Clean phone for validation
        clean_phone = re.sub(r'[^\d+]', '', phone)
        
        # Basic length validation
        if len(clean_phone) < 10:
            errors.append("Phone number too short (minimum 10 digits)")
        elif len(clean_phone) > 15:
            warnings.append("Phone number very long - please verify")
        
        # Format validation
        if self.validation_rules['require_valid_phone_format']:
            # Indian mobile number patterns
            indian_patterns = [
                r'^\+91[6-9]\d{9}$',  # +91 followed by 10 digits starting with 6-9
                r'^[6-9]\d{9}$',      # 10 digits starting with 6-9
                r'^0[6-9]\d{9}$'      # 0 followed by 10 digits starting with 6-9
            ]
            
            # International patterns
            international_patterns = [
                r'^\+\d{10,14}$',     # + followed by 10-14 digits
                r'^\d{10,14}$'        # 10-14 digits
            ]
            
            is_valid_format = False
            for pattern in indian_patterns + international_patterns:
                if re.match(pattern, clean_phone):
                    is_valid_format = True
                    break
            
            if not is_valid_format:
                warnings.append("Phone number format may be invalid")
        
        # Check for repeated digits
        if len(set(clean_phone.replace('+', ''))) <= 2:
            warnings.append("Phone number has too many repeated digits")
        
        return {
            'valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings
        }

    def _check_duplicates(self, name: str, email: str, phone: str) -> Dict:
        """Check for duplicate candidates based on email and phone only (not name)"""
        try:
            candidates = get_all_candidates_from_azure()
            
            for candidate in candidates:
                candidate_name = candidate.get('name', '')
                candidate_email = candidate.get('email', '')
                candidate_phone = candidate.get('phone', '')
                uploaded_by = candidate.get('uploaded_by', 'Unknown')
                
                # Exact email match
                if email and candidate_email and email.lower() == candidate_email.lower():
                    return {
                        'found': True,
                        'exact_match': True,
                        'type': 'email',
                        'message': f"Email '{email}' already exists for {candidate_name} (uploaded by {uploaded_by})",
                        'existing_candidate': candidate
                    }
                
                # Exact phone match
                if phone and candidate_phone and phone == candidate_phone:
                    return {
                        'found': True,
                        'exact_match': True,
                        'type': 'phone',
                        'message': f"Phone '{phone}' already exists for {candidate_name} (uploaded by {uploaded_by})",
                        'existing_candidate': candidate
                    }
                
                # Name similarity check removed - duplicates now checked only by email and phone
            
            return {'found': False}
            
        except Exception as e:
            logger.error(f"Error checking duplicates: {e}")
            return {'found': False, 'error': str(e)}

    def _validate_additional_fields(self, skills: str, experience: int, job_role: str) -> Dict:
        """Validate additional resume fields"""
        warnings = []
        score = 0.0
        
        # Skills validation
        if skills and skills.strip() and skills.strip() != 'N/A':
            score += 0.1
            skills_list = [s.strip() for s in skills.split(',') if s.strip()]
            if len(skills_list) < 3:
                warnings.append("Very few skills listed - consider adding more")
            elif len(skills_list) > 20:
                warnings.append("Too many skills listed - consider focusing on key skills")
        else:
            warnings.append("No skills information provided")
        
        # Experience validation
        if experience is not None and experience >= 0:
            score += 0.1
            if experience > 50:
                warnings.append("Experience seems unusually high - please verify")
        else:
            warnings.append("No experience information provided")
        
        # Job role validation
        if job_role and job_role.strip() and job_role.strip() not in ['Unknown', 'N/A']:
            score += 0.1
        else:
            warnings.append("No job role information provided")
        
        return {
            'score': score,
            'warnings': warnings
        }

    def get_filter_summary(self, validation_result: Dict) -> str:
        """Generate a human-readable summary of validation results"""
        if validation_result['is_valid']:
            status = "✅ VALID"
        else:
            status = "❌ INVALID"
        
        score = validation_result['score']
        score_text = f"Score: {score:.1%}"
        
        summary_parts = [f"{status} - {score_text}"]
        
        if validation_result['errors']:
            summary_parts.append(f"Errors: {len(validation_result['errors'])}")
        
        if validation_result['warnings']:
            summary_parts.append(f"Warnings: {len(validation_result['warnings'])}")
        
        if validation_result['duplicate_info'] and validation_result['duplicate_info']['found']:
            if validation_result['duplicate_info']['exact_match']:
                summary_parts.append("🔄 DUPLICATE FOUND")
            else:
                summary_parts.append("⚠️ POTENTIAL DUPLICATE")
        
        return " | ".join(summary_parts)

    def update_validation_rules(self, new_rules: Dict):
        """Update validation rules"""
        self.validation_rules.update(new_rules)
        logger.info(f"Updated validation rules: {new_rules}")

# Global instance
resume_filter = ResumeFilter()

def validate_resume_data(name: str, email: str, phone: str, 
                        skills: str = None, experience: int = None, 
                        job_role: str = None) -> Dict:
    """
    Main function to validate resume data
    Use this in your Flask routes before processing resumes
    """
    return resume_filter.validate_resume(name, email, phone, skills, experience, job_role)

def is_resume_valid(name: str, email: str, phone: str) -> bool:
    """Quick validation check - returns True if resume passes basic validation"""
    result = resume_filter.validate_resume(name, email, phone)
    return result['is_valid']

def get_validation_summary(name: str, email: str, phone: str, 
                          skills: str = None, experience: int = None, 
                          job_role: str = None) -> str:
    """Get a human-readable validation summary"""
    result = resume_filter.validate_resume(name, email, phone, skills, experience, job_role)
    return resume_filter.get_filter_summary(result)

# Configuration functions
def set_strict_validation():
    """Enable strict validation mode"""
    resume_filter.update_validation_rules({
        'email_required': True,
        'phone_required': True,
        'name_required': True,
        'allow_duplicate_email': False,
        'allow_duplicate_phone': False,
        'require_valid_email_domain': True,
        'require_valid_phone_format': True
    })

def set_lenient_validation():
    """Enable lenient validation mode"""
    resume_filter.update_validation_rules({
        'email_required': True,
        'phone_required': False,
        'name_required': True,
        'allow_duplicate_email': False,
        'allow_duplicate_phone': True,
        'require_valid_email_domain': False,
        'require_valid_phone_format': False
    })