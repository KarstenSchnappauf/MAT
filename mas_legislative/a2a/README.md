# MAS Legislative A2A Adapter

## Ziel, Motivation und Kontext

Dieses Verzeichnis enthält den A2A‑Adapter (Agent‑to‑Agent Protocol) für `@mas_legislative/`. Er stellt eine standardisierte, protokoll‑konforme Schnittstelle bereit, um das bestehende, terminal‑basierte Analyse‑System über ein Chat‑/Web‑Interface anzusprechen – ohne die bestehende CLI‑Nutzung zu ändern.

Warum A2A?
- Interoperabilität: Ein offener, herstellerneutraler Standard erleichtert die Kopplung von Agenten, Tools und Frontends (Google A2A, 2024/2025).
- Standardisierte Objekte: Aufgaben (Tasks), Nachrichten (Messages) und Artefakte (Artifacts) werden über JSON‑RPC 2.0 und Ereignis‑Streams (SSE) plattformneutral übertragen (JSON‑RPC, 2013; WHATWG SSE, 2023).
- UX & Telemetrie: Logs, Metriken, Einstellungen und Transparenz‑Signale stehen dem Web‑Frontend konsistent zur Verfügung – gleichwertig zur Terminal‑Erfahrung.
- Parallelbetrieb: Terminal‑Workflows bleiben unverändert nutzbar; der A2A‑Server ist rein additiv.

## Implementierter Umfang (Überblick)

- `server.py` – FastAPI JSON‑RPC 2.0 Endpunkt `/a2a`, SSE unter `/a2a/events/{task_id}`, Download‑Route und Agent Card.
- `bridge.py` – Subprozess‑Bridge, die das bestehende CLI startet, stdout live streamt und Artefakte registriert.
- `agent_card.py` – Liefert die Agent Card unter `/.well-known/agent.json` für Discovery/Capabilities.
- `settings.py` – Whitelist‑basierte Runtime‑Einstellungen (nicht‑invasiv; keine Code‑Mutation).
- `artifacts.py` – Hilfsfunktionen für Artefakt‑URIs und Pfadsicherheit.

Abhängigkeiten: `fastapi`, `uvicorn` (zu `requirements_mat.txt` hinzugefügt).

## Protokoll‑Mapping (A2A → MAS)

- Aufgaben (Tasks)
  - `tasks.create(params)` → Startet einen MAS‑Lauf als Subprozess mit der existierenden CLI.
    - Eingaben: `pdf_path?`, `prompt?`, `output?`, `flags{pdf,audit,eval,eval_pdf,eval_csv}`.
    - Der Subprozess wird ungepuffert gestartet (`python -u` + `PYTHONUNBUFFERED=1`) für Live‑Logs.
  - `tasks.get(task_id)` → Status: `queued|running|succeeded|failed`, Timestamps, Return‑Code, registrierte Artefakte.

- Nachrichten (Messages)
  - `messages.list(task_id, since?)` → Liste bisheriger Log/Status‑Nachrichten.
  - Live‑Events via SSE: `GET /a2a/events/{task_id}` streamt Status, Kommando‑Echo, Log‑Zeilen und Abschluss‑Signal.

- Artefakte (Artifacts)
  - `artifacts.list(task_id)` → Verfügbare Artefakte (z. B. `report.md`, `report.pdf`, `audit.jsonl`, `eval.csv`).
  - `artifacts.get(task_id, artifact_id)` → Pfad und Download‑URL (`/a2a/download/{task_id}/{artifact_id}`).

- Einstellungen (Settings)
  - `settings.get()` → Effektive Runtime‑Overrides (ENV > Runtime‑JSON; `config.py` bleibt unverändert).
  - `settings.set({updates})` → Whitelist: `ENABLE_REFLECTION`, `EVAL_STRICT`, `TOP_K`, `PDF_MIN_NORM_SCORE`, `MAX_CONTEXT_CHUNKS`, `COV_MAX_RETRIES`, `COV_MIN_IMPROVEMENT`, `CONSENSUS_CONFIDENCE_BOOST`.

- Discovery (Agent Card)
  - `GET /.well-known/agent.json` → Agent‑Metadaten: Version, Endpunkte, Methoden, Artefakte, Auth‑Schema.

## Funktionsweise (mit @mas_legislative/)

1) Start/Bridge
- Jeder `tasks.create`‑Aufruf erzeugt einen Subprozess mit `python -u -m mas_legislative.main ...`.
- `PYTHONUNBUFFERED=1` erzwingt ungepufferte stdout‑Ausgabe; die Bridge streamt Zeile‑für‑Zeile als A2A‑`log`‑Events über SSE.
- Heuristiken erkennen erzeugte Dateien (Markdown/PDF‑Report, Audit‑JSONL, Eval‑CSV) und registrieren sie als Artefakte.

