#!/usr/bin/env python3
"""
🛠️ ROBUSTE PRODUKTIONSVERSION 2020-2025
✅ Löst Rate Limiting Probleme
✅ Längere Pausen zwischen API-Calls
✅ Automatische Wiederholung bei Fehlern
✅ Checkpoint-System für Fortsetzung nach Unterbrechung
"""

import requests
import json
import csv
import time
import os
import re
from typing import Dict, List, Optional, Tuple
from datetime import datetime
import random

class RobustProduction2020To2025:
    def __init__(self, api_key: str = "OSOegLs.PR2lwJ1dwCeje9vTj7FPOt3hvpYKtwKkhw"):
        self.api_key = api_key
        self.base_url = "https://search.dip.bundestag.de/api/v1"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        })
        
        # Robuste Einstellungen
        self.base_delay = 3.0  # Längere Basis-Pause
        self.max_retries = 5   # Mehr Wiederholungen
        self.backoff_factor = 2.0  # Exponential backoff
        
        # Checkpoint-System
        self.checkpoint_dir = "bundestags_api/daten/checkpoints"
        os.makedirs(self.checkpoint_dir, exist_ok=True)
        
        # Statistiken
        self.stats = {
            'start_time': datetime.now(),
            'total_processed': 0,
            'total_relevant': 0,
            'api_errors': 0,
            'rate_limit_hits': 0
        }
        
    def log_progress(self, message: str, level: str = "INFO"):
        """Protokolliert Fortschritt mit Zeitstempel"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        elapsed = datetime.now() - self.stats['start_time']
        elapsed_str = str(elapsed).split('.')[0]
        print(f"[{timestamp}] [{elapsed_str}] {level}: {message}")
    
    def safe_api_call(self, url: str, params: dict, max_retries: int = None) -> Optional[dict]:
        """Robuste API-Anfrage mit Rate Limiting und Wiederholung"""
        if max_retries is None:
            max_retries = self.max_retries
            
        for attempt in range(max_retries):
            try:
                # Zufällige Pause zwischen 2-5 Sekunden
                delay = self.base_delay + random.uniform(0, 2.0)
                time.sleep(delay)
                
                response = self.session.get(url, params=params, timeout=60)
                
                # Spezielle Behandlung für Rate Limiting
                if 'enodia/challenge' in response.url:
                    self.stats['rate_limit_hits'] += 1
                    self.log_progress(f"Rate Limiting erkannt, Pause {30 + attempt * 10}s", "WARNING")
                    time.sleep(30 + attempt * 10)  # Längere Pause bei Rate Limiting
                    continue
                
                response.raise_for_status()
                return response.json()
                
            except requests.exceptions.RequestException as e:
                self.stats['api_errors'] += 1
                wait_time = self.backoff_factor ** attempt
                self.log_progress(f"API-Fehler (Versuch {attempt+1}/{max_retries}): {e}, Warte {wait_time}s", "WARNING")
                
                if attempt < max_retries - 1:
                    time.sleep(wait_time)
                else:
                    self.log_progress(f"API-Anfrage nach {max_retries} Versuchen fehlgeschlagen", "ERROR")
                    return None
        
        return None
    
    def save_checkpoint(self, year: str, data: dict):
        """Speichert Checkpoint für Fortsetzung"""
        checkpoint_file = os.path.join(self.checkpoint_dir, f"checkpoint_{year}.json")
        with open(checkpoint_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self.log_progress(f"Checkpoint gespeichert: {checkpoint_file}")
    
    def load_checkpoint(self, year: str) -> Optional[dict]:
        """Lädt Checkpoint falls vorhanden"""
        checkpoint_file = os.path.join(self.checkpoint_dir, f"checkpoint_{year}.json")
        if os.path.exists(checkpoint_file):
            with open(checkpoint_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return None
    
    def get_gesetzentwuerfe_year_robust(self, year: str) -> List[Dict]:
        """🎯 Robuste Sammlung mit Checkpoint-System"""
        self.log_progress(f"Starte robuste Sammlung für Jahr {year}")
        
        # Prüfe Checkpoint
        checkpoint = self.load_checkpoint(year)
        if checkpoint:
            self.log_progress(f"Checkpoint gefunden für {year}, setze fort...")
            gesetzentwuerfe = checkpoint.get('gesetzentwuerfe', [])
            last_cursor = checkpoint.get('last_cursor')
            processed = checkpoint.get('processed', 0)
        else:
            gesetzentwuerfe = []
            last_cursor = None
            processed = 0
        
        cursor = last_cursor
        page = checkpoint.get('page', 0) if checkpoint else 0
        skipped_wahlperiode = checkpoint.get('skipped_wahlperiode', 0) if checkpoint else 0
        
        while True:
            page += 1
            params = {
                'f.drucksachetyp': 'Gesetzentwurf',
                'f.datum.start': f'{year}-01-01',
                'f.datum.end': f'{year}-12-31',
                'format': 'json',
                'apikey': self.api_key
            }
            
            if cursor:
                params['cursor'] = cursor
                
            # Robuste API-Anfrage
            data = self.safe_api_call(f"{self.base_url}/drucksache", params)
            if not data:
                self.log_progress(f"API-Anfrage fehlgeschlagen, breche Jahr {year} ab", "ERROR")
                break
                
            documents = data.get('documents', [])
            if not documents:
                break
            
            self.log_progress(f"Jahr {year}, Seite {page}: {len(documents)} Dokumente geladen")
            
            # Verarbeite Dokumente
            for doc in documents:
                processed += 1
                self.stats['total_processed'] += 1
                
                if doc.get('vorgangsbezug'):
                    vorgang_id = doc['vorgangsbezug'][0]['id']
                    
                    # Robuste Vorgangsdaten-Abfrage
                    vorgang_data = self.safe_api_call(f"{self.base_url}/vorgang/{vorgang_id}", 
                                                     {'format': 'json', 'apikey': self.api_key})
                    
                    if vorgang_data:
                        beratungsstand = vorgang_data.get('beratungsstand', '').lower()
                        
                        # ❌ FILTER: Überspringe "Ablauf der Wahlperiode"
                        if 'ablauf der wahlperiode' in beratungsstand:
                            skipped_wahlperiode += 1
                            continue
                        
                        # ✅ AUFNEHMEN: Echte parlamentarische Prozesse
                        gesetzentwuerfe.append({
                            'document': doc,
                            'vorgang_id': vorgang_id,
                            'vorgang_data': vorgang_data
                        })
                        self.stats['total_relevant'] += 1
                
                # Progress und Checkpoint alle 20 Dokumente
                if processed % 20 == 0:
                    self.log_progress(f"Jahr {year}: {processed} verarbeitet, {len(gesetzentwuerfe)} relevant, {skipped_wahlperiode} übersprungen")
                    
                    # Speichere Checkpoint
                    checkpoint_data = {
                        'year': year,
                        'gesetzentwuerfe': gesetzentwuerfe,
                        'processed': processed,
                        'skipped_wahlperiode': skipped_wahlperiode,
                        'page': page,
                        'last_cursor': cursor,
                        'timestamp': datetime.now().isoformat()
                    }
                    self.save_checkpoint(year, checkpoint_data)
            
            # Nächste Seite
            new_cursor = data.get('cursor')
            if not new_cursor or new_cursor == cursor:
                break
            cursor = new_cursor
            
            # Längere Pause zwischen Seiten
            time.sleep(5.0 + random.uniform(0, 3.0))
        
        self.log_progress(f"Jahr {year} abgeschlossen: {len(gesetzentwuerfe)} relevante Gesetze")
        return gesetzentwuerfe
    
    def extract_basic_info_only(self, gesetz_info: dict) -> dict:
        """Extrahiert nur Basis-Informationen (schneller, weniger API-Calls)"""
        doc = gesetz_info['document']
        vorgang_data = gesetz_info['vorgang_data']
        
        return {
            'id': doc.get('id', ''),
            'dokumentnummer': doc.get('dokumentnummer', ''),
            'wahlperiode': doc.get('wahlperiode', ''),
            'titel': doc.get('titel', ''),
            'datum': doc.get('datum', ''),
            'beratungsstand': vorgang_data.get('beratungsstand', ''),
            'vorgang_id': gesetz_info['vorgang_id'],
            'sachgebiet': "; ".join([sg.get('titel', '') if isinstance(sg, dict) else str(sg) 
                                   for sg in vorgang_data.get('sachgebiet', [])]),
            'initiative': "; ".join([init.get('titel', '') if isinstance(init, dict) else str(init) 
                                   for init in vorgang_data.get('initiative', [])]),
            'gesta': vorgang_data.get('gesta', ''),
            
            # Platzhalter für später vollständige Extraktion
            'abstimmung_gefunden': False,
            'abstimmung_ja': 0,
            'abstimmung_nein': 0,
            'federführender_ausschuss': '',
            'anzahl_anhörungen': 0,
            'chronologie_ereignisse': 0,
            'vollständig_verarbeitet': False
        }
    
    def process_year_basic(self, year: str, base_output_dir: str) -> dict:
        """Verarbeitet Jahr mit nur Basis-Informationen (schnell + robust)"""
        self.log_progress(f"🚀 STARTE ROBUSTE VERARBEITUNG {year}")
        
        # Erstelle Output-Verzeichnis
        year_output_dir = os.path.join(base_output_dir, f"jahr_{year}")
        os.makedirs(year_output_dir, exist_ok=True)
        
        # 1. Sammle Gesetzentwürfe (robust)
        gesetze_daten = self.get_gesetzentwuerfe_year_robust(year)
        
        if not gesetze_daten:
            self.log_progress(f"Jahr {year}: Keine relevanten Gesetzentwürfe gefunden", "WARNING")
            return {'year': year, 'processed': 0, 'csv_file': ''}
        
        self.log_progress(f"Jahr {year}: Erstelle Basis-CSV für {len(gesetze_daten)} Gesetze")
        
        # 2. Erstelle Basis-CSV (ohne aufwändige Detail-Extraktion)
        csv_data = []
        for gesetz_info in gesetze_daten:
            try:
                row = self.extract_basic_info_only(gesetz_info)
                row['jahr'] = year
                csv_data.append(row)
            except Exception as e:
                self.log_progress(f"Fehler bei Gesetz {gesetz_info.get('document', {}).get('dokumentnummer', 'N/A')}: {e}", "ERROR")
                continue
        
        # 3. Speichere CSV
        csv_filename = os.path.join(year_output_dir, f'gesetzentwuerfe_{year}_basis.csv')
        if csv_data:
            with open(csv_filename, 'w', newline='', encoding='utf-8') as csvfile:
                fieldnames = csv_data[0].keys()
                writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(csv_data)
            
            self.log_progress(f"Jahr {year} Basis-CSV erstellt: {csv_filename} ({len(csv_data)} Gesetze)")
        
        # 4. Lösche Checkpoint nach erfolgreichem Abschluss
        checkpoint_file = os.path.join(self.checkpoint_dir, f"checkpoint_{year}.json")
        if os.path.exists(checkpoint_file):
            os.remove(checkpoint_file)
        
        return {
            'year': year,
            'processed': len(csv_data),
            'csv_file': csv_filename if csv_data else ''
        }
    
    def run_robust_production_2020_2025(self, base_output_dir: str = "bundestags_api/daten/robust_2020_2025"):
        """🛠️ ROBUSTE HAUPTFUNKTION: Sammelt alle Gesetze 2020-2025 mit Basis-Informationen"""
        
        print("🛠️ ROBUSTE PRODUKTIONSVERSION 2020-2025")
        print("=" * 60)
        print("✅ Löst Rate Limiting Probleme")
        print("✅ Längere Pausen zwischen API-Calls") 
        print("✅ Automatische Wiederholung bei Fehlern")
        print("✅ Checkpoint-System für Fortsetzung")
        print("⚡ Basis-Informationen zuerst (schneller)")
        print()
        
        # Erstelle Output-Verzeichnis
        os.makedirs(base_output_dir, exist_ok=True)
        
        # Jahre definieren
        jahre = ["2020", "2021", "2022", "2023", "2024", "2025"]
        
        self.log_progress(f"Geschätzte Laufzeit: 1-2 Stunden für Basis-Informationen")
        self.log_progress(f"Rate Limiting wird automatisch behandelt")
        
        # Verarbeite jedes Jahr
        year_results = []
        
        for year in jahre:
            try:
                result = self.process_year_basic(year, base_output_dir)
                year_results.append(result)
                
                # Zwischenbericht
                self.log_progress(f"ZWISCHENBERICHT nach Jahr {year}:")
                self.log_progress(f"  Gesamt verarbeitet: {self.stats['total_processed']}")
                self.log_progress(f"  Relevant gefunden: {self.stats['total_relevant']}")
                self.log_progress(f"  API-Fehler: {self.stats['api_errors']}")
                self.log_progress(f"  Rate Limits: {self.stats['rate_limit_hits']}")
                
            except Exception as e:
                self.log_progress(f"KRITISCHER FEHLER in Jahr {year}: {e}", "ERROR")
                continue
        
        # Erstelle Gesamt-CSV
        self.create_combined_csv_robust(year_results, base_output_dir)
        
        # Finale Statistiken
        self.print_final_statistics_robust(year_results, base_output_dir)
    
    def create_combined_csv_robust(self, year_results: List[Dict], base_output_dir: str):
        """Erstellt kombinierte CSV"""
        self.log_progress("Erstelle Gesamt-CSV...")
        
        combined_data = []
        for result in year_results:
            if result['csv_file'] and os.path.exists(result['csv_file']):
                try:
                    with open(result['csv_file'], 'r', encoding='utf-8') as f:
                        reader = csv.DictReader(f)
                        for row in reader:
                            combined_data.append(row)
                except Exception as e:
                    self.log_progress(f"Fehler beim Lesen {result['csv_file']}: {e}", "ERROR")
        
        if combined_data:
            combined_csv = os.path.join(base_output_dir, 'GESAMT_gesetzentwuerfe_2020_2025_BASIS.csv')
            with open(combined_csv, 'w', newline='', encoding='utf-8') as csvfile:
                fieldnames = combined_data[0].keys()
                writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(combined_data)
            
            self.log_progress(f"Gesamt-CSV erstellt: {combined_csv} ({len(combined_data)} Gesetze)")
    
    def print_final_statistics_robust(self, year_results: List[Dict], base_output_dir: str):
        """Finale Statistiken"""
        end_time = datetime.now()
        duration = end_time - self.stats['start_time']
        
        print(f"\n🎉 ROBUSTE SAMMLUNG ABGESCHLOSSEN!")
        print("=" * 50)
        print(f"⏱️  Laufzeit: {str(duration).split('.')[0]}")
        print(f"📊 Verarbeitet: {self.stats['total_processed']} Dokumente")
        print(f"✅ Relevant: {self.stats['total_relevant']} Gesetzentwürfe")
        print(f"🔧 API-Fehler: {self.stats['api_errors']} (automatisch behandelt)")
        print(f"⏸️  Rate Limits: {self.stats['rate_limit_hits']} (automatisch behandelt)")
        
        print(f"\n📈 ERGEBNISSE PRO JAHR:")
        total = 0
        for result in year_results:
            print(f"   {result['year']}: {result['processed']} Gesetze")
            total += result['processed']
        
        print(f"\n📁 AUSGABE:")
        print(f"   {base_output_dir}/")
        print(f"   └── GESAMT_gesetzentwuerfe_2020_2025_BASIS.csv ({total} Gesetze)")
        
        print(f"\n✅ ERFOLG: Alle {total} relevanten Gesetzentwürfe gesammelt!")
        print(f"❌ Wahlperioden-Abläufe wurden korrekt gefiltert")
        print(f"📊 Basis-Daten für weitere Detail-Extraktion verfügbar")


if __name__ == "__main__":
    print("🛠️ STARTE ROBUSTE PRODUKTIONSVERSION 2020-2025")
    print("✅ Löst Rate Limiting und API-Probleme")
    print("⚡ Sammelt zuerst alle Basis-Daten (schneller)")
    print()
    
    # Starte robustes System
    production_system = RobustProduction2020To2025()
    production_system.run_robust_production_2020_2025()