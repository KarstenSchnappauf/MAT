import sys
import os
import time
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import BaseAgent, Finding, CollisionData, NormReference, AgentScratchpad
from config import *
from typing import List, Dict, Any, Optional, Tuple
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json

# Import enhanced retrieval and web search
from tools.retrieval import smart_collection_search, dual_collection_search, QDRANT_COLLECTION, EU_LAW_COLLECTION
from tools.tavily_search import search_legal_topic
from utils.logger import logger

class AdvancedCollisionDetector(BaseAgent):
    """
    Advanced Collision Detector implementing comprehensive collision methodology:
    - Vertikale Konflikte: EU-Recht ↔ Deutsches Recht
    - Horizontale Konflikte: Deutsche Gesetze gleicher Ebene  
    - Systemübergreifende Konflikte: Verschiedene Rechtssysteme
    
    Mit detaillierter Norm-Referenzierung und Web-Research für ähnliche Fälle
    """
    
    def __init__(self):
        super().__init__()
        
        # Enhanced collision detection prompts
        self.system_prompt_standard = (
            "Du bist ein hochspezialisierter Kollisionsdetektor für deutsche und EU-Rechtsanalyse. "
            "Analysiere JEDEN Textabschnitt systematisch auf drei Kollisionstypen:\n\n"
            
            "**VERTIKALE KONFLIKTE** (EU-Recht ↔ Deutsches Recht):\n"
            "- Prüfe Vorrang des EU-Rechts (Art. 23 GG)\n"
            "- Identifiziere Richtlinien-Umsetzungskonflikte\n"
            "- Erkenne Verordnungs-Überschneidungen\n\n"
            
            "**HORIZONTALE KONFLIKTE** (Deutsche Gesetze gleicher Ebene):\n"
            "- Widersprüche zwischen Bundesgesetzen\n"
            "- Competing Jurisdictionen\n"
            "- Inkonsistente Regelungsansätze\n\n"
            
            "**SYSTEMÜBERGREIFENDE KONFLIKTE** (Verschiedene Rechtsbereiche):\n"
            "- Verfassungsrecht vs. Fachrecht\n"
            "- Öffentliches vs. Privatrecht\n"
            "- Materielles vs. Verfahrensrecht\n\n"
            
            "**LÖSUNGSPRINZIPIEN** anwenden:\n"
            "1. **Lex superior derogat legi inferiori** (Höherrangiges verdrängt Niederrangiges)\n"
            "2. **Lex specialis derogat legi generali** (Spezielleres verdrängt Allgemeineres)\n"
            "3. **Lex posterior derogat legi priori** (Späteres verdrängt Früheres)\n\n"
            
            "**DETAILLIERTE NORMREFERENZIERUNG** erforderlich:\n"
            "- Exakte Paragraph/Absatz/Satz-Angaben\n"
            "- Vollständige Gesetzesbezeichnungen\n"
            "- Relevante Rechtsprechung wenn verfügbar\n\n"
            
            "Antworte als JSON mit detaillierter Kollisionsanalyse:\n"
            "{{\n"
            "  'collision_detected': bool,\n"
            "  'collision_type': 'vertical|horizontal|cross_system|none',\n"
            "  'collision_severity': 'critical|high|medium|low',\n"
            "  'affected_norms': ['detaillierte norm referenzen'],\n"
            "  'conflicting_passages': [{{'source': '', 'paragraph': '', 'content': ''}}],\n"
            "  'applicable_principles': ['lex_superior|lex_specialis|lex_posterior'],\n"
            "  'resolution_strategy': 'detaillierte lösungsstrategie',\n"
            "  'confidence': 0.0-1.0,\n"
            "  'detailed_analysis': 'umfassende begründung mit normverweisen',\n"
            "  'requires_web_research': bool\n"
            "}}"
        )
        
        self.model_name = AGENT_MODEL
        self.llm = ChatOpenAI(model=self.model_name, temperature=0.0, openai_api_key=OPENAI_API_KEY)
        
        # Standard mode prompts
        self.prompt_standard = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n\n"
                "RETRIEVED_CONTEXT:\n{context}\n\n" 
                "CUSTOM_PROMPT:\n{custom_prompt}\n\n"
                "Führe eine systematische Kollisionsanalyse durch."
            ))
        ])
        
        # Collections preference for collision detection
        self.preferred_collections = [QDRANT_COLLECTION, EU_LAW_COLLECTION]
        self.confidence_threshold = 0.6
        
    def run(self, chunk: str, context: str, scratchpad: Optional[AgentScratchpad] = None) -> Finding:
        """
        Main run method with scratchpad integration
        """
        if scratchpad is None:
            scratchpad = AgentScratchpad()
            
        return self.run_with_scratchpad(chunk, context, scratchpad)
    
    def run_with_scratchpad(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad) -> Finding:
        """
        Enhanced run method with scratchpad integration and collision sharing
        """
        start_time = time.time()
        
        logger.log_agent_start("ADVANCED_COLLISION_DETECTOR", "collision_analysis", {
            "research_mode": scratchpad.research_mode,
            "chunk_preview": chunk[:150],
            "custom_prompt_provided": bool(scratchpad.custom_prompt)
        })
        
        # Run collision analysis
        finding = self._run_standard_mode(chunk, context, scratchpad)
        
        # Update scratchpad with collision findings
        if finding.collision_data:
            insights = [
                f"Kollision erkannt: {finding.collision_data.collision_type}",
                f"Schweregrad: {finding.collision_data.collision_severity}",
                f"Betroffene Normen: {len(finding.collision_data.affected_norms)}",
                f"Lösungsprinzip: {', '.join(finding.collision_data.applicable_principles)}"
            ]
            self.update_scratchpad(scratchpad, insights, finding.collision_data)
        
        # Track performance
        duration = time.time() - start_time
        self.track_performance("collision_analysis", duration, {
            "mode": scratchpad.research_mode,
            "collision_detected": bool(finding.collision_data)
        })
        
        logger.log_agent_output("ADVANCED_COLLISION_DETECTOR", "collision_analysis", {
            "collision_detected": bool(finding.collision_data),
            "confidence": finding.confidence,
            "analysis_duration": duration
        })
        
        return finding
    
    def _run_standard_mode(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad) -> Finding:
        """Standard collision detection mode"""
        
        chain = self.prompt_standard | self.llm | (lambda x: x.content)
        raw = chain.invoke({
            "chunk": chunk,
            "context": context,
            "custom_prompt": scratchpad.custom_prompt
        })
        
        return self._parse_collision_response(raw, "standard")
    
    def _parse_collision_response(self, raw_response: str, mode: str) -> Finding:
        """Parse collision detection response and create Finding object"""
        
        try:
            data = json.loads(raw_response)
            
            # Create collision data if collision detected
            collision_data = None
            if data.get("collision_detected", False):
                collision_data = CollisionData(
                    collision_type=data.get("collision_type", "unknown"),
                    collision_severity=data.get("collision_severity", "medium"),
                    affected_norms=data.get("affected_norms", []),
                    conflicting_passages=data.get("conflicting_passages", []),
                    applicable_principles=data.get("applicable_principles", []),
                    resolution_strategy=data.get("resolution_strategy", ""),
                    confidence=data.get("confidence", 0.5)
                )
            
            # Create finding
            finding = Finding(
                issue=data.get("detailed_analysis", "Kollisionsanalyse durchgeführt"),
                confidence=data.get("confidence", 0.5),
                norm_refs=[],  # Will be populated later
                severity=data.get("collision_severity", "info") if collision_data else "info",
                details={
                    **data,
                    "analysis_mode": mode,
                    "collision_detection_applied": True
                },
                collision_data=collision_data,
                performance_metrics={}
            )
            
            return finding
            
        except json.JSONDecodeError as e:
            # Fallback for malformed JSON
            return Finding(
                issue=f"Kollisionsanalyse-Fehler: {raw_response[:200]}",
                confidence=0.3,
                severity="error",
                details={
                    "error": str(e),
                    "raw_response": raw_response[:500],
                    "analysis_mode": mode
                }
            )
        except Exception as e:
            return Finding(
                issue=f"Unerwarteter Fehler in Kollisionserkennung: {str(e)}",
                confidence=0.2,
                severity="error",
                details={
                    "error": str(e),
                    "analysis_mode": mode
                }
            )

# Backward compatibility alias
CollisionDetector = AdvancedCollisionDetector
