import sys
import os
import time
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import BaseAgent, Finding, CollisionData, NormReference, AgentScratchpad
from config import *
from typing import List, Dict, Any, Optional
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json

# Import enhanced retrieval and web search
from tools.retrieval import smart_collection_search, QDRANT_COLLECTION, EU_LAW_COLLECTION
from tools.tavily_search import search_legal_topic
from utils.logger import logger

class AdvancedDelegationChecker(BaseAgent):
    """
    Advanced Delegation Checker mit Kollisions-Awareness für:
    - Verordnungsermächtigungen nach Art. 80 GG
    - EU-Delegierte Rechtsakte vs. Deutsche Ermächtigungen  
    - Zitiergebot und Bestimmtheitsgebot
    - Kollisionserkennung bei Delegationskonflikten
    """
    
    def __init__(self):
        super().__init__()
        
        self.system_prompt_standard = (
            "Du bist ein spezialisierter Delegationsprüfer für deutsche und EU-Rechtsanalyse mit "
            "KOLLISIONS-AWARENESS. Prüfe SYSTEMATISCH:\n\n"
            
            "**DEUTSCHE DELEGATION (Art. 80 GG):**\n"
            "- Ermächtigungsgrundlage vorhanden und hinreichend bestimmt?\n"
            "- Inhalt, Zweck und Ausmaß der Ermächtigung erkennbar?\n"
            "- Zitiergebot nach Art. 80 Abs. 1 S. 3 GG beachtet?\n"
            "- Wesentlichkeitstheorie eingehalten?\n\n"
            
            "**EU-DELEGATION vs. DEUTSCHE ERMÄCHTIGUNG:**\n"
            "- Kollision zwischen EU-delegierten Rechtsakten und deutschen Ermächtigungen?\n"
            "- Vorrang des EU-Rechts bei Delegationskonflikten?\n"
            "- Umsetzung von EU-Richtlinien durch deutsche Rechtsverordnungen?\n\n"
            
            "**KOLLISIONS-DETEKTION:**\n"
            "- **Vertikale Konflikte:** EU-Delegation vs. deutsche Ermächtigung\n"
            "- **Horizontale Konflikte:** Konkurrierende Ermächtigungsgrundlagen\n"
            "- **Systemübergreifende Konflikte:** Verschiedene Delegationsformen\n\n"
            
            "**LÖSUNGSPRINZIPIEN:**\n"
            "- Lex superior: EU-Recht vor deutschem Recht\n"
            "- Lex specialis: Spezielle Ermächtigung vor allgemeiner\n"
            "- Lex posterior: Neuere Ermächtigung bei Änderungen\n\n"
            
            "**DETAILLIERTE NORMREFERENZIERUNG:**\n"
            "- Exakte Artikel/Paragraph/Absatz-Angaben\n"
            "- Vollständige Ermächtigungsgrundlagen\n"
            "- Relevante Rechtsprechung zu Delegationsgrenzen\n\n"
            
            "Nutze verfügbare METADATEN (law_title, paragraph_number, references, legal_terms) "
            "für präzise Analyse.\n\n"
            
            "Antworte als JSON:\n"
            "{{\n"
            "  'delegation_issues': [{{'type': 'ermächtigung|zitiergebot|bestimmtheit|kollision', 'description': '', 'severity': 'critical|high|medium|low', 'affected_norm': ''}}],\n"
            "  'collision_detected': bool,\n"
            "  'collision_type': 'vertical|horizontal|cross_system|none',\n"
            "  'ermächtigungsgrundlage_vorhanden': bool,\n"
            "  'bestimmtheitsgebot_erfüllt': bool,\n"
            "  'zitiergebot_beachtet': bool,\n"
            "  'eu_delegation_konflikt': bool,\n"
            "  'norm_references': ['detaillierte referenzen'],\n"
            "  'resolution_strategy': 'lösungsstrategie',\n"
            "  'confidence': 0.0-1.0,\n"
            "  'detailed_analysis': 'umfassende delegationsanalyse',\n"
            "  'requires_web_research': bool\n"
            "}}"
        )
        
        self.model_name = AGENT_MODEL
        self.llm = ChatOpenAI(model=self.model_name, temperature=0.0, openai_api_key=OPENAI_API_KEY)
        
        # Standard prompt
        self.prompt_standard = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n\n"
                "RETRIEVED_CONTEXT:\n{context}\n\n"
                "SCRATCHPAD_KOLLISIONEN:\n{collision_context}\n\n"
                "CUSTOM_PROMPT:\n{custom_prompt}\n\n"
                "Führe eine systematische Delegationsanalyse mit Kollisions-Awareness durch."
            ))
        ])
        
        self.preferred_collections = [QDRANT_COLLECTION, EU_LAW_COLLECTION]
        self.confidence_threshold = 0.7
        
    def run(self, chunk: str, context: str, scratchpad: Optional[AgentScratchpad] = None) -> Finding:
        """Main delegation analysis with scratchpad integration"""
        if scratchpad is None:
            scratchpad = AgentScratchpad()
            
        return self.run_with_scratchpad(chunk, context, scratchpad)
    
    def run_with_scratchpad(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad) -> Finding:
        """Enhanced delegation checking with collision awareness"""
        start_time = time.time()
        
        logger.log_agent_start("ADVANCED_DELEGATION_CHECKER", "delegation_analysis", {
            "research_mode": scratchpad.research_mode,
            "collision_findings_available": len(scratchpad.collision_findings),
            "chunk_preview": chunk[:150]
        })
        
        # Create collision context from scratchpad
        collision_context = self._create_collision_context(scratchpad)
        
        # Run delegation analysis
        finding = self._run_standard_mode(chunk, context, scratchpad, collision_context)
        
        # Update scratchpad with delegation insights
        insights = [
            f"Delegationsanalyse: {finding.details.get('ermächtigungsgrundlage_vorhanden', 'Unbekannt')}",
            f"Bestimmtheitsgebot: {finding.details.get('bestimmtheitsgebot_erfüllt', 'Unbekannt')}",
            f"Zitiergebot: {finding.details.get('zitiergebot_beachtet', 'Unbekannt')}"
        ]
        
        # Check for new collisions detected by this agent
        new_collision = None
        if finding.details.get("collision_detected", False):
            new_collision = CollisionData(
                collision_type=finding.details.get("collision_type", "unknown"),
                collision_severity=finding.details.get("delegation_issues", [{}])[0].get("severity", "medium"),
                affected_norms=finding.details.get("norm_references", []),
                conflicting_passages=[],
                applicable_principles=["lex_superior"] if finding.details.get("eu_delegation_konflikt") else [],
                resolution_strategy=finding.details.get("resolution_strategy", ""),
                confidence=finding.confidence
            )
            insights.append(f"Delegationskollision erkannt: {new_collision.collision_type}")
        
        self.update_scratchpad(scratchpad, insights, new_collision)
        
        # Track performance
        duration = time.time() - start_time
        self.track_performance("delegation_analysis", duration, {
            "mode": scratchpad.research_mode,
            "collision_aware": len(scratchpad.collision_findings) > 0,
            "delegation_issues_found": len(finding.details.get("delegation_issues", []))
        })
        
        logger.log_agent_output("ADVANCED_DELEGATION_CHECKER", "delegation_analysis", {
            "delegation_issues_count": len(finding.details.get("delegation_issues", [])),
            "confidence": finding.confidence,
            "analysis_duration": duration,
            "collision_detected": bool(new_collision)
        })
        
        return finding
    
    def _create_collision_context(self, scratchpad: AgentScratchpad) -> str:
        """Create collision context from scratchpad for delegation analysis"""
        if not scratchpad.collision_findings:
            return "Keine vorherigen Kollisionsbefunde verfügbar."
        
        context_parts = ["=== KOLLISIONS-KONTEXT FÜR DELEGATIONSANALYSE ==="]
        
        for collision in scratchpad.collision_findings:
            context_parts.append(
                f"- {collision.collision_type.upper()} Kollision ({collision.collision_severity}): "
                f"{collision.resolution_strategy[:100]}..."
            )
            if collision.applicable_principles:
                context_parts.append(f"  Lösungsprinzipien: {', '.join(collision.applicable_principles)}")
        
        return "\n".join(context_parts)
    
    def _run_standard_mode(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad, collision_context: str) -> Finding:
        """Standard delegation checking mode"""
        
        chain = self.prompt_standard | self.llm | (lambda x: x.content)
        raw = chain.invoke({
            "chunk": chunk,
            "context": context,
            "collision_context": collision_context,
            "custom_prompt": scratchpad.custom_prompt
        })
        
        return self._parse_delegation_response(raw, "standard")
    
    def _parse_delegation_response(self, raw_response: str, mode: str) -> Finding:
        """Parse delegation analysis response"""
        
        try:
            data = json.loads(raw_response)
            
            # Determine severity based on delegation issues
            issues = data.get("delegation_issues", [])
            severity = "info"
            if issues:
                severities = [issue.get("severity", "low") for issue in issues]
                if "critical" in severities:
                    severity = "critical"
                elif "high" in severities:
                    severity = "high"
                elif "medium" in severities:
                    severity = "medium"
            
            finding = Finding(
                issue=data.get("detailed_analysis", "Delegationsanalyse durchgeführt"),
                confidence=data.get("confidence", 0.5),
                norm_refs=[],  # Will be populated later
                severity=severity,
                details={
                    **data,
                    "analysis_mode": mode,
                    "delegation_analysis_applied": True
                },
                performance_metrics={}
            )
            
            return finding
            
        except json.JSONDecodeError as e:
            return Finding(
                issue=f"Delegationsanalyse-Fehler: {raw_response[:200]}",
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
                issue=f"Unerwarteter Fehler in Delegationsanalyse: {str(e)}",
                confidence=0.2,
                severity="error",
                details={
                    "error": str(e),
                    "analysis_mode": mode
                }
            )

# Backward compatibility
DelegationChecker = AdvancedDelegationChecker
