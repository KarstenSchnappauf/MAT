import re
import os
from typing import Dict, Any, List, Tuple

# Lightweight, rule-based query planner for legal retrieval
# - Intent routing (anchor, doctrine, scope, citation-repair, vertical/horizontal conflict)
# - EuroVoc-like expansion (placeholder synonyms)
# - Recital/Annex hops for EU norms
# - Ontology heuristics (definition/exception, i.V.m., lex specialis/posterior cues)
# - Payload filters (CELEX/ECLI/abbreviation)


INTENTS = ("anchor", "doctrine", "scope", "citation_repair", "vertical_conflict", "horizontal_conflict")

EUROVOC_SYNONYMS = {
    # Kompetenz/Kompetenzordnung
    "kompetenz": ["zuständigkeit", "competence", "kompetenzverteilung", "zuständigkeitsordnung", "kompetenzkatalog", "kompetenzabgrenzung"],
    # Umwelt/Klima
    "umwelt": ["environment", "schutz der umwelt", "umweltrecht", "naturschutz", "umweltschutz", "umweltpolitik"],
    "klimaschutz": ["climate", "climate protection", "klimapolitik", "treibhausgasreduktion", "klimaanpassung", "klimaneutralität"],
    "klima": ["emissionshandel", "ets", "treibhausgasemissionen", "co2-bepreisung", "anpassung an den klimawandel", "klimaziele"],
    "umwelthaftung": ["environmental liability", "verschmutzer zahlt", "haftung für umweltschäden", "schutzgebiete", "umweltaufsicht", "umweltverträglichkeit"],
    "kreislaufwirtschaft": ["circular economy", "abfallwirtschaft", "recycling", "wiederverwendung", "vermeidung von abfällen", "ressourceneffizienz"],
    "chemikalien": ["chemicals", "reach", "gefährliche stoffe", "sicherheitsdatenblatt", "biozide", "stoffbeschränkungen"],
    # Datenschutz/Digitales
    "datenschutz": ["privacy", "schutz personenbezogener daten", "gdpr", "dsgvo", "data protection", "datensicherheit"],
    "datenwirtschaft": ["data economy", "data governance", "data sharing", "dga", "datenzugang", "datenaltruismus"],
    "datengovernance": ["data governance", "datenzugang", "datenräume", "datenverwaltung", "datenteilung", "datenintermediäre"],
    "digitaldienste": ["digital services", "dsa", "plattformaufsicht", "online-plattformen", "inhaltsmoderation", "sicherheitsanforderungen"],
    "digitale märkte": ["digital markets", "dma", "gatekeeper", "plattformregulierung", "plattformmacht", "marktverhalten"],
    "plattform": ["online-plattform", "intermediär", "hosting-dienst", "diensteanbieter", "gatekeeper", "marktplatz"],
    # Cybersicherheit/NIS2/KRITIS
    "cybersicherheit": ["it-sicherheit", "cybersecurity", "netz- und informationssicherheit", "nis2", "computersicherheit", "resilienz"],
    "kritische infrastrukturen": ["kritis", "essential services", "critical infrastructure", "netzbetreiber", "systemrelevante dienste", "dienste von öffentlichem interesse"],
    # Binnenmarkt/Verbraucher
    "binnenmarkt": ["internal market", "freier warenverkehr", "dienstleistungsfreiheit", "niederlassungsfreiheit", "freizügigkeit", "wettbewerbsfähigkeit"],
    "verbraucherschutz": ["consumer protection", "verbraucherrechte", "verbraucherpolitik", "verbraucherinformationsrecht", "unlautere geschäftspraktiken", "produktsicherheit"],
    # Wettbewerb/Beihilfen/Öffentliche Aufträge
    "wettbewerb": ["antitrust", "kartellrecht", "marktbeherrschung", "fusionskontrolle", "beihilfenkontrolle", "wettbewerbspolitik"],
    "staatliche beihilfen": ["state aid", "beihilfe", "subvention", "beihilfenrecht", "förderung", "de-minimis"],
    "öffentliche auftragsvergabe": ["vergabe", "public procurement", "ausschreibung", "vergaberecht", "öffentliche beschaffung", "vergabeordnung"],
    # Sektoren: Energie/Telekom/Verkehr/Gesundheit/Lebensmittel/Finanzen
    "energie": ["energy", "elektrizitätsmarkt", "gasmarkt", "energieeffizienz", "erneuerbare energien", "energiebinnenmarkt"],
    "telekommunikation": ["elektronische kommunikation", "telecom", "telekommunikationsdienste", "netzneutralität", "roaming", "telekommunikationsmarkt"],
    "verkehr": ["transport", "luftverkehr", "schienenverkehr", "seeverkehr", "straßenverkehr", "verkehrspolitik"],
    "gesundheit": ["public health", "gesundheitsschutz", "gesundheitspolitik", "medizinprodukte", "pharmazeutika", "arzneimittelrecht"],
    "lebensmittel": ["food law", "lebensmittelsicherheit", "kennzeichnung", "rückverfolgbarkeit", "hygienerecht", "verbraucherinformation"],
    "finanzmarkt": ["financial markets", "bankaufsicht", "versicherung", "mifid", "psd2", "zahlungsdienste"],
    "geldwäsche": ["anti money laundering", "aml", "terrorismusfinanzierung", "kyc", "sorgfaltspflichten", "geldwäscheprävention"],
    # Grundrechte/Verfassung
    "grundrechte": ["fundamental rights", "charta der grundrechte", "grundfreiheiten", "menschenrechte", "rechtsstaatlichkeit", "verhältnismäßigkeit"],
    # KI/High-tech
    "kuenstliche intelligenz": ["künstliche intelligenz", "ai", "ai act", "automatisierte entscheidungssysteme", "algorithmische systeme", "risikoklassifizierung"],
    "ki": ["künstliche intelligenz", "ai", "vertrauenswürdige ki", "konformitätsbewertung", "risikomanagement", "grundsatzanforderungen"],
}

