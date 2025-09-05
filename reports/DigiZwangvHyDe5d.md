# Bericht: Kollisions- und Lückenanalyse zum „Entwurf eines Gesetzes zur weiteren Digitalisierung der Zwangsvollstreckung“ (RefE)

Version: 1.0 (arbeitsstand)  
Bearbeitungsstand der Quellen: bis 2024-10 (aktueller Kontext eingearbeitet; s. Abschnitt „Aktuelle Rechtsentwicklungen“)  
Hinweis: Der RefE lag nicht im Wortlaut vor. Bitte stellen Sie den Entwurf oder Auszüge bereit bzw. erlauben Sie den Zugriff auf die angegebene PDF, damit wir die Befunde validieren und konkretisieren können.

## 1. Mandat, Umfang und Eingabelage

- Ziel: Systematische Analyse des RefE „Digitalisierung der Zwangsvollstreckung“ auf Rechtskollisionen und Regelungslücken mit deutschem Bundesrecht; Einbindung aktueller Rechtsentwicklungen; Ableitung priorisierter Nachbesserungspunkte.
- Eingangsdaten:
  - RefE-PDF: Pfad genannt, aber für uns nicht zugänglich: /Users/karsten/MAT_Testing/Gesetze/RefE_Digitalisierung_Zwangsvollstreckung.pdf
  - Collision Dashboard: keine konkreten Kollisionen identifiziert; erhebliche Daten- und Kontextlücken; Empfehlung zu Re-Scan und Governance.
  - Aktuelle Rechtsentwicklungen (Auszug, s. Abschnitt 7).
- Einschränkungen: Ohne RefE-Text sind Befunde teilweise hypothetisch und als Risiko-Hotspots zu verstehen. Validierung erforderlich.

## 2. Methodik und Prüfmaßstab

- Systematische Kollisionsmatrix entlang:
  - Unionsrecht vs. nationales Recht (Anwendungsvorrang; Costa/ENEL, Simmenthal)
  - Bundesrecht vs. Landesrecht (Art. 31 GG)
  - Verfassung/Grundrechte vs. Gesetz (praktische Konkordanz; BVerfG „Lüth“)
  - Kompetenzordnung Bund/Länder (Art. 70–74 GG; Art. 84 GG; Art. 104a GG)
  - Intertemporales Recht (lex posterior; Übergangsrecht)
  - IPR/Verfahrensrecht EU-weit (Brüssel Ia, EAPO, e-CODEX, ZustellungsVO)
  - Lex specialis vs. lex generalis (z. B. DSGVO-Spezialregime)
- Prüfgegenstand (antizipiert, typischer Inhalt solcher Entwürfe):
  - Elektronischer Rechtsverkehr in der Vollstreckung (Gerichte/Gerichtsvollzieher)
  - Digitale Register/Portale (Schuldner-, Vermögens- oder Pfändungsregister; Schnittstellen)
  - Erweiterte digitale Auskunftsrechte (Banken, Sozialleistungsträger, Register)
  - Automatisierte ePfändung/PfÜB-Workflows
  - Identitäts- und Signaturanforderungen (eID/eIDAS), Protokollierung, IT-Sicherheit
  - Datenzugriffe/Weitergaben an Dritte, Transparenz- und Rechtsschutz

## 3. Executive Summary

- Gesamtbewertung: Mittel. Keine konkreten Normenkollisionen belegbar mangels Entwurfszugang. Jedoch klare Risiko-Hotspots:
  1) Grundrechtseingriffe und DSGVO-Compliance bei massenhaften Datenabrufen, Registerverknüpfungen, Automatisierung in der Pfändung.  
  2) Kompetenz- und Organisationsgrenzen gegenüber den Ländern (Justizorganisation, IT-Infrastruktur, Finanzierung).  
  3) Systematik der ZPO (§§ 802a ff., 829 ff., 882b ff.) und Pfändungsschutz (§§ 850 ff., P‑Konto) bei digitaler Beschleunigung/Automatisierung.
  4) EU-rechtliche Einbettung (DSGVO, eIDAS 2.0, e‑CODEX, EAPO, Brüssel Ia, ZustellungsVO).
