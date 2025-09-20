"""
Tavily Search Integration for Legislative Analysis
Provides web search capabilities for current legal information and context
"""

import sys
import os
from typing import List, Dict, Optional, Any
import re
import hashlib
import requests
from datetime import datetime
from mas_legislative.utils.text_sanitizer import sanitize_query
import json

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mas_legislative.config import (
    TAVILY_API_KEY,
    WEB_SEARCH_DOMAIN_WHITELIST,
    WEB_SEARCH_EU_DOMAIN_WHITELIST,
    ENFORCE_LAW_QUALIFIED_QUERIES,
    TAVILY_EXCLUDE_GG_WHEN_NOT_CONSTITUTION,
    LOW_TAS_TAU,
    TAVILY_WHITELIST_ONLY_ON_LOW_TAS,
)
from mas_legislative.utils.logger import logger

# Import Tavily only if available
try:
    from langchain_community.tools.tavily_search import TavilySearchResults
    TAVILY_AVAILABLE = bool(TAVILY_API_KEY)
except ImportError:
    TAVILY_AVAILABLE = False
    logger.log_error("TAVILY", ImportError("langchain-community not available"), {
        "suggestion": "Install langchain-community for web search capabilities"
    })

DISABLE_WEB_SEARCH = False


def set_web_search_enabled(enabled: bool) -> None:
    """Enable or disable web search. Passing False disables web search."""
    global DISABLE_WEB_SEARCH
    DISABLE_WEB_SEARCH = not bool(enabled)


def set_web_search_disabled(disabled: bool) -> None:
    """Explicitly disable (True) or enable (False) web search."""
    global DISABLE_WEB_SEARCH
    DISABLE_WEB_SEARCH = bool(disabled)


