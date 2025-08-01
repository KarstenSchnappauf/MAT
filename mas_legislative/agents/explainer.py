import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import BaseAgent
from config import *
from typing import List, Dict
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json

class ExplainerAgent(BaseAgent):
    def __init__(self):
        self.system_prompt = (
            "Fasse alle Findings zu einer verständlichen Erläuterung zusammen und schlage "
            "konkrete Änderungen vor. Ausgabe Markdown."
        )
        self.model_name = AGENT_MODEL
        self.llm = ChatOpenAI(model=self.model_name, temperature=0.0, openai_api_key=OPENAI_API_KEY)
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", "FINDINGS_JSON:\n{findings}")
        ])

    def run(self, findings_json:str) -> str:
        chain = self.prompt | self.llm | (lambda x: x.content)
        md = chain.invoke({"findings": findings_json})
        return md
