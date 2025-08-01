import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import BaseAgent, Finding
from config import *
from typing import List, Dict, Any
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json

class ConstitutionEUVerifier(BaseAgent):
    def __init__(self):
        self.system_prompt = "Du prüfst, ob der Textabschnitt verfassungs- oder EU-rechtswidrig ist. Antworte als JSON {{'issue': str, 'confidence': 0-1, 'norm_refs': list}}."
        self.model_name = AGENT_MODEL
        self.llm = ChatOpenAI(model=self.model_name, temperature=0.0, openai_api_key=OPENAI_API_KEY)
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", "DRAFT_CHUNK:\n{chunk}\n---\nRETRIEVED_CONTEXT:\n{context}")
        ])
    def run(self, chunk:str, context:str) -> Finding:
        chain = self.prompt | self.llm | (lambda x: x.content)
        raw = chain.invoke({"chunk": chunk, "context": context})
        try:
            data = json.loads(raw)
            return Finding(**data)
        except Exception:
            return Finding(issue=raw[:200], confidence=0.5, severity="warning")
