#!/usr/bin/env python3
"""
Test Script für das Enhanced Collision Detection System

Testet die neuen Kollisions-Agenten mit der erweiterten Methodik:
- Scratchpad-basierte Inter-Agent-Kommunikation
- Vollständige Kollisions-Typologie (vertikal, horizontal, systemübergreifend)
- Detaillierte Norm-Referenzierung
- Dashboard-Integration
- Custom Prompt Support
"""

import sys
import os
from datetime import datetime

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agents.planner_agent import AdvancedPlannerAgent
from agents.collision_detector import AdvancedCollisionDetector
from agents.delegation_checker import AdvancedDelegationChecker
from agents.temporal_agent import AdvancedTemporalLogicAgent
from agents.structure_agent import AdvancedStructureAgent
from agents.language_reviewer import AdvancedLanguageReviewer
from agents.constitution_eu_verifier import ConstitutionEUVerifier
from tools.collision_dashboard import CollisionDashboard
from agents.base import AgentScratchpad

def test_enhanced_collision_system():
    """Test the enhanced collision detection system with a sample legal text"""
    
    print("🚀 ENHANCED COLLISION DETECTION SYSTEM - TEST")
    print("=" * 60)
    print(f"Test gestartet: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}")
    print()
    
    # Sample legal text with potential collisions
    sample_text = """
    § 15 Digitale Verwaltungsverfahren
    
    (1) Behörden sind berechtigt, Verwaltungsverfahren vollständig digital durchzuführen.
    Die Verordnung (EU) 2016/679 (DSGVO) ist dabei uneingeschränkt zu beachten.
    
    (2) Abweichend von § 3 Abs. 2 VwVfG können Anträge ausschließlich elektronisch 
    eingereicht werden, sofern eine technische Infrastruktur vorhanden ist.
    
    (3) Der Bundesminister für Digitales wird ermächtigt, durch Rechtsverordnung 
    nähere Bestimmungen zu treffen. Das Zitiergebot nach Art. 80 Abs. 1 S. 3 GG 
    findet Anwendung.
    
    (4) Diese Bestimmung tritt am 1. Januar 2025 in Kraft. Bestehende Verfahren 
    sind bis zum 31. Dezember 2025 auf die neuen Regelungen umzustellen.
    """
    
    custom_prompt = """
    Prüfe besonders:
    - EU-DSGVO vs. deutsche Verwaltungsverfahren (vertikale Kollisionen)
    - Widersprüche zum VwVfG (horizontale Kollisionen)  
    - Ermächtigungsgrundlage nach Art. 80 GG
    - Übergangsregelungen und zeitliche Konflikte
    """
    
    # 1. Initialize Enhanced Planner
    print("1️⃣ ENHANCED PLANNER - Initialisierung")
    print("-" * 40)
    
    planner = AdvancedPlannerAgent()
    planning_result, scratchpad = planner.plan_comprehensive_with_scratchpad(
        task="Analyse eines Gesetzentwurfs zur Digitalisierung von Verwaltungsverfahren",
        document_preview=sample_text,
        custom_prompt=custom_prompt
    )
    
    print(f"✅ Research Mode: {planning_result['research_mode']}")
    print(f"✅ Collections: {', '.join(planning_result['collections'])}")
    print(f"✅ Agent Sequence: {len(planning_result['agent_sequence'])} Agenten")
    print(f"✅ Expected Complexity: {planning_result['expected_complexity']}")
    print()
    
    # 2. Run Collision Detection (always first)
    print("2️⃣ ADVANCED COLLISION DETECTOR")
    print("-" * 40)
    
    collision_detector = AdvancedCollisionDetector()
    collision_finding = collision_detector.run_with_scratchpad(
        chunk=sample_text,
        context="Digitale Verwaltung, DSGVO, VwVfG",
        scratchpad=scratchpad
    )
    
    print(f"✅ Kollisionen erkannt: {bool(collision_finding.collision_data)}")
    if collision_finding.collision_data:
        print(f"   Typ: {collision_finding.collision_data.collision_type}")
        print(f"   Schweregrad: {collision_finding.collision_data.collision_severity}")
        print(f"   Lösungsprinzipien: {', '.join(collision_finding.collision_data.applicable_principles)}")
    print(f"✅ Confidence: {collision_finding.confidence:.2f}")
    print()
    
    # 3. Run other agents in sequence
    agents_to_test = [
        ("ConstitutionEUVerifier", ConstitutionEUVerifier()),
        ("AdvancedDelegationChecker", AdvancedDelegationChecker()),
        ("AdvancedTemporalLogicAgent", AdvancedTemporalLogicAgent()),
        ("AdvancedStructureAgent", AdvancedStructureAgent()),
        ("AdvancedLanguageReviewer", AdvancedLanguageReviewer())
    ]
    
    all_findings = [collision_finding]
    
    for i, (agent_name, agent) in enumerate(agents_to_test, 3):
        print(f"{i}️⃣ {agent_name.upper()}")
        print("-" * 40)
        
        try:
            if hasattr(agent, 'run_with_scratchpad'):
                finding = agent.run_with_scratchpad(
                    chunk=sample_text,
                    context="Digitale Verwaltung, DSGVO, VwVfG",
                    scratchpad=scratchpad
                )
            else:
                # Fallback for ConstitutionEUVerifier
                finding = agent.run(
                    chunk=sample_text,
                    context="Digitale Verwaltung, DSGVO, VwVfG",
                    scratchpad=scratchpad
                )
            
            all_findings.append(finding)
            
            print(f"✅ Analysis completed")
            print(f"   Confidence: {finding.confidence:.2f}")
            print(f"   Severity: {finding.severity}")
            
            if finding.collision_data:
                print(f"   🔴 Neue Kollision erkannt: {finding.collision_data.collision_type}")
            
            if hasattr(finding, 'web_research_results') and finding.web_research_results:
                print(f"   🌐 Web Research: {len(finding.web_research_results)} Quellen")
            
        except Exception as e:
            print(f"❌ Fehler bei {agent_name}: {str(e)}")
        
        print()
    
    # 4. Generate Dashboard
    print("4️⃣ COLLISION DASHBOARD")
    print("-" * 40)
    
    dashboard = CollisionDashboard()
    dashboard_report = dashboard.generate_collision_overview(scratchpad)
    
    print("✅ Dashboard generiert")
    print(f"   Kollisionen insgesamt: {len(scratchpad.collision_findings)}")
    print(f"   Agenten aktiv: {len(scratchpad.agent_insights)}")
    print(f"   Report Länge: {len(dashboard_report)} Zeichen")
    print()
    
    # 5. Performance Summary
    print("5️⃣ PERFORMANCE SUMMARY")
    print("-" * 40)
    
    metrics = dashboard.get_collision_metrics(scratchpad)
    
    print(f"✅ Gesamtanalyse abgeschlossen")
    print(f"   Kollisionen: {metrics['total_collisions']}")
    print(f"   Research Mode: {metrics['research_mode']}")
    print(f"   Agent Activity: {sum(metrics['agent_activity'].values())} Insights")
    
    # Print collision distribution
    if metrics['total_collisions'] > 0:
        print("\n🎯 KOLLISIONS-VERTEILUNG:")
        for severity, count in metrics['severity_distribution'].items():
            if count > 0:
                severity_icon = {"critical": "🔴", "high": "🟡", "medium": "🟠", "low": "🟢"}.get(severity, "❓")
                print(f"   {severity_icon} {severity.upper()}: {count}")
        
        print("\n📊 KOLLISIONS-TYPEN:")
        for col_type, count in metrics['type_distribution'].items():
            if count > 0:
                type_icon = {
                    "vertical": "🔺", "horizontal": "↔️", "cross_system": "🔄",
                    "temporal": "⏰", "structural": "🏗️", "terminological": "📝"
                }.get(col_type, "❓")
                print(f"   {type_icon} {col_type.upper()}: {count}")
    
    print()
    print("=" * 60)
    print("🎉 ENHANCED COLLISION SYSTEM TEST COMPLETED")
    print(f"Test beendet: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}")
    
    # Return results for further analysis
    return {
        "planning_result": planning_result,
        "scratchpad": scratchpad,
        "findings": all_findings,
        "dashboard_report": dashboard_report,
        "metrics": metrics
    }

def print_detailed_dashboard_preview(dashboard_report: str):
    """Print a preview of the dashboard report"""
    
    print("\n" + "=" * 60)
    print("📊 DASHBOARD REPORT PREVIEW")
    print("=" * 60)
    
    # Print first 2000 characters of dashboard
    preview = dashboard_report[:2000]
    if len(dashboard_report) > 2000:
        preview += "\n\n... (Dashboard-Report gekürzt - vollständiger Report verfügbar)"
    
    print(preview)
    print("=" * 60)

if __name__ == "__main__":
    try:
        # Run the test
        results = test_enhanced_collision_system()
        
        # Show detailed dashboard preview
        print_detailed_dashboard_preview(results["dashboard_report"])
        
        print("\n✅ Test erfolgreich abgeschlossen!")
        print("\nDas Enhanced Collision Detection System ist bereit für den Einsatz.")
        
    except Exception as e:
        print(f"\n❌ Test fehlgeschlagen: {str(e)}")
        print("\nBitte Konfiguration und Dependencies prüfen.")
        sys.exit(1)
