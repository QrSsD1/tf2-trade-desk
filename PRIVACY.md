# Datenschutz und lokale Daten

Diese Hinweise beschreiben die lokale Desktop-App, keine öffentlich gehostete Mehrbenutzer-Plattform. Stand: 9. Dezember 2026.

## Welche Daten die App verarbeitet

- **Screenshots und OCR:** Das eingefügte Bild wird an den lokalen Streamlit-Prozess übertragen. OCR und Bildvergleich laufen auf diesem Rechner. Die Online-Suche verwendet den ausgewählten Itemnamen und gegebenenfalls erkannte Qualitäts-, Killstreak- oder Effektmerkmale. Das Bild und die erkannten Textzeilen bleiben lokal und können während der Sitzung im Arbeitsspeicher liegen. Betriebssystem, Browser oder Crashberichte können zusätzliche Kopien halten.
- **Online-Abfragen:** PriceDB (pricedb.io / sku.pricedb.io) erhält Itemnamen, SKUs und Abfragen für Katalog, Effekte und Referenzpreise. Preisabfragen gehen an everyday.tf, stntrading.eu, scrap.tf und mit dem jeweiligen Zugangsschlüssel an die APIs von Crate.tf und backpack.tf. Diese Anbieter sehen technisch unter anderem deine IP-Adresse und die angefragten URLs. Die Oberfläche zeigt an, welche Angebote automatisch geladen wurden und welche du auf der Marktplatzseite prüfen kannst.
- **Inventar:** SteamID, öffentliche Profilinformationen, Itembeschreibungen, Asset-IDs und Mengen werden eingelesen. Die lokale aktive SteamID kann unter Windows aus der Steam-Registrierung vorgeschlagen werden. Steam erhält die Profil-/Inventarabfrage, ggf. den Steam-Web-API-Key. Die SteamID kann auch für Händler-Inventaransichten verwendet werden. Inventardaten werden von der App nicht als dauerhafte Inventardatei gespeichert, bleiben aber in Sitzung und Abrufcache im RAM. Importierte Dateien verbleiben zusätzlich dort, wo du sie selbst gespeichert hast.
- **API-Schlüssel:** Eingetragene Schlüssel werden lokal gemerkt. Standardpfad: `%LOCALAPPDATA%/TF2TradeDesk/keys.dat` unter Windows; sonst `~/.config/TF2TradeDesk/keys.dat` (abhängig von Umgebungsvariablen). Windows verwendet DPAPI; andere Betriebssysteme speichern Base64-kodiertes JSON mit Dateirechten 0600, ohne Verschlüsselung. `TF2_KEYS_FILE` kann den Speicherort ändern. Das Release-Werkzeug prüft auch die aktuell dort gespeicherten Werte, ohne sie auszugeben. Schlüssel werden nur an ihre vorgesehenen APIs gesendet. **Base64 ist keine Verschlüsselung.**
- **Handelsbrowser:** Ein eigenes Browserprofil unter `.market-browser/` speichert Cookies, Anmeldungen, Browserdaten und ggf. weitere Daten entsprechend den Einstellungen von Chrome/Edge. Die Websites und Steam verarbeiten Anmeldungen nach ihren eigenen Datenschutzinformationen. Die App kopiert keine Sitzungen aus deinem normalen Browser. Auch manuell geöffnete Links zu Quicksell.store, Marketplace.tf und Mannco.store führen zu eigenständigen Drittanbietern.
- **Spielressourcen:** Für deutsche Namen kann die App lokal installierte Steam-Bibliotheken und TF2-Sprachdateien lesen. `TF2_GAME_DIR` bezeichnet den Ordner `Team Fortress 2`. Ohne lokale Sprachdateien stehen englische Namen und eine online geladene Effektliste zur Verfügung. Ein vorhandener alter lokaler Übersetzungskatalog wird weiter unterstützt, aber nicht mit veröffentlicht.
- **Cache und Telemetrie:** Heruntergeladene öffentliche Itembilder liegen in `.cache/icons/`. Die App enthält keine eigene Analytik und deaktiviert die Streamlit-Nutzungsstatistik in der mitgelieferten Konfiguration. Browser, Drittanbieter und Abhängigkeiten können eigene Verarbeitung vornehmen. Netzwerk- und Sitzungsdaten werden im RAM zwischengespeichert.

## Daten entfernen

1. In den Einstellungen **Gespeicherte Schlüssel löschen** wählen; alternativ die oben genannte Schlüsseldatei bei geschlossener App entfernen.
2. Auf Handelsseiten und Steam abmelden. App und Handelsbrowser vollständig schließen; danach `.market-browser/` entfernen, wenn auch das lokale Profil gelöscht werden soll. Bei vermutetem Sitzungsdiebstahl zusätzlich die Sitzungen bei Steam/den Anbietern widerrufen.
3. `.cache/` kann bei geschlossener App entfernt werden. Die App lädt benötigte öffentliche Daten erneut.
4. App/Browser beenden, um ihre Arbeitsspeicher-Sitzungen zu schließen. Eigene Screenshots, Downloads, Backups und Betriebssystemdateien separat prüfen.

## Grenzen

Die App ist für die Nutzung durch eine Person auf ihrem eigenen Rechner vorgesehen und bindet standardmäßig an `127.0.0.1`. Nicht ungeprüft öffentlich hosten: Nutzertrennung, Zugriffsschutz, Löschprozesse und betreiberspezifische Datenschutzhinweise sind dafür nicht implementiert. Diese technische Dokumentation ist keine Bescheinigung vollständiger DSGVO-Konformität. Für den eigenen Betrieb gelten außerdem die Bedingungen und API-Regeln der Drittanbieter.