2) Telemetrie
- Ereignisse: `status`, `command`, `log`, `end`.
- Statuswechsel (`queued` → `running` → `succeeded|failed`) werden als Events und via `tasks.get` reflektiert.

3) Transparenz & Einstellungen
- `settings.py` bietet sichere Runtime‑Overrides. ENV‑Variablen haben Vorrang; persistente Overrides werden in `runtime_settings.json` gespeichert. `config.py` bleibt die zentrale Default‑Quelle (keine Code‑Mutation).

4) Sicherheit & Betrieb
- Lokaler Betrieb per Default. Für externen Einsatz: Bearer‑Token‑Checks, CORS‑Policies, Rate‑Limiting, Pfad‑Whitelist für `pdf_path`.
- Artefakt‑Downloads sind Read‑Only; Reports sind zusätzlich unter `/reports/` gemountet (falls vorhanden).

## Endpunkte & Beispiele

Server starten:
```bash
conda run -n mat python3 -m mas_legislative.a2a.server
```

Aufgabe anlegen (JSON‑RPC):
```bash
curl -s localhost:8080/a2a -H "Content-Type: application/json" -d '{
  "jsonrpc":"2.0","id":"1","method":"tasks.create",
  "params":{
    "pdf_path":"/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf",
    "prompt":"Compare with Directive (EU) 2022/2555 and list deviations.",
    "output":"/Users/karsten/MAT/reports/nis2_analysis.md",
    "flags":{"pdf":true,"audit":"full"}
  }
}'
```

Live‑Logs abonnieren (SSE):
```bash
curl -N localhost:8080/a2a/events/<task_id>
```

Artefakte auflisten und downloaden:
```bash
# Liste
curl -s localhost:8080/a2a -H "Content-Type: application/json" -d '{
  "jsonrpc":"2.0","id":"2","method":"artifacts.list",
  "params":{"task_id":"<task_id>"}
}'

# Download
curl -s -o report.md "http://localhost:8080/a2a/download/<task_id>/report_md"
```

Einstellungen verwalten:
```bash
# Setzen
curl -s localhost:8080/a2a -H "Content-Type: application/json" -d '{
  "jsonrpc":"2.0","id":"3","method":"settings.set",
  "params":{"updates":{"ENABLE_REFLECTION":1,"TOP_K":10}}
}'

# Lesen
curl -s localhost:8080/a2a -H "Content-Type: application/json" -d '{
  "jsonrpc":"2.0","id":"4","method":"settings.get"}
'
```

## Designentscheidungen (Kurzrationale)

- JSON‑RPC 2.0 als Transport: simpel, weit verbreitet, methodenbasiert.
- SSE für Logs: einseitiger Push genügt für Live‑Ausgaben; WebSockets nur bei bidirektionalem Streaming nötig.
- Subprozess‑Bridge statt In‑Process‑Refactor: Minimiert Invasivität und erhält die Produktionsstabilität der bestehenden CLI‑Pipeline.
- Whitelist‑Settings: Schutz vor instabilen Konfigurationen; zentrale Steuerung bleibt in `config.py` (Enable/Disable‑Flags, z. B. `ENABLE_REFLECTION`).

## Literatur (APA)

- Google. (2024/2025). Agent‑to‑Agent (A2A) Protocol Specification (v0.2.x). Abgerufen von `https://google-a2a.github.io/A2A/0.2.2/`
- JSON‑RPC Working Group. (2013). JSON‑RPC 2.0 Specification. Abgerufen von `https://www.jsonrpc.org/specification`
- WHATWG. (2023). Server‑Sent Events. Abgerufen von `https://html.spec.whatwg.org/multipage/server-sent-events.html`
- KeyValue Software Systems. (2024). A2A Agent2Agent protocol (Überblick/Einführung). Abgerufen von `https://medium.com/keyvalue-software-systems/a2a-agent2agent-protocol-754e76333a29`

## Agent Card (Beispielauszug)

```json
{
  "a2a_version": "0.2.2",
  "id": "mas_legislative",
  "endpoints": {
    "rpc": {"url": "/a2a", "protocol": "jsonrpc-2.0", "methods": [
      "tasks.create","tasks.get","messages.list","artifacts.list","artifacts.get","settings.get","settings.set"
    ]},
    "events": {"url": "/a2a/events/{task_id}", "protocol": "sse"}
  }
}
```

—

Mit diesem Adapter ist `@mas_legislative/` sowohl über die gewohnte CLI als auch über ein standardisiertes A2A‑Interface nutzbar. Logs, Metriken, Einstellungen und Artefakte sind in Echtzeit übertragbar und für ein künftiges Chat‑/Web‑UI verfügbar.
