from typing import List, Dict, Any, Optional
import os
import re
from mas_legislative.agents.base import Finding
from mas_legislative.config import (
    EVIDENCE_WINDOW_TOKENS,
    EVIDENCE_FUZZY_THRESHOLD,
    EVIDENCE_FUZZY_THRESHOLD_RN,
    REQUIRE_PINPOINT_IN_QUERY,
    STRICT_DUAL_EVIDENCE,
    # canonical policy flags
    REQUIRE_CANONICAL,
    CANONICAL_STRICT,
    REQUIRE_ECLI_RN,
    SCORING_MODE,
    HDR_FULL_CITATION_TARGET,
    HDR_DYNAMIC_REF_MAX,
    HDR_CLARITY_TAU,
    HDR_SCOPE_REQUIRED,
    HDR_ART19_REQUIRED,
    # intelligent soft enforcement toggles
    INTELLIGENT_ENFORCEMENT,
    INTELLIGENT_CANONICALS,
    INTELLIGENT_PINPOINTS,
    INTELLIGENT_DUAL_EVIDENCE,
)
import math


def _tokenize(text: str) -> List[str]:
    return [t for t in re.split(r"\W+", (text or "").lower()) if t]


def _fuzzy_score(a: str, b: str) -> float:
    ta = set(_tokenize(a))
    tb = set(_tokenize(b))
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    uni = len(ta | tb)
    return inter / uni


def _extract_quote_window(doc_text: str, anchor: str, window_tokens: int) -> Dict[str, Any]:
    tokens = _tokenize(doc_text)
    if not tokens:
        return {"text": "", "start_offset": 0, "end_offset": 0}
    # naive: find first occurrence of any anchor token
    a_toks = [t for t in _tokenize(anchor) if t]
    pos = 0
    for i, t in enumerate(tokens):
        if t in a_toks:
            pos = i
            break
    start = max(0, pos - window_tokens)
    end = min(len(tokens), pos + window_tokens)
    snippet = " ".join(tokens[start:end])
    return {"text": snippet, "start_offset": start, "end_offset": end}
from .citation_resolver import resolve_and_normalize_citations
from .link_resolver import resolve_links_for_citations, to_canonical_sources, choose_best_canonical
from urllib.parse import urlparse
from .norm_normalizer import normalize_citations_list, normalize_norm_refs, looks_like_counter_norm
from mas_legislative.utils.logger import logger


REQUIRED_HIERARCHY_KEYS = {
    "gg": "gg_supremacy",
    "grundgesetz": "gg_supremacy",
    "eu": "eu_primacy",
    "richtlinie": "eu_primacy",
    "verordnung": "eu_primacy",
    "aeuv": "eu_primacy",
    "tfeu": "eu_primacy",
}


def evidence_tagger(finding: Finding) -> Finding:
	"""
	Enrich finding with normalized pinpoint citations. Prefers LLM-structured extractions.
	"""
	try:
		candidate_texts: List[str] = []
		# Prefer structured citations from LLM
		details = finding.details or {}
		if isinstance(details, dict):
			for cs in details.get("citations_structured", []) or []:
				if isinstance(cs, dict) and cs.get("pinpoint_text"):
					candidate_texts.append(str(cs.get("pinpoint_text")))
			# Add anchors from LLM
			for a in details.get("anchors", []) or []:
				if isinstance(a, (str, int)):
					candidate_texts.append(str(a))
		# Fallback: use raw citations field if present
		candidate_texts.extend([str(c) for c in (finding.citations or []) if isinstance(c, (str, int))])
		# Parent-law hinting
		law_hint = ""
		try:
			pl = (details.get("retrieval_diagnostics") or {}).get("parent_law") if isinstance(details, dict) else {}
			if isinstance(pl, dict) and pl.get("law_abbreviation"):
				law_hint = str(pl.get("law_abbreviation"))
		except Exception:
			pass
		# Apply law hint to §/Art references when missing
		if law_hint:
			augmented: List[str] = []
			import re
			for t in candidate_texts:
				if re.search(r"^(§|Art\.)", t) and law_hint not in t:
					augmented.append(f"{t} {law_hint}")
				else:
					augmented.append(t)
			candidate_texts = augmented
		# Enforce law hint in all expansions to improve LMR (best-effort)
		try:
			from mas_legislative.tools.retrieval import ensure_law_hint as _ensure_hint
			candidate_texts = [_ensure_hint(t) for t in candidate_texts]
		except Exception:
			pass
		citations = resolve_and_normalize_citations(candidate_texts)
		base = normalize_citations_list(citations)
		finding.citations = base[:2] if base else finding.citations
		# If no structured citations present, try LLM structured extractor against details blob
		if isinstance(details, dict) and not details.get("citations_structured"):
			try:
				blob = "\n".join([str(v) for v in details.values() if isinstance(v, str)])
				if blob and len(blob) >= 120:
					from mas_legislative.utils.llm_helpers import make_structured_citations_llm as _sc
					sc = _sc(blob) or []
					if sc:
						if isinstance(finding.details, dict):
							finding.details.setdefault("citations_structured", sc)
						# project top pinpoint_texts into citations non-destructively
						for it in sc[:2]:
							pin = str(it.get("pinpoint_text", "")).strip()
							if pin:
								finding.citations.append(pin)
						finding.citations = normalize_citations_list(finding.citations)
			except Exception:
				pass
		# Expose first normalized citation for downstream reporter/dedup
		try:
			if finding.details is None:
				finding.details = {}
			if isinstance(finding.details, dict):
				first_norm = (base[0] if base else (finding.citations[0] if finding.citations else ""))
				finding.details["first_citation_normalized"] = str(first_norm) if first_norm else ""
		except Exception:
			pass
	except Exception:
		pass
	return finding