- Handlungspriorität: RefE-Text beibringen und entlang der Hotspots verproben; Datenschutz-Folgenabschätzung (DPIA), präzise Ermächtigungsgrundlagen (Art. 6 Abs. 1 lit. c/e, Art. 6 Abs. 3, Art. 23 DSGVO), klare Zuständigkeits- und Finanzierungsregeln, Schutzmechanismen beim Pfändungsschutz, Übergangsvorschriften.
- Strategische Empfehlung: Governance- und Monitoring-Framework für die digitale Vollstreckung (Protokollierung, Audit-Trails, IT‑Sicherheit, KPIs, Fehler-/Fehlalarmquote, Rechtsmittel- und Korrekturpfade).

## 4. Detaillierte Kollisionsanalyse (Hotspots)

Hinweis: Nachfolgende Befunde sind als potentielle Kollisionen/Lücken formuliert, die typischerweise bei Digitalisierungsentwürfen der Vollstreckung auftreten. Sie sind am konkreten RefE zu validieren.

### 4.1 Verfassung/Grundrechte vs. einfaches Recht

- Potentielle Kollision: Umfangreiche digitale Auskunftsrechte und Registerverknüpfungen können in das Recht auf informationelle Selbstbestimmung (Art. 2 Abs. 1 i.V.m. Art. 1 Abs. 1 GG) eingreifen.  
  - Prüfmaßstab: Erforderlichkeit, Geeignetheit, Verhältnismäßigkeit; hinreichend bestimmte gesetzliche Grundlage; Zweckbindung; Datenminimierung; klare Lösch-/Sperrfristen; Benachrichtigungs- und Rechtsschutzregime.
  - Risiko: Hoch, wenn „Generalklausel“-artige Zugriffe oder automatische Massenvorgänge ohne abgestufte Eingriffsschwellen vorgesehen werden.
  - Abhilfe: Präzise Tatbestandsvoraussetzungen, gestufte Zugriffskonzepte (z. B. richterliche Anordnung bei tieferen Eingriffen), Logging, unabhängige Kontrollen, effektiver Rechtsschutz und ex-post-Benachrichtigung mit Ausnahmen nach Art. 23 DSGVO begründet.

- Potentielle Kollision: Digitale Automatisierung der Pfändung kann unzulässig in Pfändungsschutzregime eingreifen (Art. 1 Abs. 1 GG i.V.m. Sozialstaatsprinzip; Schutzbereiche durch §§ 850 ff. ZPO, § 54 SGB I u. a.).  
  - Risiko: Mittel bis hoch, wenn Algorithmen nicht zuverlässig Sozialleistungen, Unpfändbarkeiten und Freibeträge berücksichtigen.  
  - Abhilfe: Verbindliche Prüf- und Fehlervermeidungslogik, Test- und Zertifizierungspflichten, human-in-the-loop bei Grenzfällen, schnelle Korrektur- und Erstattungsmechanismen.

### 4.2 DSGVO/BDSG-Compliance

- Potentielle Kollision: Unklare Rechtsgrundlagen für Datenverarbeitung.  
  - Erforderlich: Art. 6 Abs. 1 lit. c/e i.V.m. Abs. 3 DSGVO mit hinreichend spezifischer nationaler Norm; für Beschränkungen Betroffenenrechte: Art. 23 DSGVO mit spezifischen Regelungen (Zwecke, Datenkategorien, Umfang, Garantien, Speicherfristen, Risiken, Rechte).  
  - Risiko: Hoch, falls der RefE nur generische Befugnisse regelt oder keine hinreichend determinierten Speicher-/Löschfristen sowie Protokollierungspflichten enthält.

- Besondere Kategorien/Art. 10 DSGVO: Verarbeitung von Gesundheitsdaten, Gewerkschaftszugehörigkeit, strafrechtlichen Verurteilungen/Ordnungswidrigkeiten bei Vollstreckung.  
  - Abhilfe: Enge Zweckbindung, gesetzliche Schranken, technische und organisatorische Maßnahmen, differenzierte Rollen (Gerichte/Gerichtsvollzieher vs. Dritte).

### 4.3 Bundesrecht vs. Landesrecht (Organisation/Finanzierung)

