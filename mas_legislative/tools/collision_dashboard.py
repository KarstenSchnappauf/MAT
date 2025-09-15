"""
Collision Dashboard System for MAS Legislative Analysis

Provides integrated collision analysis dashboard with:
- Real-time collision monitoring
- Performance metrics visualization  
- Detailed collision reports
- Resolution tracking
"""

import sys
import os
from datetime import datetime
from typing import List, Dict, Any, Optional
import json

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mas_legislative.agents.base import AgentScratchpad, CollisionData, Finding, NormReference
from mas_legislative.utils.logger import logger

class CollisionDashboard:
    """
    🆕 O3-Enhanced Advanced Collision Dashboard for comprehensive collision analysis tracking
    
    Features:
    - Executive Summary with Risk-Level Assessment
    - Deep Research Mode as Standard
    - O3-Model Integration (ohne Handlungsempfehlungen)
    - BGH-Standard Citation Support
    - Enhanced Performance Tracking
    """
    
    def __init__(self):
        # O3 Model for enhanced recommendations
        from langchain_openai import ChatOpenAI
        from mas_legislative.config import OPENAI_API_KEY, AGENT_MODEL, O3_REASONING_TEMPERATURE
        
        # 🆕 O3 Model for enhanced dashboard recommendations (fallback-safe)
        try:
            self.o3_model = ChatOpenAI(
                model=AGENT_MODEL,
                temperature=O3_REASONING_TEMPERATURE,
                openai_api_key=OPENAI_API_KEY
            )
        except Exception:
            # Fallback to a conservative default if configured model is unavailable
            self.o3_model = ChatOpenAI(
                model="gpt-4o-mini",
                temperature=O3_REASONING_TEMPERATURE,
                openai_api_key=OPENAI_API_KEY
            )
        
        self.dashboard_data = {
            "session_id": datetime.now().strftime("%Y%m%d_%H%M%S"),
            "start_time": datetime.now(),
            "total_collisions": 0,
            "collision_severity_counts": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "collision_type_counts": {"vertical": 0, "horizontal": 0, "cross_system": 0, "temporal": 0, "structural": 0, "terminological": 0},
            "agent_performance": {},
            "resolution_strategies": {},
            "active_collisions": [],
            "resolved_collisions": [],
            "scratchpad_updates": [],
            "research_mode": "deep",  # Default to deep research
            "o3_recommendations": [],
            "executive_summary": {},
            "enhanced_citations": []
        }
    
    def generate_collision_overview(self, scratchpad: AgentScratchpad) -> str:
        """Generate comprehensive collision overview for dashboard"""
        
        logger.log_agent_start("COLLISION_DASHBOARD", "generate_overview", {
            "collision_count": len(scratchpad.collision_findings),
            "agent_insights_count": len(scratchpad.agent_insights)
        })
        
        # Update dashboard data with current scratchpad
        self._update_dashboard_data(scratchpad)
        
        # 🆕 Generate O3-Enhanced Executive Summary first
        executive_summary = self._generate_o3_executive_summary(scratchpad)
        
        # Generate overview sections
        overview_sections = []
        
        # 1. 🆕 O3-Enhanced Executive Summary with Risk Assessment
        overview_sections.append(executive_summary)
        
        # 2. Enhanced Collision Analysis Matrix
        overview_sections.append(self._generate_enhanced_collision_matrix(scratchpad))
        
        # 3. 🆕 O3-Resolution Strategy Overview (recommendations disabled)
        overview_sections.append(self._generate_o3_resolution_overview(scratchpad))
        
        # 4. Enhanced Agent Performance Summary
        overview_sections.append(self._generate_enhanced_performance_summary(scratchpad))
        
        # 5. Detailed Collision Findings with BGH-Citations
        overview_sections.append(self._generate_detailed_findings_enhanced(scratchpad))
        
        dashboard_report = "\n\n".join(overview_sections)
        
        logger.log_agent_output("COLLISION_DASHBOARD", "generate_overview", {
            "report_length": len(dashboard_report),
            "sections_generated": len(overview_sections),
            "total_collisions_tracked": self.dashboard_data["total_collisions"]
        })
        
        return dashboard_report
    
    def _update_dashboard_data(self, scratchpad: AgentScratchpad) -> None:
        """Update internal dashboard data with scratchpad information"""
        
        # Count collisions by type and severity
        for collision in scratchpad.collision_findings:
            self.dashboard_data["total_collisions"] += 1
            
            # Count by severity
            severity = collision.collision_severity.lower()
            if severity in self.dashboard_data["collision_severity_counts"]:
                self.dashboard_data["collision_severity_counts"][severity] += 1
            
            # Count by type
            collision_type = collision.collision_type.lower()
            if collision_type in self.dashboard_data["collision_type_counts"]:
                self.dashboard_data["collision_type_counts"][collision_type] += 1
            
            # Track resolution strategies
            strategy = collision.resolution_strategy
            if strategy:
                if strategy not in self.dashboard_data["resolution_strategies"]:
                    self.dashboard_data["resolution_strategies"][strategy] = 0
                self.dashboard_data["resolution_strategies"][strategy] += 1
        
        # Track agent performance
        for agent_name, insights in scratchpad.agent_insights.items():
            if agent_name not in self.dashboard_data["agent_performance"]:
                self.dashboard_data["agent_performance"][agent_name] = {
                    "insights_count": 0,
                    "collision_detections": 0,
                    "performance_metrics": {}
                }
            
            self.dashboard_data["agent_performance"][agent_name]["insights_count"] = len(insights)
            
            # Count collision detections by this agent
            agent_collisions = [c for c in scratchpad.collision_findings 
                              if any(agent_name.lower() in insight.lower() for insight in insights)]
            self.dashboard_data["agent_performance"][agent_name]["collision_detections"] = len(agent_collisions)
        
        # Add scratchpad update
        self.dashboard_data["scratchpad_updates"].append({
            "timestamp": datetime.now().isoformat(),
            "collision_count": len(scratchpad.collision_findings),
            "agent_count": len(scratchpad.agent_insights),
            "research_mode": scratchpad.research_mode
        })
    
    def _generate_executive_summary(self, scratchpad: AgentScratchpad) -> str:
        """Generate executive summary section"""
        
        collision_count = len(scratchpad.collision_findings)
        agent_count = len(scratchpad.agent_insights)
        
        # Determine overall risk level
        critical_count = sum(1 for c in scratchpad.collision_findings if c.collision_severity == "critical")
        high_count = sum(1 for c in scratchpad.collision_findings if c.collision_severity == "high")
        
        if critical_count > 0:
            risk_level = "🔴 KRITISCH"
            risk_description = f"{critical_count} kritische Kollision(en) erfordern sofortige Aufmerksamkeit"
        elif high_count > 0:
            risk_level = "🟡 HOCH"
            risk_description = f"{high_count} schwerwiegende Kollision(en) identifiziert"
        elif collision_count > 0:
            risk_level = "🟢 MODERAT"
            risk_description = f"{collision_count} Kollision(en) mit mittlerem/niedrigem Risiko"
        else:
            risk_level = "✅ NIEDRIG"
            risk_description = "Keine Kollisionen erkannt"
        
        return f"""# 📊 KOLLISIONS-DASHBOARD - EXECUTIVE SUMMARY

**Analyse-Session:** {self.dashboard_data["session_id"]}  
**Zeitraum:** {self.dashboard_data["start_time"].strftime("%d.%m.%Y %H:%M")} - {datetime.now().strftime("%H:%M")}  
**Research Mode:** {scratchpad.research_mode.upper()}

## 🎯 Gesamtbewertung

**Risiko-Level:** {risk_level}  
**Beschreibung:** {risk_description}

**Erkannte Kollisionen:** {collision_count}  
**Analysierte Agenten:** {agent_count}  
**Performance-Modus:** {scratchpad.research_mode}"""
    
    def _generate_collision_matrix(self, scratchpad: AgentScratchpad) -> str:
        """Generate collision analysis matrix"""
        
        # Count collisions by type
        collision_types = {}
        for collision in scratchpad.collision_findings:
            col_type = collision.collision_type
            if col_type not in collision_types:
                collision_types[col_type] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
            
            severity = collision.collision_severity.lower()
            if severity in collision_types[col_type]:
                collision_types[col_type][severity] += 1
        
        matrix_rows = []
        matrix_rows.append("## 📈 KOLLISIONS-ANALYSE MATRIX")
        matrix_rows.append("")
        matrix_rows.append("| Kollisionstyp | Kritisch | Hoch | Mittel | Niedrig | Gesamt |")
        matrix_rows.append("|---------------|----------|------|--------|---------|--------|")
        
        for col_type, severities in collision_types.items():
            total = sum(severities.values())
            display_type = {
                "vertical": "🔺 Vertikal (EU↔DE)",
                "horizontal": "↔️ Horizontal (DE↔DE)", 
                "cross_system": "🔄 Systemübergreifend",
                "temporal": "⏰ Zeitlich",
                "structural": "🏗️ Strukturell",
                "terminological": "📝 Terminologisch"
            }.get(col_type, f"❓ {col_type.title()}")
            
            matrix_rows.append(f"| {display_type} | {severities['critical']} | {severities['high']} | {severities['medium']} | {severities['low']} | **{total}** |")
        
        # Add total row
        total_critical = sum(c.collision_severity == "critical" for c in scratchpad.collision_findings)
        total_high = sum(c.collision_severity == "high" for c in scratchpad.collision_findings)  
        total_medium = sum(c.collision_severity == "medium" for c in scratchpad.collision_findings)
        total_low = sum(c.collision_severity == "low" for c in scratchpad.collision_findings)
        total_all = len(scratchpad.collision_findings)
        
        matrix_rows.append("|---------------|----------|------|--------|---------|--------|")
        matrix_rows.append(f"| **GESAMT** | **{total_critical}** | **{total_high}** | **{total_medium}** | **{total_low}** | **{total_all}** |")
        
        return "\n".join(matrix_rows)
    
    def _generate_resolution_overview(self, scratchpad: AgentScratchpad) -> str:
        """Generate resolution strategy overview"""
        
        resolution_sections = []
        resolution_sections.append("## ⚖️ LÖSUNGSSTRATEGIEN ÜBERBLICK")
        resolution_sections.append("")
        
        # Group by applicable principles
        principle_groups = {"lex_superior": [], "lex_specialis": [], "lex_posterior": [], "other": []}
        
        for collision in scratchpad.collision_findings:
            principles = collision.applicable_principles
            if "lex_superior" in principles:
                principle_groups["lex_superior"].append(collision)
            elif "lex_specialis" in principles:
                principle_groups["lex_specialis"].append(collision)
            elif "lex_posterior" in principles:
                principle_groups["lex_posterior"].append(collision)
            else:
                principle_groups["other"].append(collision)
        
        # Generate principle-based summary
        principle_descriptions = {
            "lex_superior": "**Lex Superior** (Höherrangiges Recht verdrängt niederrangiges)",
            "lex_specialis": "**Lex Specialis** (Spezielleres Recht verdrängt allgemeineres)",  
            "lex_posterior": "**Lex Posterior** (Späteres Recht verdrängt früheres)",
            "other": "**Andere Lösungsansätze**"
        }
        
        for principle, collisions in principle_groups.items():
            if collisions:
                resolution_sections.append(f"### {principle_descriptions[principle]}")
                resolution_sections.append(f"**Anzahl Kollisionen:** {len(collisions)}")
                resolution_sections.append("")
                
                for i, collision in enumerate(collisions[:3], 1):  # Show max 3 examples
                    resolution_sections.append(f"{i}. **{collision.collision_type.title()}** - {collision.resolution_strategy[:100]}...")
                
                if len(collisions) > 3:
                    resolution_sections.append(f"   ... und {len(collisions) - 3} weitere")
                resolution_sections.append("")
        
        return "\n".join(resolution_sections)
    
    def _generate_performance_summary(self, scratchpad: AgentScratchpad) -> str:
        """Generate agent performance summary"""
        
        performance_sections = []
        performance_sections.append("## 🚀 AGENT PERFORMANCE ZUSAMMENFASSUNG")
        performance_sections.append("")
        
        # Add performance metrics table
        performance_sections.append("| Agent | Insights | Kollisionen | Effizienz | Status |")
        performance_sections.append("|-------|----------|-------------|-----------|--------|")
        
        for agent_name, insights in scratchpad.agent_insights.items():
            insights_count = len(insights)
            
            # Count collisions detected by this agent (simplified heuristic)
            agent_collisions = sum(1 for c in scratchpad.collision_findings 
                                 if agent_name.lower().replace("advanced", "").replace("_", "") in str(c.resolution_strategy).lower())
            
            # Calculate efficiency score
            efficiency = "⭐⭐⭐" if agent_collisions > 0 else "⭐⭐" if insights_count > 2 else "⭐"
            status = "🟢 Aktiv" if insights_count > 0 else "⚪ Inaktiv"
            
            performance_sections.append(f"| {agent_name} | {insights_count} | {agent_collisions} | {efficiency} | {status} |")
        
        # Add research mode info
        performance_sections.append("")
        performance_sections.append(f"**Research Mode:** {scratchpad.research_mode.upper()}")
        performance_sections.append(f"**Custom Prompt:** {'✅ Aktiv' if scratchpad.custom_prompt else '❌ Nicht gesetzt'}")
        
        return "\n".join(performance_sections)
    
    def _generate_detailed_findings(self, scratchpad: AgentScratchpad) -> str:
        """Generate detailed findings section"""
        
        findings_sections = []
        findings_sections.append("## 🔍 DETAILLIERTE KOLLISIONSBEFUNDE")
        findings_sections.append("")
        
        if not scratchpad.collision_findings:
            findings_sections.append("✅ **Keine Kollisionen erkannt** - Das Dokument zeigt keine Rechtskonflikte.")
            return "\n".join(findings_sections)
        
        # Sort collisions by severity
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        sorted_collisions = sorted(scratchpad.collision_findings, 
                                 key=lambda x: severity_order.get(x.collision_severity, 4))
        
        for i, collision in enumerate(sorted_collisions, 1):
            severity_icon = {
                "critical": "🔴",
                "high": "🟡", 
                "medium": "🟠",
                "low": "🟢"
            }.get(collision.collision_severity, "❓")
            
            type_icon = {
                "vertical": "🔺",
                "horizontal": "↔️",
                "cross_system": "🔄",
                "temporal": "⏰",
                "structural": "🏗️",
                "terminological": "📝"
            }.get(collision.collision_type, "❓")
            
            findings_sections.append(f"### {severity_icon} Kollision #{i}: {type_icon} {collision.collision_type.title()}")
            findings_sections.append(f"**Schweregrad:** {collision.collision_severity.upper()}")
            findings_sections.append(f"**Lösungsprinzipien:** {', '.join(collision.applicable_principles)}")
            findings_sections.append(f"**Betroffene Normen:** {len(collision.affected_norms)}")
            findings_sections.append("")
            findings_sections.append(f"**Lösungsstrategie:**")
            findings_sections.append(f"{collision.resolution_strategy}")
            findings_sections.append("")
            
            if collision.conflicting_passages:
                findings_sections.append("**Konflikt-Details:**")
                for j, passage in enumerate(collision.conflicting_passages[:2], 1):  # Max 2 passages
                    findings_sections.append(f"{j}. {passage}")
                findings_sections.append("")
        
        return "\n".join(findings_sections)
    
    def export_dashboard_data(self, filepath: Optional[str] = None) -> str:
        """Export dashboard data to JSON file"""
        
        if filepath is None:
            filepath = f"collision_dashboard_{self.dashboard_data['session_id']}.json"
        
        # Make data JSON serializable
        export_data = {
            **self.dashboard_data,
            "start_time": self.dashboard_data["start_time"].isoformat(),
            "export_time": datetime.now().isoformat()
        }
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(export_data, f, indent=2, ensure_ascii=False)
            
            logger.log_agent_output("COLLISION_DASHBOARD", "export_data", {
                "export_successful": True,
                "filepath": filepath,
                "data_size": len(json.dumps(export_data))
            })
            
            return filepath
            
        except Exception as e:
            logger.log_error("COLLISION_DASHBOARD", e, {
                "action": "export_dashboard_data",
                "filepath": filepath
            })
            return ""
    
    def _generate_o3_executive_summary(self, scratchpad: AgentScratchpad) -> str:
        """🆕 Generate O3-Enhanced Executive Summary with Risk Assessment"""
        try:
            from langchain.prompts import ChatPromptTemplate
            
            # Create O3 prompt for executive summary
            o3_summary_prompt = ChatPromptTemplate.from_messages([
                ("system", """Du bist ein hochspezialisierter Rechtsexperte für Executive Summaries und Risiko-Assessment.

Erstelle eine präzise Executive Summary basierend auf den Kollisionsbefunden:

**AUFGABE:**
1. **Risiko-Level Assessment**: Bewerte das Gesamtrisiko (Niedrig/Mittel/Hoch/Kritisch)
2. **Kollisions-Übersicht**: Fasse die wichtigsten Kollisionen zusammen
3. **Prioritäten-Matrix**: Identifiziere die dringendsten Handlungsfelder
4. **Strategische Empfehlungen**: Gib konkrete nächste Schritte

**FORMAT:**
- **Gesamtbewertung**: [Risiko-Level] - [Begründung]
- **Kritische Befunde**: [Top 3 wichtigste Kollisionen]
- **Handlungspriorität**: [Sofortige Maßnahmen]
- **Strategische Empfehlung**: [Langfristige Lösungsansätze]"""),
                ("human", "Kollisionsbefunde: {collision_data}\nAgent-Insights: {agent_insights}\nPerformance-Daten: {performance_data}")
            ])
            
            # Prepare data for O3 analysis
            collision_summary = []
            for collision in scratchpad.collision_findings:
                collision_summary.append({
                    "type": collision.collision_type,
                    "severity": collision.collision_severity,
                    "affected_norms": collision.affected_norms[:3],  # Top 3
                    "resolution_strategy": collision.resolution_strategy[:100]  # Summary
                })
            
            agent_summary = {}
            for agent, insights in scratchpad.agent_insights.items():
                agent_summary[agent] = insights[:2]  # Top 2 insights per agent
            
            # Generate O3 executive summary
            summary_chain = o3_summary_prompt | self.o3_model | (lambda x: x.content)
            
            o3_summary = summary_chain.invoke({
                "collision_data": json.dumps(collision_summary, ensure_ascii=False, indent=2),
                "agent_insights": json.dumps(agent_summary, ensure_ascii=False, indent=2),
                "performance_data": json.dumps(scratchpad.performance_metrics, ensure_ascii=False, indent=2)
            })
            try:
                # Log AI message content
                if isinstance(o3_summary, str) and o3_summary.strip():
                    logger.log_agent_ai_message("COLLISION_DASHBOARD", o3_summary, kind="assistant", meta={"stage": "o3_executive_summary"})
            except Exception:
                pass
            
            # Store for dashboard data
            self.dashboard_data["executive_summary"] = {
                "generated_at": datetime.now().isoformat(),
                "risk_level": self._extract_risk_level(o3_summary),
                "summary": o3_summary
            }
            
            return f"# 🎯 **EXECUTIVE SUMMARY - Enhanced Collision Analysis**\n\n{o3_summary}"
            
        except Exception as e:
            logger.log_error("COLLISION_DASHBOARD", e, {"action": "o3_executive_summary"})
            return self._generate_fallback_executive_summary(scratchpad)
    
    def _generate_enhanced_collision_matrix(self, scratchpad: AgentScratchpad) -> str:
        """🆕 Generate enhanced collision matrix with detailed norm references"""
        matrix_lines = ["# 📊 **ENHANCED COLLISION ANALYSIS MATRIX**\n"]
        
        if not scratchpad.collision_findings:
            matrix_lines.append("✅ **Keine Rechtskollisionen erkannt**\n")
            return "\n".join(matrix_lines)
        
        # Group by collision type
        collision_groups = {}
        for collision in scratchpad.collision_findings:
            collision_type = collision.collision_type
            if collision_type not in collision_groups:
                collision_groups[collision_type] = []
            collision_groups[collision_type].append(collision)
        
        # Generate enhanced matrix
        for collision_type, collisions in collision_groups.items():
            matrix_lines.append(f"## ⚔️ **{collision_type.upper()} KOLLISIONEN**")
            matrix_lines.append(f"**Anzahl:** {len(collisions)}")
            
            for i, collision in enumerate(collisions, 1):
                severity_icon = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}.get(collision.collision_severity, "⚪")
                
                matrix_lines.append(f"### {severity_icon} **Kollision #{i}** ({collision.collision_severity.upper()})")
                matrix_lines.append(f"**Betroffene Normen:** {len(collision.affected_norms)}")
                
                # Show first 3 affected norms with details
                for norm in collision.affected_norms[:3]:
                    matrix_lines.append(f"- {norm}")
                
                if len(collision.affected_norms) > 3:
                    matrix_lines.append(f"- ... und {len(collision.affected_norms) - 3} weitere")
                
                matrix_lines.append(f"**Lösungsprinzipien:** {', '.join(collision.applicable_principles)}")
                try:
                    conf_val = float(getattr(collision, "confidence", 0.0) or 0.0)
                except Exception:
                    conf_val = 0.0
                matrix_lines.append(f"**Confidence:** {conf_val:.2f}")
                matrix_lines.append("")
        
        return "\n".join(matrix_lines)
    
    def _generate_o3_resolution_overview(self, scratchpad: AgentScratchpad) -> str:
        """🆕 Generate O3-Enhanced resolution overview (no recommendations)"""
        try:
            from langchain.prompts import ChatPromptTemplate
            
            # Create neutral O3 prompt (no actionable recommendations)
            o3_resolution_prompt = ChatPromptTemplate.from_messages([
                ("system", """Du bist ein hochspezialisierter Rechtsexperte für Kollisionsauflösung.

Erstelle eine kurze, verständliche Übersicht (ohne Handlungsempfehlungen):

**AUSGABE (Markdown, kurz):**
- Wichtigste Kollisionsgruppen (Typ, Prinzip, Hierarchie) mit 1–2 Sätzen Erklärung
- Relevante Belege (Pinpoints/ECLI/CELEX) in Klammern
"""),
                ("human", "Kollisionsdaten: {collision_data}\nPrinzipien/Hierarchie: {resolution_strategies}")
            ])
            
            # Prepare resolution data
            resolution_data = []
            for collision in scratchpad.collision_findings:
                resolution_data.append({
                    "type": collision.collision_type,
                    "severity": collision.collision_severity,
                    "principles": collision.applicable_principles,
                    "strategy": collision.resolution_strategy,
                    "confidence": collision.confidence
                })
            
            # Generate O3 resolution overview
            resolution_chain = o3_resolution_prompt | self.o3_model | (lambda x: x.content)
            
            o3_resolutions = resolution_chain.invoke({
                "collision_data": json.dumps(resolution_data, ensure_ascii=False, indent=2),
                "resolution_strategies": json.dumps(self.dashboard_data["resolution_strategies"], ensure_ascii=False, indent=2)
            })
            try:
                if isinstance(o3_resolutions, str) and o3_resolutions.strip():
                    logger.log_agent_ai_message("COLLISION_DASHBOARD", o3_resolutions, kind="assistant", meta={"stage": "o3_resolution_overview"})
            except Exception:
                pass
            
            # Store neutral overview
            self.dashboard_data["o3_resolution_overview"] = {
                "generated_at": datetime.now().isoformat(),
                "overview": o3_resolutions
            }
            
            return f"# 🧭 **RESOLUTION OVERVIEW (ohne Empfehlungen)**\n\n{o3_resolutions}"
            
        except Exception as e:
            logger.log_error("COLLISION_DASHBOARD", e, {"action": "o3_resolution_overview"})
            return self._generate_fallback_resolution_overview(scratchpad)
    
    def _generate_enhanced_performance_summary(self, scratchpad: AgentScratchpad) -> str:
        """🆕 Generate enhanced performance summary with deep research metrics"""
        summary_lines = ["# 📈 **ENHANCED AGENT PERFORMANCE SUMMARY**\n"]
        
        summary_lines.append(f"**Research Mode:** {scratchpad.research_mode.upper()} (Standard: Deep)")
        summary_lines.append(f"**Analysierte Agenten:** {len(scratchpad.agent_insights)}")
        summary_lines.append(f"**Performance-Modus:** Deep Research als Standard")
        summary_lines.append("")
        
        # Agent-specific performance
        for agent_name, insights in scratchpad.agent_insights.items():
            summary_lines.append(f"## 🤖 **{agent_name}**")
            summary_lines.append(f"**Insights generiert:** {len(insights)}")
            
            # Show top insights
            for insight in insights[:3]:
                summary_lines.append(f"- {insight}")
            
            if len(insights) > 3:
                summary_lines.append(f"- ... und {len(insights) - 3} weitere Insights")
            
            summary_lines.append("")
        
        # Performance metrics if available
        if scratchpad.performance_metrics:
            summary_lines.append("## ⚡ **PERFORMANCE METRICS**")
            for metric, value in scratchpad.performance_metrics.items():
                if isinstance(value, (int, float)):
                    summary_lines.append(f"**{metric}:** {value:.2f}s" if isinstance(value, float) else f"**{metric}:** {value}")
                else:
                    summary_lines.append(f"**{metric}:** {value}")
            summary_lines.append("")
        
        return "\n".join(summary_lines)
    
    def _generate_detailed_findings_enhanced(self, scratchpad: AgentScratchpad) -> str:
        """🆕 Generate detailed findings with BGH-standard citations"""
        findings_lines = ["# 📋 **DETAILED COLLISION FINDINGS - Enhanced Citations**\n"]
        
        if not scratchpad.collision_findings:
            findings_lines.append("✅ **Keine detaillierten Kollisionsbefunde verfügbar**\n")
            return "\n".join(findings_lines)
        
        for i, collision in enumerate(scratchpad.collision_findings, 1):
            findings_lines.append(f"## 📄 **Kollisionsbefund #{i}**")
            findings_lines.append(f"**Typ:** {collision.collision_type}")
            findings_lines.append(f"**Schweregrad:** {collision.collision_severity}")
            try:
                conf_val2 = float(getattr(collision, "confidence", 0.0) or 0.0)
            except Exception:
                conf_val2 = 0.0
            findings_lines.append(f"**Confidence:** {conf_val2:.2f}")
            findings_lines.append("")
            
            # Affected norms with enhanced details
            if collision.affected_norms:
                findings_lines.append("### 📖 **Betroffene Normen:**")
                for norm in collision.affected_norms:
                    findings_lines.append(f"- {norm}")
                findings_lines.append("")
            
            # Conflicting passages with Qdrant references
            if collision.conflicting_passages:
                findings_lines.append("### ⚔️ **Konfligierende Passagen:**")
                for passage in collision.conflicting_passages:
                    findings_lines.append(f"**Quelle:** {passage.get('source', 'Unbekannt')}")
                    findings_lines.append(f"**Paragraph:** {passage.get('paragraph', 'Unbekannt')}")
                    if passage.get('qdrant_id'):
                        findings_lines.append(f"**Qdrant-ID:** {passage.get('qdrant_id')}")
                    findings_lines.append(f"**Inhalt:** {passage.get('content', '')[:200]}...")
                    findings_lines.append("")
            
            # Resolution strategy
            if collision.resolution_strategy:
                findings_lines.append("### 🎯 **Lösungsstrategie:**")
                findings_lines.append(collision.resolution_strategy)
                findings_lines.append("")
            
            # Applicable principles
            if collision.applicable_principles:
                findings_lines.append("### ⚖️ **Anwendbare Rechtsprinzipien:**")
                for principle in collision.applicable_principles:
                    principle_description = {
                        "lex_superior": "Lex superior derogat legi inferiori - Höherrangiges Recht verdrängt niederrangiges",
                        "lex_specialis": "Lex specialis derogat legi generali - Spezielleres Recht verdrängt allgemeines",
                        "lex_posterior": "Lex posterior derogat legi priori - Späteres Recht verdrängt früheres"
                    }.get(principle, principle)
                    
                    findings_lines.append(f"- **{principle_description}**")
                findings_lines.append("")
        
        return "\n".join(findings_lines)
    
    def _extract_risk_level(self, o3_summary: str) -> str:
        """Extract risk level from O3 summary"""
        risk_keywords = {
            "kritisch": "Kritisch",
            "hoch": "Hoch", 
            "mittel": "Mittel",
            "niedrig": "Niedrig"
        }
        
        summary_lower = o3_summary.lower()
        for keyword, level in risk_keywords.items():
            if keyword in summary_lower:
                return level
        
        return "Unbekannt"
    
    def _generate_fallback_executive_summary(self, scratchpad: AgentScratchpad) -> str:
        """Fallback executive summary when O3 fails"""
        return f"""# 🎯 **EXECUTIVE SUMMARY - Standard Analysis**

**Gesamtbewertung:** {len(scratchpad.collision_findings)} Kollisionen erkannt
**Research Mode:** {scratchpad.research_mode}
**Analysierte Agenten:** {len(scratchpad.agent_insights)}

**Hinweis:** O3-Enhanced Analysis nicht verfügbar - Standard-Analyse verwendet"""
    
    def _generate_fallback_resolution_overview(self, scratchpad: AgentScratchpad) -> str:
        """Fallback resolution overview when O3 fails"""
        return f"""# 🎯 **RESOLUTION STRATEGIES - Standard Analysis**

**Erkannte Kollisionen:** {len(scratchpad.collision_findings)}
**Verfügbare Lösungsprinzipien:** Lex superior, Lex specialis, Lex posterior

**Hinweis:** O3-Enhanced Recommendations nicht verfügbar - Standard-Analyse verwendet"""

    def get_collision_metrics(self, scratchpad: AgentScratchpad) -> Dict[str, Any]:
        """Get collision metrics for external analysis"""
        
        return {
            "total_collisions": len(scratchpad.collision_findings),
            "severity_distribution": {
                severity: sum(1 for c in scratchpad.collision_findings if c.collision_severity == severity)
                for severity in ["critical", "high", "medium", "low"]
            },
            "type_distribution": {
                col_type: sum(1 for c in scratchpad.collision_findings if c.collision_type == col_type)
                for col_type in ["vertical", "horizontal", "cross_system", "temporal", "structural", "terminological"]
            },
            "resolution_principles": {
                principle: sum(1 for c in scratchpad.collision_findings if principle in c.applicable_principles)
                for principle in ["lex_superior", "lex_specialis", "lex_posterior"]
            },
            "agent_activity": {
                agent: len(insights) for agent, insights in scratchpad.agent_insights.items()
            },
            "research_mode": scratchpad.research_mode,
            "analysis_timestamp": datetime.now().isoformat()
        }