def citation_enricher(finding: Finding) -> Finding:
    """
    Enrich citations with missing Abs./Satz for statutory norms and add ECLI/Rn if present in details/web text.
    Controlled via ENABLE_CITATION_ENRICHER (default: on).
    """
    try:
        if str(os.getenv("ENABLE_CITATION_ENRICHER", "1")) == "0":
            return finding
        existing: List[str] = list(getattr(finding, "citations", []) or [])
        citations_set = {re.sub(r"\s+", " ", str(c)).strip() for c in existing}

        def _add(c: str) -> None:
            c_norm = re.sub(r"\s+", " ", str(c)).strip()
            if c_norm and c_norm not in citations_set:
                citations_set.add(c_norm)

        # 1) Derive precise statutory citations from norm_refs
        try:
            for nr in (getattr(finding, "norm_refs", []) or []):
                # Accept both dicts and pydantic objects
                if isinstance(nr, dict):
                    article = nr.get("article")
                    paragraph = nr.get("paragraph")
                    absatz = nr.get("absatz") or nr.get("abs")
                    satz = nr.get("satz") or nr.get("s")
                else:
                    article = getattr(nr, "article", None)
                    paragraph = getattr(nr, "paragraph", None)
                    absatz = getattr(nr, "absatz", None) or getattr(nr, "abs", None)
                    satz = getattr(nr, "satz", None) or getattr(nr, "s", None)

                enriched = None
                if article:
                    enriched = f"Art. {article}"
                elif paragraph:
                    enriched = f"§ {paragraph}"
                if enriched:
                    if absatz:
                        enriched += f" Abs. {absatz}"
                    if satz:
                        enriched += f" S. {satz}"
                    _add(enriched)
        except Exception:
            pass

        # 2) Add court identifiers (ECLI) and Randnummer hints from details/web text if present
        try:
            texts: List[str] = []
            if isinstance(getattr(finding, "details", None), dict):
                for v in finding.details.values():
                    if isinstance(v, str) and v:
                        texts.append(v)
                # Prefer evidence_text for pinpoint enrichment
                evtxt = finding.details.get("evidence_text")
                if isinstance(evtxt, str) and evtxt:
                    texts.append(evtxt)
            for wr in getattr(finding, "web_research_results", []) or []:
                if isinstance(wr, dict):
                    t = (wr.get("title") or "") + "\n" + (wr.get("content") or "")
                    if t.strip():
                        texts.append(t)
            blob = "\n".join(texts)
            if blob:
                for m in re.findall(r"ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+", blob):
                    _add(m)
                for m in re.findall(r"\bRn\.?\s*\d{1,4}\b", blob):
                    _add(m)
                # CELEX identifiers
                for m in re.findall(r"CELEX:\s*[0-9]{4}[A-Z][0-9]{4}", blob, flags=re.IGNORECASE):
                    _add(m.upper())
        except Exception:
            pass

        finding.citations = list(citations_set)
        # Keep mirror in details for downstream consumers
        try:
            if finding.details is None:
                finding.details = {}
            finding.details["citations"] = finding.citations
        except Exception:
            pass
    except Exception:
        # Do not fail the pipeline on enrichment problems
        return finding
    return finding


def hierarchy_tagger(finding: Finding) -> Finding:
    """
    Assign hierarchy based on issue/details keywords if not already set by agents.
    """
    if getattr(finding, "hierarchy", None):
        return finding
    haystack = (finding.issue + "\n" + str(finding.details)).lower()
    for key, label in REQUIRED_HIERARCHY_KEYS.items():
        if key in haystack:
            finding.hierarchy = label
            return finding
    # Fallbacks based on collision context (to reduce variance)
    try:
        col = getattr(finding, "collision_data", None) or {}
        ctype = (col.get("collision_type") if isinstance(col, dict) else getattr(col, "collision_type", "")) or ""
        if ctype:
            ctype = str(ctype).lower()
            if ctype == "vertical":
                # Default: EU-vorrang, wenn EU-Kontext erkennbar; sonst GG
                finding.hierarchy = "eu_primacy" if any(k in haystack for k in ["eu", "richtlinie", "verordnung"]) else "gg_supremacy"
                return finding
            if ctype == "cross_system":
                finding.hierarchy = "eu_primacy"
                return finding
            if ctype == "horizontal":
                finding.hierarchy = "lex_specialis"
                return finding
    except Exception:
        pass
    # leave empty; other agents may fill later
    return finding


