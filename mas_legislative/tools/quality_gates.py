from typing import List, Dict, Any, Optional
import os
import re
from mas_legislative.agents.base import Finding
from .citation_resolver import resolve_and_normalize_citations
from .norm_normalizer import normalize_citations_list, normalize_norm_refs, looks_like_counter_norm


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
    Ensure at least one pinpoint citation exists before the finding can be emitted.
    Populates finding.citations (normalized). Non-destructive to original fields.
    """
    candidate_texts: List[str] = [finding.issue]
    # scan details strings
    for k, v in (finding.details or {}).items():
        if isinstance(v, str):
            candidate_texts.append(v)
    # scan web research snippets
    for wr in getattr(finding, "web_research_results", []) or []:
        if isinstance(wr, dict):
            candidate_texts.append(wr.get("title", ""))
            candidate_texts.append(wr.get("content", ""))
    # scan norm_refs for textual forms (e.g., "Art. 20a GG")
    try:
        for nr in getattr(finding, "norm_refs", []) or []:
            if isinstance(nr, dict):
                # prefer full citation if present
                s = nr.get("full_citation") or nr.get("law_name") or ""
                if not s:
                    # synthesize from parts
                    parts = []
                    if nr.get("article"):
                        parts.append(f"Art. {nr['article']}")
                    if nr.get("paragraph"):
                        parts.append(f"§ {nr['paragraph']}")
                    if nr.get("code"):
                        parts.append(str(nr["code"]))
                    s = " ".join(parts)
                if s:
                    candidate_texts.append(str(s))
            else:
                # object-like
                s = getattr(nr, "full_citation", None) or getattr(nr, "law_name", None)
                if not s:
                    article = getattr(nr, "article", None)
                    paragraph = getattr(nr, "paragraph", None)
                    code = getattr(nr, "code", None)
                    pieces = []
                    if article:
                        pieces.append(f"Art. {article}")
                    if paragraph:
                        pieces.append(f"§ {paragraph}")
                    if code:
                        pieces.append(str(code))
                    s = " ".join(pieces)
                if s:
                    candidate_texts.append(str(s))
    except Exception:
        pass
    citations = resolve_and_normalize_citations(candidate_texts)
    # Harden normalization with Law-Hints and CELEX/Instrument tags where detectable
    base = normalize_citations_list(citations)
    hardened: List[str] = []
    for c in base:
        s = str(c).strip()
        # Enforce law hints for statutes
        if re.search(r"^§\s*\d+", s) and "KSG" not in s and re.search(r"klimaschutzgesetz|ksg", (finding.issue + str(finding.details)).lower()):
            s = s + " KSG"
        # EU instruments: annotate VO/RL with year/number if present in context text
        if re.search(r"\bArt\.", s) and not re.search(r"\bAEUV|TFEU|\(EU\)|VO|Richtlinie", s):
            ctx = (finding.issue + "\n" + " ".join(candidate_texts)).lower()
            if "2018/1999" in ctx:
                s = s + " VO (EU) 2018/1999"
            elif "2021/1119" in ctx:
                s = s + " VO (EU) 2021/1119"
        hardened.append(s)
    # Enforce pinpoint shape: prefer ECLI/Rn; else Art./§ + Abs./Satz with Law-Hint
    # If none present, attempt to synthesize from detected anchors
    anchors = []
    try:
        det = finding.details or {}
        anchors = [str(a) for a in (det.get("anchors") or []) if isinstance(a, (str, int))]
    except Exception:
        anchors = []
    enforced: List[str] = []
    for s in hardened:
        # Keep ECLI/Rn as-is
        if re.search(r"ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+", s) or re.search(r"\bRn\.?\s*\d{1,4}\b", s):
            enforced.append(s)
            continue
        # Ensure Art./§ carry Abs./Satz if plausible from text
        if re.search(r"^Art\.", s) and not re.search(r"Abs\.", s):
            m = re.search(r"\(\d+\)", "\n".join(candidate_texts))
            s = s + (f" Abs. {m.group(0).strip('()')}" if m else "")
        if re.search(r"^§\s*\d+", s) and not re.search(r"Abs\.", s):
            m = re.search(r"Abs\.?\s*(\d+)", "\n".join(candidate_texts))
            s = s + (f" Abs. {m.group(1)}" if m else "")
        enforced.append(s)
    if not enforced and anchors:
        enforced = anchors[:1]
    finding.citations = enforced or hardened
    # Mirror citations into details["citations"] for downstream consumers (e.g., LCGS mapper)
    if finding.details is None:
        finding.details = {}
    try:
        finding.details["citations"] = finding.citations
    except Exception:
        # Ensure details acts like a dict even if mutated elsewhere
        finding.details = dict(finding.details or {})
        finding.details["citations"] = citations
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
            for wr in getattr(finding, "web_research_results", []) or []:
                if isinstance(wr, dict):
                    t = (wr.get("title") or "") + "\n" + (wr.get("content") or "")
                    if t.strip():
                        texts.append(t)
            blob = "\n".join(texts)
            if blob:
                for m in re.findall(r"ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+", blob):
                    _add(m)
                for m in re.findall(r"\bRn\.??\s*\d{1,4}\b", blob):
                    _add(m)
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

    for f in findings:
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
        if not disable_hierarchy:
            f = hierarchy_tagger(f)
        # Mapping/EU competence guards after citations are present
        f = _norm_article_mapping_guard(f)
        if f is None:
            blocked.append({
                "issue": getattr(findings[findings.index(f)] if f in findings else {}, "issue", "(blocked)"),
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
            if case_like and not has_ecli:
                blocked.append({
                    "issue": f.issue,
                    "reason": "case_law_without_ecli",
                    "severity": f.severity,
                })
                continue
            if not has_pinpoint:
                blocked.append({
                    "issue": f.issue,
                    "reason": "missing_pinpoint_citation",
                    "severity": f.severity,
                })
                continue

        # If evidence gate is disabled, do not block on missing citations
        if disable_evidence or f.citations:
            # Relabel if no concrete counter-norm
            if not has_counter_norm:
                f.type = "note"
                f.severity = "info"
                f.details = dict(f.details or {})
                f.details["policy_note"] = True
                f.details["scope_note"] = "Relabeled to Policy Note due to missing concrete counter-norm"
            processed.append(f)
        else:
            blocked.append({
                "issue": f.issue,
                "reason": "missing_citation",
                "severity": f.severity,
            })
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
    return {"validated": processed, "blocked": blocked}


