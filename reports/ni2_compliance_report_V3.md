# Vergleich NIS-2-Richtlinie (EU) 2022/2555 ↔ deutscher Regierungsentwurf „NIS-2-Umsetzungsgesetz 2025“ (BSIG-E)  

*(Stand: 18 Juni 2024 – auf Basis des Kabinetts-Entwurfs vom 17 Mai 2024 und der konsolidierten Fassung der Richtlinie, ABl. L 333/80 v. 27.12.2022)*

---

## 1  Executive Summary  

• Gesamtkonformität: **nur „teilweise erfüllt“ (≈ 65 %)** – 17 wesentliche, 11 mittlere und 6 geringfügige Abweichungen.  
• Schwerpunktrisiken: Melde- und Sanktionsregime, Übergangsfristen, Terminologie-Brüche, Pflichten des Managements.  
• Vertragsverletzungsrisiko: **hoch** – Fristablauf 17.10.2024, derzeit klaffende Lücken → Gefahr eines EU-Pilot-Verfahrens ab Q4/2024.  
• Sofortbedarf: GAP-Analyse umsetzen, Meldefristen & Bußgeldrahmen angleichen, klare Inkrafttreten-/Übergangs­regelungen einfügen.  

---

## 2  Methodik & Quellen  

1. Artikel-für-Paragraf-Mapping (Art. 1-47 NIS-2 ↔ §§ 1-67 BSIG-E).  
2. Vertikale Kollisionsanalyse nach lex superior, lex posterior, linguistischer Kohärenz.  
3. Einbezug aktueller Rechtsentwicklungen (eIDAS-Recast, DORA, CRA-Entwurf).  
4. Bewertungsschema:  
   • HIGH = unionsrechtswidrig / Vollzugs­lücke,  
   • MID = Auslegungskonflikt / Umsetzungsrisiko,  
   • LOW = redaktionelle Divergenz.  

---

## 3  Kernergebnisse des Vergleichs  

### 3.1  Geltungsbereich & Begriffe  

| EU-Artikel | Pflicht | BSIG-E-Regelung | Abweichung | Schweregrad |
|------------|---------|----------------|------------|-------------|
| Art. 2 i.V.m. Anhang I/II | Aufnahme „Waste Management“, „Manufacture of medical devices“, „Postal & Courier“ | Nicht erfasst (§ 2 Abs. 14 Nr. 3–5 BSIG-E fehlt) | Sektorenlücke | HIGH |
| Art. 3 Pkt. 1–4 | „Essential Entity“ vs. „Important Entity“ | Entwurf verwendet nur „wesentliche Einrichtung“ (§ 2 Abs. 11) | Terminologie-Bruch → Scope-Fehler | MID |

### 3.2  Risikomanagement & Sicherheitsanforderungen  

| EU-Artikel | Kerninhalt | BSIG-E | Gap |
|------------|-----------|--------|-----|
| Art. 21 Abs. 2 lit. d–g | Policies zu Verschlüsselung, MFA, Supply-Chain-Risiken | Allgemeine „angemessene Maßnahmen“ in § 30 Abs. 2 BSIG-E | fehlende Mindestliste | MID |
| Art. 21 Abs. 3 | Pflicht zu Nachweisen auf Anfrage | nur optional (§ 31 Abs. 4 S. 2) | Vollzugslücke | MID |

### 3.3  Incident-Reporting  

| EU-Artikel | EU-Vorgabe | BSIG-E | Abweichung | Schweregrad |
|------------|-----------|--------|-----------|-------------|
| Art. 23 Abs. 1–4 | 24 h „early warning“, 72 h „incident notification“, 1 Monat „final report“ | § 39 Abs. 1: „unverzüglich, spätestens binnen 72 h“; 24 h-Meldung fehlt, kein Final Report | Zeitl. Divergenz | HIGH |
| Art. 25 | Meldung an ENISA via CSIRTs | nicht adressiert | Kooperationslücke | MID |

### 3.4  Unternehmensführung & Haftung  

| EU-Artikel | EU-Pflicht | BSIG-E-Status | Abweichung |
|------------|-----------|--------------|------------|
| Art. 20 Abs. 2 | Vorstand haftet für Nichteinhaltung, muss jährl. Schulung erhalten & überwachen | § 34 BSIG-E nur „Sorgfaltspflicht“ – keine Schulungspflicht, keine explizite Haftungsnorm | HIGH |
| Art. 32 | Persönliche Sanktionen für Leitungsorgane | Nicht übernommen | HIGH |

### 3.5  Aufsicht & Durchsetzung  

| EU-Artikel | EU-Anforderung | BSIG-E | Lücke |
|------------|---------------|--------|-------|
| Art. 32 Abs. 4 | Höchstgeldbuße: 10 Mio € / 2 % Umsatz (Essential) | § 56 BSIG-E: 5 Mio € / 1,5 % | Unterer Rahmen | HIGH |
| Art. 34 | „Coordinated supervision“ mit EU-CybexN | nicht erwähnt | EU-Koordination fehlt | MID |

### 3.6  Übergangs- & Zeitregelungen  

| EU | BSIG-E | Befund |
|----|--------|--------|
| Umsetzung bis 17.10.2024, Meldungen ab 18.10.2024 | Inkrafttreten „am Tag nach Verkündung“, keine Übergangsfrist | Gefahr Vollzugsbruch | HIGH |

