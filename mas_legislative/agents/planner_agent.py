import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import BaseAgent
from config import *
from typing import List
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate

class PlannerAgent(BaseAgent):
    def __init__(self):
        self.system_prompt = (
            "Du bist der Orchestrator eines Multi‑Agenten‑Systems zur Gesetzesprüfung. "
            "Analysiere die Eingabeaufgabe (Gesetzesentwurf) inhaltlich und wähle für jede Chunk‑Analyse "
            "die folgende feste Sequenz spezialisierter Agenten: "
            "[constitution_eu_verifier, collision_detector, delegation_checker, temporal_agent, structure_agent, "
            "language_reviewer]. Gib die Liste exakt in dieser Reihenfolge als JSON-Array zurück."
        )
        self.model_name = PLANNER_MODEL
        self.llm = ChatOpenAI(model=self.model_name, openai_api_key=OPENAI_API_KEY)
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", "{task}")
        ])

    def run(self, task:str) -> List[str]:
        chain = self.prompt | self.llm | (lambda x: x.content)
        agents_json = chain.invoke({"task": task})
        try:
            import json
            agent_list = json.loads(agents_json)
            return agent_list
        except Exception:
            # fallback to default deterministic list
            return ["constitution_eu_verifier","collision_detector","delegation_checker",
                    "temporal_agent","structure_agent","language_reviewer"]