DOCTRINE_SEEDS = [
    "Anwendungsvorrang des Unionsrechts",
    "praktische Konkordanz",
    "Art. 80 GG",
]


def classify_intent(prompt: str) -> str:
    p = prompt.lower()
    if re.search(r"(§|art\.)\s*\d+", p):
        return "anchor"
    if any(k in p for k in ["zuständigkeit", "kompetenz", "art. 80 gg", "ermächtigung"]):
        return "doctrine"
    if any(k in p for k in ["adressat", "gilt für", "zeitlich", "übergang"]):
        return "scope"
    if any(k in p for k in ["ecli", "celex", "zitier", "pinpoint", "randnummer"]):
        return "citation_repair"
    if any(k in p for k in ["eu-", "union", "verordnung", "richtlinie", "aeuv", "tfeu", "celex:"]):
        return "vertical_conflict"
    return "horizontal_conflict"


def eurovoc_expand(term: str, max_terms: int = 6) -> List[str]:
    out: List[str] = []
    for k, syns in EUROVOC_SYNONYMS.items():
        if k in term.lower():
            out.extend(syns)
    return out[:max_terms]


def build_payload_filter(query: str) -> Dict[str, Any]:
    # Qdrant filter DSL (rest.Filter) will be constructed by callers; here we return a spec
    spec: Dict[str, Any] = {"must": []}
    # Prefer PDF-derived law hint when available
    try:
        from os import getenv as _env
        import os as _os
        pdf = _env("CURRENT_PDF_PATH", "") or ""
        if pdf:
            base = _os.path.basename(pdf).lower()
            if "ksg" in base:
                spec["must"].append({"key": "parent_law.law_abbreviation", "match": {"value": "KSG"}})
    except Exception:
        pass
    # Fallback to inline token only if not generic
    m = re.search(r"\b([A-ZÄÖÜ]{2,6})\b", query)
    if m:
        tok = m.group(1)
        if tok not in {"EU", "VO", "RL", "AEUV", "TFEU"}:
            spec["must"].append({"key": "parent_law.law_abbreviation", "match": {"value": tok}})
    mc = re.search(r"CELEX:([0-9A-Z]+)", query, flags=re.IGNORECASE)
    if mc:
        # CELEX filter applies only to eu_law collection; caller will scope it
        spec["must"].append({"key": "parent_law.oj_reference", "match": {"value": mc.group(1)}})
    return spec if spec["must"] else {}


def add_recital_annex_hops(query: str) -> List[str]:
    hops: List[str] = []
    if re.search(r"\b(VO|RL)\s*\(EU\)|CELEX:\d+", query, flags=re.IGNORECASE):
        base = query
        hops.append(base + " Erwägungsgründe")
        hops.append(base + " Annex")
    return hops


def apply_ontology_heuristics(query: str) -> List[str]:
    variants: List[str] = []
    if any(k in query.lower() for k in ["definition", "unbestimmt"]):
        variants.append(query + " Definition Legalbegriff")
    if any(k in query.lower() for k in ["ausnahme", "abweichend", "soweit nicht"]):
        variants.append(query + " Ausnahmevorschrift i.V.m.")
    if any(k in query.lower() for k in ["lex specialis", "lex posterior", "kollidiert"]):
        variants.append(query + " lex specialis lex posterior")
    return variants


def plan_queries(prompt: str, *, enable_eurovoc: bool = True, enable_recitals: bool = True, enable_ontology: bool = True) -> Dict[str, Any]:
    intent = classify_intent(prompt)
    base = [prompt]
    # EuroVoc
    if enable_eurovoc:
        for t in eurovoc_expand(prompt):
            base.append(f"{prompt} {t}")
    # Recital/Annex hops
    if enable_recitals:
        base.extend(add_recital_annex_hops(prompt))
    # Ontology heuristics
    if enable_ontology:
        base.extend(apply_ontology_heuristics(prompt))
    # Dedup, crop
    seen = set(); out: List[str] = []
    for q in base:
        if q and q.lower() not in seen:
            seen.add(q.lower()); out.append(q)
    filt = build_payload_filter(prompt)
    # Intelligent collection hinting: detect EU tokens vs. German § tokens
    def _eu_like(s: str) -> bool:
        t = s.lower()
        return ("celex:" in t) or (" rl " in t) or ("richtlinie (eu)" in t) or ("verordnung (eu)" in t) or ("aeuv" in t) or ("tfeu" in t) or bool(re.search(r"\bvo\b|\brl\b", t))
    def _de_like(s: str) -> bool:
        return ("§" in s) or bool(re.search(r"\bgg\b|\bbgb\b|\bbsig\b|\bksg\b|\bgwb\b", s.lower()))
    eu_hint = _eu_like(prompt)
    de_hint = _de_like(prompt)
    collections: List[str] = []
    if eu_hint and not de_hint:
        collections = ["eu_law"]
    elif de_hint and not eu_hint:
        collections = ["bundesgesetze"]
    else:
        collections = ["bundesgesetze", "eu_law"]
    return {"intent": intent, "queries": out[:8], "payload_filter": filt, "collections_hint": collections}


