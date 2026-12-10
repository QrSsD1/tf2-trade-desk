# Sicherheit und Veröffentlichung

## Sichere Nutzung

- Lokal über `Starten.cmd` ausführen. Keine Portfreigabe und keinen öffentlichen Tunnel für diese persönliche Desktop-App einrichten.
- Steam- und Händleranmeldungen nur auf den Originaldomains abschließen. Passwörter und Steam-Guard-Codes gehören nicht in Issues, Quelltext oder API-Key-Felder.
- Jeder Handel wird vom Nutzer auf der Originalseite geprüft und bestätigt. Referenzpreise, Margen und Bestände sind Momentaufnahmen, keine garantierten Auszahlungen.
- Regelmäßig Abhängigkeiten aktualisieren und Tests ausführen. API-Limits und Anbieterbedingungen beachten; Anmeldung garantiert keinen automatisierten Zugang.

## GitHub-Paket erstellen

```powershell
python tools/prepare_release.py --output C:/Temp/tf2-github-ready.zip
```

Das Werkzeug verwendet `release-files.json` als ausdrückliche Dateiliste, verweigert Symlinks, prüft typische Geheimnismuster sowie die aktuell lokal gespeicherten API-Key-Werte und erstellt ein ZIP ohne Laufzeitdaten. Befunde nennen Datei, Zeile und Kategorie, niemals den gefundenen Wert. Das Ziel muss außerhalb der Quelldateien liegen und darf noch nicht existieren.

```powershell
python tools/prepare_release.py --check
python -m unittest -q
```

`--check` prüft die freigegebenen Quelldateien, die gespeicherten Prüfsummen und, falls Git vorhanden ist, die Dateien im Git-Index. Nach einer Quelltextänderung `python tools/prepare_release.py --refresh-checksums` ausführen und die aktualisierte `SHA256SUMS` mit einchecken. Im ZIP beziehen sich die Prüfsummen auf die dort enthaltenen Dateibytes. Neue Quelldateien erst nach Prüfung der Dateiliste hinzufügen. Vor jedem Push zusätzlich `git diff --cached --stat` und den vollständigen vorgemerkten Diff prüfen. `.gitignore` schützt keine bereits getrackten Dateien. Die automatischen Prüfungen ergänzen die manuelle Kontrolle und erkennen nicht jeden möglichen Schlüssel oder personenbezogenen Inhalt.

Nicht veröffentlichen: `.market-browser/`, `.env*`, `keys.dat`, `.streamlit/secrets.toml`, lokale Agent-Konfiguration, reale Inventarexporte, Logs, private Screenshots, Cache, virtuelle Umgebungen oder Kopien dieser Daten. Das ZIP enthält eine Dateiliste mit SHA-256-Prüfsummen.

Die drei freigegebenen README-Bilder zeigen Beispieldaten und dürfen keine PNG-Metadaten enthalten. Vor einer Aktualisierung auch den sichtbaren Bildinhalt auf private Daten prüfen.

## Falls später ein Geheimnis veröffentlicht wird

Den betroffenen Schlüssel beim Anbieter widerrufen/ersetzen bzw. die Sitzung beenden; anschließend aktuelle Dateien und gegebenenfalls Git-Historie bereinigen. Ein Löschen im letzten Commit allein beseitigt frühere Kopien nicht. Sicherheitsprobleme ohne Schlüssel, Cookies oder personenbezogene Daten melden; Details zu aktiven Zugangsdaten nicht in öffentliche Issues schreiben.