class TavilyLegalSearch:
    """Enhanced Tavily search specifically tailored for legislative analysis"""
    
    def __init__(self):
        self.available = TAVILY_AVAILABLE and TAVILY_API_KEY is not None
        if self.available:
            self.search_tool = TavilySearchResults(
                api_key=TAVILY_API_KEY,
                max_results=8,
                search_depth="advanced",
                include_answer=True,
                include_raw_content=True
            )
        else:
            self.search_tool = None
            
        try:
            from mas_legislative.tools.retrieval import _current_agent_tag as _cur_agent
            from mas_legislative.utils import supervisor as _sup
            by_agent = _cur_agent() or "TAVILY"
            budget = _sup.snapshot(by_agent)
            _sup.log_snapshot(by_agent)
        except Exception:
            by_agent = "TAVILY"; budget = {}
        logger.log_agent_start("TAVILY", "initialization", {
            "available": self.available,
            "api_key_configured": bool(TAVILY_API_KEY),
            "search_depth": "advanced" if self.available else "unavailable",
            "by_agent": by_agent,
            "budget": budget,
        })

    def _normalize_tool_output(self, raw: Any) -> List[Dict[str, Any]]:
        """Normalize Tavily tool output into a list of result dicts.

        Handles variants:
        - list[dict]
        - dict with 'results' key
        - JSON string (loads to dict/list)
        - plain string → extract URLs as minimal results
        """
        import re
        if isinstance(raw, list):
            return [r for r in raw if isinstance(r, dict)]
        if isinstance(raw, dict):
            if isinstance(raw.get("results"), list):
                return [r for r in raw.get("results") if isinstance(r, dict)]
            # langchain Tool sometimes wraps under 'output'
            out = raw.get("output")
            if isinstance(out, list):
                return [r for r in out if isinstance(r, dict)]
            if isinstance(out, str):
                raw = out  # fallthrough to str parsing
        if isinstance(raw, str):
            try:
                j = json.loads(raw)
                return self._normalize_tool_output(j)
            except Exception:
                # very weak fallback: extract URLs
                urls = re.findall(r"https?://[^\s)]+", raw)
                cleaned = []
                for u in urls:
                    # strip stray quotes/parentheses
                    cu = u.strip().strip("'\"")
                    cu = cu.rstrip("')(")
                    # filter out Tavily API/tool endpoints
                    ul = cu.lower()
                    if "api.tavily.com" in ul or ul.endswith("tavily.com"):
                        continue
                    cleaned.append(cu)
                return [{"title": "", "url": u, "content": ""} for u in cleaned]
        return []

    def _include_domains_list(self, de_only: bool = False) -> List[str]:
        """Return normalized include_domains list from config, honoring de_only.

        The list contains bare hostnames without scheme or site: prefix.
        """
        try:
            base = WEB_SEARCH_DOMAIN_WHITELIST
            eu = WEB_SEARCH_EU_DOMAIN_WHITELIST
            domains = base if de_only else (base + eu)
            return list({d.replace('site:', '').replace('https://', '').replace('http://', '') for d in domains})
        except Exception:
            return []

    def _site_filters(self, include_domains: List[str]) -> str:
        """Build a space-OR site: filter expression as fallback when API doesn't accept include_domains."""
        if not include_domains:
            return ""
        return " OR ".join([f"site:{d}" for d in include_domains])

    def search_current_legal_context(self, findings: List[Dict], max_searches: int = 3) -> Dict[str, Any]:
        """
        Search for current legal context based on analysis findings
        
        Args:
            findings: List of findings from legal analysis
            max_searches: Maximum number of search queries to execute
            
        Returns:
            Dictionary with search results and metadata
        """
        if DISABLE_WEB_SEARCH:
            return {"available": False, "results": [], "error": "Web search disabled by configuration"}
        if not self.available:
            return {"available": False, "results": [], "error": "Tavily search not available"}
        
        try:
            from mas_legislative.tools.retrieval import _current_agent_tag as _cur_agent
            from mas_legislative.utils import supervisor as _sup
            by_agent = _cur_agent() or "TAVILY"
            budget = _sup.snapshot(by_agent)
            _sup.log_snapshot(by_agent)
        except Exception:
            by_agent = "TAVILY"; budget = {}
        logger.log_agent_start("TAVILY", "current_legal_context_search", {
            "findings_count": len(findings),
            "max_searches": max_searches,
            "search_strategy": "legal_context_focused",
            "by_agent": by_agent,
            "budget": budget,
        })
        
        # Extract key legal concepts and issues for search
        search_queries = [sanitize_query(q) for q in self._generate_search_queries(findings, max_searches)]
        # Guard: if all queries look like bare anchors (e.g., "§ 4", "Art. 26") without law hints, skip web search
        try:
            import re as _re
            def _bare(q: str) -> bool:
                return bool(_re.fullmatch(r"(?i)\s*(?:art\.|§)\s*\d+[a-z]?\s*", q))
            # soften guard if we have any law hint in findings (parent_law)
            has_law_hint = False
            try:
                for f in findings:
                    det = (f.get("details") or {}) if isinstance(f, dict) else {}
                    diag = det.get("retrieval_diagnostics") or {}
                    pl = diag.get("parent_law") or {}
                    if isinstance(pl, dict) and (pl.get("law_abbreviation") or pl.get("law_title")):
                        has_law_hint = True
                        break
            except Exception:
                has_law_hint = False
            if search_queries and all(_bare(q) for q in search_queries) and not has_law_hint:
                return {"available": True, "results": [], "metadata": {"queries_executed": 0, "total_results": 0, "successful_searches": 0, "query_details": [], "stop_reason": "bare_anchor_without_law_hint"}, "summary": ""}
        except Exception:
            pass
        
        all_results = []
        search_metadata = {
            "queries_executed": 0,
            "total_results": 0,
            "successful_searches": 0,
            "query_details": []
        }
        consecutive_empty = 0
        seen_queries = set()
        
        for i, query in enumerate(search_queries):
            # Deduplicate identical queries
            if query in seen_queries:
                continue
            seen_queries.add(query)
            try:
                from mas_legislative.utils import supervisor as _sup
                b = _sup.snapshot(by_agent)
            except Exception:
                b = {}
            try:
                logger.log_agent_progress("TAVILY", f"Executing search {i+1}/{len(search_queries)}", f"{query[:100]} (by_agent={by_agent}) budgets={b}")
                
                # Execute search with German legal context (extended domain whitelist)
                # Domain targeting from curated legal sources
                enhanced_query = f"Deutschland Recht Gesetz {query}"
                # Prefer API-side domain inclusion when supported by Tavily tool
                include_domains = self._include_domains_list(de_only=False)
                results_raw = None
                try:
                    # Preferred path for Tool API
                    results_raw = self.search_tool.invoke({"query": enhanced_query, "include_domains": include_domains, "search_depth": "advanced", "max_results": 8, "time_range": "365d"})
                except Exception:
                    # Fallback: some versions expect a plain string
                    # emulate include_domains by appending simple site: filters
                    site_filters = self._site_filters(include_domains)
                    results_raw = self.search_tool.run(f"{enhanced_query} {site_filters}")

                normalized = self._normalize_tool_output(results_raw)
                processed_results = self._process_search_results(normalized, query)
                # Extra hard filter to enforce whitelist in case upstream changes bypass _process_search_results
                try:
                    whitelist_hosts = [w.split(":",1)[-1] for w in (WEB_SEARCH_DOMAIN_WHITELIST + WEB_SEARCH_EU_DOMAIN_WHITELIST)]
                    processed_results = [r for r in processed_results if any(h in str(r.get("url","")) .lower() for h in whitelist_hosts)]
                except Exception:
                    pass
                # Count authoritative hits for monitoring and early stop
                authoritative_hits = 0
                try:
                    whitelist_hosts = [w.split(":",1)[-1] for w in (WEB_SEARCH_DOMAIN_WHITELIST + WEB_SEARCH_EU_DOMAIN_WHITELIST)]
                    for pr in processed_results:
                        ul = str(pr.get("url", "")).lower()
                        if any(h in ul for h in whitelist_hosts):
                            authoritative_hits += 1
                except Exception:
                    authoritative_hits = len(processed_results)

                # Supervisor fallback: broaden query if empty
                if not processed_results:
                    # 1) Remove site restriction
                    fallback_query = f"{query} Verfassungsrecht EU Recht"
                    try:
                        results_raw_fb = self.search_tool.invoke({"query": fallback_query})
                    except Exception:
                        results_raw_fb = self.search_tool.run(fallback_query)
                    normalized_fb = self._normalize_tool_output(results_raw_fb)
                    processed_results = self._process_search_results(normalized_fb, query)
                    try:
                        whitelist_hosts = [w.split(":",1)[-1] for w in (WEB_SEARCH_DOMAIN_WHITELIST + WEB_SEARCH_EU_DOMAIN_WHITELIST)]
                        processed_results = [r for r in processed_results if any(h in str(r.get("url","")) .lower() for h in whitelist_hosts)]
                    except Exception:
                        pass

                if not processed_results:
                    # 2) English bridge if still empty
                    english_query = f"{query} constitutional court EU law site:eur-lex.europa.eu OR site:curia.europa.eu"
                    try:
                        results_raw_en = self.search_tool.invoke({"query": english_query})
                    except Exception:
                        results_raw_en = self.search_tool.run(english_query)
                    normalized_en = self._normalize_tool_output(results_raw_en)
                    processed_results = self._process_search_results(normalized_en, query)
                    try:
                        whitelist_hosts = [w.split(":",1)[-1] for w in (WEB_SEARCH_DOMAIN_WHITELIST + WEB_SEARCH_EU_DOMAIN_WHITELIST)]
                        processed_results = [r for r in processed_results if any(h in str(r.get("url","")) .lower() for h in whitelist_hosts)]
                    except Exception:
                        pass
                all_results.extend(processed_results)
                
                search_metadata["queries_executed"] += 1
                search_metadata["total_results"] += len(processed_results)
                search_metadata["successful_searches"] += 1
                search_metadata["query_details"].append({
                    "query": query,
                    "enhanced_query": enhanced_query,
                    "results_count": len(processed_results),
                    "include_domains": include_domains,
                    "authoritative_hits": authoritative_hits
                })
                # Track empties and stop after two consecutive zero-result searches
                if len(processed_results) == 0:
                    consecutive_empty += 1
                else:
                    consecutive_empty = 0
                # Early stop if at least one authoritative hit is found to ensure TAS>0
                try:
                    if authoritative_hits >= 1:
                        search_metadata["stop_reason"] = "min_authoritative_hits_reached"
                        break
                except Exception:
                    pass
                if consecutive_empty >= 2:
                    search_metadata["stop_reason"] = "consecutive_empty_results"
                    break
                
            except Exception as e:
                logger.log_error("TAVILY", e, {
                    "query": query,
                    "search_index": i,
                    "action": "search_execution"
                })
                search_metadata["query_details"].append({
                    "query": query,
                    "error": str(e),
                    "results_count": 0
                })
                consecutive_empty += 1
                if consecutive_empty >= 2:
                    search_metadata["stop_reason"] = "consecutive_errors_or_empty"
                    break
        
        # Final hard whitelist enforcement as a safety net
        try:
            whitelist_hosts = [w.split(":",1)[-1] for w in (WEB_SEARCH_DOMAIN_WHITELIST + WEB_SEARCH_EU_DOMAIN_WHITELIST)]
            all_results = [r for r in all_results if any(h in str(r.get("url","")) .lower() for h in whitelist_hosts)]
        except Exception:
            pass

        result = {
            "available": bool(all_results),
            "results": all_results,
            "metadata": search_metadata,
            "summary": self._generate_search_summary(all_results) if all_results else ""
        }
        
        try:
            from mas_legislative.utils import supervisor as _sup
            b_end = _sup.snapshot(by_agent)
        except Exception:
            b_end = {}
        logger.log_agent_output("TAVILY", "current_legal_context_search", {
            "total_results": len(all_results),
            "successful_queries": search_metadata["successful_searches"],
            "failed_queries": search_metadata["queries_executed"] - search_metadata["successful_searches"],
            "summary_available": bool(result["summary"]),
            "by_agent": by_agent,
            "budget": b_end,
        }, search_metadata)
        
        return result

    def search_specific_legal_topic(self, topic: str, context: str = "") -> Dict[str, Any]:
        """
        Search for current information on a specific legal topic
        
        Args:
            topic: Specific legal topic or concept
            context: Additional context for the search
            
        Returns:
            Dictionary with search results
        """
        if DISABLE_WEB_SEARCH:
            return {"available": False, "results": [], "error": "Web search disabled by configuration"}
        if not self.available:
            return {"available": False, "results": [], "error": "Tavily search not available"}
        
        try:
            from mas_legislative.tools.retrieval import _current_agent_tag as _cur_agent
            from mas_legislative.utils import supervisor as _sup
            by_agent = _cur_agent() or "TAVILY"
            budget = _sup.snapshot(by_agent)
            _sup.log_snapshot(by_agent)
        except Exception:
            by_agent = "TAVILY"; budget = {}
        # Pre-gating: budget and trivial/malformed intent guard before logging "Starting"
        try:
            from mas_legislative.utils import supervisor as _sup
            if not _sup.allow_web(by_agent):
                logger.log_agent_output("TAVILY", "specific_topic_search_gated", {
                    "reason": "budget_or_stall",
                    "topic": topic,
                    "by_agent": by_agent,
                    "budget": _sup.snapshot(by_agent)
                })
                return {"available": True, "results": [], "topic": topic, "query_used": topic, "error": "gated_by_budget"}
        except Exception:
            pass
        # Intent gating (regex first)
        import re as _re
        _t_norm = str(topic or "").strip()
        trivial_anchor = bool(_re.fullmatch(r"(?i)\s*(?:art\.|§)\s*\d+[a-z]?\s*", _t_norm))
        has_law_hint = bool(_re.search(r"\b([A-ZÄÖÜ]{2,6}|AEUV|TFEU|CELEX:|ECLI:)\b", _t_norm))
        if trivial_anchor and not has_law_hint and int(ENFORCE_LAW_QUALIFIED_QUERIES or 0) == 1:
            logger.log_agent_output("TAVILY", "specific_topic_search_gated", {
                "reason": "trivial_anchor_no_hint",
                "topic": topic,
                "by_agent": by_agent,
            })
            return {"available": True, "results": [], "topic": topic, "query_used": topic, "error": "gated_by_intent"}
        # LLM tie-breaker only if ambiguous (not trivial, not clearly doctrine/case-law)
        try:
            if not has_law_hint and not trivial_anchor:
                from mas_legislative.utils.llm_helpers import intent_tiebreak_llm as _itb
                itb = _itb(_t_norm, context)
                if isinstance(itb, dict) and itb.get("intent") in {"trivial_anchor", "malformed"}:
                    logger.log_agent_output("TAVILY", "specific_topic_search_gated", {
                        "reason": f"llm_{itb.get('intent')}",
                        "topic": topic,
                        "by_agent": by_agent,
                    })
                    return {"available": True, "results": [], "topic": topic, "query_used": topic, "error": "gated_by_llm_intent"}
                # Borderline: authority intent probe – only if LLM says likely authoritative sources
                if isinstance(itb, dict) and itb.get("intent") == "doctrine_research":
                    try:
                        from mas_legislative.utils.llm_helpers import authority_intent_llm as _ai
                        ai = _ai(_t_norm, context) or {}
                        if not bool(ai.get("should_search", True)):
                            logger.log_agent_output("TAVILY", "specific_topic_search_gated", {
                                "reason": "llm_authority_intent_false",
                                "topic": topic,
                                "by_agent": by_agent,
                            })
                            return {"available": True, "results": [], "topic": topic, "query_used": topic, "error": "gated_by_llm_authority"}
                    except Exception:
                        pass
        except Exception:
            pass

        logger.log_agent_start("TAVILY", "specific_topic_search", {
            "topic": topic,
            "context_available": bool(context),
            "search_strategy": "topic_focused",
            "by_agent": by_agent,
            "budget": budget,
        })
        
        # Create focused query for specific legal topic
        topic = sanitize_query(topic)
        context = sanitize_query(context)
        query_parts = ["Deutschland", "Recht", "Gesetz", topic]
        # If topic looks like a bare anchor (e.g., § 1 Abs. 2), add law hint from CURRENT_PDF_PATH
        try:
            import re as _re
            bare_anchor = bool(_re.match(r"^(?:art\.|§)\s*", topic, flags=_re.IGNORECASE))
            if bare_anchor:
                pdf_path = os.getenv("CURRENT_PDF_PATH", "")
                pflat = (pdf_path or "").lower()
                if "grundgesetz" in pflat or "bverfg" in pflat or "gg" in pflat:
                    query_parts.append("Grundgesetz GG")
                # Hard guard: if no law hint could be inferred and enforcement is on, do not issue web search
                if ENFORCE_LAW_QUALIFIED_QUERIES == 1 and not any(x for x in query_parts if __import__('re').search(r"\b[A-ZÄÖÜ]{2,6}\b|VO\s*\(EU\)|RL\s*\(EU\)|CELEX:|ECLI:", x)):
                    return {"available": True, "results": [], "error": "law_qualified_required", "query_used": topic}
        except Exception:
            pass
        if context:
            query_parts.append(context[:100])  # Limit context length
        
        include_domains = self._include_domains_list(de_only=False)
        # TAS-aware restriction: when TAS is low, restrict to whitelist only (no broad crawling)
        try:
            # Pull TAS from any finding's performance_metrics if present
            tas_values = []
            for f in findings:
                pm = f.get('performance_metrics') if isinstance(f, dict) else None
                if isinstance(pm, dict) and 'tas' in pm:
                    try:
                        tas_values.append(float(pm.get('tas')))
                    except Exception:
                        pass
            tas = min(tas_values) if tas_values else None
            if tas is not None and float(tas) < float(LOW_TAS_TAU) and int(TAVILY_WHITELIST_ONLY_ON_LOW_TAS or 0) == 1:
                # Enforce whitelist-only behavior by limiting include_domains (already whitelisted)
                pass  # include_domains already whitelist; we avoid adding any broad filters
        except Exception:
            pass
        query = " ".join(query_parts)
        # If the topic is a pure paragraph/article without law hint and enforcement is on, avoid issuing a useless search
        try:
            import re as _re
            if ENFORCE_LAW_QUALIFIED_QUERIES == 1 and _re.fullmatch(r"(?i)\s*(?:art\.|§)\s*\d+[a-z]?\s*", topic) and not _re.search(r"\b[A-ZÄÖÜ]{2,6}\b|AEUV|TFEU|VO\s*\(EU\)|RL\s*\(EU\)|CELEX:|ECLI:", query):
                return {"available": True, "results": [], "query_used": topic, "topic": topic}
        except Exception:
            pass
        # Optional negative filters to avoid GG if not in constitutional context
        if TAVILY_EXCLUDE_GG_WHEN_NOT_CONSTITUTION == 1:
            low = (topic + " " + context).lower()
            if not any(k in low for k in ["gg", "grundgesetz", "verfass", "bverfg", "ecli:de:bverfg"]):
                query += " -GG -Grundgesetz"
        
        try:
            results_raw = None
            try:
                results_raw = self.search_tool.invoke({"query": query, "include_domains": include_domains, "search_depth": "advanced", "max_results": 8, "time_range": "365d"})
            except Exception:
                site_filters = self._site_filters(include_domains)
                results_raw = self.search_tool.run(f"{query} {site_filters}")

            normalized = self._normalize_tool_output(results_raw)
            processed_results = self._process_search_results(normalized, topic)
            try:
                whitelist_hosts = [w.split(":",1)[-1] for w in (WEB_SEARCH_DOMAIN_WHITELIST + WEB_SEARCH_EU_DOMAIN_WHITELIST)]
                processed_results = [r for r in processed_results if any(h in str(r.get("url","")) .lower() for h in whitelist_hosts)]
            except Exception:
                pass

            # No-result lockout: avoid thrashing on this topic within the run
            if not processed_results:
                try:
                    from mas_legislative.utils import supervisor as _sup
                    logger.log_agent_output("TAVILY", "specific_topic_search_lockout", {
                        "topic": topic,
                        "by_agent": by_agent,
                        "budget": _sup.snapshot(by_agent)
                    })
                except Exception:
                    pass
            
            result = {
                "available": bool(processed_results),
                "results": processed_results,
                "query_used": query,
                "topic": topic
            }
            
            try:
                from mas_legislative.utils import supervisor as _sup
                b_end = _sup.snapshot(by_agent)
            except Exception:
                b_end = {}
            logger.log_agent_output("TAVILY", "specific_topic_search", {
                "results_found": len(processed_results),
                "query_successful": True,
                "topic": topic,
                "by_agent": by_agent,
                "budget": b_end,
            })
            
            return result
            
        except Exception as e:
            try:
                from mas_legislative.utils import supervisor as _sup
                b_err = _sup.snapshot(by_agent)
            except Exception:
                b_err = {}
            logger.log_error("TAVILY", e, {
                "topic": topic,
                "query": query,
                "action": "specific_topic_search",
                "by_agent": by_agent,
                "budget": b_err,
            })
            return {
                "available": True,
                "results": [],
                "error": str(e),
                "query_used": query,
                "topic": topic,
                "by_agent": by_agent,
                "budget": b_err,
            }

    def _generate_search_queries(self, findings: List[Dict], max_queries: int) -> List[str]:
        """Generate focused, anchor-driven search queries based on findings.

        Enhancement: Prefer including a short context snippet (e.g., sentence after the anchor)
        from the input PDF or the agent's conflicting passages to avoid mis-qualifying
        bare anchors to the wrong law.
        """
        import re
        queries: List[str] = []
        seen = set()

        def _add(q: str):
            q = sanitize_query(q)
            if q and q not in seen:
                seen.add(q)
                queries.append(q)

        # Prefer anchors/citations over generic concepts and attach CELEX/ECLI/law-abbrev seeds when available
        for finding in findings:
            details = finding.get("details", {}) or {}
            # anchors from details
            anchors = []
            if isinstance(details.get("anchors"), list):
                anchors.extend([str(a) for a in details.get("anchors") if isinstance(a, (str, int))])
            # structured citations → pinpoint_text
            try:
                cstruct = details.get("citations_structured") or []
                if isinstance(cstruct, list):
                    for cs in cstruct:
                        if isinstance(cs, dict) and cs.get("pinpoint_text"):
                            anchors.append(str(cs.get("pinpoint_text")))
            except Exception:
                pass
            # Extract CELEX/ECLI tokens from citations/details for seeding
            celex_tokens: List[str] = []
            ecli_tokens: List[str] = []
            try:
                for c in (finding.get("citations") or []):
                    s = str(c)
                    m1 = re.findall(r"CELEX:[0-9A-Z]+", s, flags=re.IGNORECASE)
                    m2 = re.findall(r"ECLI:[A-Z]{2}:[A-Za-z0-9:_.-]+", s)
                    celex_tokens.extend(m1)
                    ecli_tokens.extend(m2)
            except Exception:
                pass
            # Try to get law hint from parent_law
            law_hint = ""
            try:
                pl = (details.get("retrieval_diagnostics") or {}).get("parent_law") if isinstance(details, dict) else {}
                if isinstance(pl, dict):
                    law_hint = pl.get("law_abbreviation") or pl.get("law_title") or ""
            except Exception:
                law_hint = ""
            # anchors from citations
            for c in finding.get("citations", []) or []:
                cl = str(c)
                if re.search(r"§\s*\d+", cl) or re.search(r"Art\.?\s*\d+", cl) or re.search(r"\bRn\.?\s*\d+", cl, flags=re.IGNORECASE):
                    anchors.append(cl)

            # Normalize and build anchor queries (with context when available)
            for a in anchors[:max(1, max_queries//2)]:
                # Attach law hint to bare paragraph/article
                a_q = a
                if law_hint and not re.search(r"\b([A-ZÄÖÜ]{2,6}|AEUV|TFEU|VO|RL)\b|\(EU\)", a_q, flags=re.IGNORECASE):
                    a_q = f"{a} {law_hint}"

                # Try to build a context-augmented query using sentence/excerpt after the anchor
                ctx = self._context_snippet_for_anchor(a, finding)
                if ctx:
                    qa = f"{a_q} {ctx}".strip()
                    # Enforce law-qualified if required (same policy as for bare anchors)
                    if ENFORCE_LAW_QUALIFIED_QUERIES == 1 and not re.search(r"(\b[A-ZÄÖÜ]{2,6}\b|AEUV|TFEU|CELEX:|ECLI:|VO\s*\(EU\)|RL\s*\(EU\))", qa, flags=re.IGNORECASE):
                        # If still bare, keep context-only variant as last resort (will be filtered later)
                        pass
                    _add(qa)
                    # Also add a focused variant with a legal keyword
                    if "§" in a_q:
                        _add(f"{a_q} {ctx} Kommentar Auslegung")
                    elif re.search(r"art\.", a_q, flags=re.IGNORECASE):
                        _add(f"{a_q} {ctx} Auslegung Anwendung")
                    continue  # context variants suffice

                # Fallbacks when no context snippet is available
                if ENFORCE_LAW_QUALIFIED_QUERIES == 1 and not re.search(r"(\b[A-ZÄÖÜ]{2,6}\b|AEUV|TFEU|CELEX:|ECLI:|VO\s*\(EU\)|RL\s*\(EU\))", a_q, flags=re.IGNORECASE):
                    continue
                if re.search(r"\bRn\.?\s*(\d+)", a_q, flags=re.IGNORECASE):
                    _add(f"{a_q} BVerfG Rn.")
                elif "Art" in a_q or "art" in a_q.lower():
                    _add(f"{a_q} Auslegung Anwendung")
                elif "§" in a_q:
                    _add(f"{a_q} Kommentar Auslegung")

            # Add direct CELEX/ECLI queries (domain-scoped) if available
            for cx in celex_tokens[:2]:
                _add(f"{cx} site:eur-lex.europa.eu")
            for ec in ecli_tokens[:2]:
                # Prefer court sites; include generic to allow summaries
                _add(f"{ec} site:curia.europa.eu OR site:bverfg.de OR site:juris.de")

        # Add targeted norm reference queries
        norm_references = set()
        for finding in findings:
            for ref in (finding.get("norm_refs") or [])[:2]:
                if isinstance(ref, str) and len(ref) < 80:
                    norm_references.add(ref)
        for norm in list(norm_references):
            if len(queries) >= max_queries:
                break
            _add(f"{norm} Rechtsprechung BVerfG/EU")

        # Carefully add CELEX/ECLI/Law-Abbrev seeded queries if we still have capacity
        if len(queries) < max_queries:
            hints = set()
            for finding in findings:
                det = (finding.get("details") or {}) if isinstance(finding, dict) else {}
                pl = (det.get("retrieval_diagnostics") or {}).get("parent_law") if isinstance(det, dict) else {}
                if isinstance(pl, dict):
                    abbr = pl.get("law_abbreviation")
                    title = pl.get("law_title")
                    if abbr:
                        hints.add(str(abbr))
                    if title:
                        hints.add(str(title))
            for h in list(hints):
                if len(queries) >= max_queries:
                    break
                _add(f"{h} CELEX ECLI Rechtsprechung EU")
        if not queries:
            # final tiny fallback
            _add("CELEX EU Recht ECLI Verordnung Richtlinie")

        return queries[:max_queries]

    def _context_snippet_for_anchor(self, anchor: str, finding: Dict[str, Any], max_len: int = 140) -> str:
        """Best-effort: derive a short topical snippet near the anchor.

        Preference order:
        1) Sentence after the anchor in the input PDF (if loaded).
        2) A conflicting_passage content from the Finding that includes the anchor.
        3) A short fragment from the Finding issue/details if they include the anchor.
        """
        try:
            # 1) PDF sentence after anchor
            s = self._extract_pdf_snippet_after_anchor(anchor, max_len=max_len)
            if s:
                return s
        except Exception:
            pass
        # 2) Use conflicting passages
        try:
            cd = finding.get("collision_data") or {}
            for p in (cd.get("conflicting_passages") or []):
                txt = str(p.get("content", "")).strip()
                if not txt:
                    continue
                if self._anchor_matches_text(anchor, txt):
                    return self._first_sentence_after_anchor(anchor, txt, max_len=max_len)
        except Exception:
            pass
        # 3) Last resort: try details/issue
        try:
            blob = " ".join([
                str(finding.get("issue", ""))[:400],
                str((finding.get("details") or {}).get("analysis", ""))[:400],
            ]).strip()
            if blob and self._anchor_matches_text(anchor, blob):
                return self._first_sentence_after_anchor(anchor, blob, max_len=max_len)
        except Exception:
            pass
        return ""

    def _extract_pdf_snippet_after_anchor(self, anchor: str, max_len: int = 140) -> str:
        """Read the sentence (or clause) after an anchor from the currently loaded PDF text.

        Requires that mas_legislative.tools.faiss_pdf_store.pdf_vector_store.pdf_content is available.
        """
        try:
            from mas_legislative.tools.faiss_pdf_store import pdf_vector_store
            text = getattr(pdf_vector_store, "pdf_content", "") or ""
            if not text or not isinstance(text, str):
                return ""
            if not self._anchor_matches_text(anchor, text):
                return ""
            return self._first_sentence_after_anchor(anchor, text, max_len=max_len)
        except Exception:
            return ""

    def _anchor_matches_text(self, anchor: str, text: str) -> bool:
        import re as _re
        a = str(anchor)
        try:
            if "§" in a:
                m = _re.search(r"§\s*\d+[a-zA-Z]?", a)
                if not m:
                    return False
                num = _re.sub(r"[^0-9a-zA-Z]", "", m.group(0))
                # match § <num> loosely in text
                return bool(_re.search(rf"§\s*{_re.escape(num)}\b", text))
            if "Art" in a or "art" in a.lower():
                m = _re.search(r"Art\.?\s*\d+[a-zA-Z]?", a, flags=_re.IGNORECASE)
                if not m:
                    return False
                num = _re.sub(r"[^0-9a-zA-Z]", "", m.group(0))
                return bool(_re.search(rf"Art\.?\s*{_re.escape(num)}\b", text, flags=_re.IGNORECASE))
            return False
        except Exception:
            return False

    def _first_sentence_after_anchor(self, anchor: str, text: str, max_len: int = 140) -> str:
        """Return a compact sentence/clause that follows immediately after the anchor occurrence."""
        import re as _re
        a = str(anchor)
        # Build a permissive pattern for the anchor itself
        patterns = []
        try:
            if "§" in a:
                m = _re.search(r"§\s*\d+[a-zA-Z]?", a)
                if m:
                    num = _re.sub(r"[^0-9a-zA-Z]", "", m.group(0))
                    patterns.append(rf"§\s*{_re.escape(num)}(?:[^\S\n].*?)?")
            if "Art" in a or "art" in a.lower():
                m = _re.search(r"Art\.?\s*\d+[a-zA-Z]?", a, flags=_re.IGNORECASE)
                if m:
                    num = _re.sub(r"[^0-9a-zA-Z]", "", m.group(0))
                    patterns.append(rf"Art\.?\s*{_re.escape(num)}(?:[^\S\n].*?)?")
        except Exception:
            pass
        if not patterns:
            return ""
        # Find first match and then the next sentence boundary
        for pat in patterns:
            try:
                m = _re.search(pat, text, flags=_re.IGNORECASE | _re.DOTALL)
                if not m:
                    continue
                tail = text[m.end():]
                # sentence boundary: '.', '!', ';', or newline
                end = len(tail)
                for sep in ['.', '!', ';', '\n']:
                    pos = tail.find(sep)
                    if pos != -1:
                        end = min(end, pos)
                snippet = tail[:max(end, 0)].strip()
                # compress whitespace and cap length
                snippet = _re.sub(r"\s+", " ", snippet)[:max_len].strip()
                # Avoid returning empty connectors
                if len(snippet) >= 12:
                    return snippet
            except Exception:
                continue
        # LLM fallback sentence locator (budget-gated)
        try:
            from mas_legislative.utils.llm_helpers import sentence_locator_llm as _sl
            out = _sl(anchor, text) or ""
            return out[:max_len] if out else ""
        except Exception:
            pass
        return ""

    def _process_search_results(self, raw_results: List[Dict], query: str) -> List[Dict]:
        """Process and filter search results for legal relevance"""
        processed = []
        
        if not isinstance(raw_results, list):
            return processed
        
        for result in raw_results:
            if not isinstance(result, dict):
                continue
                
            # Extract and clean result data
            url_raw = result.get("url", "")
            url_clean = str(url_raw).strip().strip("'\"")
            url_clean = url_clean.rstrip("')(")
            url_lower = url_clean.lower()
            # skip Tavily tool/api endpoints
            if "api.tavily.com" in url_lower or url_lower.endswith("tavily.com"):
                continue
            processed_result = {
                "title": result.get("title", "").strip(),
                "url": url_clean,
                "content": result.get("content", "").strip()[:1000],  # Limit content length
                "relevance_score": self._calculate_legal_relevance(result, query),
                "query": query,
                "source_type": self._identify_source_type(url_clean)
            }
            
            # Whitelist enforcement: keep only authoritative domains from config
            try:
                from mas_legislative.config import WEB_SEARCH_DOMAIN_WHITELIST, WEB_SEARCH_EU_DOMAIN_WHITELIST
                whitelist_hosts = [w.split(":",1)[-1] for w in (WEB_SEARCH_DOMAIN_WHITELIST + WEB_SEARCH_EU_DOMAIN_WHITELIST)]
                if not any(host in url_lower for host in whitelist_hosts):
                    continue
            except Exception:
                pass
            # Drop Eur-Lex tool/search pages; keep only ELI/CELEX/doc pages
            if "eur-lex.europa.eu" in url_lower:
                if any(tok in url_lower for tok in ["advanced-search", "search", "help", "home" ]):
                    continue
                if not any(tok in url_lower for tok in ["celex:", "/eli/", "/legal-content/"]):
                    continue
            # Exclude dictionary/lexikon/blog pages like juraforum Lexikon
            if any(bad in url_lower for bad in ["lexikon", "blog", "wiki"]):
                continue
            
            # Only include results with some legal relevance
            if processed_result["relevance_score"] > 0.3:
                processed.append(processed_result)
        
        # Sort by relevance score
        processed.sort(key=lambda x: x["relevance_score"], reverse=True)
        
        return processed

    def _calculate_legal_relevance(self, result: Dict, query: str) -> float:
        """Calculate relevance score for legal context"""
        score = 0.5  # Base score
        
        title = result.get("title", "").lower()
        content = result.get("content", "").lower()
        url = result.get("url", "").lower()
        
        # Legal domain indicators
        legal_domains = ["bundesgerichtshof", "bundesverwaltungsgericht", "bundesverfassungsgericht", 
                        "gesetze", "recht", "jura", "legal", "europa.eu", "bundestag.de"]
        if any(domain in url for domain in legal_domains):
            score += 0.3
        
        # Legal terminology
        legal_terms = ["gesetz", "recht", "verordnung", "urteil", "entscheidung", "rechtsprechung",
                      "verfassung", "eu-recht", "bundesrecht", "kommentar"]
        legal_term_count = sum(1 for term in legal_terms if term in title or term in content)
        score += min(legal_term_count * 0.1, 0.3)
        
        # Query relevance
        query_words = query.lower().split()[:3]  # Use main query terms
        query_relevance = sum(1 for word in query_words if word in title or word in content[:500])
        score += min(query_relevance * 0.1, 0.2)
        
        return min(score, 1.0)

    def _identify_source_type(self, url: str) -> str:
        """Identify the type of legal source"""
        url_lower = url.lower()
        
        if any(domain in url_lower for domain in ["bundesgerichtshof", "bgh"]):
            return "Bundesgerichtshof"
        elif any(domain in url_lower for domain in ["bundesverfassungsgericht", "bverfg"]):
            return "Bundesverfassungsgericht"
        elif "europa.eu" in url_lower:
            return "EU-Institution"
        elif "bundestag.de" in url_lower:
            return "Bundestag"
        elif any(domain in url_lower for domain in ["gesetze", "recht", "legal"]):
            return "Rechtsdatenbank"
        else:
            return "Sonstige Quelle"

    def _generate_search_summary(self, results: List[Dict]) -> str:
        """Generate a summary of search results"""
        if not results:
            return "Keine relevanten aktuellen Informationen gefunden."
        
        # Group by source type
        source_types = {}
        for result in results:
            source_type = result.get("source_type", "Unbekannt")
            if source_type not in source_types:
                source_types[source_type] = []
            source_types[source_type].append(result)
        
        summary_parts = [f"Gefunden: {len(results)} relevante aktuelle Quellen"]
        
        for source_type, source_results in source_types.items():
            summary_parts.append(f"- {source_type}: {len(source_results)} Quelle(n)")
        
        return " | ".join(summary_parts)

    # --- Browsing & Snapshot helpers ---
    def _snapshot_dir(self) -> str:
        base = os.path.expanduser("/Users/karsten/MAT/reports/web_snapshots")
        try:
            os.makedirs(base, exist_ok=True)
        except Exception:
            pass
        return base

    def _fetch_and_snapshot(self, url: str, timeout: float = 12.0) -> Dict[str, Any]:
        """Fetch a URL, compute sha256 over text content, and write snapshot for audit."""
        try:
            r = requests.get(url, timeout=timeout, allow_redirects=True)
            if r.status_code >= 400:
                return {"ok": False, "status": r.status_code, "url": url}
            text = r.text or ""
            sha = hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()
            path = os.path.join(self._snapshot_dir(), f"{sha}.txt")
            try:
                if not os.path.exists(path):
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(text)
            except Exception:
                pass
            return {"ok": True, "url": url, "sha256": sha, "snapshot_path": path, "content": text, "content_len": len(text)}
        except Exception as e:
            return {"ok": False, "error": str(e), "url": url}

    def _extract_links(self, html: str) -> List[str]:
        try:
            hrefs = re.findall(r"href=\"(http[s]?://[^\"\s]+)\"", html, flags=re.IGNORECASE)
            out = []
            seen = set()
            for u in hrefs[:50]:
                key = u.split("#", 1)[0]
                if key not in seen:
                    seen.add(key)
                    out.append(u)
            return out
        except Exception:
            return []

    def _extract_ecli_rn(self, text: str) -> Dict[str, Any]:
        out: Dict[str, Any] = {"ecli": None, "rns": []}
        try:
            m = re.search(r"ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+", text)
            if m:
                out["ecli"] = m.group(0)
            rns = re.findall(r"\bRn\.?\s*(\d{1,4})\b", text)
            out["rns"] = list(dict.fromkeys(rns))[:8]
        except Exception:
            pass
        return out

    # New: Deep research with explicit source targeting table + multi-hop + snapshots
    def deep_research(self, intent: str, anchors: Optional[List[str]] = None, de_only: bool = False, *, fetch_pages: bool = True, follow_links: bool = True, max_hops: int = 1, max_pages: int = 6) -> Dict[str, Any]:
        """Perform a deep research pass using curated German/EU legal sources.

        - intent: short description of what to find (e.g., "KSG §13 interne CO2-Preis Methodenkonflikt BHO §7")
        - anchors: optional list of pinpoints to seed queries
        - de_only: restricts to German sources (excludes EUR-Lex/Curia)
        """
        if DISABLE_WEB_SEARCH:
            return {"available": False, "results": [], "error": "Web search disabled by configuration"}
        if not self.available:
            return {"available": False, "results": [], "error": "Tavily search not available"}

        try:
            from mas_legislative.tools.retrieval import _current_agent_tag as _cur_agent
            from mas_legislative.utils import supervisor as _sup
            by_agent = _cur_agent() or "TAVILY"
            b0 = _sup.snapshot(by_agent)
            _sup.log_snapshot(by_agent)
        except Exception:
            by_agent = "TAVILY"; b0 = {}
        logger.log_agent_start("TAVILY", "deep_research", {
            "intent": (intent or "")[:120],
            "anchors": anchors[:3] if anchors else [],
            "de_only": bool(de_only),
            "max_hops": max_hops,
            "max_pages": max_pages,
            "by_agent": by_agent,
            "budget": b0,
        })

        include_domains = self._include_domains_list(de_only=de_only)

        seeds: List[str] = []
        try:
            if anchors:
                for a in anchors[:3]:
                    seeds.append(f"{a} Kommentar Auslegung")
        except Exception:
            pass
        if not seeds:
            seeds = [intent]

        queries = []
        for s in seeds:
            queries.append(f"Deutschland Recht {sanitize_query(s)}")

        all_results: List[Dict[str, Any]] = []
        meta = {"queries": queries, "executed": 0, "include_domains": include_domains, "authoritative_hits": 0}
        consecutive_empty = 0
        for q in queries:
            try:
                raw = None
                try:
                    raw = self.search_tool.invoke({"query": q, "include_domains": include_domains, "search_depth": "advanced", "max_results": 8, "time_range": "365d"})
                except Exception:
                    site_filters = self._site_filters(include_domains)
                    raw = self.search_tool.run(f"{q} {site_filters}")
                norm = self._normalize_tool_output(raw)
                proc = self._process_search_results(norm, q)
                all_results.extend(proc)
                meta["executed"] += 1
                # Count authoritative hits and early stop if we have at least one
                try:
                    whitelist_hosts = [w.split(":",1)[-1] for w in (WEB_SEARCH_DOMAIN_WHITELIST + WEB_SEARCH_EU_DOMAIN_WHITELIST)]
                    for pr in proc:
                        ul = str(pr.get("url", "")).lower()
                        if any(h in ul for h in whitelist_hosts):
                            meta["authoritative_hits"] += 1
                except Exception:
                    pass
                if not proc:
                    consecutive_empty += 1
                else:
                    consecutive_empty = 0
                if meta.get("authoritative_hits", 0) >= 1:
                    break
                if consecutive_empty >= 2:
                    break
            except Exception as e:
                try:
                    from mas_legislative.utils import supervisor as _sup
                    bq = _sup.snapshot(by_agent)
                except Exception:
                    bq = {}
                logger.log_error("TAVILY", e, {"action": "deep_research", "query": q, "by_agent": by_agent, "budget": bq})
                consecutive_empty += 1
                if consecutive_empty >= 2:
                    break

        # Optional: fetch pages and enrich with snapshots, ECLI/Rn, and limited multi-hop
        enriched: List[Dict[str, Any]] = []
        if fetch_pages and all_results:
            try:
                from mas_legislative.config import WEB_SEARCH_DOMAIN_WHITELIST, WEB_SEARCH_EU_DOMAIN_WHITELIST
                allowed_hosts = [w.split(":",1)[-1] for w in (WEB_SEARCH_DOMAIN_WHITELIST + WEB_SEARCH_EU_DOMAIN_WHITELIST)]
            except Exception:
                allowed_hosts = []
            per_host: Dict[str, int] = {}
            queue: List[tuple] = []
            for r in all_results[:max_pages]:
                queue.append((r, 0, None))
            visited = set()
            while queue and len(enriched) < max_pages:
                item, hop, parent = queue.pop(0)
                url = item.get("url", "")
                if not url or url in visited:
                    continue
                visited.add(url)
                host = re.sub(r"^https?://", "", url).split("/", 1)[0].lower()
                if allowed_hosts and not any(h in host for h in allowed_hosts):
                    continue
                cnt = per_host.get(host, 0)
                if cnt >= 3:
                    continue
                per_host[host] = cnt + 1
                snap = self._fetch_and_snapshot(url)
                if not snap.get("ok"):
                    continue
                text = snap.get("content", "")
                info = self._extract_ecli_rn(text)
                excerpt = text[:1500]
                enriched.append({
                    **item,
                    "hop": hop,
                    "parent_url": parent,
                    "sha256": snap.get("sha256"),
                    "snapshot_path": snap.get("snapshot_path"),
                    "content_full_len": snap.get("content_len", 0),
                    "content": item.get("content") or excerpt,
                    "extracted_citations": {k: v for k, v in info.items() if v}
                })
                if follow_links and hop < max_hops and len(enriched) < max_pages:
                    links = self._extract_links(text)
                    children = []
                    for u in links:
                        h = re.sub(r"^https?://", "", u).split("/", 1)[0].lower()
                        if allowed_hosts and any(ah in h for ah in allowed_hosts):
                            children.append(u)
                        if len(children) >= 3:
                            break
                    for cu in children:
                        queue.append(({"url": cu, "title": "(followed)", "content": ""}, hop + 1, url))

        payload = enriched if enriched else all_results
        try:
            from mas_legislative.utils import supervisor as _sup
            bend = _sup.snapshot(by_agent)
        except Exception:
            bend = {}
        return {
            "available": True,
            "results": payload,
            "summary": self._generate_search_summary(payload),
            "metadata": meta,
            "by_agent": by_agent,
            "budget": bend,
        }


# Global instance for easy access
tavily_search = TavilyLegalSearch()


def search_current_legal_context(findings: List[Dict], max_searches: int = 3) -> Dict[str, Any]:
    """Convenience function for searching current legal context"""
    return tavily_search.search_current_legal_context(findings, max_searches)


def search_legal_topic(topic: str, context: str = "") -> Dict[str, Any]:
    """Convenience function for searching specific legal topics"""
    return tavily_search.search_specific_legal_topic(topic, context)


def disable_web_search_temporarily():
    """Context helper for temporarily disabling web search (not used as context manager to avoid overhead)."""
    set_web_search_enabled(False)
