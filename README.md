# garmin-ssf

Tool zum Ausfüllen der SSF-Trainingspläne mit Ergebnissen aus Garmin Connect.

## Schnellstart: Trainingsplan ausfüllen

Du brauchst einen Computer mit Windows, macOS oder Linux, Python 3.12 oder neuer, ein Garmin-Connect-Konto und deinen Trainingsplan als Excel-Datei (`.xlsx`). Falls Python noch nicht installiert ist, lade es von [python.org](https://www.python.org/downloads/) herunter. Unter Windows achte beim Installieren darauf, **Add Python to PATH** auszuwählen.

### 1. Projekt einmalig einrichten

Öffne ein Terminal im Projektordner. Führe die Befehle für dein Betriebssystem aus. Das richtet eine eigene Python-Umgebung für dieses Projekt ein:

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

**macOS oder Linux:**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

### 2. Erst prüfen, dann ausfüllen

Ersetze den Beispielpfad durch den Speicherort deiner Excel-Datei und `27` durch die Kalenderwoche, die du bearbeiten möchtest. Verwende den passenden Befehl für dein Betriebssystem:

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\python.exe -m garmin_ssf fill "C:\Users\Name\Documents\Trainingsplan.xlsx" --week 27 --dry-run
```

**macOS oder Linux:**

```bash
.venv/bin/python -m garmin_ssf fill "$HOME/Documents/Trainingsplan.xlsx" --week 27 --dry-run
```

`--dry-run` zeigt die geplanten Änderungen, ohne die Excel-Datei zu verändern. Wenn Garmin-Daten heruntergeladen werden müssen, fragt das Programm bei Bedarf nach deinen Garmin-Zugangsdaten und gegebenenfalls einem MFA-Code. Folge auch eventuellen Fragen zu Notizen im Trainingsplan. Ein separater `login`-Befehl ist für diesen Ablauf nicht nötig.

Prüfe die angezeigten Änderungen. Wenn sie stimmen, führe denselben Befehl ohne `--dry-run` aus:

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\python.exe -m garmin_ssf fill "C:\Users\Name\Documents\Trainingsplan.xlsx" --week 27
```

**macOS oder Linux:**

```bash
.venv/bin/python -m garmin_ssf fill "$HOME/Documents/Trainingsplan.xlsx" --week 27
```

Die ausgewählte Woche wird in der Excel-Datei aktualisiert. Vor dem Schreiben erstellt das Programm automatisch eine Sicherungskopie. Wenn die Originaldatei unverändert bleiben soll, gib stattdessen einen Ausgabeort an:

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\python.exe -m garmin_ssf fill "C:\Users\Name\Documents\Trainingsplan.xlsx" --week 27 --output "C:\Users\Name\Documents\Trainingsplan_ausgefüllt.xlsx"
```

**macOS oder Linux:**

```bash
.venv/bin/python -m garmin_ssf fill "$HOME/Documents/Trainingsplan.xlsx" --week 27 --output "$HOME/Documents/Trainingsplan_ausgefüllt.xlsx"
```

## Status

Alle vier Phasen sind implementiert:

1. Excel-Parser und Offline-Vorschau
2. Garmin-Login und Aktivitäts-Cache
3. Matching, Ergebnisformatierung und Vorschau mit Garmin-Daten
4. Schreiben in Excel mit Backup, Dry-Run und Wettkampf-Auflösung

`fill` unterstützt manuelle Notizen zu Garmin-Aktivitäten und zu geplanten Einheiten ohne zugeordnetes Garmin-Ergebnis.

### Validierung

Die Validierung deckt Excel-Parsing, Plan-Erkennung und Garmin-Ergebnisse ab:

- Tabellenblätter, Tageszeilen und Kalenderwochen werden erkannt.
- Alle D-Zellen sind klassifiziert (`result`, `alternative`, `note`, `empty`).
- Wettkampf-Alternativen wie `Wenn Dortmund` werden anhand passender Garmin-Aktivitäten aufgelöst.
- 130 Unit-Tests laufen grün.
- `fill` wurde mit lokalen Excel-Dateien und echten Garmin-Cache-Daten validiert.

## Installation

Die Einrichtung für Windows, macOS und Linux steht im [Schnellstart](#schnellstart-trainingsplan-ausfüllen). Die folgenden Detailbeispiele zeigen Windows-Befehle. Auf macOS/Linux ersetze `.\garmin-ssf.cmd` durch `.venv/bin/python -m garmin_ssf` und passe Dateipfade an dein System an.

## Excel-Vorschau

```powershell
.\garmin-ssf.cmd inspect "path\to\training-plan.xlsx"
.\garmin-ssf.cmd inspect "path\to\training-plan.xlsx" --week 53
.\garmin-ssf.cmd preview "path\to\training-plan.xlsx" --week 53
```

Ohne `--with-garmin` bleibt `preview` komplett offline. Es wird nichts geschrieben.

## Garmin

### Login

```powershell
.\garmin-ssf.cmd login
```

- E-Mail wird abgefragt oder aus `GARMIN_EMAIL` gelesen.
- Passwort wird mit `getpass` abgefragt oder aus `GARMIN_PASSWORD` gelesen.
- Bei MFA fragt das Tool interaktiv nach dem Code.
- Vorhandene Tokens werden durch einen frischen Login ersetzt.
- Tokens werden unter `.garmin/garmin_tokens.json` gespeichert und sind gitignoriert.

Tokens löschen:

```powershell
.\garmin-ssf.cmd logout
```

### Aktivitäten anzeigen

```powershell
.\garmin-ssf.cmd activities --from 2026-05-18 --to 2026-05-24
.\garmin-ssf.cmd activities --plan "path\to\training-plan.xlsx" --week 21
.\garmin-ssf.cmd activities --plan "path\to\training-plan.xlsx" --week 53 --refresh
```

- Ohne Datum und ohne Plan werden die letzten 7 Tage abgefragt.
- Die Rohdaten werden als JSON unter `output/garmin/` gecacht.
- `--refresh` ignoriert den Cache und holt neu von Garmin.
- Der Cache enthält sensible Aktivitätsdaten und ist gitignoriert.

Der separate `activities`-Befehl ist optional. `fill` lädt fehlende Daten automatisch und verwendet vorhandene Cache-Dateien wieder.

Mit `--laps` werden zusätzlich die Laps/Runden jeder Aktivität gecacht. Das ist für den separaten `activities`-Befehl nützlich, damit eine anschließende Vorschau bei Intervallen und langen Läufen einzelne Splits anzeigen kann. `fill` lädt fehlende Laps bei Bedarf automatisch:

```powershell
.\garmin-ssf.cmd activities --plan "path\to\training-plan.xlsx" --week 21 --laps
```

### Vorschau mit Garmin-Daten

```powershell
.\garmin-ssf.cmd preview "path\to\training-plan.xlsx" --week 21 --with-garmin
.\garmin-ssf.cmd preview "path\to\training-plan.xlsx" --week 53 --with-garmin
```

- Aktivitäten werden nach ihrem Garmin-Lokaldatum dem passenden Tag zugeordnet; mehrere Aktivitäten desselben Tages bleiben gemeinsam im Ergebnis.
- Datum, Aktivitätstyp und geplante Kilometer helfen bei der Zuordnung. Abweichungen vom Einheitstyp und Aktivitäten an ungeplanten Tagen erhalten den kursiven Vermerk `Abweichend vom Plan`.
- Ein breiterer Cache (z. B. der ganze Plan) wird ebenfalls verwendet, wenn er den Zeitraum abdeckt.
- `PROPOSE` = Vorschlag vorhanden, `REVIEW` = keine Aktivität gefunden, `KEEP` = bestehender Inhalt bleibt.

Ergebnisformate:

```text
12,09 km · 4:51/km · HF 139
Langer DL - Splits:
1. 0,50 km · 1:41 · 3:22/km · HF 144
2. 0,50 km · 1:42 · 3:24/km · HF 162
Rad 42,50 km · 2:10:00 · HF 139

EL: 2,43 km
4x(400/500/300) - Splits:
1. 0,40 km · 1:18 · 3:15/km · HF 140
2. 0,50 km · 1:41 · 3:22/km · HF 145
3. 0,30 km · 55'' · 3:05/km · HF 150
AL: 1,64 km
```

Wenn Splits ausgegeben werden, ist das Format einheitlich: eine kurze Einheitenbezeichnung vor `- Splits:`, danach je Lap Distanz, Dauer, Pace und – falls vorhanden – Herzfrequenz. Bei Intervallen werden Belastungsläufe gelistet; Erholungslaps bleiben außen vor.

### Abkürzungen im Trainingsplan

- `Gym.` = Gymnastik / Dehnen
- `Steig.` = Steigerungslauf
- `BS` = Beschleunigungslauf (Sprint)
- `GP` = Gehpause
- `TP` = Trabpause

`GP` und `TP` beschreiben Pausen innerhalb einer Einheit, keine separaten Aktivitäten.
Steigerungen und Sprints/Beschleunigungsläufe sind normalerweise Laufbestandteile und werden nicht als eigene Garmin-Aktivität oder als separate Runden erwartet.

Auch hier wird **nichts** in die Excel-Datei geschrieben.

## Excel füllen

```powershell
# Erst ansehen, ohne zu schreiben
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 21 --dry-run

# Dann wirklich schreiben (mit automatischem Backup)
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 21

# Eine separate Ausgabedatei erstellen; die Quelldatei bleibt unverändert
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 21 --output "output\filled-plan.xlsx"
```

`fill` erledigt den Garmin-Abgleich selbst: Es verwendet passende Cache-Daten oder lädt sie bei Bedarf von Garmin Connect und speichert sie automatisch. Fehlende Lap-Daten für zugeordnete Aktivitäten werden ebenfalls geladen. Beim ersten Online-Lauf fragt das Tool nach Garmin-E-Mail, Passwort und gegebenenfalls MFA; der Login-Token wird für spätere Läufe gespeichert. Ein vorheriger `login`- oder `activities`-Befehl ist nicht nötig.
Mit `--output PFAD` wird eine Kopie der Quelldatei unter dem angegebenen Pfad bearbeitet; die Quelle bleibt unverändert. Existiert die Ausgabedatei bereits, wird sie vor dem Ersetzen standardmäßig gesichert.

`--refresh` lädt Aktivitäten und Laps trotz vorhandener Cache-Daten erneut. `--email` beziehungsweise `GARMIN_EMAIL` kann die E-Mail-Abfrage vermeiden; `GARMIN_PASSWORD` kann optional für nicht-interaktive Umgebungen gesetzt werden.

Weitere optionale Einstellungen: `--week`, `--from`, `--to`, `--output`, `--dry-run`, `--no-backup`, `--refresh`, `--race`, `--no-race` und Notizoptionen.

### Matching-Korrekturen

- `road_biking` wird zuverlässig als Radlauf erkannt (nicht als Lauf mit Pace).
- Zwift- und `virtual_ride`-Aktivitäten erscheinen als `Rad indoor` mit Zeit, HF und optional Watt – ohne Distanzangabe.
- Auch unbekannte Garmin-Aktivitäten werden nicht verworfen.
- Aktivitäten an Tagen ohne geplante Einheit werden eingetragen und als ungeplant markiert.
- Intervalle werden aus den passenden Garmin-Laps rekonstruiert; Ein- und Auslaufen bleiben als separate Aktivitäten gekennzeichnet.
- Berganläufe (`BAL`) und Treppenläufe werden bei vorhandenen Laps separat als Splits ausgegeben, ohne den davor absolvierten Dauerlauf zu ersetzen.
- Wenn Einlaufen, Intervalle, Auslaufen und Spezialabschnitte in einer Garmin-Aktivität stecken, werden die Abschnitte anhand ihrer Lap-Reihenfolge getrennt ausgewiesen.
- Bei Radläufen wird keine sinnlose Laps-Pace ausgegeben.
- Orange Platzhalter-Schrift in Ergebniszellen wird beim Füllen der ausgewählten Woche schwarz normalisiert.
- Wettkampfergebnisse ergänzen Distanz, Zeit, Pace und Puls zum geplanten Wettkampfnamen.

### Aktualisieren der Ergebnisse

Bei jedem `fill` werden die D-Zellen der ausgewählten Tageszeilen aus den aktuellen Garmin-Daten neu aufgebaut. Dadurch bleiben keine alten Einträge oder Platzhalter stehen:

| D-Zelle | Verhalten |
|---|---|
| Garmin-Aktivität vorhanden | aktuelles Ergebnis wird eingetragen |
| keine Garmin-Aktivität | Zelle wird geleert oder enthält nur die optionale Notiz |
| zukünftige Einheit | bleibt in C und D einschließlich Formatierung unverändert |
| erkannter Plantext in D | wird bei einer erkannten Wettkampf-Alternative oder einem Wettkampftitel in D in derselben Woche nach C übernommen |
| erkannte manuelle Notiz | bleibt erhalten und wird an das Ergebnis angehängt |
| Wettkampf-Alternative | Szenario wird zuerst bestimmt; danach wird das Ergebnis neu aufgebaut |

### Wettkampf-Alternativen

Zeilen mit Hinweisen wie `Wenn kein Wettkampf:`, `(kann auch mit GPS gemacht werden):` oder `Wenn Dortmund` werden automatisch aufgelöst. Ein eigenständiger Wettkampftitel in D (z. B. `LVN-Cross Wesseling`) aktiviert ebenfalls das Wettkampf-Szenario der Woche, sofern an diesem Tag eine Garmin-Aktivität vorliegt. Weitere als Plan erkannte Einträge in D werden dann nach C übernommen. Bei einem Orts-/Veranstaltungshinweis muss der Name in einer Garmin-Aktivität derselben Woche vorkommen:

```powershell
# Automatisch: Aktivitätsname entscheidet (z. B. "Silvesterlauf" => Rennen gelaufen)
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 53 --dry-run

# Manuell überschreiben
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 53 --race --dry-run
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 53 --no-race --dry-run
```

Dabei gilt:

- Spalte **C** enthält danach die tatsächlich umgesetzte Einheit.
- Spalte **D** enthält das Ergebnis.
- `--race` und `--no-race` erzwingen die Entscheidung, falls die Automatik nicht klar ist.

### Manuelle Aktivitätsnotizen

`fill` fragt für jede einer Garmin-Aktivität zugeordnete Planzeile nach einer optionalen Notiz. Wenn für eine geplante Einheit keine Garmin-Aktivität gefunden wurde, kann ebenfalls eine Notiz zum ausgefallenen Training hinterlegt werden. Die Abfrage zeigt Datum und geplante Einheit:

```text
Zeile 8 · 2026-05-23 · Plan: Brühler Stadtlauf 5km
Garmin: Brühl Laufen (5,13 km)
Notiz [Enter=überspringen/beibehalten, -=löschen]:
```

- Eine kurze Notiz wird in Spalte **D** in einer eigenen Zeile angehängt, ohne Präfix, kursiv in Arial.
- Bei einer geplanten Einheit ohne Garmin-Ergebnis wird die Notiz als Eintrag in Spalte **D** gespeichert.
- **Enter** überspringt die Notiz bzw. behält eine vorhandene Notiz bei.
- `-` löscht eine vorhandene Notiz.
- Erkannte manuelle Notizen bleiben beim Neuaufbau des Ergebnisses erhalten.

Bei Wettkämpfen sind nur die Ergebniswerte fett. Bei Intervallen werden die einzelnen Split-Zeilen hervorgehoben; Ein- und Auslaufen bleiben normal. Alle übrigen Ergebnisbereiche bleiben normal formatiert.
Intervalle, Minutenläufe, gesteigerte Dauerläufe und Wettkämpfe verwenden für einzelne Garmin-Laps dieselbe `Splits:`-Struktur.
Mehrzeilige Ergebnisse aktivieren den Textumbruch und passen bei Bedarf die Zeilenhöhe an, damit Notizen sichtbar sind.

Für nicht-interaktive Läufe lassen sich die Abfragen mit `--no-note-prompt` überspringen. `--notes` (Alias `--race-note`) wendet eine gemeinsame Notiz nur auf Wettkampf-Zeilen an:

```powershell
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 21 --no-note-prompt
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 53 --notes "lief gut"
```

Eine neue Notiz ergänzt beziehungsweise ersetzt die erkannte vorhandene Notiz.

### Backup / Dry-Run

- `--dry-run` zeigt alle geplanten Zelländerungen und schreibt nichts.
- Ohne `--no-backup` wird vor dem Schreiben eine Kopie `<name>_backup_<Zeitstempel>.xlsx` angelegt (bei `--output` wird eine vorhandene Zieldatei gesichert).

Beispielausgabe:

```text
MODE      WRITE
BRANCH DECISIONS
  #1 week=53 scenario=race (race activity: Silvesterlauf 2026)
CHANGES   4 cell(s)

ROW  COL  OLD                          NEW                          REASON
 53  D    Wenn kein Wettkampf: 10km~  10,02 km · 4:50/km · HF 1~  alternative
 54  D    (kann auch mit GPS gemach~  Silvesterlauf 2026 · 10,0~  alternative
BACKUP    ..._backup_20261220_161734.xlsx
OK        wrote 4 cell(s)
```

## Sicherheit

Das Tool nutzt einen inoffiziellen Garmin-Connect-Client. Credentials und MFA-Code gehen HTTPS direkt an Garmin. Der Refresh-Token in `.garmin/garmin_tokens.json` entspricht einem Passwort: nicht teilen, nicht committen.

Die Backup-Dateien und `output/garmin/` enthalten Trainingsdaten und sind gitignoriert (`output/`).

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
