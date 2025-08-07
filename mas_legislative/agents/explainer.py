import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.base import BaseAgent
from config import *
from typing import List, Dict, Optional, Any
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json

# Import Tavily search functionality
from tools.tavily_search import search_current_legal_context
from utils.logger import logger

class ExplainerAgent(BaseAgent):
    def __init__(self):
        self.system_prompt = (
            "Fasse alle Findings zu einer verständlichen Erläuterung zusammen und schlage "
            "konkrete Änderungen vor. Ausgabe Markdown."
        )
        
        # Enhanced system prompt for web-context integration
        self.enhanced_system_prompt = (
            "Du erstellst einen hochwertigen, umfassenden Bericht basierend auf der durchgeführten "
            "Rechtsanalyse und aktuellen Kontextinformationen. Integriere sowohl die systematische "
            "Analyse als auch aktuelle Rechtsentwicklungen in deinen Bericht. "
            "Strukturiere den Bericht klar und biete konkrete, umsetzbare Empfehlungen. "
            "Ausgabe: Strukturierter Markdown-Bericht."
        )
        
        self.model_name = AGENT_MODEL
        self.llm = ChatOpenAI(model=self.model_name, temperature=0.0, openai_api_key=OPENAI_API_KEY)
        
        # Standard prompt (legacy support)
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", "FINDINGS_JSON:\n{findings}")
        ])
        
        # Enhanced prompt with web context
        self.enhanced_prompt = ChatPromptTemplate.from_messages([
            ("system", self.enhanced_system_prompt),
            ("user", (
                "SYSTEMATISCHE_ANALYSE:\n{findings}\n\n"
                "AKTUELLE_RECHTSENTWICKLUNGEN:\n{web_context}\n\n"
                "Erstelle einen umfassenden Bericht, der beide Informationsquellen intelligent verknüpft."
            ))
        ])

    def run(self, findings_json: str) -> str:
        """Legacy run method for backward compatibility"""
        chain = self.prompt | self.llm | (lambda x: x.content)
        md = chain.invoke({"findings": findings_json})
        return md

    def run_with_web_context(self, findings_json: str, enable_web_search: bool = True, 
                           max_web_searches: int = 3, custom_prompt: str = "") -> str:
        """
        Enhanced run method with optional web context integration
        
        Args:
            findings_json: JSON string of analysis findings
            enable_web_search: Whether to perform web search for additional context
            max_web_searches: Maximum number of web searches to perform
            
        Returns:
            Enhanced markdown report with current legal context
        """
        logger.log_agent_start("EXPLAINER", "enhanced_report_generation", {
            "findings_length": len(findings_json),
            "web_search_enabled": enable_web_search,
            "max_searches": max_web_searches,
            "enhancement_strategy": "web_context_integration"
        })
        
        # Parse findings for web search
        web_context = ""
        web_search_metadata = {"available": False, "results_count": 0}
        
        if enable_web_search:
            try:
                # Handle both JSON strings and formatted strings with dashboard
                if findings_json.strip().startswith("COLLISION_DASHBOARD:"):
                    # Extract JSON from formatted string
                    json_start = findings_json.find("DETAILED_FINDINGS:")
                    if json_start != -1:
                        json_part = findings_json[json_start + len("DETAILED_FINDINGS:"):].strip()
                        findings_data = json.loads(json_part) if json_part else []
                    else:
                        findings_data = []
                elif findings_json.strip():
                    # Standard JSON string
                    findings_data = json.loads(findings_json)
                else:
                    # Empty or None input
                    findings_data = []
                
                logger.log_agent_progress("EXPLAINER", "Performing web search for current legal context")
                
                # Search for current legal context
                web_search_result = search_current_legal_context(findings_data, max_web_searches)
                
                if web_search_result.get("available", False):
                    web_context = self._format_web_context(web_search_result)
                    web_search_metadata = {
                        "available": True,
                        "results_count": len(web_search_result.get("results", [])),
                        "successful_queries": web_search_result.get("metadata", {}).get("successful_searches", 0),
                        "summary": web_search_result.get("summary", "")
                    }
                    
                    logger.log_agent_progress("EXPLAINER", "Web context integration", 
                                            f"Integrated {web_search_metadata['results_count']} current sources")
                else:
                    logger.log_agent_progress("EXPLAINER", "Web search unavailable", 
                                            "Falling back to standard analysis-only report")
                    
            except json.JSONDecodeError as e:
                logger.log_error("EXPLAINER", e, {
                    "action": "findings_parsing_for_web_search",
                    "fallback": "standard_report_generation"
                })
            except Exception as e:
                logger.log_error("EXPLAINER", e, {
                    "action": "web_search_execution",
                    "fallback": "standard_report_generation"
                })
        
        # Generate report with or without web context
        if web_context and web_search_metadata["available"]:
            logger.log_agent_progress("EXPLAINER", "Generating enhanced report with web context")
            
            # Use custom prompt if provided
            if custom_prompt:
                enhanced_prompt_with_custom = self._create_custom_enhanced_prompt(custom_prompt)
                chain = enhanced_prompt_with_custom | self.llm | (lambda x: x.content)
                md = chain.invoke({
                    "findings": findings_json,
                    "web_context": web_context,
                    "custom_instructions": custom_prompt
                })
            else:
                chain = self.enhanced_prompt | self.llm | (lambda x: x.content)
                md = chain.invoke({
                    "findings": findings_json,
                    "web_context": web_context
                })
            
            # Add web context metadata to report
            md += self._append_web_search_metadata(web_search_metadata)
            
        else:
            logger.log_agent_progress("EXPLAINER", "Generating standard report without web context")
            if custom_prompt:
                md = self.run_with_custom_prompt(findings_json, custom_prompt)
            else:
                md = self.run(findings_json)
        
        logger.log_agent_output("EXPLAINER", "enhanced_report_generation", {
            "report_generated": True,
            "report_length": len(md),
            "web_context_included": bool(web_context),
            "web_sources_count": web_search_metadata.get("results_count", 0),
            "enhancement_successful": web_search_metadata.get("available", False)
        }, web_search_metadata)
        
        return md

    def should_use_web_search(self, findings_data: List[Dict]) -> bool:
        """
        Determine if web search would be beneficial based on findings
        
        Args:
            findings_data: Parsed findings from analysis
            
        Returns:
            True if web search is recommended
        """
        # Check for indicators that web search would be valuable
        web_search_indicators = 0
        
        for finding in findings_data:
            # High severity issues benefit from current context
            if finding.get("severity") in ["high", "critical", "error"]:
                web_search_indicators += 2
            
            # Constitutional or EU law issues benefit from recent developments
            issue_text = finding.get("issue", "").lower()
            if any(term in issue_text for term in ["verfassung", "eu-recht", "grundrecht", "europäisch"]):
                web_search_indicators += 1
            
            # Low confidence findings might benefit from additional sources
            if finding.get("confidence", 1.0) < 0.7:
                web_search_indicators += 1
        
        # Use web search if we have enough indicators or few findings (needs enrichment)
        return web_search_indicators >= 2 or len(findings_data) < 3

    def _format_web_context(self, web_search_result: Dict[str, Any]) -> str:
        """Format web search results for prompt integration"""
        if not web_search_result.get("results"):
            return "Keine aktuellen Rechtsentwicklungen verfügbar."
        
        context_parts = ["=== AKTUELLE RECHTSENTWICKLUNGEN ===\n"]
        
        # Add summary if available
        if summary := web_search_result.get("summary"):
            context_parts.append(f"Überblick: {summary}\n")
        
        # Add individual results
        context_parts.append("Relevante Quellen:\n")
        for i, result in enumerate(web_search_result["results"][:5], 1):  # Limit to top 5
            context_parts.append(
                f"{i}. **{result.get('title', 'Unbekannt')}** ({result.get('source_type', 'Quelle')})\n"
                f"   {result.get('content', '')[:300]}...\n"
                f"   URL: {result.get('url', '')}\n"
            )
        
        return "\n".join(context_parts)

    def _append_web_search_metadata(self, metadata: Dict[str, Any]) -> str:
        """Append web search metadata to the report"""
        if not metadata.get("available", False):
            return ""
        
        metadata_section = [
            "\n\n---\n",
            "## Hinweise zur Berichterstellung\n",
            f"Dieser Bericht integriert {metadata.get('results_count', 0)} aktuelle Rechtsinformationen ",
            f"aus {metadata.get('successful_queries', 0)} Websuchen. ",
            f"{metadata.get('summary', '')}\n",
            "\n*Die systematische Analyse basiert auf den Sammlungen 'bundesgesetze' und 'eu_law'. ",
            "Aktuelle Kontextinformationen wurden durch Websuche ergänzt.*"
        ]
        
        return "".join(metadata_section)

    def run_with_custom_prompt(self, findings_json: str, custom_prompt: str) -> str:
        """
        Generate report with custom user instructions
        
        Args:
            findings_json: JSON string of analysis findings
            custom_prompt: Custom user instructions for analysis focus
            
        Returns:
            Markdown report incorporating custom instructions
        """
        if not custom_prompt:
            return self.run(findings_json)
        
        logger.log_agent_start("EXPLAINER", "custom_prompt_report_generation", {
            "findings_length": len(findings_json),
            "custom_prompt_length": len(custom_prompt),
            "custom_prompt_preview": custom_prompt[:100] + "..." if len(custom_prompt) > 100 else custom_prompt
        })
        
        # Create custom prompt template
        custom_prompt_template = self._create_custom_prompt_template(custom_prompt)
        
        chain = custom_prompt_template | self.llm | (lambda x: x.content)
        md = chain.invoke({
            "findings": findings_json,
            "custom_instructions": custom_prompt
        })
        
        logger.log_agent_output("EXPLAINER", "custom_prompt_report_generation", {
            "report_generated": True,
            "report_length": len(md),
            "custom_instructions_integrated": True,
            "report_preview": md[:300] + "..." if len(md) > 300 else md
        })
        
        return md

    def _create_custom_prompt_template(self, custom_prompt: str) -> ChatPromptTemplate:
        """Create a prompt template that incorporates custom user instructions"""
        custom_system_prompt = (
            "Du erstellst einen hochwertigen, umfassenden Rechtsbericht basierend auf der durchgeführten "
            "Analyse. Du berücksichtigst dabei BESONDERS die spezifischen Anweisungen des Benutzers. "
            "Strukturiere den Bericht klar und fokussiere auf die vom Benutzer gewünschten Aspekte. "
            "Ausgabe: Strukturierter Markdown-Bericht mit Fokus auf Benutzeranweisungen."
        )
        
        return ChatPromptTemplate.from_messages([
            ("system", custom_system_prompt),
            ("user", (
                "ANALYSE_ERGEBNISSE:\n{findings}\n\n"
                "SPEZIFISCHE_BENUTZERANWEISUNGEN:\n{custom_instructions}\n\n"
                "Erstelle einen umfassenden Bericht, der die Analyse-Ergebnisse präsentiert und "
                "dabei BESONDERS auf die spezifischen Benutzeranweisungen eingeht."
            ))
        ])

    def _create_custom_enhanced_prompt(self, custom_prompt: str) -> ChatPromptTemplate:
        """Create enhanced prompt template with web context AND custom instructions"""
        custom_enhanced_system_prompt = (
            "Du erstellst einen hochwertigen, umfassenden Bericht basierend auf der systematischen "
            "Rechtsanalyse und aktuellen Kontextinformationen. Du berücksichtigst dabei BESONDERS "
            "die spezifischen Anweisungen des Benutzers. Integriere sowohl die systematische Analyse "
            "als auch aktuelle Rechtsentwicklungen und fokussiere dabei auf die vom Benutzer gewünschten Aspekte. "
            "Ausgabe: Strukturierter Markdown-Bericht mit Fokus auf Benutzeranweisungen und aktuellem Kontext."
        )
        
        return ChatPromptTemplate.from_messages([
            ("system", custom_enhanced_system_prompt),
            ("user", (
                "SYSTEMATISCHE_ANALYSE:\n{findings}\n\n"
                "AKTUELLE_RECHTSENTWICKLUNGEN:\n{web_context}\n\n"
                "SPEZIFISCHE_BENUTZERANWEISUNGEN:\n{custom_instructions}\n\n"
                "Erstelle einen umfassenden Bericht, der alle Informationsquellen intelligent verknüpft "
                "und dabei BESONDERS auf die spezifischen Benutzeranweisungen eingeht."
            ))
        ])
