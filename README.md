# finance

Ein persönliches Haushaltsbuch für das iPhone ab iOS 17. Die deutschsprachige SwiftUI-App führt Einnahmen und Ausgaben in Euro und zeigt den Saldo über alle erfassten Buchungen. Sie funktioniert offline. Buchungen und importierte Belege werden im App-Speicher des Geräts gespeichert.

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
