import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import BaseAgent
from config import *
from typing import List, Dict, Any
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json

class PlannerAgent(BaseAgent):
    def __init__(self):
        self.system_prompt = (
            "Du bist der Orchestrator eines Multi‑Agenten‑Systems zur Gesetzesprüfung. "
            "Analysiere die Eingabeaufgabe (Gesetzesentwurf) inhaltlich und entscheide: "
            "1. Welche Collections (bundesgesetze/eu_law) für den Kontext relevant sind "
            "2. Die optimale Sequenz spezialisierter Agenten: "
            "[constitution_eu_verifier, collision_detector, delegation_checker, temporal_agent, structure_agent, "
            "language_reviewer]. "
            "Gib die Antwort als JSON zurück: "
            '{\"collections\": [\"bundesgesetze\", \"eu_law\"], \"agent_sequence\": [...], \"reasoning\": \"...\"}'
        )
        self.model_name = PLANNER_MODEL
        self.llm = ChatOpenAI(model=self.model_name, openai_api_key=OPENAI_API_KEY)
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", "{task}")
        ])
        
        # Collection decision prompt
        self.collection_prompt = ChatPromptTemplate.from_messages([
            ("system", (
                "Du analysierst Gesetzentwürfe und entscheidest, welche Datenquellen relevant sind. "
                "Verfügbare Collections: "
                "- 'bundesgesetze': Deutsche Gesetze, Grundgesetz, nationale Rechtsnormen "
                "- 'eu_law': EU-Verordnungen, EU-Richtlinien, EU-Verträge, EU-Rechtsprechung "
                "Analysiere den Textinhalt und gib eine Liste relevanter Collections zurück. "
                "Antworte als JSON: {\"collections\": [...], \"reasoning\": \"...\"}"
            )),
            ("user", "DOKUMENT_INHALT:\n{document_preview}")
        ])

    def run(self, task: str) -> List[str]:
        """Legacy method for backward compatibility - returns only agent sequence"""
        planning_result = self.plan_comprehensive(task)
        return planning_result.get("agent_sequence", [
            "constitution_eu_verifier", "collision_detector", "delegation_checker",
            "temporal_agent", "structure_agent", "language_reviewer"
        ])

    def plan_comprehensive(self, task: str, document_preview: str = None, custom_prompt: str = "") -> Dict[str, Any]:
        """
        Comprehensive planning including collection selection and agent sequencing
        
        Args:
            task: Description of the analysis task
            document_preview: Preview of document content for collection decision
            
        Returns:
            Dict with collections, agent_sequence, and reasoning
        """
        try:
            # First, determine relevant collections if document preview is available
            if document_preview:
                collections = self.decide_collections(document_preview)
            else:
                # Default to both collections if no preview
                collections = ["bundesgesetze", "eu_law"]
            
            # Then plan the agent sequence with collection context
            chain = self.prompt | self.llm | (lambda x: x.content)
            planning_input = f"{task}\n\nRelevante Collections: {collections}"
            planning_json = chain.invoke({"task": planning_input})
            
            try:
                planning_result = json.loads(planning_json)
                
                # Ensure we have all required fields
                result = {
                    "collections": planning_result.get("collections", collections),
                    "agent_sequence": planning_result.get("agent_sequence", [
                        "constitution_eu_verifier", "collision_detector", "delegation_checker",
                        "temporal_agent", "structure_agent", "language_reviewer"
                    ]),
                    "reasoning": planning_result.get("reasoning", "Standard agent sequence für deutsche Gesetzesprüfung"),
                    "collection_weights": self._calculate_collection_weights(
                        planning_result.get("collections", collections), 
                        document_preview or task
                    )
                }
                
                return result
                
            except json.JSONDecodeError:
                # Fallback parsing for malformed JSON
                return self._create_fallback_plan(collections, task)
                
        except Exception as e:
            # Complete fallback
            return self._create_fallback_plan(["bundesgesetze", "eu_law"], task)

    def decide_collections(self, document_preview: str) -> List[str]:
        """
        Decide which collections are relevant based on document content
        
        Args:
            document_preview: Preview of the document content
            
        Returns:
            List of relevant collection names
        """
        try:
            chain = self.collection_prompt | self.llm | (lambda x: x.content)
            collections_json = chain.invoke({"document_preview": document_preview[:3000]})  # Limit input size
            
            try:
                result = json.loads(collections_json)
                collections = result.get("collections", ["bundesgesetze"])
                
                # Validate collections
                valid_collections = [c for c in collections if c in ["bundesgesetze", "eu_law"]]
                if not valid_collections:
                    return ["bundesgesetze"]  # Default fallback
                
                return valid_collections
                
            except json.JSONDecodeError:
                # Fallback: analyze content heuristically
                return self._heuristic_collection_decision(document_preview)
                
        except Exception:
            # Error fallback
            return ["bundesgesetze"]

    def _heuristic_collection_decision(self, text: str) -> List[str]:
        """Fallback heuristic collection decision based on keywords"""
        text_lower = text.lower()
        
        collections = ["bundesgesetze"]  # Always include German law
        
        # EU law indicators
        eu_indicators = [
            "regulation", "directive", "commission", "council", "parliament",
            "european union", "eu", "treaty", "article", "annex", 
            "official journal", "oj", "verordnung (eu)", "richtlinie (eu)"
        ]
        
        if any(indicator in text_lower for indicator in eu_indicators):
            collections.append("eu_law")
        
        return collections

    def _calculate_collection_weights(self, collections: List[str], context: str) -> Dict[str, float]:
        """Calculate relative weights for different collections based on context"""
        weights = {}
        
        # Default equal weighting
        base_weight = 1.0 / len(collections) if collections else 1.0
        for collection in collections:
            weights[collection] = base_weight
        
        # Adjust weights based on context keywords
        context_lower = context.lower()
        
        # Increase EU law weight for EU-related content
        if "eu_law" in collections:
            eu_strength = sum(1 for keyword in [
                "regulation", "directive", "commission", "european", "eu", "treaty"
            ] if keyword in context_lower)
            
            if eu_strength > 0:
                weights["eu_law"] = min(0.7, base_weight + (eu_strength * 0.1))
                # Rebalance other collections
                remaining_weight = (1.0 - weights["eu_law"]) / (len(collections) - 1)
                for col in collections:
                    if col != "eu_law":
                        weights[col] = remaining_weight
        
        return weights

    def _create_fallback_plan(self, collections: List[str], task: str) -> Dict[str, Any]:
        """Create fallback plan when LLM planning fails"""
        return {
            "collections": collections,
            "agent_sequence": [
                "constitution_eu_verifier", "collision_detector", "delegation_checker",
                "temporal_agent", "structure_agent", "language_reviewer"
            ],
            "reasoning": f"Fallback planning für Task: {task[:100]}...",
            "collection_weights": {col: 1.0/len(collections) for col in collections}
        }
