# Copyright (c) 2024 GradientM IT Consulting & Services Pvt Ltd
# All rights reserved.

import sqlite3
import re
from typing import List, Dict, Any
from functools import lru_cache
from db import DB_NAME, fetch_all_candidates
from azure_openai_chat import AzureOpenAIChatService

class ATSChatEngine:
    """Conversational AI interface for ATS system"""
    
    def __init__(self):
        self.db_name = DB_NAME
        self.conversation_history = []
        self.azure_openai = AzureOpenAIChatService()
        # Pre-compile regex patterns for better performance
        self._skill_patterns = [
            re.compile(r'python|java|javascript|js|react|angular|vue|node|nodejs', re.IGNORECASE),
            re.compile(r'sql|mysql|postgresql|mongodb|database', re.IGNORECASE),
            re.compile(r'aws|azure|gcp|cloud|docker|kubernetes|k8s', re.IGNORECASE),
            re.compile(r'machine learning|ml|ai|artificial intelligence|data science', re.IGNORECASE),
            re.compile(r'html|css|javascript|frontend|backend|fullstack', re.IGNORECASE),
            re.compile(r'c\+\+|c#|\.net|php|ruby|go|golang|rust', re.IGNORECASE),
            re.compile(r'analytics|excel|tableau|power bi|bi', re.IGNORECASE),
            re.compile(r'agile|scrum|kanban|project management', re.IGNORECASE)
        ]
        self._exp_patterns = [
            re.compile(r'(\d+)\+?\s*years?', re.IGNORECASE),
            re.compile(r'(\d+)\s*-\s*(\d+)\s*years?', re.IGNORECASE),
            re.compile(r'at least (\d+)\s*years?', re.IGNORECASE),
            re.compile(r'minimum (\d+)\s*years?', re.IGNORECASE)
        ]
        self._role_patterns = [
            re.compile(r'(software engineer|developer|programmer)', re.IGNORECASE),
            re.compile(r'(data scientist|data analyst|data engineer)', re.IGNORECASE),
            re.compile(r'(product manager|project manager|pm)', re.IGNORECASE),
            re.compile(r'(devops|sre|site reliability)', re.IGNORECASE),
            re.compile(r'(designer|ui|ux|frontend developer)', re.IGNORECASE),
            re.compile(r'(backend developer|full stack|fullstack)', re.IGNORECASE),
            re.compile(r'(qa|tester|quality assurance)', re.IGNORECASE),
            re.compile(r'(business analyst|ba|analyst)', re.IGNORECASE)
        ]
        self._name_pattern = re.compile(r'candidate named (\w+)|person called (\w+)|(\w+)\'s resume', re.IGNORECASE)
        
    @lru_cache(maxsize=128)
    def parse_natural_language(self, query: str) -> Dict[str, Any]:
        """Convert natural language query to structured search parameters"""
        # Initialize search parameters
        search_params = {
            'skills': [],
            'experience_min': None,
            'experience_max': None,
            'job_role': None,
            'name': None,
            'email': None
        }
        
        # Extract skills using pre-compiled patterns
        for pattern in self._skill_patterns:
            matches = pattern.findall(query)
            search_params['skills'].extend(matches)
        
        # Extract experience using pre-compiled patterns
        for pattern in self._exp_patterns:
            matches = pattern.findall(query)
            if matches:
                if isinstance(matches[0], tuple) and len(matches[0]) > 1:
                    search_params['experience_min'] = int(matches[0][0])
                    search_params['experience_max'] = int(matches[0][1])
                else:
                    val = matches[0] if isinstance(matches[0], str) else matches[0][0]
                    search_params['experience_min'] = int(val)
                break
        
        # Extract job role using pre-compiled patterns
        for pattern in self._role_patterns:
            match = pattern.search(query)
            if match:
                search_params['job_role'] = match.group(1)
                break
        
        # Extract name using pre-compiled pattern
        name_match = self._name_pattern.search(query)
        if name_match:
            search_params['name'] = next(group for group in name_match.groups() if group)
        
        return search_params
    
    def search_candidates(self, params: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Search candidates based on parsed parameters"""
        with sqlite3.connect(self.db_name) as conn:
            conn.row_factory = sqlite3.Row  # Enable dict-like access
            cursor = conn.cursor()
            
            # Build optimized query with indexes in mind
            conditions = []
            values = []
            
            if params['name']:
                conditions.append("name LIKE ? COLLATE NOCASE")
                values.append(f"%{params['name']}%")
                
            if params['job_role']:
                conditions.append("job_role LIKE ? COLLATE NOCASE")
                values.append(f"%{params['job_role']}%")
                
            if params['skills']:
                skill_conditions = ["skills LIKE ? COLLATE NOCASE" for _ in params['skills']]
                conditions.append(f"({' OR '.join(skill_conditions)})")
                values.extend(f"%{skill}%" for skill in params['skills'])
                    
            if params['experience_min'] is not None:
                conditions.append("experience >= ?")
                values.append(params['experience_min'])
                
            if params['experience_max'] is not None:
                conditions.append("experience <= ?")
                values.append(params['experience_max'])
            
            query = "SELECT name, email, phone, skills, experience, job_role, company, status FROM candidates"
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            
            cursor.execute(query, values)
            return [dict(row) for row in cursor.fetchall()]
    
    def generate_response(self, query: str, candidates: List[Dict] = None) -> str:
        """Generate natural language response based on search results or general query"""
        
        # Check if this is a candidate search query
        if self.azure_openai.is_candidate_search_query(query):
            if candidates is None:
                # Parse the query and search for candidates
                params = self.parse_natural_language(query)
                candidates = self.search_candidates(params)
            
            if not candidates:
                # Use AI to generate a helpful response when no candidates found
                return self.azure_openai.generate_response(
                    f"No candidates found for query: '{query}'. Please provide suggestions for refining the search."
                )
            
            # Generate AI response with candidate context
            candidate_summary = [{
                'name': c['name'],
                'job_role': c['job_role'], 
                'experience': c['experience'],
                'skills': c['skills'][:100] + '...' if len(c['skills']) > 100 else c['skills'],
                'company': c['company']
            } for c in candidates[:3]]  # Limit to top 3 for context
            
            ai_response = self.azure_openai.generate_response(query, candidate_summary)
            
            # Add structured candidate list
            if len(candidates) == 1:
                c = candidates[0]
                structured_info = (f"\n\n**Candidate Details:**\n"
                                 f"**{c['name']}** - {c['job_role']}\n"
                                 f"- Company: {c['company']}\n- Status: {c['status']}\n"
                                 f"- Experience: {c['experience']} years\n- Skills: {c['skills']}\n"
                                 f"- Email: {c['email']}\n- Phone: {c['phone']}")
            else:
                count = len(candidates)
                structured_info = f"\n\n**Found {count} candidates:**\n"
                for i, c in enumerate(candidates[:5], 1):
                    structured_info += f"{i}. **{c['name']}** - {c['job_role']} ({c['experience']} yrs) | {c['company']} - {c['status']}\n"
                
                if count > 5:
                    structured_info += f"\n... and {count - 5} more candidates."
            
            return ai_response + structured_info
        
        else:
            # General HR/recruitment question - use AI only
            return self.azure_openai.generate_general_response(query)
    
    @lru_cache(maxsize=1)
    def get_suggestions(self) -> List[str]:
        """Get suggested queries for users"""
        return [
            "Show me Python developers with 5+ years experience",
            "Find candidates with AWS and Docker skills",
            "Generate interview questions for software engineer",
            "What are the best practices for remote interviews?",
            "List all data scientists",
            "Interview questions for data scientist role",
            "Find frontend developers with React experience",
            "How to assess technical skills during interviews?",
            "Show me senior software engineers",
            "What questions to ask for cultural fit?",
            "Find candidates with cloud experience",
            "How to conduct effective phone screenings?"
        ]