- Potentielle Kollision: Bund regelt digitale Infrastruktur/IT-Standards der Justizvollstreckung zu detailliert, obwohl die Länder die Organisation der Gerichte/Justizverwaltung verantworten.  
  - Normen: Art. 30, 70 ff., 83, 84 GG; Kostenverteilung Art. 104a GG; ZPO (Bund) legt Verfahren fest, nicht zwingend IT-Betrieb im Detail.  
  - Risiko: Mittel; steigt, wenn der RefE verpflichtende technische Plattformen/Architekturen vorschreibt, ohne bundesstaatliche Abstimmung (z. B. über Justiz‑IT‑Staatsverträge) oder ohne Bundesratszustimmung, wo erforderlich.
  - Abhilfe: Technikoffene Soll‑Standards, Verweisung auf abgestimmte Interoperabilitäts- und Sicherheitsprofile (z. B. durch Rechtsverordnung im Benehmen mit den Ländern), klare Finanzierungsregeln, Übergänge, Mitsprache der Länder (RACI-Governance).

### 4.4 ZPO-Systematik, Lex specialis/Generalis

- Potentielle Kollision: Doppel- oder Parallelregime zu bestehenden ZPO‑Vorschriften
  - §§ 802a ff. ZPO (Gerichtsvollzieher, Vermögensauskunft, Auskunftsersuchen), §§ 829 ff. ZPO (Pfändung), §§ 882b ff. ZPO (Schuldnerverzeichnis), § 850k ZPO (P‑Konto), ERVV/ERVR (Elektronischer Rechtsverkehr).  
  - Risiko: Mittel; bei Überschneidungen, unklaren Zuständigkeiten, divergierenden Fristen/Formerfordernissen (z. B. elektronische Signatur/Identifikation).  
  - Abhilfe: Klarer Vorrang- und Verweisungsmechanismus; Anpassung bestehender Normen statt Parallelnormen; konsistente Begriffsverwendung (z. B. „elektronisches Dokument“, „qualifizierte elektronische Signatur“).

### 4.5 EU-Rechtliche Einbettung

- DSGVO: s. 4.2. Anwendungsvorrang, unionsrechtskonforme Auslegung/Nichtanwendung nationaler Normen bei Konflikt.
- eIDAS 2.0 (VO (EU) 2024/…; „eIDAS‑Reform“): Anforderungen an qualifizierte Vertrauensdienste, Signaturen, Siegel; nationale eID‑Wallet‑Einbindung.  
  - Risiko: Niedrig bis mittel, wenn der RefE technische oder qualifikationsbezogene Anforderungen abweichend oder zu eng festlegt.  
  - Abhilfe: Dynamische Verweisung auf eIDAS‑Konformität und ETSI‑Standards.

- e‑CODEX‑VO (EU) 2023/2844: Interoperabler, sicherer grenzüberschreitender Justizverkehr.  
  - Risiko: Mittel bei grenzüberschreitenden Vollstreckungen, wenn nationale Systeme nicht anschlussfähig sind.  
  - Abhilfe: Interoperabilitätsanforderungen, Gateways, Schnittstellenbeschreibungen.

- Brüssel Ia (VO (EU) 1215/2012) und EAPO (VO (EU) 655/2014): Anerkennung/Vollstreckung und Kontenpfändung in der EU.  
  - Risiko: Mittel, wenn nationale ePfändungsmechanik die EAPO‑Schutzmechanismen oder Rangfragen unterläuft.  
  - Abhilfe: Klare Anknüpfung; Vorrangregeln; Konfliktlösung und Übergangsrecht.

- Zustellungs‑VO (EU) 2020/1784: Elektronische Zustellung über dezentrales IT‑System.  
  - Risiko: Niedrig bis mittel; Sicherstellen, dass nationale eZustellung kompatibel ist.

- DDG/DSA/TTDSG: Nur relevant, falls Pflichten ggü. Plattformen/Hostprovidern für Drittauskunft/Datenerhebung vorgesehen sind.  
  - Risiko: Niedrig; aber Konsistenz mit bestehenden Haftungs-/Auskunftsregimen prüfen.

### 4.6 Intertemporale und Übergangsvorschriften

- Potentielle Lücke/Kollision: Fehlende oder unzureichende Übergangsregeln für laufende Vollstreckungen, bereits erlassene PfÜB, bestehende Eintragungen im Schuldnerverzeichnis, Datenmigration aus Alt‑Systemen.  
  - Risiko: Mittel.  
  - Abhilfe: Stichtagsregelungen, Parallelbetrieb, Migrations- und Validierungspläne, rangwahrende Fortgeltung.

