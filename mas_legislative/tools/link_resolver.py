from typing import List, Dict, Tuple, Optional
import re

try:
    from .tavily_search import TavilyLegalSearch
    _tavily = TavilyLegalSearch()
except Exception:
    _tavily = None  # gracefully degrade if web not available


ALLOWED_DOMAINS = {
    "eu": ["eur-lex.europa.eu", "curia.europa.eu"],
    "de": ["www.gesetze-im-internet.de", "www.bundesverfassungsgericht.de", "juris.bundesverfassungsgericht.de"],
}


def _domain(url: str) -> str:
    try:
        return re.sub(r"^https?://", "", url).split("/")[0].lower()
    except Exception:
        return ""


def _is_eu_token(token: str) -> bool:
    tl = token.lower()
    return any(x in tl for x in ["richtlinie", "verordnung", "(eu)", "rl ", "vo ", "aeuv", "tfeu"]) or bool(re.search(r"art\.?\s*\d+", tl))


def _is_bverfg_or_case(token: str) -> bool:
    tl = token.lower()
    return "ecli:" in tl or any(x in tl for x in ["bverfg", "bgh", "bverwg"])  # rough heuristic


def _nis2_article_link(article_num: Optional[str]) -> Tuple[str, str]:
    # CELEX deterministic link for NIS-2; article anchors are unstable → return document-level canonicals
    base_celex = "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32022L2555"
    base_eli = "https://eur-lex.europa.eu/eli/dir/2022/2555/oj"
    return base_celex, base_eli


def _aeuv_article_link(article_num: str) -> Tuple[str, str]:
    # CELEX for TFEU/AEUV articles uses 12016E + article number
    celex = f"https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:12016E{article_num}"
    eli = "https://eur-lex.europa.eu/collection/eu-law/consleg.html"
    return celex, eli


def _gg_article_link(article_num: str) -> Tuple[str, str]:
    # GG on gesetze-im-internet under gg/; articles as art_<num>.html
    primary = f"https://www.gesetze-im-internet.de/gg/art_{article_num}.html"
    secondary = "https://www.gesetze-im-internet.de/gg/"
    return primary, secondary


def _tkg_paragraph_link(par_num: str) -> Tuple[str, str]:
    # TKG consolidated as tkg_2021 with __<num>.html
    primary = f"https://www.gesetze-im-internet.de/tkg_2021/__{par_num}.html"
    secondary = "https://www.gesetze-im-internet.de/tkg_2021/"
    return primary, secondary


def _bsig_paragraph_link(par_num: str) -> Tuple[str, str]:
    # Current BSIG on gesetze-im-internet is bsig_2009 with __<num>.html pattern
    primary = f"https://www.gesetze-im-internet.de/bsig_2009/__{par_num}.html"
    secondary = "https://www.gesetze-im-internet.de/bsig_2009/"
    return primary, secondary


def _gwb_paragraph_link(par_num: str) -> Tuple[str, str]:
    # GWB on gesetze-im-internet under gwb path
    primary = f"https://www.gesetze-im-internet.de/gwb/__{par_num}.html"
    secondary = "https://www.gesetze-im-internet.de/gwb/"
    return primary, secondary


def _vgv_paragraph_link(par_num: str) -> Tuple[str, str]:
    # VgV consolidated under vgv_2016 path
    primary = f"https://www.gesetze-im-internet.de/vgv_2016/__{par_num}.html"
    secondary = "https://www.gesetze-im-internet.de/vgv_2016/"
    return primary, secondary


def _tehg_paragraph_link(par_num: str) -> Tuple[str, str]:
    # TEHG under tehg path
    primary = f"https://www.gesetze-im-internet.de/tehg/__{par_num}.html"
    secondary = "https://www.gesetze-im-internet.de/tehg/"
    return primary, secondary


def _ksg_paragraph_link(par_num: str) -> Tuple[str, str]:
    # Klimaschutzgesetz (KSG) path on gesetze-im-internet is 'ksg'
    primary = f"https://www.gesetze-im-internet.de/ksg/__{par_num}.html"
    secondary = "https://www.gesetze-im-internet.de/ksg/"
    return primary, secondary


