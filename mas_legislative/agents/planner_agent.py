import sys
import os
import time
from datetime import datetime

from mas_legislative.agents.base import BaseAgent, AgentScratchpad, CollisionData, Finding
from mas_legislative.config import *
from typing import List, Dict, Any, Optional, Tuple
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json

# Import dashboard and enhanced tools
from mas_legislative.tools.collision_dashboard import CollisionDashboard
from mas_legislative.utils.logger import logger

class AdvancedPlannerAgent(BaseAgent):
    def __init__(self):
        super().__init__()
        # 🆕 Planning model with per-agent effort (GPT‑5/O compatible)
        _model = get_agent_model("PLANNER") if 'get_agent_model' in globals() else PLANNER_MODEL
        _effort = get_agent_effort("PLANNER") if 'get_agent_effort' in globals() else REASONING_EFFORT
        try:
            self.o3_model = ChatOpenAI(model=_model, temperature=1, openai_api_key=OPENAI_API_KEY)
        except Exception:
            self.o3_model = ChatOpenAI(model=_model, temperature=1, openai_api_key=OPENAI_API_KEY)
        
        self.system_prompt = (
            "Du bist der ADVANCED ORCHESTRATOR eines Multi-Agenten-Systems zur kollisionsorientierten "
            "Gesetzesprüfung mit SCRATCHPAD-KOORDINATION. Du koordinierst:\n\n"
            
            "**VERFÜGBARE AGENTEN:**\n"
            "- **AdvancedHarmonizationAgent**: EU-Harmonisierung (Voll-/Mindest-/gemischt) + Öffnungsklauseln (vor Kollision)\n"
            "- **AdvancedCollisionDetector**: Hauptkollisionserkennung (nur bei EU‑Vergleich/Kollision erforderlich; nach Harmonization)\n"
            "- **ConstitutionEUVerifier**: Verfassungs- und EU-Rechtsprüfung\n"
            "- **FundamentalRightsAgent**: Grundrechte (Art. 1–19 GG), Verhältnismäßigkeit, Zitiergebot, Wesentlichkeit\n"
            "- **CompetenceAgent**: Kompetenzordnung Bund/Länder/EU (Art. 30, 70–74, 72, 23 GG; AEUV)\n"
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
            "1. EU-Kontext erkannt → HarmonizationAgent vor CollisionDetector einplanen\n"
            "2. CollisionDetector als Baseline direkt nach Harmonization (oder zuerst, wenn kein EU-Kontext)\n"
            "3. Bei EU-Bezug: ConstitutionEUVerifier mit hoher Priorität\n"
            "4. Bei Delegationskonflikten: DelegationChecker verstärkt\n\n"
            
            "**DASHBOARD INTEGRATION:**\n"
            "- Echtzeit-Kollisions-Dashboard wird generiert\n"
            "- Performance-Tracking für alle Agenten\n"
            "- Integrierte Lösungsstrategien\n\n"
            
            "Analysiere Task und Custom Prompt. Bestimme:\n"
            "1. Collections (bundesgesetze/eu_law)\n"
            "2. Research Mode (standard/deep)\n"
            "3. Agent-Sequenz (CollisionDetector nur bei EU‑Vergleich/Kollision)\n"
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
        self.model_name = _model  # centrally controlled
        try:
            if str(self.model_name).lower().startswith(("o", "gpt-5")):
                self.llm = ChatOpenAI(model=self.model_name, temperature=1, openai_api_key=OPENAI_API_KEY)
            else:
                self.llm = ChatOpenAI(model=self.model_name, openai_api_key=OPENAI_API_KEY)
        except Exception:
            if str(self.model_name).lower().startswith(("o", "gpt-5")):
                self.llm = ChatOpenAI(model=self.model_name, temperature=1, openai_api_key=OPENAI_API_KEY)
            else:
                self.llm = ChatOpenAI(model=self.model_name, openai_api_key=OPENAI_API_KEY)
        
        # 🆕 O3-Enhanced Planning Prompt with Reasoning Traces
        self.o3_planning_prompt = ChatPromptTemplate.from_messages([
            ("system", f"""Du bist ein hochspezialisierter KI-Orchestrator für kollisionsorientierte Gesetzesprüfung.
 
 **DEINE AUFGABE:**
 Analysiere die gegebene Aufgabe und erstelle einen optimalen Analyse-Plan mit detaillierter Begründung.
 
 **VERFÜGBARE AGENTEN:**
 - **AdvancedCollisionDetector**: Hauptkollisionserkennung (nur bei EU‑Vergleich/Kollision einsetzen)
 - **ConstitutionEUVerifier**: Verfassungs- und EU-Rechtsprüfung
 - **AdvancedDelegationChecker**: Art. 80 GG Ermächtigungsprüfung
 - **AdvancedTemporalLogicAgent**: Zeitliche Regelungen mit Lex posterior
 - **AdvancedStructureAgent**: Strukturprüfung mit Kollisions-Awareness
 - **AdvancedLanguageReviewer**: Terminologie-Kollisionen
 
 **COLLECTIONS:**
 - 'bundesgesetze': Deutsche Gesetze, Grundgesetz, nationale Rechtsnormen
 - 'eu_law': EU-Verordnungen, EU-Richtlinien, EU-Verträge
 
 **RESEARCH MODES:**
 - 'standard': Basis-Analyse
 - 'deep': Umfassende Analyse (Standard für rechtliche Komplexität)
 
 **REASONING PROCESS:**
 1. **Task Analysis**: Was ist die Kernaufgabe?
 2. **Complexity Assessment**: Wie komplex ist die rechtliche Materie?
 3. **Collection Selection**: Welche Datenquellen sind relevant?
 4. **Agent Sequencing**: Welche Agenten in welcher Reihenfolge?
 5. **Research Mode**: Standard oder Deep Research?
 
 {self.system_prompt}
 
 HINWEIS (HdR-AUDIT, falls aktiv): Priorisiere Agenten und Gates so, dass Scope-Extraktion (Adressaten/Gebiet/zeitlich/sachlich), Definitions-Glossar/Konsistenz, Vollzitat-Formatierung, Verweisungstechnik (statisch/dynamisch) und Änderungsliste (betroffene §§ anderer Gesetze) zuverlässig erfüllt werden. Plane erforderliche Validierungs-Gates (≥2 Pinpoints je Seite, Scope pro Kernnorm, Vollzitat-Quote ≥ 0.9).
 """),
            ("user", "{task}")
        ])
        
        # Standard prompt for fallback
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
                                          custom_prompt: str = "", user_selected_agents: List[str] = None) -> Tuple[Dict[str, Any], AgentScratchpad]:
        """
        Advanced comprehensive planning with scratchpad initialization
        
        Args:
            task: Description of the analysis task
            document_preview: Preview of document content for collection decision
            custom_prompt: Custom user instructions
            user_selected_agents: Optional list of user-selected agents to enforce (bypasses AI planning)
            
        Returns:
            Tuple of (planning_result, initialized_scratchpad)
        """
        start_time = time.time()
        
        # CRITICAL: If user explicitly selected agents, respect that choice!
        if user_selected_agents and isinstance(user_selected_agents, list) and len(user_selected_agents) > 0:
            # COMPREHENSIVE LOGGING
            print(f"\n{'='*80}")
            print(f"✅ PLANNER: USER AGENT SELECTION ENFORCED")
            print(f"   Input: {user_selected_agents}")
            print(f"   Count: {len(user_selected_agents)}")
            print(f"   Bypassing AI planning completely")
            print(f"{'='*80}\n")
            
            logger.log_agent_progress("ADVANCED_PLANNER", "USER_AGENT_SELECTION_ENFORCED", {
                "selected_agents": user_selected_agents,
                "count": len(user_selected_agents),
                "message": "Bypassing AI planner - using user-selected agents only",
                "effective_sequence": user_selected_agents
            })
            
            # Return simple plan with only user-selected agents
            scratchpad = AgentScratchpad(initiated_by="AdvancedPlannerAgent", task_description=task, custom_prompt=custom_prompt)
            planning_result = {
                "collections": ["bundesgesetze", "eu_law"],  # Keep both collections available
                "research_mode": "intelligent",
                "agent_sequence": user_selected_agents,  # Use ONLY user-selected agents
                "collision_focus_areas": ["vertical", "horizontal", "cross_system"],
                "dashboard_config": {"realtime": True, "detailed_metrics": True},
                "reasoning": f"User-selected {len(user_selected_agents)} agent(s): {', '.join(user_selected_agents)}",
                "expected_complexity": "intelligent",
                "collection_weights": {"bundesgesetze": 0.5, "eu_law": 0.5}
            }
            
            # VERIFICATION LOG
            print(f"✅ PLANNER OUTPUT:")
            print(f"   agent_sequence: {planning_result['agent_sequence']}")
            print(f"   reasoning: {planning_result['reasoning']}\n")
            
            return (planning_result, scratchpad)
        
        start_time = time.time()
        
        logger.log_agent_start("ADVANCED_PLANNER", "comprehensive_planning", {
            "task_preview": task[:150],
            "has_document_preview": bool(document_preview),
            "has_custom_prompt": bool(custom_prompt)
        })
        try:
            from mas_legislative.tools.query_planner import plan_queries
            qp = plan_queries(task)
            # Honor intelligent collection hint from planner
            hinted = qp.get("collections_hint") if isinstance(qp, dict) else None
            if isinstance(hinted, list) and hinted:
                collections = [c for c in hinted if c in ["bundesgesetze", "eu_law"]] or ["bundesgesetze"]
            else:
                collections = ["bundesgesetze", "eu_law"]
            
            if not document_preview:
                document_preview = ""
            # Decide collections using preview as additional signal
            try:
                doc_cols = self.decide_collections(document_preview)
            except Exception as e:
                # Fallback if collection decision fails
                logger.log_error("PLANNER", e, {"action": "decide_collections_fallback"})
                doc_cols = []
            # Merge and dedup
            merged = []
            for c in (collections + doc_cols):
                if c in ["bundesgesetze", "eu_law"] and c not in merged:
                    merged.append(c)
            collections = merged or ["bundesgesetze"]

            # Respect scope strictly: user prompt can explicitly forbid EU scope regardless of preview
            # Enhanced detection: consider task + custom_prompt + document_preview for inclusion
            txt_prompt = (custom_prompt or "").lower()
            # Hard deny markers: force national-only even if preview mentions EU
            deny_eu_markers = [
                "nur bundesgesetz", "nur bundesgesetze", "nur deutsches recht", "ohne eu",
                "kein eu", "keine eu-normen", "nur nationale normen", "nur deutsches bundesgesetz"
            ]
            combined_text = f"{task} {document_preview or ''} {custom_prompt or ''}".lower()
            eu_markers = [
                "eur-lex", "celex", "aeuv", "tfeu", "eugh", "ecli", "union law", "eu-recht", "eu recht",
                "richtlinie", "verordnung", "directive", "regulation", "eu-norm", "eu norm", "grch", "grundrechtecharta"
            ]
            if any(m in txt_prompt for m in deny_eu_markers):
                collections = [c for c in (collections or []) if c != "eu_law"] or ["bundesgesetze"]
            else:
                # If EU is indicated anywhere in task/prompt/preview, ensure eu_law is included,
                # but do NOT remove eu_law unless explicitly denied.
                if any(m in combined_text for m in eu_markers):
                    if "eu_law" not in collections:
                        collections.append("eu_law")
            if not collections:
                collections = ["bundesgesetze"]
            # Determine research mode based on complexity
            research_mode = self._assess_complexity(task, document_preview, custom_prompt)
            # 🆕 O3-Enhanced planning with reasoning traces
            planning_input = self._create_enhanced_planning_input(task, collections, custom_prompt, research_mode)
            
            # Use O3 model for intelligent planning with reasoning traces
            o3_chain = self.o3_planning_prompt | self.o3_model | (lambda x: x.content)
            planning_json = o3_chain.invoke({"task": planning_input})
            try:
                logger.log_agent_ai_message("PLANNER", planning_json, kind="planning", meta={
                    "stage": "comprehensive_planning",
                    "collections": collections,
                    "complexity": research_mode
                })
            except Exception:
                pass
            
            # 🆕 Log O3 reasoning traces
            self._log_o3_reasoning_trace("planning", planning_json, {
                "task_preview": task[:150],
                "complexity": research_mode,
                "collections": collections
            })
            
            try:
                # 🔧 Clean JSON response for markdown code blocks
                cleaned_planning_json = self._clean_json_response(planning_json)
                planning_result = json.loads(cleaned_planning_json)
                
                # Ensure preferred baseline sequence (harmonization → collision → constitution → ...),
                # but gate CollisionDetector to EU‑Vergleich/Kollisionsbedarf.
                preferred = [
                    "AdvancedHarmonizationAgent",
                    "AdvancedCollisionDetector",
                    "ConstitutionEUVerifier",
                    "FundamentalRightsAgent",
                    "CompetenceAgent",
                    "AdvancedDelegationChecker",
                    "AdvancedTemporalLogicAgent",
                    "AdvancedStructureAgent",
                    "AdvancedLanguageReviewer",
                ]
                agent_sequence = planning_result.get("agent_sequence", [])
                # Merge while preserving preferred order for present agents
                present = {a for a in agent_sequence}
                ordered = [a for a in preferred if a in present]
                # Add any remaining agents at the end in original order
                for a in agent_sequence:
                    if a not in ordered:
                        ordered.append(a)
                
                # Create comprehensive result
                # Deterministic weights: eu_law 0.6, bundesgesetze 0.4 when both present
                def _pin_weights(cols: List[str]) -> Dict[str, float]:
                    if set(cols) == set(["bundesgesetze", "eu_law"]) or ("bundesgesetze" in cols and "eu_law" in cols):
                        return {"eu_law": 0.7, "bundesgesetze": 0.3}
                    # fallback: equal weights
                    base = 1.0/len(cols) if cols else 1.0
                    return {c: base for c in cols}

                result = {
                    "collections": planning_result.get("collections", collections),
                    "research_mode": planning_result.get("research_mode", research_mode),
                    "agent_sequence": ordered,
                    "collision_focus_areas": planning_result.get("collision_focus_areas", ["vertical", "horizontal", "cross_system"]),
                    "dashboard_config": planning_result.get("dashboard_config", {"realtime": True, "detailed_metrics": True}),
                    "reasoning": planning_result.get("reasoning", "Erweiterte kollisionsorientierte Analyse"),
                    "expected_complexity": planning_result.get("expected_complexity", research_mode),
                    "collection_weights": _pin_weights(planning_result.get("collections", collections))
                }
                # Ensure EU harmonization + verifier are present when EU context is detected
                eu_context_text = f"{task} {document_preview or ''} {custom_prompt or ''}".lower()
                eu_triggers = [
                    "eur-lex", "celex", "aeuv", "tfeu", "eugh", "ecli", "union law", "eu-recht", "eu recht",
                    "richtlinie", "verordnung", "directive", "regulation", "eu-norm", "eu norm", "grch", "grundrechtecharta"
                ]
                eu_context = ("eu_law" in result["collections"]) or any(t in eu_context_text for t in eu_triggers)
                # Harmonizer decision: for EU context, always derive a harmonization profile first.
                # Broaden triggers to also catch deviation/implementation phrasing.
                harmonizer_triggers = [
                    "harmonisierung", "harmonisation", "öffnungsklausel", "opening clause", "vollharmonisierung", "mindestharmonisierung", "gemischte harmonisierung",
                    "abweichung", "abweichungen", "deviation", "umsetzung", "implementierung"
                ]
                # Enforce harmonizer whenever EU context is present (robust default)
                needs_harmonizer = bool(eu_context)
                # Gate: include CollisionDetector only when EU comparison/collision is requested
                if not eu_context:
                    result["agent_sequence"] = [a for a in result["agent_sequence"] if a != "AdvancedCollisionDetector"]
                if needs_harmonizer and "AdvancedHarmonizationAgent" not in result["agent_sequence"]:
                    seq = result["agent_sequence"]
                    # place harmonization before collision if collision present; else prepend
                    try:
                        i = seq.index("AdvancedCollisionDetector")
                        if i > 0:
                            result["agent_sequence"] = seq[:i] + ["AdvancedHarmonizationAgent"] + seq[i:]
                        else:
                            result["agent_sequence"].insert(0, "AdvancedHarmonizationAgent")
                    except ValueError:
                        result["agent_sequence"].insert(0, "AdvancedHarmonizationAgent")
                if eu_context and "ConstitutionEUVerifier" not in result["agent_sequence"]:
                    seq = result["agent_sequence"]
                    try:
                        i = seq.index("AdvancedCollisionDetector")
                        result["agent_sequence"] = seq[:i+1] + ["ConstitutionEUVerifier"] + seq[i+1:]
                    except ValueError:
                        result["agent_sequence"].insert(0, "ConstitutionEUVerifier")
                # Heuristics: include FundamentalRightsAgent whenever "grundrecht", "freiheit", "informationelle Selbstbestimmung", "zitiergebot" present
                full_text = f"{task} {document_preview or ''} {custom_prompt or ''}".lower()
                gr_triggers = ["grundrecht", "freiheit", "informationelle selbstbestimmung", "art. 1", "art. 2", "art. 5", "art. 10", "art. 12", "art. 13", "art. 14", "zitiergebot", "verhältnismäßig", "parlamentsvorbehalt", "wesentlichkeit"]
                if any(t in full_text for t in gr_triggers) and "FundamentalRightsAgent" not in result["agent_sequence"]:
                    # place after ConstitutionEUVerifier
                    seq = result["agent_sequence"]
                    try:
                        i = seq.index("ConstitutionEUVerifier")
                        result["agent_sequence"] = seq[:i+1] + ["FundamentalRightsAgent"] + seq[i+1:]
                    except ValueError:
                        result["agent_sequence"].insert(0, "FundamentalRightsAgent")
                # Heuristics: include CompetenceAgent on federalism/EU triggers
                comp_triggers = ["kompetenz", "zuständigkeit", "art. 70", "art. 72", "bedarfsgesetz", "laender", "länder", "bund", "konkurrierend", "aeuv", "tfeu", "art. 23 gg"]
                if any(t in full_text for t in comp_triggers) and "CompetenceAgent" not in result["agent_sequence"]:
                    # place before DelegationChecker
                    seq = result["agent_sequence"]
                    try:
                        j = seq.index("AdvancedDelegationChecker")
                        result["agent_sequence"] = seq[:j] + ["CompetenceAgent"] + seq[j:]
                    except ValueError:
                        result["agent_sequence"].append("CompetenceAgent")
                # DelegationChecker tightening: only include if explicit triggers present
                triggers = ["art. 80 gg", "ermächtigung", "zitiergebot", "delegation"]
                trigger_text = (document_preview or task or "").lower()
                if not any(t in trigger_text for t in triggers):
                    result["agent_sequence"] = [a for a in result["agent_sequence"] if a != "AdvancedDelegationChecker"]
                
                # Initialize scratchpad
                scratchpad = self._initialize_scratchpad(result, custom_prompt)
                
                # Track performance
                duration = time.time() - start_time
                self.track_performance("comprehensive_planning", duration, {
                    "collections_count": len(result["collections"]),
                    "agents_count": len(result["agent_sequence"]),
                    "research_mode": result["research_mode"],
                    "complexity": research_mode
                })
                
                logger.log_agent_output("ADVANCED_PLANNER", "comprehensive_planning", {
                    "planning_successful": True,
                    "research_mode": result["research_mode"],
                    "agent_count": len(result["agent_sequence"]),
                    "expected_complexity": research_mode,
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
        """🆕 Assess complexity of the analysis task - Deep Research as Standard"""
        
        # 🆕 Enhanced complexity assessment with Deep Research preference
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
        
        # 🆕 Default to Deep Research Mode - only use standard for very simple cases
        if len(custom_prompt) > 200 or len(task) > 500:
            return "high"  # Prefer deep research
        elif any(keyword in full_text for keyword in ["nis2", "eu-recht", "verfassung", "kollision"]):
            return "high"  # Force deep research for legal complexity
        else:
            return "medium"  # Deep research as standard, even for "simple" cases
    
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
        
        # 🆕 Default to Deep Research Mode
        research_mode = planning_result.get("research_mode", "deep")  # Changed default from "standard" to "deep"
        
        scratchpad = AgentScratchpad(
            research_mode=research_mode,
            custom_prompt=(custom_prompt or ""),
            shared_context={
                "collections": planning_result.get("collections", []),
                "expected_complexity": planning_result.get("expected_complexity", "medium"),
                "collision_focus_areas": planning_result.get("collision_focus_areas", []),
                "dashboard_config": planning_result.get("dashboard_config", {}),
                "planning_reasoning": planning_result.get("reasoning", ""),
                "deep_research_default": True  # Flag for deep research as standard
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
    
    def _clean_json_response(self, raw_response: str) -> str:
        """🔧 Clean JSON response by removing markdown code blocks"""
        # Remove ```json and ``` markers
        cleaned = raw_response.strip()
        
        # Remove opening ```json
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:].strip()
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:].strip()
        
        # Remove closing ```
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3].strip()
        
        return cleaned
    
    def _log_o3_reasoning_trace(self, operation: str, o3_response: str, context: Dict[str, Any]) -> None:
        """🆕 Log O3 reasoning traces for analysis and debugging"""
        try:
            # Extract reasoning traces from O3 response
            reasoning_traces = self._extract_reasoning_traces(o3_response)
            
            logger.log_agent_progress("O3_PLANNER", f"reasoning_trace_{operation}", {
                "operation": operation,
                "reasoning_steps": len(reasoning_traces),
                "context": context,
                "full_response_length": len(o3_response)
            })
            
            # Log detailed reasoning traces
            for i, trace in enumerate(reasoning_traces):
                try:
                    logger.log_agent_ai_message("PLANNER", trace, kind="o3_reasoning", meta={
                        "step": i+1,
                        "operation": operation
                    })
                except Exception:
                    logger.log_agent_progress("O3_PLANNER", f"reasoning_step_{i+1}", {
                        "step": i+1,
                        "reasoning": trace[:200] + "..." if len(trace) > 200 else trace,
                        "full_reasoning": trace
                    })
                
        except Exception as e:
            logger.log_error("O3_PLANNER", e, {
                "action": "reasoning_trace_logging",
                "operation": operation
            })
    
    def _extract_reasoning_traces(self, o3_response: str) -> List[str]:
        """🆕 Extract reasoning traces from O3 response"""
        traces = []
        
        try:
            import re
            
            # 🔧 Fixed regex patterns - escape asterisks properly
            reasoning_patterns = [
                r"\*\*Task Analysis:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Complexity Assessment:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Collection Selection:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Agent Sequencing:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Research Mode:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Reasoning:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Begründung:\*\*\s*(.*?)(?=\*\*|\n\n|$)"
            ]
            
            for pattern in reasoning_patterns:
                try:
                    matches = re.findall(pattern, o3_response, re.DOTALL | re.IGNORECASE)
                    for match in matches:
                        if match.strip():
                            traces.append(match.strip())
                except re.error as regex_err:
                    # Skip problematic patterns
                    continue
            
            # If no structured reasoning found, extract by paragraphs
            if not traces:
                paragraphs = [p.strip() for p in o3_response.split('\n\n') if p.strip() and not p.strip().startswith('{')]
                traces = paragraphs[:5]  # Limit to first 5 reasoning paragraphs
        
        except Exception as e:
            # Fallback: simple paragraph extraction
            traces = [o3_response[:200] + "..." if len(o3_response) > 200 else o3_response]
        
        return traces
    
    def _create_enhanced_fallback_plan(self, collections: List[str], task: str, 
                                     custom_prompt: str) -> Tuple[Dict[str, Any], AgentScratchpad]:
        """Create enhanced fallback plan when LLM planning fails"""
        
        # 🆕 Determine research mode based on task indicators - Default to Deep
        research_mode = "deep"  # Always default to deep research in fallback
        
        fallback_result = {
            "collections": collections,
            "research_mode": research_mode,
            "agent_sequence": [
                "AdvancedHarmonizationAgent", "AdvancedCollisionDetector", "ConstitutionEUVerifier", "FundamentalRightsAgent", "CompetenceAgent", "AdvancedDelegationChecker",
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