### 4.7 Verfahrens‑ und Rechtsschutzarchitektur

- Potentielle Lücke: Fehlende explizite Rechtsmittel gegen automatisierte Systemakte oder Drittauskunftsanordnungen; unklare Benachrichtigungsausnahmen.  
  - Abhilfe: Festlegung von Beschwerdewegen, Fristen, Zuständigkeiten, Benachrichtigungsmodalitäten; Dokumentations- und Begründungspflichten.

## 5. Lückenanalyse (regelungstechnisch/operativ)

- Rechtsgrundlagen-Detailierung:
  - Bestimmtheit des Zwecks, Datenkategorien, Adressatenkreis, Schwellen (z. B. erfolglose gütliche Einziehung/Grenzpfändbarkeit), Speicher- und Löschfristen, Protokollierung, Zugriffsbeschränkungen, Kontrollinstanz, DPIA-Pflicht.
- Governance und Zuständigkeiten:
  - Rollenklärung Bund/Länder/Gerichte/GV/Zentralstellen; RACI; Bundesratsbeteiligung, wo organisatorisch/finanzwirksam.
- IT‑Sicherheit/Compliance:
  - BSI‑Grundschutz/ISO‑27001, kryptografische Anforderungen, Schlüsselverwaltung, eSign/eSiegel, Zeitstempel; Incident‑Response; regelmäßige Audits.
- Interoperabilität:
  - Schnittstellen zu Banken, Registerbetreibern, Sozialbehörden; Standardisierte Datenmodelle; XJustiz‑Profile; e‑CODEX‑Kompatibilität.
- Qualitätssicherung:
  - Abnahmekriterien, Fehlerraten-Grenzwerte bei Automatisierung, Monitoring‑KPIs (Coverage, Trefferquote, Fehlalarme), Peer‑Review/Revision.
- Transparenz/Rechtsschutz:
  - Betroffenenrechte, Benachrichtigung (mit Art. 23‑Ausnahmen), Auskunfts-/Berichtigungsrechte, schnelle Korrektur/Erstattung bei Fehlpfändungen.
- Intertemporales:
  - Migrationskonzept, Datenaltlasten, Registrierung bestehender Pfändungen/Ränge.

## 6. Konkrete Prüffragen an den RefE (Checkliste)

Bitte prüfen Sie im Entwurf insbesondere, ob:
- die Datenverarbeitungstatbestände hinreichend bestimmt sind (Zweck, Kategorien, Schwellen, Fristen, Adressaten, Garantien) und Art. 6 Abs. 3 sowie Art. 23 DSGVO-textgenau umsetzen;
- Pfändungsschutz-Logik (§§ 850 ff. ZPO, § 54 SGB I) in ePfändung fachlich/technisch abgesichert ist (inkl. Sozialleistungskennzeichnung, Freibeträge, P‑Konto‑Automatik);
- die Befugnisse nach §§ 802a ff., 829 ff., 882b ff. ZPO konsistent fortentwickelt werden statt parallele Sonderregime zu schaffen;
- eIDAS‑Konformität für Signaturen/Siegel/Zeitstempel normiert ist (keine abweichenden nationalen „Quasi‑Standards“);
- Rollen, Finanzierung und IT‑Betrieb mit den Ländern abgestimmt sind (Art. 84, 104a GG) und ggf. Bundesratszustimmung vorgesehen ist, sofern organisatorisch/finanzwirksam;
- Übergangsvorschriften für laufende Verfahren/Migration enthalten sind;
- Rechtsmittel-/Benachrichtigungsregeln bei automatisierten Maßnahmen klar geregelt sind;
- Protokollierung, Audit‑Trails, Aufsicht und regelmäßige unabhängige Audits verankert sind.

## 7. Aktuelle Rechtsentwicklungen und Einbindung

- DSGVO: Unverändert maßgeblich für Vollstreckungsdatenverarbeitung, inkl. Art. 6, 9, 10, 23, 32, 35.
- eIDAS‑Reform (2024): Stärkt EU‑weit qualifizierte Vertrauensdienste und eID‑Wallets; nationale Vorschriften sollten dynamisch auf eIDAS‑Konformität verweisen.
- e‑CODEX‑VO (EU) 2023/2844: Verpflichtet zur sicheren, interoperablen grenzüberschreitenden Justizkommunikation.
- Brüssel Ia (VO 1215/2012), Zustellungs‑VO (2020/1784), EAPO (VO 655/2014): Relevante Schnittstellen bei grenzüberschreitender Vollstreckung und Kontenpfändung.
- DDG (deutsches Digitale‑Dienste‑Gesetz, 2024): Relevanz nur, wenn der RefE Auskunfts-/Mitwirkungspflichten für in Deutschland niedergelassene Diensteanbieter in der Zivilvollstreckung adressiert; Konsistenz mit DSA/TTDSG beachten.

