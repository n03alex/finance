# finance

## Windows-App (empfohlen für Windows)

**[Windows-Builds öffnen](https://github.com/n03alex/finance/actions/workflows/windows.yml)**

Eine eigenständige deutschsprachige Desktop-App für Windows 10/11 (64 Bit, x64). Einnahmen und Ausgaben, Cent-genaue Euro-Beträge, Datum, Beschreibung, unveränderliche Buchungs-IDs, Suche, Monatsfilter, Bearbeiten/Löschen sowie mehrere Bilder und PDF-Belege (bis 20 MB je Datei). Die App benötigt nach dem Download kein Internet, kein Benutzerkonto und keine separat installierte Python-Laufzeit.

### So startest du Finance

1. Im GitHub-Reiter **Actions → Windows Finance** den jüngsten erfolgreichen Lauf öffnen.
2. Unter **Artifacts** das Paket **Finance-Windows-x64** herunterladen und vollständig entpacken.
3. `Finance.exe` starten. Ein Installer oder Administratorrechte sind nicht nötig. Die EXE ist nicht digital signiert; Windows kann deshalb eine Sicherheitswarnung anzeigen. Nur aus diesem Repository beziehen.

Die App speichert Buchungen und Belege in `%LOCALAPPDATA%\\Finance\\finance.sqlite3`, getrennt von der EXE. Beim Update die App schließen und die EXE ersetzen. Daten und Backups sind nicht zusätzlich durch ein App-Passwort verschlüsselt. Sie werden nicht an GitHub gesendet. Beim Öffnen eines Belegs wird für das Standardprogramm eine temporäre Kopie erzeugt; beim normalen Schließen werden die temporären Dateien soweit möglich entfernt. 

Über **Backup exportieren** alle Buchungen einschließlich Belegen als JSON sichern. Die Windows-App kann auch vorhandene Finance-JSON-Backups der Web-App importieren. Bestehende Buchungen mit identischer ID werden dabei nicht überschrieben; es gibt keine automatische Synchronisierung.

### Sicherheit und Grenzen

Die App speichert Daten lokal in SQLite. Sie verwendet parametrisierte SQL-Abfragen, atomare Exporte, geschützte Datenbank- und SQLite-Hilfsdateien, Größen- und Strukturprüfungen für JSON-Backups sowie eine einfache Dateikopfprüfung für Belege. Eine aussagekräftige Dateiendung allein reicht nicht aus. Beim Löschen überschreibt SQLite gelöschte Inhalte in normalen Tabellen, soweit dies vom Datenbankmechanismus unterstützt wird; dies ist keine Garantie für spurenfreie Löschung auf Datenträgern, in Backups oder in bereits erstellten Kopien.

Je Beleg sind bis zu 20 MB, je Buchung insgesamt bis zu 100 MB zulässig. JSON-Backups sind auf 256 MiB beschränkt, um Speicherüberlastung zu begrenzen. Größere Datenbanken bei komplett geschlossener App über den vollständigen Datenordner separat und geschützt sichern. Alte Belege mit unpassender Dateisignatur werden nicht automatisch gelöscht, können aber beim erneuten Speichern oder Öffnen abgelehnt werden.

Der Windows-Workflow enthält automatisierte Security-Regressionstests (SQL-Injection, manipulierte JSON-Daten, ID-Kollisionen, übergroße Eingaben, Dateiverknüpfungen, Pfade, Dateitypen, Datenbankintegrität) und prüft die installierten Python-Build-Pakete mit pip-audit auf bekannte Schwachstellen. Die verwendeten GitHub Actions sind auf feste Commit-SHAs referenziert; PyInstaller ist auf eine gepatchte Version aktualisiert. Der Windows-Build verwendet Python 3.14.11 und das offizielle SQLite-3.55.0-Windows-DLL, dessen SHA3-256-Prüfsumme vor der Installation auf dem isolierten CI-Runner geprüft wird. Der Selbsttest der fertigen EXE bestätigt beide Laufzeitversionen.

Die lokale Datenbank und JSON-Backups sind weiterhin nicht verschlüsselt, die EXE ist nicht digital signiert, und die App sollte **nicht als Administrator** ausgeführt werden. Die Dateikopfprüfung ersetzt keinen Schadsoftware-Scanner. Bilder und PDFs werden beim Öffnen in das Standardprogramm des Betriebssystems übergeben; nur vertrauenswürdige Dokumente öffnen. Automatisierte Tests und ein Abhängigkeits-Scan sind kein Nachweis vollständiger Lückenfreiheit.

### Windows-Entwicklung

```powershell
$env:PYTHONPATH = "Windows"
python -m unittest discover -s Windows/tests -p 'test_*.py' -v
python Windows/tests/ui_smoke.py
python Windows/finance.py
```

Der Windows-Workflow prüft die Datenbank, Import/Export und die Oberfläche und verpackt die App mit PyInstaller zu einer portablen EXE. Anschließend wird die fertige EXE getestet. Die ZIP-Artefakte sind 30 Tage verfügbar; bei diesem öffentlichen Repository sind sie auch für andere angemeldete GitHub-Nutzer zugänglich. Sie enthalten ausschließlich die App, keine persönlichen Finanzeinträge. Der Workflow ist manuell erneut startbar.

## Web-App für das iPhone (PWA)

[Finance öffnen](https://n03alex.github.io/finance/)

Die Web-App erfasst Einnahmen und Ausgaben, Berechnungen in Euro, Beschreibungen, Datum, eindeutige Buchungs-IDs sowie Bilder und PDF-Belege. Buchungen lassen sich suchen, bearbeiten und löschen. Die App speichert Daten einschließlich Belegen über IndexedDB auf dem Gerät. Sie funktioniert nach dem ersten vollständigen Laden auch offline. Ein JSON-Backup exportiert alle Buchungen einschließlich Belegen und kann auf einem anderen Gerät importiert werden. Beim Import bleiben vorhandene Buchungen mit derselben ID erhalten.

### Installation

Öffne die veröffentlichte App in Safari auf dem iPhone. Wähle im Teilen-Menü **Zum Home-Bildschirm hinzufügen** und gegebenenfalls **Als Web-App öffnen**. Starte die App über das neue Symbol. Lege deine erste Buchung in der installierten App an.

Die App hat keinen Server für persönliche Finanzdaten. Backups enthalten die Buchungsdaten und Belege unverschlüsselt; bewahre sie sicher auf. Website-Daten und installierte Web-Apps können gelöscht werden. Exportiere regelmäßig ein Backup.

### GitHub Pages

Unter **Settings → Pages** die Veröffentlichungsquelle **Deploy from a branch**, Branch **main** und Ordner **/docs** wählen. Die PWA enthält keine externen Abhängigkeiten und nutzt relative URLs. Bei Änderungen am App-Code sollte die Cache-Version in `docs/sw.js` erhöht werden. Lokal lässt sie sich über einen HTTP-Server testen, z. B. `python3 -m http.server 8000` und dann die Seite `http://localhost:8000/docs/`.

## Native SwiftUI-App

Ein persönliches Haushaltsbuch für das iPhone ab iOS 17. Die deutschsprachige SwiftUI-App führt Einnahmen und Ausgaben in Euro und zeigt den Saldo über alle erfassten Buchungen. Sie funktioniert offline. Buchungen und importierte Belege werden im App-Speicher des Geräts gespeichert.

## Native App ohne eigenen Mac bauen

Der GitHub-Actions-Workflow [iPhone IPA](../../actions/workflows/ipa.yml) erstellt eine unsignierte IPA für echte iPhones (ARM64, iOS 17 oder neuer). Über **Actions → iPhone IPA → Run workflow** kann der Build erneut gestartet werden. Nach einem erfolgreichen Lauf das Artefakt **Finance-unsigned-IPA** öffnen, ZIP-Datei entpacken und die Datei `Finance-unsigned.ipa` verwenden. Die Build-Artefakte sind sieben Tage verfügbar; bei diesem öffentlichen Repository sind sie auch für andere angemeldete GitHub-Nutzer zugänglich. Sie enthalten keine persönlichen Finanzdaten.

**Wichtig:** iOS installiert keine unsignierte IPA direkt aus der Dateien-App. Die IPA muss vor dem Installieren mit einem für das Gerät geeigneten Apple-Zertifikat und Provisioning-Profil signiert werden (z. B. über eine Sideloading-Lösung). Für den offiziellen TestFlight-Weg ist ein eigener, entsprechend signierter und zu App Store Connect hochgeladener Build notwendig. Die IPA ist nicht mit der PWA verknüpft; deren gespeicherte Buchungen werden nicht automatisch übernommen.

## Auf dem iPhone starten

1. Dieses Repository auf einem Mac mit Xcode 16 oder neuer klonen und `Finance.xcodeproj` öffnen.
2. Das Schema **Finance** und als Ziel das eigene iPhone auswählen. Zum Ausprobieren reicht auch ein iPhone-Simulator.
3. Für das eigene Gerät im Target **Finance** unter **Signing & Capabilities** das eigene Team wählen. Falls Xcode eine bereits belegte Bundle-ID meldet, dort einen eigenen eindeutigen Bundle Identifier setzen.
4. Mit **⌘R** bauen und starten. Falls das iPhone dazu auffordert, den Entwicklermodus aktivieren.

## Eine Buchung erfassen

- Über **+** eine Einnahme oder Ausgabe anlegen, den positiven Betrag eingeben und das Datum wählen. Beträge wie `12,50` werden centgenau gespeichert.
- Eine Beschreibung ergänzen. Unter **Belege** Fotos aus der Fotomediathek oder Bilder und PDFs aus der Dateien-App hinzufügen. Mehrere Belege pro Buchung sind möglich, jeweils bis zu 20 MB.
- **Speichern** aktualisiert die Übersicht. Antippen einer Buchung öffnet die Details mit Belegvorschau und kopierbarer Buchungs-ID (UUID).
- Über **Bearbeiten** lassen sich Angaben ändern und Belege hinzufügen oder entfernen. Die ID bleibt gleich. Beim bestätigten Löschen einer Buchung werden auch ihre Belege entfernt.

## Prüfung

Der Workflow **iOS** baut das Xcode-Projekt für den iOS-Simulator und prüft Betragseingabe sowie Speichern, erneutes Laden, Bearbeiten und Löschen mit SwiftData. Die Tests verwenden ausschließlich temporäre Testdaten.