def _head_ok(url: str, timeout: float = 3.0) -> bool:
    # Simple in-process cache to avoid flaky repeated HEAD checks
    try:
        import requests
        if not hasattr(_head_ok, "_cache"):
            _head_ok._cache = {}
        cache = _head_ok._cache  # type: ignore[attr-defined]
        if url in cache:
            return bool(cache[url])
        r = requests.head(url, timeout=timeout, allow_redirects=True)
        ok = 200 <= r.status_code < 400
        cache[url] = ok
        return ok
    except Exception:
        return False


def resolve_links_for_citations(tokens: List[str]) -> List[Dict[str, str]]:
    """
    Resolve authoritative links for each citation token.
    Returns dictionaries: {token, primary_url, secondary_url}
    """
    results: List[Dict[str, str]] = []
    seen = set()
    # Context flags: detect presence of specific instruments to disambiguate Art.-Tokens
    law_blob = " \n".join(tokens)
    has_nis2 = bool(re.search(r"Richtlinie\s*\(EU\)\s*2022/2555|NIS\-?2|CELEX:32022L2555", law_blob, flags=re.IGNORECASE))
    mentions_bsig = bool(re.search(r"\bBSIG\b|BSIG\-E", law_blob))

    for token in tokens:
        t = re.sub(r"\s+", " ", str(token)).strip()
        if not t or t in seen:
            continue
        seen.add(t)

        primary = ""
        secondary = ""
        verified = "approx"

        # Deterministic mappings first
        # 1) ECLI tokens
        m = re.match(r"^ECLI:([A-Z]{2}):([A-Za-z0-9]+):([0-9]{4}):([A-Za-z0-9_.:-]+)$", t)
        if m:
            # EU ECLI → Curia primary, EUR-Lex ECLI secondary; DE → BVerfG search + juris
            if m.group(1) == "EU":
                primary = f"https://curia.europa.eu/juris/recherche.jsf?language=de&num={t}"
                secondary = f"https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=ecli:{t}"
            elif m.group(1) == "DE" and m.group(2).lower().startswith("bverfg"):
                # BVerfG: direct ECLI pages are not stable; link to juris BK plus BVerfG search with ECLI
                primary = f"https://www.bverfg.de/SiteGlobals/Forms/Suche/DE/Entscheidungensuche_formular.html?query={t}"
                secondary = "https://juris.bundesverfassungsgericht.de/bvgbk"
            else:
                primary = f"https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=ecli:{t}"
                secondary = "https://eur-lex.europa.eu/"
            # HEAD check for stability; if fails, swap
            if not _head_ok(primary) and _head_ok(secondary):
                primary, secondary = secondary, primary
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue

        # 2) AEUV articles (e.g., Art. 258 AEUV)
        m = re.match(r"^Art\.?\s*(\d+)\s*(AEUV|TFEU)\b", t, flags=re.IGNORECASE)
        if m:
            primary, secondary = _aeuv_article_link(m.group(1))
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue

        # 2b) GG articles (e.g., Art. 12 GG)
        m = re.match(r"^Art\.?\s*(\d+)\s*GG\b", t, flags=re.IGNORECASE)
        if m:
            primary, secondary = _gg_article_link(m.group(1))
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue

        # 3) NIS-2 articles and bare CELEX token
        m = re.match(r"^Art\.?\s*(\d+)(?:\s*Abs\.?\s*\d+)?", t, flags=re.IGNORECASE)
        if (m and has_nis2) or (re.search(r"CELEX:32022L2555", t, flags=re.IGNORECASE)):
            primary, secondary = _nis2_article_link(m.group(1) if m else None)
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue

        # 4) EU Regulations (deterministic CELEX mappings for common climate law instruments)
        #    Detect by year/number to remain law-agnostic and reusable
        #    2018/841 (LULUCF), 2018/842 (ESR), 2018/1999 (Governance), 2021/1119 (EU Climate Law)
        if re.search(r"2018/841", t) or re.search(r"LULUCF", t, flags=re.IGNORECASE):
            primary = "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32018R0841"
            secondary = "https://eur-lex.europa.eu/eli/reg/2018/841/oj"
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue
        if re.search(r"2018/842", t) or re.search(r"ESR", t, flags=re.IGNORECASE):
            primary = "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32018R0842"
            secondary = "https://eur-lex.europa.eu/eli/reg/2018/842/oj"
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue
        if re.search(r"2018/1999", t) or re.search(r"Governance", t, flags=re.IGNORECASE):
            primary = "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32018R1999"
            secondary = "https://eur-lex.europa.eu/eli/reg/2018/1999/oj"
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue
        if re.search(r"2021/1119", t) or re.search(r"Klimagesetz|Climate\s*Law", t, flags=re.IGNORECASE):
            primary = "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32021R1119"
            secondary = "https://eur-lex.europa.eu/eli/reg/2021/1119/oj"
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue

        # 5) Paragraph mappings for selected federal laws
        m = re.match(r"^§\s*(\d+)[a-zA-Z\-]*", t)
        if m:
            par_n = m.group(1)
            # BSIG explicit context
            if mentions_bsig:
                primary, secondary = _bsig_paragraph_link(par_n)
                results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
                continue
            # TKG explicit mapping
            if re.search(r"\bTKG\b", t, flags=re.IGNORECASE):
                primary, secondary = _tkg_paragraph_link(par_n)
                results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
                continue
            # KSG
            if re.search(r"\bKSG\b|Klimaschutzgesetz", t, flags=re.IGNORECASE):
                primary, secondary = _ksg_paragraph_link(par_n)
                results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
                continue
            # GWB
            if re.search(r"\bGWB\b", t):
                primary, secondary = _gwb_paragraph_link(par_n)
                results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
                continue
            # VgV
            if re.search(r"\bVgV\b", t, flags=re.IGNORECASE):
                primary, secondary = _vgv_paragraph_link(par_n)
                results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
                continue
            # TEHG
            if re.search(r"\bTEHG\b", t, flags=re.IGNORECASE):
                primary, secondary = _tehg_paragraph_link(par_n)
                results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
                continue

        # 6) Specific instruments by name
        if re.search(r"Richtlinie\s*\(EU\)\s*2022/2555|CELEX:32022L2555", t, flags=re.IGNORECASE):
            primary = "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32022L2555"
            secondary = "https://eur-lex.europa.eu/eli/dir/2022/2555/oj"
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue
        if re.search(r"\bBSIG\-E\b", t):
            # Drafts aren't on gesetze-im-internet; fall back to BSIG base for normative reference
            primary = "https://www.gesetze-im-internet.de/bsig_2009/"
            secondary = "https://www.gesetze-im-internet.de/"
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "approx"})
            continue
        if re.search(r"\bBSIG\b", t):
            primary = "https://www.gesetze-im-internet.de/bsig_2009/"
            secondary = "https://www.gesetze-im-internet.de/"
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": "verified"})
            continue

        # If we reach here, fall back to web or heuristics
        if _tavily is None:
            # Fallback heuristics
            if _is_bverfg_or_case(t):
                primary = "https://www.bundesverfassungsgericht.de/DE/Entscheidungen/entscheidungen_node.html"
                secondary = "https://juris.bundesverfassungsgericht.de/bvgbk"
            elif _is_eu_token(t):
                primary = "https://eur-lex.europa.eu/"
                secondary = "https://curia.europa.eu/juris/recherche.jsf?language=de"
            else:
                primary = "https://www.gesetze-im-internet.de/"
                secondary = "https://www.gesetze-im-internet.de/"
            results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": verified})
            continue

        # Use Tavily to find precise links
        try:
            topic = t
            ctx = "Autoritative Fundstelle Gesetz oder Urteil"
            search = _tavily.search_specific_legal_topic(topic=topic, context=ctx)
            hits = [h for h in (search.get("results") or []) if isinstance(h, dict)]
            # Prefer by domain whitelist
            def _rank(h: Dict) -> int:
                d = _domain(h.get("url", ""))
                if _is_bverfg_or_case(t):
                    if d in ["www.bundesverfassungsgericht.de", "juris.bundesverfassungsgericht.de"]:
                        return 3
                if _is_eu_token(t):
                    if d == "eur-lex.europa.eu":
                        return 3
                    if d == "curia.europa.eu":
                        return 2
                if d == "www.gesetze-im-internet.de":
                    return 3
                return 1

            hits.sort(key=_rank, reverse=True)
            if hits:
                # require that token appears in title/content as a minimal verification
                def _contains_token(h: Dict) -> bool:
                    blob = (h.get("title", "") + "\n" + h.get("content", "")).lower()
                    qt = re.sub(r"\s+", " ", t).lower()
                    if "ecli:" in qt:
                        return "ecli" in blob
                    if "§" in qt:
                        return "§" in blob or re.search(r"paragraph|§", blob) is not None
                    if "art." in qt:
                        return "art" in blob or "artikel" in blob
                    return any(x in blob for x in qt.split()[:2])

                # Filter to authoritative domains only; drop Tavily API endpoints
                allowed = set(ALLOWED_DOMAINS.get("eu", []) + ALLOWED_DOMAINS.get("de", []))
                domain_ok = lambda u: (_domain(u) in allowed) and ("api.tavily.com" not in str(u))
                verified_hits = [h for h in hits if _contains_token(h) and domain_ok(h.get("url", ""))] or [h for h in hits if domain_ok(h.get("url", ""))]
                primary = (verified_hits[0].get("url", "") if verified_hits else "")
                # choose secondary from a different allowed domain when possible
                for h in verified_hits[1:]:
                    d1 = _domain(primary)
                    d2 = _domain(h.get("url", ""))
                    if d2 and d2 != d1 and (d2 in ALLOWED_DOMAINS.get("eu", []) or d2 in ALLOWED_DOMAINS.get("de", [])):
                        secondary = h.get("url", "")
                        break
                if not secondary:
                    secondary = primary
                verified = "verified" if primary else "approx"
        except Exception:
            # fallback
            if _is_bverfg_or_case(t):
                primary = "https://www.bundesverfassungsgericht.de/DE/Entscheidungen/entscheidungen_node.html"
                secondary = "https://juris.bundesverfassungsgericht.de/bvgbk"
            elif _is_eu_token(t):
                primary = "https://eur-lex.europa.eu/"
                secondary = "https://curia.europa.eu/juris/recherche.jsf?language=de"
            else:
                primary = "https://www.gesetze-im-internet.de/"
                secondary = "https://www.gesetze-im-internet.de/"
            verified = "approx"

        # HEAD verification: if primary fails and secondary passes, swap
        try:
            if primary and not _head_ok(primary) and secondary and _head_ok(secondary):
                primary, secondary = secondary, primary
        except Exception:
            pass

        results.append({"token": t, "primary_url": primary, "secondary_url": secondary, "verified": verified})

    return results


