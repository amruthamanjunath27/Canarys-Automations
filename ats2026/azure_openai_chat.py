# Copyright (c) 2024 GradientM IT Consulting & Services Pvt Ltd
# All rights reserved.

import os
from openai import AzureOpenAI
from dotenv import load_dotenv
from typing import List, Dict, Any
import json

load_dotenv()

class AzureOpenAIChatService:
    """Azure OpenAI powered chat service for ATS system"""
    
    def __init__(self):
        self.client = AzureOpenAI(
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            api_version=os.getenv("AZURE_OPENAI_API_VERSION"),
            azure_endpoint=os.getenv("AZURE_OPENAI_API_BASE")
        )
        self.deployment_name = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")
        
    def generate_response(self, user_message: str, candidates_context: List[Dict] = None) -> str:
        """Generate AI response using Azure OpenAI"""
        
        # System prompt for ATS context
        system_prompt = """You are an AI assistant for an Applicant Tracking System (ATS). 
        You help HR professionals and recruiters find and manage candidates. 
        
        Your capabilities include:
        - Answering questions about candidates
        - Providing insights on recruitment and hiring
        - Helping with candidate search and filtering
        - General HR and recruitment advice
        - Generating interview questions for specific roles
        - Providing best practices for interviewing
        
        Be professional, helpful, and provide actionable insights.
        If candidate data is provided, use it to give specific recommendations.
        Always aim to be supportive and informative for HR professionals."""
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ]
        
        # Add candidate context if available
        if candidates_context:
            context_message = f"Here are some relevant candidates from the database: {json.dumps(candidates_context, indent=2)}"
            messages.insert(-1, {"role": "system", "content": context_message})
        
        try:
            response = self.client.chat.completions.create(
                model=self.deployment_name,
                messages=messages,
                max_tokens=500,
                temperature=0.7
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            return f"I apologize, but I'm experiencing technical difficulties. Error: {str(e)}"
    
    def is_candidate_search_query(self, message: str) -> bool:
        """Determine if the message is asking for candidate search"""
        search_keywords = [
            'find', 'search', 'show', 'list', 'candidates', 'developers', 
            'engineers', 'experience', 'skills', 'python', 'java', 'react',
            'years', 'company', 'resume', 'cv', 'who has', 'with experience'
        ]
        
        # Exclude interview question requests from candidate search
        interview_keywords = ['interview questions', 'questions to ask', 'what to ask']
        
        message_lower = message.lower()
        
        # If it's an interview question, don't treat as candidate search
        if any(keyword in message_lower for keyword in interview_keywords):
            return False
            
        return any(keyword in message_lower for keyword in search_keywords)
    
    def generate_general_response(self, user_message: str) -> str:
        """Generate response for general HR/recruitment questions and interview questions"""
        
        # Check if it's an interview question request
        if self.is_interview_question_request(user_message):
            return self.generate_interview_questions(user_message)
        
        system_prompt = """You are an expert HR and recruitment consultant with deep knowledge in:
        - Recruitment best practices and strategies
        - Interview techniques and methodologies
        - Candidate evaluation and assessment
        - HR processes and workflows
        - Talent acquisition and retention
        - Technical and behavioral interviewing
        - Diversity and inclusion in hiring
        - Employment law and compliance
        
        Provide helpful, actionable advice. Be professional yet conversational.
        If asked about specific topics, provide detailed guidance with examples."""
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ]
        
        try:
            response = self.client.chat.completions.create(
                model=self.deployment_name,
                messages=messages,
                max_tokens=600,
                temperature=0.7
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            return f"I apologize, but I'm experiencing technical difficulties. Error: {str(e)}"
    
    def is_interview_question_request(self, message: str) -> bool:
        """Check if user is asking for interview questions"""
        interview_keywords = [
            'interview questions', 'questions to ask', 'interview', 'questions for',
            'what to ask', 'how to interview', 'technical questions', 'behavioral questions'
        ]
        message_lower = message.lower()
        return any(keyword in message_lower for keyword in interview_keywords)
    
    def generate_interview_questions(self, user_message: str) -> str:
        """Generate specific interview questions based on role/skill"""
        
        system_prompt = """You are an expert interviewer and HR consultant. Generate relevant interview questions based on the user's request.
        
        Provide:
        1. Technical questions (if applicable)
        2. Behavioral questions
        3. Situational questions
        4. Role-specific questions
        
        Format your response clearly with question categories and provide 3-5 questions per category.
        Include brief guidance on what to look for in answers."""
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ]
        
        try:
            response = self.client.chat.completions.create(
                model=self.deployment_name,
                messages=messages,
                max_tokens=800,
                temperature=0.8
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            return f"I apologize, but I'm experiencing technical difficulties. Error: {str(e)}"