Quellenhinweise (Auswahl):
- DSGVO (EU) 2016/679
- eIDAS (EU) 910/2014 i.d.F. der Reform 2024
- e‑CODEX‑VO (EU) 2023/2844
- Brüssel Ia (EU) 1215/2012; Zustellungs‑VO (EU) 2020/1784; EAPO (EU) 655/2014
- ZPO, insb. §§ 802a ff., 829 ff., 850 ff., 882b ff.; ERVV
- GG: Art. 1, 2, 30, 70 ff., 83, 84, 104a
- SGB I § 54 (Unpfändbarkeit bestimmter Sozialleistungen)

(Die im Dashboard gelisteten drei Webquellen sind thematisch nur teilweise einschlägig; maßgeblicher ist das vorstehende Normenset für die Vollstreckungsdigitalisierung.)

## 8. Konfliktlösung: Einordnung nach Kollisionsprinzipien

- Unionsrecht vs. nationales Recht: Anwendungsvorrang (Simmenthal). Nationale Normen unionsrechtskonform auslegen; unvereinbare Normteile unangewendet.
- Bundesrecht vs. Landesrecht: lex superior (Art. 31 GG), Beachtung der Kompetenz-/Organisationsgrenzen; Bundesratszustimmung, wo verfassungsrechtlich erforderlich.
- Verfassung vs. Gesetz: praktische Konkordanz; strenge Verhältnismäßigkeitsprüfung bei Daten‑/Automatisierungseingriffen; ggf. verfassungskonforme Auslegung.
- Lex specialis: Spezielle Vollstreckungsnormen der ZPO gehen allgemeinen Verwaltungsvorschriften vor; DSGVO‑Spezialregeln sind zu beachten.
- Intertemporal: Übergangsvorschriften steuern Anwendbarkeit; keine echte Rückwirkung zu Lasten Betroffener ohne Rechtfertigung.

## 9. Handlungsempfehlungen (gesetzestechnisch und operativ)

- Gesetzestechnisch:
  - Präzisieren: Tatbestände, Zwecke, Datenkategorien, Speicher-/Löschfristen, Protokollierungs- und Kontrollpflichten, Benachrichtigungsausnahmen gem. Art. 23 DSGVO mit Garantien.
  - Verweisung: Technikoffene, eIDAS‑konforme Anforderungen; Anknüpfung an XJustiz/e‑CODEX Profile.
  - Systematik: Änderungen primär als Anpassungen in §§ 802a ff., 829 ff., 882b ff. ZPO; klarer Vorrang und Terminologieharmonisierung.
  - Föderal: Zustimmungsbedürftigkeit prüfen; Länderbeteiligung, Finanzierungsklarheit (Art. 104a GG); Rechtsverordnungs‑Ermächtigungen im Benehmen mit Ländern.
  - Übergang: Stichtage, Parallelbetrieb, Migrations- und Validierungsregeln; Rangwahrung.

- Operativ/Compliance:
  - DPIA, Security by Design/Default, BSI‑Grundschutz; unabhängige Audits.
  - Monitoring: KPIs zu Coverage, Treffer-/Fehlalarmquote; Incident‑Response und Korrekturprozesse.
  - Schulung und Rollen: Human‑in‑the‑loop‑Kontrollen bei kritischen Automatisierungen (Pfändungsschutz).
  - Transparenz/Rechtsschutz: Klare Rechtsmittel, schnelle Entstörung/Erstattung bei Fehlpfändungen.

## 10. Nächste Schritte und benötigte Unterlagen

- Bitte bereitstellen:
  - RefE‑Text (oder relevante Auszüge), ideal inkl. Begründung und Folgenabschätzung;
  - Geplante IT‑Zielarchitektur/Standards, Schnittstellenbeschreibungen, Datenschutzkonzept (DPIA‑Entwurf);
  - Einschätzung zur Länderabstimmung/Finanzierung und etwaige Bundesratsbedürftigkeit.