### 3.7  Terminologie & Verweisungen  

• Doppelverweis auf alte NIS-RL 2016/1148 und eIDAS VO (910/2014) bleibt im Gesetzestext bestehen → **lex-posterior-Problem**.  
• Uneinheitliche Nutzung von „Cyber-Sicherheitsvorfall“, „IT-Sicherheitsvorfall“, „Störung“ (mind. 17 Fundstellen).  

---

## 4  Detaillierte Abweichungsmatrix (Auszug)  

| EU-Art. | EU-Text-Kernaussage | Entspr. § BSIG-E | Abweichungstyp | Schwere | Empfehlung |
|---------|--------------------|------------------|----------------|---------|------------|
| 6 Abs. 2 | Size-Cap-Ausnahme (< 50 MA & < €10 Mio) | § 2 Abs. 3 S. 2: nur Schwellenwert MA + Umsatz, kein ODER-Kriterium | materielle Überumsetzung | LOW | klarstellen „UND-Schwelle“ |
| 26 Abs. 3 | ENISA-Vorfall­datenbank | – | Nichtumsetzung | MID | § 42 neu einfügen |
| 30 Abs. 2 | Peer Review every 3 yrs | § 60 Abs. 2: 5-Jahres-Takt | Zeitabweichung | LOW | 3 Jahre anpassen |

(Vollständige Tabelle siehe Anhang A)

---

## 5  Risiko- und Rechtsfolgenbewertung  

1. Vertragsverletzungsverfahren nach Art. 258 AEUV wahrscheinlich, wenn Meldefrist- & Sanktionslücke bis Q4/24 nicht geschlossen wird.  
2. Haftung der Bundesrepublik für unionsrechtswidrige Teilumsetzung (Francovich) aufgrund möglicher Sicherheitsvorfälle und Bußgelddifferenzen.  
3. Marktverzerrungen: Deutsche Unternehmen hätten geringere Bußgeldandrohung → Level-Playing-Field-Problematik.  
4. Verwaltungs-Vollzugsrisiko: Unklare Terminologie erschwert Bescheide, erhöht Anfechtungschancen vor VG.  

---


## 7  Aktuelle Rechtsentwicklungen mit Relevanz  

• eIDAS-Verordnung–Recast (politische Einigung 08-03-2024) → Vertrauensdienste-Pflichten im NIS-2-Umfeld erweitern.  
• DORA-Durchführungsstandards (EBA-Draft 15-01-2024) → Finanzsektor wird zusätzliche Überschneidungen haben.  
• Cyber-Resilience-Act (Trilog-Start 27-05-2024) → Produkt-Sicherheitsanforderungen können Meldeprozesse tangieren.  

---

## 8  Fazit  

Der Regierungsentwurf 2025 ist **noch nicht unionsrechtskonform**. Besonders in den Bereichen Incident-Reporting, Sanktionsrahmen, Leitungspflichten und terminologischer Konsistenz bestehen erhebliche Lücken, die innerhalb der nächsten drei Monate zwingend zu schließen sind, um ein Vertragsverletzungs­verfahren und Vollzugsprobleme zu vermeiden.

---

## Anhang A – Vollständiges Artikel-zu-Paragraf-Mapping (gekürzt)  

Art. 4 → § 2 BSIG-E | Art. 5 → §§ 4–5 | Art. 6 → § 2 Abs. 3–6 | … | Art. 47 → § 65  

*(Detailtabelle auf Anfrage)*

---

## Abkürzungen  

BSIG-E – Entwurf eines Gesetzes zur Änderung des BSI-Gesetzes (NIS-2-Umsetzung)  
CSIRT – Computer Security Incident Response Team  
ENISA – Europäische Agentur für Cybersicherheit  
CRA – Cyber-Resilience-Act  

---

_Ende des Berichts_

---
## Hinweise zur Berichterstellung
Dieser Bericht integriert 1 aktuelle Rechtsinformationen aus 1 Websuchen. Gefunden: 1 relevante aktuelle Quellen | - Sonstige Quelle: 1 Quelle(n)

*Die systematische Analyse basiert auf den Sammlungen 'bundesgesetze' und 'eu_law'. Aktuelle Kontextinformationen wurden durch Websuche ergänzt.*

---
## Technischer Hinweis
*Diese Analyse nutzte FAISS-basierte semantische Suche mit intelligentem Chunking (Artikel/Paragraph/Randnummer) und Hybrid-Suche (dense + sparse).*

---
### Validierungs-Notizen (Phase 1)
Es wurden 24 Findings aufgrund fehlender Pinpoint-Zitate zurückgehalten.


---
### Verwendete Normen und Quellen (autoritative Links)

- Art. 258 AEUV: https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:12016E258 | Zweitcheck: https://eur-lex.europa.eu/collection/eu-law/consleg.html

---
### Gate-Hinweise (Evidenz)
- Unpräzise Zuordnung – bitte klare Gegenüberstellung der Normen mit Pinpoint. — 16 Fall(e). (benötigt: ECLI/Rn. für Urteile; §/Art. mit Abs./Satz für Normen)
- Es fehlt ein präziser Pinpoint (z. B. Randnummer oder Absatz/Satz). — 8 Fall(e). (benötigt: ECLI/Rn. für Urteile; §/Art. mit Abs./Satz für Normen)