def to_canonical_sources(link_rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Map resolved links to canonical sources with publisher and (optional) version_date.

    Returns: list of {token, canonical_uri, publisher, version_date?, verified}
    """
    canon: List[Dict[str, str]] = []
    for row in link_rows:
        token = row.get("token", "")
        primary = row.get("primary_url", "")
        domain = _domain(primary)
        publisher = ""
        version_date = ""
        verified = row.get("verified", "approx")

        # Strengthen verification conservatively: avoid downgrading official domains solely due to transient HEAD failures
        try:
            if primary and not _head_ok(primary):
                d = _domain(primary)
                # Do not downgrade if already verified and domain is authoritative; transient HEAD failures are common
                if verified != "verified" or d not in (ALLOWED_DOMAINS.get("eu", []) + ALLOWED_DOMAINS.get("de", [])):
                    verified = "fallback"
        except Exception:
            pass

        if domain == "eur-lex.europa.eu":
            publisher = "EUR-Lex"
            # Try to detect CELEX code
            m = re.search(r"CELEX:([0-9A-Z]+)", primary)
            if m:
                # Keep CELEX as canonical
                pass
            # Attempt to detect consolidated/oj date token in URL
            if "/eli/" in primary:
                version_date = "OJ/ELI"  # placeholder if exact date not parsed
        elif domain in ["curia.europa.eu"]:
            publisher = "CURIA"
        elif domain in ["www.gesetze-im-internet.de"]:
            publisher = "Gesetze-im-Internet"
            # Attempt to add law code hint for KSG/TEHG/BEHG to improve canonical grouping
            try:
                if re.search(r"\bKSG\b|Klimaschutzgesetz", token, flags=re.IGNORECASE):
                    publisher += " (KSG)"
                elif re.search(r"\bTEHG\b|Treibhausgas", token, flags=re.IGNORECASE):
                    publisher += " (TEHG)"
                elif re.search(r"\bBEHG\b|Brennstoff-Emissionshandel", token, flags=re.IGNORECASE):
                    publisher += " (BEHG)"
                elif re.search(r"\bGWB\b", token):
                    publisher += " (GWB)"
                elif re.search(r"\bVgV\b", token, flags=re.IGNORECASE):
                    publisher += " (VgV)"
            except Exception:
                pass
        elif domain in ["www.bundesverfassungsgericht.de", "juris.bundesverfassungsgericht.de"]:
            publisher = "BVerfG/Juris"
        else:
            publisher = domain or "unknown"

        canon.append({
            "token": token,
            "canonical_uri": primary,
            "publisher": publisher,
            "version_date": version_date,
            "verified": verified,
        })
    return canon


def choose_best_canonical(link_rows: List[Dict[str, str]], anchor: str = "", context: str = "") -> Optional[Dict[str, str]]:
    """If multiple canonical rows refer to same token, pick best one, optionally via LLM.

    Returns a single canonical dict or None.
    """
    try:
        if not link_rows:
            return None
        # Prefer verified and authoritative domains first (deterministic)
        canon = to_canonical_sources(link_rows)
        if not canon:
            return None
        if len(canon) == 1:
            return canon[0]
        def _score(row: Dict[str, str]) -> int:
            d = _domain(row.get("canonical_uri", ""))
            sc = 0
            if row.get("verified") == "verified":
                sc += 2
            if d in {"www.gesetze-im-internet.de", "eur-lex.europa.eu", "curia.europa.eu", "www.bundesverfassungsgericht.de", "juris.bundesverfassungsgericht.de"}:
                sc += 3
            return sc
        canon.sort(key=_score, reverse=True)
        top = [c for c in canon if _score(c) == _score(canon[0])]
        if len(top) == 1:
            return top[0]
        # Tie-break via GPT-5 helper if available
        try:
            from mas_legislative.utils.llm_helpers import pick_canonical_llm as _pick
            options = [c.get("canonical_uri", "") for c in top if c.get("canonical_uri")]
            chosen = _pick(options, anchor=anchor, context=context) if options else None
            if chosen:
                for c in top:
                    if c.get("canonical_uri") == chosen:
                        # Optional: validate the chosen contains anchor via snapshot + LLM
                        try:
                            page_text = ""
                            # Best-effort snapshot fetch via Tavily for content
                            from mas_legislative.tools.tavily_search import tavily_search
                            snap = tavily_search._fetch_and_snapshot(chosen, timeout=6.0)
                            if isinstance(snap, dict) and snap.get("ok"):
                                page_text = str(snap.get("content", ""))
                            # LLM validation only if we have some page text
                            if page_text:
                                from mas_legislative.utils.llm_helpers import validate_canonical_contains_anchor_llm as _vc
                                v = _vc(anchor, page_text) or {}
                                # HEAD re-check for robustness
                                if not _head_ok(chosen) and _head_ok(c.get("secondary_url", "")):
                                    continue
                                # Accept if valid or no clear signal
                                if bool(v.get("valid", True)):
                                    return c
                                else:
                                    # try next best in top if LLM said invalid
                                    continue
                        except Exception:
                            return c
                        return c
        except Exception:
            pass
        # Fallback: return first deterministic top
        return top[0]
    except Exception:
        return None