- Nach Erhalt: 
  - Präzise Norm‑zu‑Norm‑Prüfung, rote Flaggen mit konkreten Paragrafen, Bearbeitung einer konsolidierten Änderungsliste mit Formulierungsvorschlägen; Re‑Scan mit erweiterten Regeln und Stichproben.

---

Kurzfazit: Ohne Entwurfswortlaut sind keine harten Kollisionen belegbar. Die Digitalisierungsziele sind erreichbar, sofern Grundrechtsschutz (insb. DSGVO), föderale Kompetenz-/Finanzierungsfragen, ZPO‑Systematik und EU‑Interoperabilität stringent und detailliert abgesichert werden. Ein strukturierter Re‑Check am RefE ist dringend angeraten.

---
## Hinweise zur Berichterstellung
Dieser Bericht integriert 3 aktuelle Rechtsinformationen aus 1 Websuchen. Gefunden: 3 relevante aktuelle Quellen | - EU-Institution: 1 Quelle(n) | - Sonstige Quelle: 1 Quelle(n) | - Rechtsdatenbank: 1 Quelle(n)

*Die systematische Analyse basiert auf den Sammlungen 'bundesgesetze'. Aktuelle Kontextinformationen wurden durch Websuche ergänzt.*

## Technische Laufzeit
Gesamtdauer der Analyse: n/a min

Quellenbegründungen zu „5. Lückenanalyse (regelungstechnisch/operativ)“:

---
## Technischer Hinweis
*Diese Analyse nutzte FAISS-basierte semantische Suche mit intelligentem Chunking (Artikel/Paragraph/Randnummer) und Hybrid-Suche (dense + sparse).*

---
### Validierungs-Notizen (Phase 1)
Es wurden 255 Findings aufgrund fehlender Pinpoint-Zitate zurückgehalten.


---
### Verwendete Normen und Quellen (autoritative Links)

- Art. 31 GG: https://www.gesetze-im-internet.de/gg/art_31.html [Gesetze-im-Internet]
- Art. 84 GG: https://www.gesetze-im-internet.de/englisch_gg/ [Gesetze-im-Internet]
- Art. 104a GG: https://www.gesetze-im-internet.de/englisch_gg/ [Gesetze-im-Internet]
- Art. 1 Abs. 1 GG: https://www.gesetze-im-internet.de/gg/art_1.html [Gesetze-im-Internet]

---
### Gate-Hinweise (Evidenz)
- Es fehlt ein Beleg (Zitat). — 143 Fall(e). (benötigt: ECLI/Rn. für Urteile; §/Art. mit Abs./Satz für Normen)
- Weitere Präzisierung der Belege erforderlich. — 112 Fall(e). (benötigt: ECLI/Rn. für Urteile; §/Art. mit Abs./Satz für Normen)

---
## Technische Laufzeit
Gesamtdauer der Analyse: 33.32 min

### Retrieval Fitness Index (RFI) - CRITICAL
**Gesamt-RFI: 0.000/1.000** (CRITICAL)

#### Komponenten-Breakdown:
- **PAC** (PDF Anchor Coverage): 0.000 (Gewichtung: 25%)
- **HMQ** (Hybrid Match Quality): 0.000 (Gewichtung: 20%)
- **LMR** (Law‑Hint/ECLI/CELEX Rate): 0.000 (Gewichtung: 15%)
- **CRR** (Canonical Resolution Rate): 0.000 (Gewichtung: 10%)
- **DEA** (Dual‑Evidence Availability): 0.000 (Gewichtung: 10%)
- **TAS** (Tavily Authority Score): 0.000 (Gewichtung: 10%)
- **HY** (HyDE Yield): 0.000 (Gewichtung: 10%)

#### Optimierungsempfehlungen:
- HIGH: Improve PDF anchor coverage through better FAISS matching
- MEDIUM: Improve hybrid match quality through better reranking
- HIGH: Enhance citation quality with law hints and pinpoints
- CRITICAL: Force canonical sources resolution for ALL citations
- CRITICAL: Force dual evidence (quote+URL) for ALL findings
- CRITICAL: Force web research for ALL findings with authoritative domains
- HIGH: Enable HyDE for ALL queries to improve yield
