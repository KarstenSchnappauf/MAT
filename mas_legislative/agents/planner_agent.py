import sys
import os
import time
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import BaseAgent, AgentScratchpad, CollisionData, Finding
from config import *
from typing import List, Dict, Any, Optional, Tuple
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json

# Import dashboard and enhanced tools
from tools.collision_dashboard import CollisionDashboard
from utils.logger import logger

class AdvancedPlannerAgent(BaseAgent):
    def __init__(self):
        super().__init__()
        
        self.system_prompt = (
            "Du bist der ADVANCED ORCHESTRATOR eines Multi-Agenten-Systems zur kollisionsorientierten "
            "Gesetzesprüfung mit SCRATCHPAD-KOORDINATION. Du koordinierst:\n\n"
            
            "**VERFÜGBARE AGENTEN:**\n"
            "- **AdvancedCollisionDetector**: Hauptkollisionserkennung (läuft IMMER zuerst)\n"
            "- **ConstitutionEUVerifier**: Verfassungs- und EU-Rechtsprüfung\n"
            "- **AdvancedDelegationChecker**: Ermächtigungsprüfung mit Kollisions-Awareness\n"
            "- **AdvancedTemporalLogicAgent**: Zeitliche Regelungen mit lex posterior\n"
            "- **AdvancedStructureAgent**: Strukturprüfung mit Kollisions-Awareness\n"
            "- **AdvancedLanguageReviewer**: Sprachprüfung mit Terminologie-Kollisionen\n\n"
            
            "**SCRATCHPAD-KOORDINATION:**\n"
            "- Alle Agenten teilen Kollisionsbefunde über Scratchpad\n"
            "- Jeder Agent berücksichtigt vorherige Kollisionsergebnisse\n"
            "- Research Mode: 'standard' oder 'deep' je nach Komplexität\n"
            "- Custom Prompt wird an alle Agenten weitergereicht\n\n"
            
            "**KOLLISIONS-PRIORISIERUNG:**\n"
            "1. CollisionDetector läuft IMMER zuerst (Baseline)\n"
            "2. Weitere Agenten basierend auf erkannten Kollisionstypen\n"
            "3. Bei EU-Bezug: ConstitutionEUVerifier mit hoher Priorität\n"
            "4. Bei Delegationskonflikten: DelegationChecker verstärkt\n\n"
            
            "**DASHBOARD INTEGRATION:**\n"
            "- Echtzeit-Kollisions-Dashboard wird generiert\n"
            "- Performance-Tracking für alle Agenten\n"
            "- Integrierte Lösungsstrategien\n\n"
            
            "Analysiere Task und Custom Prompt. Bestimme:\n"
            "1. Collections (bundesgesetze/eu_law)\n"
            "2. Research Mode (standard/deep)\n"
            "3. Agent-Sequenz (CollisionDetector IMMER zuerst)\n"
            "4. Spezielle Prioritäten basierend auf Kollisionsrisiko\n\n"
            
            "Antworte als JSON:\n"
            "{{\n"
            "  'collections': ['bundesgesetze', 'eu_law'],\n"
            "  'research_mode': 'standard|deep',\n"
            "  'agent_sequence': ['AdvancedCollisionDetector', ...],\n"
            "  'collision_focus_areas': ['vertical', 'horizontal', 'cross_system'],\n"
            "  'dashboard_config': {{'realtime': bool, 'detailed_metrics': bool}},\n"
            "  'reasoning': 'detaillierte begründung',\n"
            "  'expected_complexity': 'low|medium|high|critical'\n"
            "}}"
        )
        self.model_name = AGENT_MODEL  # Use same model as other agents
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

    def plan_comprehensive_with_scratchpad(self, task: str, document_preview: str = None, 
                                          custom_prompt: str = "") -> Tuple[Dict[str, Any], AgentScratchpad]:
        """
        Advanced comprehensive planning with scratchpad initialization
        
        Args:
            task: Description of the analysis task
            document_preview: Preview of document content for collection decision
            custom_prompt: Custom user instructions
            
        Returns:
            Tuple of (planning_result, initialized_scratchpad)
        """
        start_time = time.time()
        
        logger.log_agent_start("ADVANCED_PLANNER", "comprehensive_planning", {
            "task_preview": task[:150],
            "has_document_preview": bool(document_preview),
            "has_custom_prompt": bool(custom_prompt)
        })
        try:
            # Determine collections and complexity
            if document_preview:
                collections = self.decide_collections(document_preview)
                complexity = self._assess_complexity(task, document_preview, custom_prompt)
            else:
                collections = ["bundesgesetze", "eu_law"]
                complexity = self._assess_complexity(task, "", custom_prompt)
            
            # Determine research mode based on complexity
            research_mode = "deep" if complexity in ["high", "critical"] else "standard"
            
            # Enhanced planning with collision focus
            planning_input = self._create_enhanced_planning_input(task, collections, custom_prompt, complexity)
            
            chain = self.prompt | self.llm | (lambda x: x.content)
            planning_json = chain.invoke({"task": planning_input})
            
            try:
                planning_result = json.loads(planning_json)
                
                # Ensure CollisionDetector is always first
                agent_sequence = planning_result.get("agent_sequence", [])
                if "AdvancedCollisionDetector" not in agent_sequence:
                    agent_sequence.insert(0, "AdvancedCollisionDetector")
                elif agent_sequence[0] != "AdvancedCollisionDetector":
                    agent_sequence.remove("AdvancedCollisionDetector")
                    agent_sequence.insert(0, "AdvancedCollisionDetector")
                
                # Create comprehensive result
                result = {
                    "collections": planning_result.get("collections", collections),
                    "research_mode": planning_result.get("research_mode", research_mode),
                    "agent_sequence": agent_sequence,
                    "collision_focus_areas": planning_result.get("collision_focus_areas", ["vertical", "horizontal", "cross_system"]),
                    "dashboard_config": planning_result.get("dashboard_config", {"realtime": True, "detailed_metrics": True}),
                    "reasoning": planning_result.get("reasoning", "Erweiterte kollisionsorientierte Analyse"),
                    "expected_complexity": planning_result.get("expected_complexity", complexity),
                    "collection_weights": self._calculate_collection_weights(
                        planning_result.get("collections", collections), 
                        document_preview or task
                    )
                }
                
                # Initialize scratchpad
                scratchpad = self._initialize_scratchpad(result, custom_prompt)
                
                # Track performance
                duration = time.time() - start_time
                self.track_performance("comprehensive_planning", duration, {
                    "collections_count": len(result["collections"]),
                    "agents_count": len(result["agent_sequence"]),
                    "research_mode": result["research_mode"],
                    "complexity": complexity
                })
                
                logger.log_agent_output("ADVANCED_PLANNER", "comprehensive_planning", {
                    "planning_successful": True,
                    "research_mode": result["research_mode"],
                    "agent_count": len(result["agent_sequence"]),
                    "expected_complexity": complexity,
                    "planning_duration": duration
                })
                
                return result, scratchpad
                
            except json.JSONDecodeError:
                # Enhanced fallback
                fallback_result, fallback_scratchpad = self._create_enhanced_fallback_plan(collections, task, custom_prompt)
                return fallback_result, fallback_scratchpad
                
        except Exception as e:
            logger.log_error("ADVANCED_PLANNER", e, {
                "action": "comprehensive_planning",
                "task_preview": task[:100]
            })
            # Complete fallback
            fallback_result, fallback_scratchpad = self._create_enhanced_fallback_plan(["bundesgesetze", "eu_law"], task, custom_prompt)
            return fallback_result, fallback_scratchpad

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

    def _assess_complexity(self, task: str, document_preview: str, custom_prompt: str) -> str:
        """Assess complexity of the analysis task"""
        
        complexity_indicators = {
            "critical": ["verfassungswidrig", "eu-vertragsverletzung", "grundrechte", "systemkollision"],
            "high": ["kollision", "widerspruch", "richtlinie", "verordnung", "delegation", "ermächtigung"],
            "medium": ["verweisung", "struktur", "übergang", "frist", "terminologie"],
            "low": ["sprache", "stil", "klarheit", "lesbarkeit"]
        }
        
        full_text = f"{task} {document_preview} {custom_prompt}".lower()
        
        for level, indicators in complexity_indicators.items():
            if any(indicator in full_text for indicator in indicators):
                return level
        
        # Default based on text length and custom prompt complexity
        if len(custom_prompt) > 200 or len(task) > 500:
            return "medium"
        else:
            return "low"
    
    def _create_enhanced_planning_input(self, task: str, collections: List[str], 
                                      custom_prompt: str, complexity: str) -> str:
        """Create enhanced planning input with collision focus"""
        
        planning_parts = [
            f"ANALYSE-TASK: {task}",
            f"VERFÜGBARE COLLECTIONS: {collections}",
            f"ERWARTETE KOMPLEXITÄT: {complexity}",
        ]
        
        if custom_prompt:
            planning_parts.append(f"CUSTOM PROMPT: {custom_prompt}")
        
        planning_parts.append(f"KOLLISIONS-FOKUS: Besondere Aufmerksamkeit auf {complexity}-Komplexität Kollisionen")
        
        return "\n\n".join(planning_parts)
    
    def _initialize_scratchpad(self, planning_result: Dict[str, Any], custom_prompt: str) -> AgentScratchpad:
        """Initialize scratchpad with planning results"""
        
        scratchpad = AgentScratchpad(
            research_mode=planning_result.get("research_mode", "standard"),
            custom_prompt=custom_prompt,
            shared_context={
                "collections": planning_result.get("collections", []),
                "expected_complexity": planning_result.get("expected_complexity", "medium"),
                "collision_focus_areas": planning_result.get("collision_focus_areas", []),
                "dashboard_config": planning_result.get("dashboard_config", {}),
                "planning_reasoning": planning_result.get("reasoning", "")
            }
        )
        
        # Add initial planning insights
        scratchpad.agent_insights["AdvancedPlannerAgent"] = [
            f"Planning completed for {planning_result.get('expected_complexity', 'medium')} complexity task",
            f"Research mode: {scratchpad.research_mode}",
            f"Agent sequence: {len(planning_result.get('agent_sequence', []))} agents",
            f"Collections: {', '.join(planning_result.get('collections', []))}"
        ]
        
        return scratchpad
    
    def _create_enhanced_fallback_plan(self, collections: List[str], task: str, 
                                     custom_prompt: str) -> Tuple[Dict[str, Any], AgentScratchpad]:
        """Create enhanced fallback plan when LLM planning fails"""
        
        # Determine research mode based on task indicators
        research_mode = "deep" if any(keyword in task.lower() for keyword in 
                                    ["kollision", "widerspruch", "eu", "verfassung"]) else "standard"
        
        fallback_result = {
            "collections": collections,
            "research_mode": research_mode,
            "agent_sequence": [
                "AdvancedCollisionDetector", "ConstitutionEUVerifier", "AdvancedDelegationChecker",
                "AdvancedTemporalLogicAgent", "AdvancedStructureAgent", "AdvancedLanguageReviewer"
            ],
            "collision_focus_areas": ["vertical", "horizontal", "cross_system"],
            "dashboard_config": {"realtime": True, "detailed_metrics": True},
            "reasoning": f"Fallback planning für Task: {task[:100]}... (enhanced collision-aware)",
            "expected_complexity": "medium",
            "collection_weights": {col: 1.0/len(collections) for col in collections}
        }
        
        fallback_scratchpad = self._initialize_scratchpad(fallback_result, custom_prompt)
        fallback_scratchpad.agent_insights["AdvancedPlannerAgent"].append("Fallback planning applied")
        
        return fallback_result, fallback_scratchpad

    def plan_comprehensive(self, task: str, document_preview: str = None, custom_prompt: str = "") -> Dict[str, Any]:
        """Legacy method for backward compatibility - returns only planning result"""
        planning_result, _ = self.plan_comprehensive_with_scratchpad(task, document_preview, custom_prompt)
        return planning_result

    def _create_fallback_plan(self, collections: List[str], task: str) -> Dict[str, Any]:
        """Legacy fallback method for backward compatibility"""
        fallback_result, _ = self._create_enhanced_fallback_plan(collections, task, "")
        return fallback_result

# Backward compatibility alias
PlannerAgent = AdvancedPlannerAgent