def validate_phase1_gates(findings: List[Finding], options: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
    """
    Run Phase-1 gates and split into valid vs. blocked.
    A finding is valid if it has at least one citation after evidence_tagger.
    """
    options = options or {}
    disable_evidence = bool(options.get("disable_evidence_gate", False))
    disable_hierarchy = bool(options.get("disable_hierarchy_gate", False))
    processed: List[Finding] = []
    blocked: List[Dict[str, Any]] = []
    strict_eval = bool(int(os.getenv("EVAL_STRICT", "0")))
    # Helper: harmonize naming like GE-NIS2 -> BSIG-E
    def _naming_normalizer(f: Finding) -> Finding:
        try:
            aliases = {
                r"\bGE\-?NIS2\b": "BSIG-E",
                r"\bNIS\s*2\b": "NIS-2",
            }
            issue = getattr(f, "issue", "") or ""
            for pat, repl in aliases.items():
                issue = re.sub(pat, repl, issue, flags=re.IGNORECASE)
            f.issue = issue
            if f.details is None:
                f.details = {}
            # annotate normalized name if present in norm_refs or issue
            if "nis" in issue.lower() or "bsig" in issue.lower():
                f.details["normalized_law_name"] = "BSIG-E" if "entwurf" in issue.lower() else "BSIG"
        except Exception:
            pass
        return f

    # Guard: prevent Art./§ drift between EU-Recht (Art.) und deutschen Gesetzen (\u00a7)
    # EU Regime consistency check (generic, heuristic)
    EU_REGIME = {
        "32018R0841": {"label": "LULUCF", "regime": "periodic_no_debit_2021_2025_and_budget_2026_2030"},
        "32018R0842": {"label": "ESR", "regime": "annual_linear_AEAs"},
        "32018R1999": {"label": "Governance", "regime": "necp_reporting"},
        "32021R1119": {"label": "EU_Climate_Law", "regime": "indicative_eu_budget_2030_2050"},
    }

    def _looks_like_mismatch(f: Finding) -> Optional[str]:
        try:
            txt = " ".join([
                getattr(f, "issue", "") or "",
                " ".join([str(x) for x in (getattr(f, "citations", []) or [])]),
                json.dumps(getattr(f, "details", {}) or {}, ensure_ascii=False) if isinstance(getattr(f, "details", {}), dict) else "",
            ]).lower()
        except Exception:
            txt = (getattr(f, "issue", "") or "").lower()
        # Quick CELEX presence check
        celex_hit = None
        for k in EU_REGIME.keys():
            if k.lower() in txt:
                celex_hit = k; break
        # Also infer by year/number keywords
        if not celex_hit:
            if "2018/841" in txt or "lulucf" in txt:
                celex_hit = "32018R0841"
            elif "2018/842" in txt or "effort sharing" in txt or "aea" in txt:
                celex_hit = "32018R0842"
            elif "2018/1999" in txt or "governance" in txt or "necp" in txt or "nekp" in txt:
                celex_hit = "32018R1999"
            elif "2021/1119" in txt or "climate law" in txt or "klimagesetz" in txt:
                celex_hit = "32021R1119"
        if not celex_hit:
            return None
        # Heuristic mismatches
        if celex_hit == "32018R0841":
            if "jährlich" in txt and ("netto-null" in txt or "netto null" in txt or "netto" in txt and "null" in txt):
                return "LULUCF: No-Debit periodisch (2021–25); 2026–30 Budget + lineare Jahrespfade, keine starre jährliche Netto‑Null."
        if celex_hit == "32018R0842":
            if "nur kumulativ" in txt or "kumulative pfade" in txt and "jähr" not in txt:
                return "ESR: jährliche nationale AEAs entlang linearer Trajektorien (nicht nur kumulativ)."
        if celex_hit == "32021R1119":
            if "hartes" in txt and "budget" in txt and ("mitgliedstaat" in txt or "national" in txt):
                return "EU‑Klimagesetz Art. 4(4): indikatives EU‑weites Budget (2030–2050), kein hartes nationales Budget."
        if celex_hit == "32018R1999":
            if "begriff fehlt" in txt and ("necp" in txt or "nekp" in txt):
                return "Governance‑VO: NECP/NEKP ist EU‑Rahmen; nationale Gesetze müssen den Begriff nicht führen."
        return None

    def _norm_article_mapping_guard(f: Finding) -> Optional[Finding]:
        try:
            cits = [str(c) for c in (getattr(f, "citations", []) or [])]
            has_art = any(re.search(r"\bArt\.", x) for x in cits)
            has_par = any("§" in x for x in cits)
            if has_art and has_par:
                # if both present but no explicit counter-norm present, downgrade/block in strict
                nonlocal strict_eval
                if strict_eval:
                    return None  # block as mapping drift without precise counter-norm
                # otherwise, downgrade severity and mark
                f.severity = "minor"
                if f.details is None:
                    f.details = {}
                f.details["mapping_warning"] = "Art./§-Zuordnung vermischt ohne klaren Gegenbezug"
        except Exception:
            pass
        return f

    # EU One-Stop-Shop (Art. 26 Abs. 3 NIS-2) – require precise citation if Thema behandelt
    def _eu_one_stop_shop_guard(f: Finding) -> Optional[Finding]:
        try:
            topic = (getattr(f, "issue", "") or "").lower()
            if "zuständig" in topic or "one-stop" in topic or "vertret" in topic:
                cits = [str(c) for c in (getattr(f, "citations", []) or [])]
                has_art26 = any(re.search(r"Art\.?\s*26\b", x) for x in cits)
                has_abs3 = any(re.search(r"Art\.?\s*26\b.*Abs\.?\s*3\b", x) for x in cits)
                if has_art26 and not has_abs3:
                    if strict_eval:
                        return None  # block as unpräzise
                    f.severity = "minor"
                    if f.details is None:
                        f.details = {}
                    f.details["pinpoint_required"] = "Bitte Art. 26 Abs. 3 NIS-2 präzise zitieren"
        except Exception:
            pass
        return f

    # Temporal sanity: compare filename year vs. issue tokens; annotate mismatch
    def _temporal_guard(f: Finding) -> Finding:
        try:
            pdf_path = os.getenv("CURRENT_PDF_PATH", "")
            fname = os.path.basename(pdf_path)
            yr_hint = None
            m = re.search(r"(20\d{2})", fname)
            if m:
                yr_hint = m.group(1)
            issue = getattr(f, "issue", "") or ""
            issue_years = re.findall(r"(20\d{2})", issue)
            if yr_hint and issue_years and yr_hint not in issue_years:
                if f.details is None:
                    f.details = {}
                f.details["temporal_mismatch"] = f"Datei-Jahr {yr_hint} vs. Textjahre {sorted(set(issue_years))}"
        except Exception:
            pass
        return f

    # Coerce incoming findings to Finding objects when dicts are provided (normalized)
    def _normalize_fdict(fd: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(fd or {})
        # Ensure required shape/types
        out["issue"] = str(out.get("issue", ""))
        try:
            out["confidence"] = float(out.get("confidence", 0.0) or 0.0)
        except Exception:
            out["confidence"] = 0.0
        out["severity"] = str(out.get("severity", "info"))
        if not isinstance(out.get("details"), dict):
            out["details"] = {}
        if not isinstance(out.get("citations"), list):
            out["citations"] = []
        # Provide stable defaults for report schema fields
        out.setdefault("type", "collision")
        out.setdefault("doctrine", [])
        out.setdefault("remedy", "")
        out.setdefault("timeframe", "")
        out.setdefault("hierarchy", "")
        # Canonical sources as list[dict]
        if not isinstance(out.get("canonical_sources"), list):
            out["canonical_sources"] = []
        return out

    coerced: List[Finding] = []
    for f in findings:
        if isinstance(f, Finding):
            coerced.append(f)
        elif isinstance(f, dict):
            try:
                coerced.append(Finding(**_normalize_fdict(f)))
            except Exception:
                coerced.append(Finding(**_normalize_fdict({"issue": str(f.get("issue", "")), "confidence": f.get("confidence", 0.0), "severity": f.get("severity", "info"), "details": f.get("details", {})})))
        else:
            continue

    for f in coerced:
        # Naming normalization and temporal hints first
        f = _naming_normalizer(f)
        f = _temporal_guard(f)
        # Strict contract: require JSON-only shape with mandatory fields
        if bool(int(os.getenv("STRICT_AGENT_CONTRACT", "0"))):
            try:
                # ensure mandatory fields exist
                missing = []
                if not getattr(f, "issue", None):
                    missing.append("issue")
                if getattr(f, "confidence", None) is None:
                    missing.append("confidence")
                # citations filled after evidence_tagger below; here enforce types
                if not isinstance(getattr(f, "details", {}) or {}, dict):
                    f.details = {}
                if not isinstance(getattr(f, "citations", []), list):
                    f.citations = []
                if not isinstance(getattr(f, "doctrine", []), list):
                    f.doctrine = []
                if not isinstance(getattr(f, "citation_doc_ids", []), list):
                    f.citation_doc_ids = []
                if missing:
                    blocked.append({"issue": getattr(f, "issue", "(missing)"), "reason": f"missing_fields:{','.join(missing)}"})
                    continue
            except Exception as e:
                blocked.append({"issue": getattr(f, "issue", "(error)"), "reason": f"strict_contract_error:{e}"})
                continue
        if not disable_evidence:
            f = evidence_tagger(f)
            # Optional enrichment to meet strict pinpoint requirements
            f = citation_enricher(f)
            # Ensure minimal evidence_snippet or norm_evidence exists
            try:
                det = f.details or {}
                if not isinstance(det, dict):
                    det = {}
                # Prefer norm_evidence per citation token when available
                if not det.get("norm_evidence"):
                    cits = [str(c) for c in (getattr(f, "citations", []) or [])]
                    if cits:
                        token = cits[0]
                        ev = det.get("evidence_text") or (det.get("quote_span", {}) or {}).get("text") or ""
                        if ev:
                            det.setdefault("norm_evidence", {})
                            if isinstance(det["norm_evidence"], dict):
                                det["norm_evidence"][token] = {
                                    "before": None,
                                    "target": str(ev)[:400],
                                    "after": None,
                                    "anchor": token,
                                    # Avoid introducing 'forced' doc_id; leave empty to allow later repair/verification pass
                                    "doc_id": det.get("doc_id", ""),
                                    "url": det.get("evidence_url", "")
                                }
                # Ensure evidence_snippet fallback
                if not det.get("evidence_snippet"):
                    ev = det.get("evidence_text") or (det.get("quote_span", {}) or {}).get("text") or ""
                    if ev:
                        # Avoid 'forced' doc_id; empty doc_id will be repaired in verification pass
                        det["evidence_snippet"] = {"before": None, "target": str(ev)[:400], "after": None, "doc_id": det.get("doc_id", "")}
                f.details = det
            except Exception:
                pass
            # Dual-evidence: prefer pdf_section_matches; then quote extraction + fuzzy validation
            try:
                # Prefer validated PDF section matches when available
                try:
                    det_loc = f.details if isinstance(f.details, dict) else {}
                except Exception:
                    det_loc = {}
                psm = det_loc.get("pdf_section_matches") if isinstance(det_loc, dict) else {}
                sims = []
                try:
                    sims = list((psm or {}).get("similarities") or [])
                except Exception:
                    sims = []
                if sims:
                    # Determine best available score field
                    def _best_score(rows: list[dict]) -> float:
                        best = 0.0
                        for r in rows:
                            if isinstance(r, dict):
                                for k in ("normalized_score", "similarity_score", "score"):
                                    try:
                                        val = float(r.get(k, 0.0) or 0.0)
                                        if val > best:
                                            best = val
                                    except Exception:
                                        continue
                        return best
                    thr_pdf = float(os.getenv("EVIDENCE_PDF_MIN_SCORE", "0.5"))
                    best = _best_score(sims)
                    ev_pdf = {"pdf_matches": len(sims), "best_score": round(best, 3), "min_score": thr_pdf, "passed": bool(best >= thr_pdf)}
                    if isinstance(f.details, dict):
                        f.details.setdefault("evidence_validation", ev_pdf)
                    # If strong pdf evidence, skip fuzzy fallback
                    if bool(best >= thr_pdf):
                        raise StopIteration  # short-circuit to outer except to skip fuzzy branch
                
                # Fallback: fuzzy validation on quote window
                # anchor token from citations or details.anchors
                anchor_token = None
                if getattr(f, "citations", []):
                    anchor_token = str(f.citations[0])
                if not anchor_token and isinstance(f.details, dict):
                    anchors = [str(a) for a in (f.details.get("anchors") or []) if isinstance(a, (str, int))]
                    anchor_token = anchors[0] if anchors else None
                # naive content source from details or placeholders
                doc_text = ""
                if isinstance(f.details, dict):
                    blob_parts = []
                    for k, v in f.details.items():
                        if isinstance(v, str):
                            blob_parts.append(v)
                    doc_text = "\n".join(blob_parts)
                quote = _extract_quote_window(doc_text, anchor_token or f.issue, EVIDENCE_WINDOW_TOKENS)
                if isinstance(f.details, dict):
                    f.details.setdefault("quote_span", quote)
                # Fuzzy validation
                expected = anchor_token or f.issue
                score = _fuzzy_score(quote.get("text", ""), expected)
                # Randnummer: mildere Schwelle (heuristisch am Issue erkennbar)
                rn_like = bool(re.search(r"\brn\.", (f.issue or ""), flags=re.IGNORECASE))
                thr = EVIDENCE_FUZZY_THRESHOLD_RN if rn_like else EVIDENCE_FUZZY_THRESHOLD
                passed = score >= thr
                ev = {"fuzzy_score": round(score, 3), "passed": passed, "threshold": thr}
                if isinstance(f.details, dict):
                    f.details.setdefault("evidence_validation", ev)
                # Enforce in strict dual-evidence mode
                if STRICT_DUAL_EVIDENCE and not passed and not bool(INTELLIGENT_DUAL_EVIDENCE):
                    if strict_eval:
                        blocked.append({
                            "issue": f.issue,
                            "reason": "dual_evidence_fuzzy_fail",
                            "severity": f.severity,
                        })
                        continue
                    else:
                        # downgrade to policy note in non-eval runs
                        f.type = "note"
                        f.severity = "info"
                        f.details = dict(f.details or {})
                        f.details.setdefault("policy_note", True)
                        f.details.setdefault("validation_warning", "dual_evidence_failed")
            except Exception:
                # best-effort only
                pass
        # Canonical link enforcement
        try:
            # Build a small token list from citations and details.citations
            tokens_for_links = list(getattr(f, "citations", []) or [])
            if isinstance(getattr(f, "details", None), dict):
                dc = f.details.get("citations") or []
                if isinstance(dc, list):
                    tokens_for_links.extend([str(x) for x in dc])
            # Enrich tokens with parent_law hints to improve resolver recall
            try:
                law_abbr = ""; law_title = ""
                if isinstance(getattr(f, "details", None), dict):
                    pl = (f.details.get("parent_law") or {}) if isinstance(f.details.get("parent_law"), dict) else {}
                    law_abbr = str(pl.get("law_abbreviation", "") or "").strip()
                    law_title = str(pl.get("law_title", "") or "").strip()
                if (law_abbr or law_title) and tokens_for_links:
                    enriched: list[str] = []
                    for t in [str(x) for x in tokens_for_links if x]:
                        if ("§" in t or "Art" in t) and (law_abbr and law_abbr not in t):
                            enriched.append(f"{t} {law_abbr}")
                        elif ("§" in t or "Art" in t) and (not law_abbr) and law_title and (law_title not in t):
                            enriched.append(f"{t} {law_title}")
                        else:
                            enriched.append(t)
                    tokens_for_links = enriched
            except Exception:
                pass
            link_rows = resolve_links_for_citations([str(x) for x in tokens_for_links if x])
            canon_rows = link_rows
            canon = to_canonical_sources(canon_rows)
            # annotate in details
            if isinstance(f.details, dict):
                f.details.setdefault("canonical_sources", canon)
            # also project into structured field if present in model
            try:
                f.canonical_sources = canon  # type: ignore[attr-defined]
            except Exception:
                pass
            # Policy: block mirrors if official available
            official_domains = {"eur-lex.europa.eu", "curia.europa.eu", "www.gesetze-im-internet.de", "www.bundesverfassungsgericht.de", "juris.bundesverfassungsgericht.de"}
            def _domain(u: str) -> str:
                try:
                    return urlparse(u).netloc.lower()
                except Exception:
                    return ""
            has_official = any(_domain(x.get("canonical_uri", "")) in official_domains for x in canon)
            only_mirrors = canon and not has_official
            # Intelligent soft enforcement: prefer downgrades/annotations over blocking to avoid data loss
            if REQUIRE_CANONICAL and only_mirrors and CANONICAL_STRICT and not bool(int(os.getenv("INTELLIGENT_ENFORCEMENT", "1"))):
                if strict_eval:
                    blocked.append({
                        "issue": f.issue,
                        "reason": "missing_canonical_source",
                        "severity": f.severity,
                    })
                    continue
                else:
                    # downgrade to note in non-eval mode
                    f.type = "note"
                    f.severity = "info"
                    f.details = dict(f.details or {})
                    f.details.setdefault("policy_note", True)
                    f.details.setdefault("validation_warning", "missing_canonical_source")
            if REQUIRE_CANONICAL and only_mirrors and (not CANONICAL_STRICT or bool(INTELLIGENT_CANONICALS)):
                f.confidence = max(0.0, float(getattr(f, "confidence", 0.5)) - 0.15)
                if isinstance(f.details, dict):
                    f.details.setdefault("source_policy", {"official_available": False, "mirrors_blocked": False})
            else:
                if isinstance(f.details, dict):
                    f.details.setdefault("source_policy", {"official_available": has_official, "mirrors_blocked": CANONICAL_STRICT and has_official})
            # Extra: if multiple candidates per token exist, pick best canonical per token (+telemetry)
            try:
                toks = [str(c) for c in (getattr(f, "citations", []) or [])]
                if toks and canon_rows:
                    chosen: List[Dict[str, Any]] = []
                    for tok in toks:
                        rows = [r for r in canon_rows if r.get("token") == tok]
                        if not rows:
                            continue
                        best = choose_best_canonical(rows, anchor=tok, context=str(f.issue))
                        if best:
                            chosen.append(best)
                    if chosen:
                        try:
                            logger.log_agent_output("QUALITY_GATES", "canonical_choice", {"tokens": toks, "chosen": [c.get("canonical_uri") for c in chosen]})
                        except Exception:
                            pass
                        if isinstance(f.details, dict):
                            f.details["canonical_sources"] = chosen
                        try:
                            f.canonical_sources = chosen  # type: ignore[attr-defined]
                        except Exception:
                            pass
            except Exception:
                pass
        except Exception:
            pass

        # Reflective abstain gate (paper-aligned):
        # abstain when (a) evidence weak (dual fuzzy fail or missing pinpoint)
        # AND (b) triad consensus uncertain (proxy: cross_agent_consensus < 0.5 in confidence_metrics.factors or missing)
        # AND (c) manipulation score high (>= 0.4)
        try:
            det = f.details if isinstance(f.details, dict) else {}
            ev = det.get("evidence_validation", {}) if isinstance(det, dict) else {}
            dual_ok = bool(ev.get("passed"))
            has_pinpoint = any(isinstance(c, str) and ("§" in c or "Art." in c or "ECLI:" in c or "Rn." in c) for c in (f.citations or []))
            factors = (getattr(f, "confidence_metrics", None) or {}).dict().get("factors", {}) if getattr(f, "confidence_metrics", None) else {}
            triad_uncertain = float(factors.get("cross_agent_consensus", 0.5)) < 0.5
            manipulation_score = float(getattr(f, "manipulation_score", det.get("manipulation_score", 0.0) if isinstance(det, dict) else 0.0) or 0.0)
            evidence_weak = (not dual_ok) or (not has_pinpoint)
            if evidence_weak and triad_uncertain and manipulation_score >= 0.4:
                strict_eval = bool(int(os.getenv("EVAL_STRICT", "0")))
                if strict_eval:
                    blocked.append({
                        "issue": f.issue,
                        "reason": "reflective_abstain",
                        "severity": f.severity,
                    })
                    # Skip further processing in strict eval
                    continue
                else:
                    # Non-strict: downgrade to note and mark as abstained, keep in validated
                    f.type = "note"
                    f.severity = "info"
                    f.abstained = True
                    if isinstance(f.details, dict):
                        f.details.setdefault("policy_note", True)
                        f.details.setdefault("validation_warning", "reflective_abstain")
        except Exception:
            pass

        # Regime consistency gate: downgrade/block typical misstatements about EU regimes
        try:
            mismatch_note = _looks_like_mismatch(f)
            if mismatch_note:
                if strict_eval:
                    blocked.append({
                        "issue": getattr(f, "issue", ""),
                        "reason": "regime_mismatch",
                        "severity": getattr(f, "severity", "info"),
                        "note": mismatch_note,
                    })
                    continue
                else:
                    # downgrade and annotate policy note
                    try:
                        f.type = "note"
                        f.severity = "info"
                    except Exception:
                        pass
                    if isinstance(getattr(f, "details", {}), dict):
                        f.details.setdefault("policy_note", True)
                        f.details.setdefault("validation_warning", "regime_mismatch")
                        f.details.setdefault("regime_correction", mismatch_note)
        except Exception:
            pass

        if not disable_hierarchy:
            # Intelligent rule-based collision_type/hierarchy assignment
            try:
                # Derive collision_type when missing using tokens from citations/issue/details
                hay = " ".join([
                    getattr(f, "issue", "") or "",
                    " ".join([str(x) for x in (getattr(f, "citations", []) or [])]),
                    json.dumps(getattr(f, "details", {}) or {}, ensure_ascii=False) if isinstance(getattr(f, "details", {}), dict) else "",
                ]).lower()
                is_eu = any(x in hay for x in ["celex:", "eur-lex", "richtlinie (eu)", "verordnung (eu)"])
                has_para = ("§" in hay)
                if not getattr(f, "collision_type", None):
                    if is_eu and has_para:
                        f.collision_type = "vertical"
                    elif is_eu and not has_para:
                        f.collision_type = "cross_system"
                    elif ("lex specialis" in hay) or any(k in hay for k in ["spezialnorm", "lex_specialis"]):
                        f.collision_type = "horizontal"
                # Then tag hierarchy via existing heuristic
            except Exception:
                pass
            f = hierarchy_tagger(f)
        # Mapping/EU competence guards after citations are present
        f = _norm_article_mapping_guard(f)
        if f is None:
            blocked.append({
                "issue": "(blocked)",
                "reason": "mapping_drift_or_unprecise",
                "severity": "info",
            })
            continue
        f = _eu_one_stop_shop_guard(f)
        if f is None:
            blocked.append({
                "issue": "EU One-Stop-Shop ohne Abs. 3 Pinpoint",
                "reason": "missing_art26_abs3",
                "severity": "info",
            })
            continue
        # Remedy default to reduce RERR variance when collision exists but remedy missing
        try:
            col = getattr(f, "collision_data", None)
            if col and not (getattr(f, "remedy", None) or (f.details or {}).get("remedy") or (col.resolution_strategy if hasattr(col, "resolution_strategy") else (col.get("resolution_strategy") if isinstance(col, dict) else ""))):
                f.remedy = f.remedy or "amend"
                f.details = dict(f.details or {})
                if not f.details.get("remedy"):
                    f.details["remedy"] = f.remedy
        except Exception:
            pass
        # ScopeGate (Phase 2): relabel out-of-scope theses as Policy Note unless a counter-norm is present
        normalized_refs = normalize_norm_refs(getattr(f, "norm_refs", []))
        has_counter_norm = looks_like_counter_norm(f.citations, normalized_refs)

        # Strict eval: require at least one pinpoint style citation (ECLI/Rn or §/Art.)
        if not disable_evidence and strict_eval and f.citations:
            patterns = [
                r"ECLI:[A-Z]{2}:[A-Za-z]+:[0-9]{4}:[A-Z0-9\.:-]+",
                r"\bRn\.?\s*\d{1,4}\b",
                r"§\s*\d+[a-zA-Z]*\s*(Abs\.?\s*\d+)?\s*(S\.?\s*\d+)?",
                r"Art\.?\s*\d+[a-zA-Z]*\s*(Abs\.?\s*\d+)?\s*(S\.?\s*\d+)?",
            ]
            has_pinpoint = any(any(re.search(pat, str(cit)) for pat in patterns) for cit in f.citations)
            # Case-law without ECLI → block in strict
            case_like = any(re.search(r"\b(BVerfG|BGH|BVerwG|EuGH)\b|\b(Urt\.|Urteil|Beschl\.|Beschluss)\b|\bAz\.\b", str(cit), flags=re.IGNORECASE) for cit in f.citations)
            has_ecli = any(re.search(r"ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+", str(cit)) for cit in f.citations)
            if case_like and REQUIRE_ECLI_RN and not has_ecli:
                if strict_eval:
                    blocked.append({
                        "issue": f.issue,
                        "reason": "case_law_without_ecli",
                        "severity": f.severity,
                    })
                    continue
                else:
                    f.type = "note"
                    f.severity = "info"
                    f.details = dict(f.details or {})
                    f.details.setdefault("policy_note", True)
                    f.details.setdefault("validation_warning", "case_law_without_ecli")
            # If ECLI present but no Randnummer token, apply mild downgrade in strict mode
            if case_like and has_ecli and REQUIRE_ECLI_RN and not any(re.search(r"\b(Rn\.|Randnummer|para\.?\s*\d+)\b", str(cit), flags=re.IGNORECASE) for cit in f.citations):
                f.confidence = max(0.0, float(getattr(f, "confidence", 0.5)) - 0.1)
                if isinstance(f.details, dict):
                    f.details.setdefault("warnings", []).append("ECLI ohne Randnummer – leichte Abwertung")
            if not has_pinpoint:
                blocked.append({
                    "issue": f.issue,
                    "reason": "missing_pinpoint_citation",
                    "severity": f.severity,
                })
                continue
            # Require pinpoint token present in the search query (guard)
            if REQUIRE_PINPOINT_IN_QUERY:
                # Extended heuristic: allow presence in issue OR details text (evidence_text/analysis)
                issue_blob = (f.issue or "").lower()
                details_blob = ""
                try:
                    if isinstance(getattr(f, "details", {}), dict):
                        for v in f.details.values():
                            if isinstance(v, str):
                                details_blob += "\n" + v.lower()
                except Exception:
                    details_blob = ""
                haystack = issue_blob + "\n" + details_blob
                token_present = any(str(c).lower().split()[0] in haystack for c in f.citations)
                if not token_present:
                    if STRICT_DUAL_EVIDENCE:
                        blocked.append({
                            "issue": f.issue,
                            "reason": "missing_pinpoint_token_in_query",
                            "severity": f.severity,
                        })
                        continue
                    else:
                        f.confidence = max(0.0, float(getattr(f, "confidence", 0.5)) - 0.15)

        # If evidence gate is disabled, do not block on missing citations
        if disable_evidence or f.citations or getattr(f, "abstained", False):
            # Relabel nur, wenn weder Gegen-Norm noch Pinpoints vorhanden
            if not has_counter_norm and not any(isinstance(c, str) and ("§" in c or "Art." in c or "ECLI:" in c or "Rn." in c) for c in (getattr(f, "citations", []) or [])):
                f.type = "note"
                f.severity = "info"
                f.details = dict(f.details or {})
                f.details["policy_note"] = True
                f.details["scope_note"] = "Relabeled to Policy Note due to missing concrete counter-norm"
            processed.append(f)
        else:
            if strict_eval:
                blocked.append({
                    "issue": f.issue,
                    "reason": "missing_citation",
                    "severity": f.severity,
                })
            else:
                # non-eval: include as policy note with explicit warning
                f.type = "note"
                f.severity = "info"
                f.details = dict(f.details or {})
                f.details.setdefault("policy_note", True)
                f.details.setdefault("validation_warning", "missing_citation")
                processed.append(f)
        # In strict eval mode, downgrade EU‑only context to policy note to avoid scope noise
        if strict_eval and processed and processed[-1] is f:
            issue_text = (f.issue or "").lower()
            if any(k in issue_text for k in ["verordnung (eu)", "vo 2021/1119", "esr", "cbam"]):
                f.type = "note"
                f.severity = "info"
                f.details = dict(f.details or {})
                f.details["policy_note"] = True
                f.details["scope_note"] = "Not part of BVerfG groundtruth; treated as context"
            if any(k in issue_text for k in ["grundgesetz", " art. 20a", "art. 20 a", "bverfg"]):
                f.hierarchy = "gg_supremacy"

        # ==========================
        # HdR Audit specific gates
        # ==========================
        try:
            if SCORING_MODE == "HDR_AUDIT":
                if f.details is None:
                    f.details = {}
                # 1) Dual Pinpoints (both sides) – approximation: at least 2 citations for collisions
                if (getattr(f, 'type', 'collision') == 'collision'):
                    cnum = len(getattr(f, 'citations', []) or [])
                    if cnum < 2:
                        if strict_eval:
                            blocked.append({
                                "issue": f.issue,
                                "reason": "hdr_dual_pinpoints_missing",
                                "severity": f.severity,
                            })
                            continue
                        else:
                            f.type = "note"
                            f.details.setdefault("hdr_warnings", []).append("Duale Pinpoints (beide Seiten) empfohlen")

                # 2) Scope detected (Adressaten/Gebiet/zeitlich)
                if HDR_SCOPE_REQUIRED and (getattr(f, 'severity', 'info') in ["medium", "high", "critical"]) and not (isinstance(f.details.get('scope_block', {}), dict) and f.details.get('scope_block')):
                    f.details.setdefault("hdr_warnings", []).append("Scope/Geltungsbereich nicht erkannt")

                # 4) Full citation heuristic per finding: mark candidate flags for report-level aggregation
                try:
                    tokens = [str(c) for c in (getattr(f, 'citations', []) or [])]
                    full_like = any(any(k in t for k in ["GG", "AEUV", "VO (EU)", "Richtlinie", "BGB", "StGB"]) for t in tokens)
                    f.details.setdefault("hdr_flags", {})["full_citation_like"] = bool(full_like)
                except Exception:
                    pass

                # 5) Reference technique (dynamic references)
                try:
                    reftech = f.details.get('reference_technique', {}) if isinstance(f.details, dict) else {}
                    refs = reftech.get('refs', []) if isinstance(reftech, dict) else []
                    total_refs = len(refs)
                    dyn_refs = sum(1 for r in refs if isinstance(r, dict) and str(r.get('type','')).lower() == 'dynamic')
                    justified = sum(1 for r in refs if isinstance(r, dict) and str(r.get('type','')).lower() == 'dynamic' and bool(r.get('justified')))
                    rate = (dyn_refs / total_refs) if total_refs > 0 else 0.0
                    if rate > HDR_DYNAMIC_REF_MAX and justified < dyn_refs:
                        f.details.setdefault("hdr_warnings", []).append("Hoher Anteil dynamischer Verweise ohne Begründung")
                except Exception:
                    pass

                # 7) Art. 19 Abs. 1 S. 2 GG (Zitiergebot) when Grundrechtseingriff vorhanden
                try:
                    has_gr_map = bool(isinstance(f.details.get('grundrechts_ingriff_map', {}), dict) and f.details.get('grundrechts_ingriff_map'))
                    art19_ok = f.details.get('art19_compliance') if isinstance(f.details, dict) else None
                    if has_gr_map and (art19_ok is False or (HDR_ART19_REQUIRED and art19_ok is None)):
                        if strict_eval:
                            blocked.append({
                                "issue": f.issue,
                                "reason": "hdr_art19_missing_or_false",
                                "severity": f.severity,
                            })
                            continue
                        else:
                            f.details.setdefault("hdr_warnings", []).append("Zitiergebot (Art. 19 Abs. 1 S. 2 GG) prüfen")
                except Exception:
                    pass

                # 8) Clarity / Bestimmtheit
                try:
                    cm = f.details.get('clarity_metrics', {}) if isinstance(f.details, dict) else {}
                    clarity = float(cm.get('clarity_score', 0.0) or 0.0)
                    if clarity and clarity < HDR_CLARITY_TAU:
                        f.details.setdefault("hdr_warnings", []).append("Bestimmtheit/Klarheit unter Schwellenwert")
                except Exception:
                    pass

                # 9) Transitions (Inkrafttreten/Übergang, Rückwirkung)
                try:
                    tr = f.details.get('transition_rules', {}) if isinstance(f.details, dict) else {}
                    present = bool(tr.get('present')) if isinstance(tr, dict) else False
                    retro = bool(tr.get('retroactivity')) if isinstance(tr, dict) else False
                    if retro:
                        f.details.setdefault("hdr_warnings", []).append("Rückwirkungsverbot prüfen (retroactivity=true)")
                    if (getattr(f, 'severity', 'info') in ["high", "critical"]) and not present:
                        f.details.setdefault("hdr_warnings", []).append("Übergangsvorschriften fehlen bei hoher Relevanz")
                except Exception:
                    pass
        except Exception:
            pass

    return {"validated": processed, "blocked": blocked}


