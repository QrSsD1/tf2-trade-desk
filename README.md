# Trade Desk · TF2-Preisvergleich

Eine lokale App für Team Fortress 2, die dir zeigt, **wo du ein Item am günstigsten kaufst und am teuersten verkaufst**. Sie vergleicht die Angebote mehrerer Handelsseiten in Keys und Refined Metal, sucht im ganzen Katalog nach Kauf-und-Verkauf-Paaren mit Gewinn und prüft dein Inventar auf gute Verkaufschancen.

**Wichtig vorweg:** Die App liest nur. Sie kauft, verkauft und tauscht nie von selbst. Jedes Angebot öffnet sie auf der Originalseite, dort bestätigst du den Tausch selbst. Alle Preise sind Momentaufnahmen und keine Gewinnzusage.

Start: `Starten.cmd` doppelklicken (siehe „Start unter Windows“ weiter unten). Die App öffnet sich im Browser.

## Einblick in die App

Die Screenshots zeigen die App mit Beispieldaten. Weitere Ansichten findest du unter [Mein Inventar](#3-mein-inventar-verkaufschancen-für-deine-items) und [Robo-Teile verkaufen](#4-robo-teile-verkaufen-alle-robot-parts-auf-einmal).

![Preisvergleich für ein Tour of Duty Ticket mit Marktwert, günstigstem Kaufpreis und höchstem Ankaufgebot](docs/screenshots/preisvergleich.png)

## Inhalt

1. [Begriffe kurz erklärt](#begriffe-kurz-erklärt)
2. [Die vier Bereiche](#die-vier-bereiche): Preisvergleich, Profit-Scanner, Mein Inventar, Robo-Teile verkaufen
3. [Einstellungen](#einstellungen)
4. [Märkte, Handelsbrowser und Anmeldung](#märkte-handelsbrowser-und-anmeldung)
5. [Automatische Helfer](#automatische-helfer): Schutz vor Sperren, Ton, Schlüssel merken
6. [Was das Tool nicht tut](#was-das-tool-nicht-tut)
7. [Technische Details und Sonderfälle](#technische-details-und-sonderfälle)

## Begriffe kurz erklärt

| Begriff | Bedeutung |
|---|---|
| **Key** | Der Mann Co. Supply Crate Key, die Haupt-Handelswährung in TF2. |
| **Ref / Refined Metal** | Kleine Währung. 1 Ref = 3 Reclaimed = 9 Scrap. Die App rechnet intern in Scrap und zeigt Ref (z. B. 0,11 Ref = 1 Scrap). |
| **Verkaufsangebot (Ask)** | Jemand will das Item **verkaufen**. Du **kaufst** dort. |
| **Kaufgebot / Ankauf (Bid)** | Jemand will das Item **kaufen**. Du **verkaufst** dort. |
| **Spanne / Gewinn** | Unterschied zwischen dem Preis, zu dem du irgendwo kaufst, und dem Preis, zu dem du woanders verkaufst, nach Abzug eines Puffers. |
| **Puffer** | Sicherheitsabzug pro Stück, damit kleine Preisschwankungen den Gewinn nicht auffressen. |
| **Variante / SKU** | Das genaue Item mit Qualität, Effekt und Eigenschaften. „Strange Professional Killstreak Rocket Launcher“ und „Rocket Launcher“ sind verschiedene Varianten mit verschiedenen Preisen. Die SKU ist ihr Code, z. B. `205;11;kt-3`. |
| **Referenzpreis / Katalogpreis** | Ein Richtwert von PriceDB (stammt von backpack.tf). Er hilft bei der Auswahl und bei der Schätzung des Marktwerts, ist aber **nie** ein echtes Angebot. |
| **Bestand / Ankaufkapazität** | Wie viele Stück ein Verkäufer wirklich hat bzw. ein Käufer noch abnehmen will. Nur bestätigte Mengen zählen. |
| **Handelsbrowser** | Ein eigenes Chrome- oder Edge-Fenster der App (Ordner `.market-browser`). Die App liest darüber angemeldete Seiten wie STN.Trading und scrap.tf. Angebote öffnen sich standardmäßig als Tab in deinem normalen Browser, nicht hier. |
| **Unusual / Effekt** | Item mit Partikeleffekt. Der Effekt bestimmt den Preis, deshalb muss er feststehen. |
| **Killstreak (Basis / Specialized / Professional)** | Waffen mit Killstreak-Set. Die Stufe gehört zur Variante. **Sheen** und **Killstreaker** sind Zusatzeffekte, die den Preis erhöhen können. |
| **Festivized, Strange, Australium …** | Weitere Eigenschaften, die die Variante ändern. |

## Die vier Bereiche

Oben in der App wählst du den Bereich.

### 1. Preisvergleich: ein einzelnes Item prüfen

**Wofür:** Du willst wissen, was ein Item wert ist und wo du es am besten kaufst oder verkaufst.

**So geht es:**
- **Item finden** – drei Wege:
  - **Screenshot:** Bild per Datei, Ziehen oder Strg + V einfügen (PNG, JPG, WebP bis 15 MB). Die App liest Namen, Qualität und Effekt lokal auf deinem PC, auch deutsche Itemnamen. Bei Unusuals wählst du den Effekt aus, wenn er nicht erkannt wurde.
  - **Itemname:** englischen Namen eingeben. Für Killstreak-Waffen gibt es die Auswahl **Killstreak** oder du schreibst die Stufe in den Namen, auch abgekürzt: `pro ks Rocket Launcher`, `spezialised Brass Beast`, `Strange Professional Killstreak Black Box`. Gibst du nur den Waffennamen ein, werden die Killstreak-Versionen mitgesucht.
  - **Schnellauswahl:** drei Klicks für häufige Items (Sapped Splitting Headache, Tour of Duty Ticket, Key).
- **Itemvariante wählen**, falls es mehrere Treffer gibt, und die **Anzahl** eintragen.
- **Preise aktualisieren** holt alles neu. **Angebotsalter höchstens** blendet Angebote aus, die länger nicht aktualisiert wurden (Standard 72 Stunden).

**Was du siehst:**
- **Geschätzter Marktwert:** Mitte zwischen PriceDB-Ankauf und -Verkauf.
- **Du kaufst ab:** das günstigste passende Verkaufsangebot (Button **Zum günstigsten Angebot**).
- **Beim Sofortverkauf erhältst du:** das höchste Kaufgebot (Button **Zum höchsten Gebot**).
- **Alle passenden Angebote:** alle Händler nach Preis sortiert, umschaltbar zwischen Kaufen und Verkaufen.
- **Alle Märkte im Überblick:** eine Zeile pro Markt mit Status, Anzahl Angebote, dem Grund, falls nichts gelesen wurde, und einem Link zum Item auf dem Markt.
- **Preisquellen und Kurs:** die Originalwerte von PriceDB und der verwendete Key-Kurs.

Die Buttons öffnen das Angebot als neuen Tab in deinem aktuellen Browser, mit dem Steam-Handelslink des Händlers, wenn er bekannt ist.

### 2. Profit-Scanner: Kauf-und-Verkauf-Paare finden

**Wofür:** Du willst, dass die App von selbst Items findet, die du bei einem Markt günstig kaufen und bei einem anderen teurer verkaufen kannst.

**Zwei Suchearten:**
- **Alle Items durchsuchen:** geht den ganzen Katalog (rund 95.000 Varianten) im Hintergrund durch, ordnet die Items nach „wird gerade gehandelt“ und zeigt Treffer schon während des Scans. Du kannst die Seite währenddessen benutzen. **Scan anhalten** und **Fortsetzen** behalten die Ergebnisse. Sind alle Märkte gerade gesperrt, wartet der Scan von selbst und macht danach weiter. Am Ende spielt ein Ton.
- **Schnellscan (Auswahl):** prüft pro Klick einen kleinen Teil des Katalogs (bis 100 Items), mit **Nächste Items prüfen** geht es weiter. Dort kannst du eigene Items eintragen, die zuerst geprüft werden.

**Die Felder:**

| Feld | Bedeutung |
|---|---|
| **Budget in Keys** | So viel willst du höchstens pro Paar ausgeben. Teurere Items werden übersprungen, und die Menge richtet sich nach dem Budget. |
| **Mindestgewinn pro Stück (Ref)** | Kleinster Gewinn pro Stück (nach Puffer), der noch angezeigt wird. |
| **Puffer pro Stück (Ref)** | Sicherheitsabzug pro Stück vom Gewinn. |
| **Kategorie** | Alle, Unusuals, Killstreak-Waffen (alle Stufen oder einzeln: Professional, Specialized, Basis) oder Andere Items. Kits und Fabricators zählen nicht als Waffe. |
| **Mindestspanne (%)** | Gewinn im Verhältnis zum Kaufpreis. 10 % heißt: bei 10 Ref Einsatz mindestens 1 Ref Gewinn. |
| **Angebotsalter höchstens** | Nur Angebote, die in dieser Zeit aktualisiert wurden. |
| **Katalogpreis höchstens so alt** (Alle Items) | Items, deren Richtpreis älter ist, werden kaum gehandelt und übersprungen. |
| **Wie viele Items durchsuchen** (Alle Items) | 100 bis 2.500 oder alle passenden. Ungefähr 4 Sekunden pro Item. |
| **Items pro Durchlauf** (Schnellscan) | Wie viele Items ein Klick prüft. |
| **Bestimmte Items zusätzlich prüfen** (Schnellscan) | Ein vollständiger englischer Variantenname pro Zeile. |

**Was ein Treffer ist:** Für **dieselbe exakte Variante** gibt es ein echtes Verkaufsangebot (dort kaufst du) und ein echtes Kaufgebot eines **anderen** Händlers (dort verkaufst du), beide mit bestätigter Menge. Ein Richtpreis ersetzt nie einen echten Käufer.

**Jeder Treffer zeigt:** Kaufpreis und -markt, Verkaufspreis und -markt, Spanne nach Puffer in Ref und %, die höchstmögliche Menge. Mit **Geplante Stückzahl** rechnest du den Gewinn für deine Menge. Die Buttons **Kaufangebot öffnen**, **Verkaufsangebot öffnen** und **Beide Angebote neu prüfen** kontrollieren vorher beide Originalangebote erneut und öffnen nichts, wenn sich Preis oder Bestand geändert haben. Unter **Geprüfte Items und Quellen** steht, was durchsucht wurde und welche Quelle ausgefallen ist.

### 3. Mein Inventar: Verkaufschancen für deine Items

![Tabellenansicht eines Beispielinventars mit Stückzahlen, Handelbarkeit und geschätzten Marktwerten](docs/screenshots/inventar.png)

**Wofür:** Du willst wissen, welche deiner Items du gerade besonders gut verkaufen kannst.

**So geht es:**
1. **TF2-Inventar einlesen** (deine SteamID wird vorgeschlagen, oder Profillink / SteamID64 eingeben). Das Inventar muss öffentlich sein oder im Handelsbrowser bei Steam angemeldet. Mit dem **Steam-Web-API-Schlüssel** (Einstellungen) geht es über die offizielle Schnittstelle mit eigenem Limit.
2. Blockiert Steam (Antwort „null“, Limit 429), hilft der Bereich **Steam blockiert? Inventar aus deinem Browser einfügen**: Link im eigenen Browser öffnen, Text kopieren, in die App einfügen. Dann sendet die App nichts an Steam.
3. **Alle meine Items** erscheinen standardmäßig als **Bildraster wie im TF2-Rucksack**: kleine Item-Bilder mit Rahmen in der Qualitätsfarbe, der Stückzahl unten rechts, nicht handelbare Items abgedunkelt mit dem Hinweis „nicht handelbar“. **Fährst du mit der Maus über ein Item**, erscheint eine Karte mit Name (in der Qualitätsfarbe), Typ, Anzahl, Status, geschätztem Marktwert, allen Beschreibungszeilen (Sheen, Killstreaker, Farbe, Spells und so weiter) und der SKU. **Klick** wählt ein Item aus oder ab, **Umschalt + Klick** wählt einen Bereich, **Doppelklick** öffnet den Preisvergleich für das Item. Über **Ansicht** wechselst du zur **Tabelle**: jede Variante mit Anzahl, Status (Handelbar, Nicht handelbar, Manuell prüfen, Nicht zugeordnet), geschätztem Marktwert pro Stück und insgesamt in Ref, Zusatzmerkmalen (Sheen, Killstreaker, Farbe) und SKU. Oben stehen der geschätzte Gesamtwert deines Inventars und die Zahl der nicht handelbaren Items. Mit **Item suchen** (Name, SKU, Merkmal), **Zeigen** (Alle, Handelbar, Nicht handelbar, Unusuals, Killstreak-Waffen, Manuell prüfen) und **Sortieren** (Inventar-Reihenfolge, Wert pro Stück, Gesamtwert, Name, Anzahl) grenzt du beide Ansichten ein. In der Tabelle sortiert zusätzlich ein Klick auf die Spaltenüberschrift.
   - **Woher die Bilder kommen:** Der Browser lädt sie direkt von Valves Bild-Servern (`community.cloudflare.steamstatic.com`) anhand der Bildkennung aus der Steam-Beschreibung deiner Items; dabei werden keine Kontodaten gesendet. Fehlt die Kennung (z. B. bei manchen Importen), zeigt die App das Standardbild des Items aus Valves Item-Schema (`media.steampowered.com`), sonst den Namen. Items mit Farbe, Spell oder Effekt zeigen dann das Grundbild.
4. **Items auswählen:** Im Bildraster per Klick, in der Tabelle in der Spalte **Auswählen** per Haken. **Alle angezeigten auswählen** hakt alles an, was der Filter zeigt, **Auswahl leeren** nimmt alle Haken weg. Die Auswahl bleibt beim Filtern erhalten. Darunter steht, wie viele Varianten und Stück ausgewählt sind und was sie ungefähr wert sind.
5. **Stückzahl festlegen:** Unter **Ausgewählt** steht pro ausgewähltem Item eine Zeile mit Name, Anzahl im Inventar, einem **Zahlenfeld für die Stückzahl** (Standard 1, höchstens so viele, wie du hast) und dem Knopf **Max**, der alle vorhandenen Stück einträgt. Hast du z. B. 7 Kisten, wählst du 1 bis 7 oder klickst auf **Max** für alle 7. **Alle auf Max** und **Alle auf 1** setzen die Menge für alle ausgewählten Items auf einmal. Die Zeile darunter zeigt, wie viele Stück von wie vielen gewählt sind und was sie ungefähr wert sind.
6. **Was du mit der Auswahl tun kannst:**
   - **Auswahl auf Verkaufschancen prüfen (n):** sucht für jedes angehakte Item die Ankaufgebote **für die gewählte Stückzahl**. Nimmt der höchste Käufer weniger Stück ab, als du verkaufen willst, wird der Rest auf die nächsten Käufer verteilt (höchstes Gebot zuerst). Oben steht der **Erlös der gewählten Mengen**; Stücke ohne bestätigten Käufer fehlen dort und werden ausdrücklich genannt.
   - **Ergebniskarten:** Jede Karte beginnt mit der gewählten Menge und hat ein eigenes Zahlenfeld mit **Max**. Sie zeigt den Erlös für die Menge, bei mehreren Käufern ein Ausklappfeld **So verteilst du n Stück auf k Käufer** (Käufer, Quelle, Stück, Preis, Summe, Links zu den weiteren Angeboten). **Verkaufsangebot prüfen und öffnen** prüft das höchste Gebot für die Stückzahl, die dieser Käufer abnimmt, erneut und öffnet es; die weiteren Käufer öffnest du über ihre Links und prüfst sie dort selbst.
   - **Abarbeiten: ein Item nach dem anderen:** Nach der Verkaufsprüfung steht über den Ergebnissen eine Liste mit **allen geprüften Items** (Status, Stück, bestes Gebot, Erlös, Käufer; ein ▶ zeigt das aktuelle Item) und darunter die Karte des aktuellen Items. Mit **◀ Voriges**, **Nächstes ▶**, **Nächstes offenes Item** oder der Auswahlliste **Item** springst du zu jedem anderen Item, ohne neu auszuwählen. Wird ein Angebot geöffnet, steht das Item auf **◐ geöffnet**; **Als verkauft markieren und weiter** setzt es auf **✓ verkauft** und springt zum nächsten offenen Item, **Wieder auf offen setzen** nimmt die Markierung zurück. Der Fortschrittsbalken zeigt „n von m als verkauft markiert“. Die Markierungen sind nur eine Merkhilfe für diese Sitzung; verkauft wird auf der Originalseite. Ein neuer Scan beginnt eine neue Liste.
   - **Preise vergleichen (kaufen und verkaufen):** pro ausgewähltem Item ein Knopf in der Mengenzeile. Er öffnet den Bereich Preisvergleich für genau dieses Item, **mit der gewählten Stückzahl** in „Anzahl“ und einem Knopf **Max (n)** für alles, was du hast. Oben im Preisvergleich steht eine Leiste **Aus deiner Auswahl: Item 2 von 7** mit **◀ Voriges Item**, **Nächstes Item ▶** (springt mit der jeweils gewählten Menge zum nächsten ausgewählten Item, am Ende wieder zum ersten) und **← Zurück zum Inventar**. Deine Auswahl, die Mengen, die Filter und die Ergebnisse bleiben dabei erhalten. Der Knopf steht auch auf jeder Ergebniskarte, und ein Doppelklick auf ein Item im Bildraster öffnet denselben Vergleich. Nach einer neuen Suche im Preisvergleich ist die Leiste weg.
   - **Alle handelbaren Varianten auf Verkaufschancen prüfen:** wie bisher für alles.
7. Optional die Schwellen unter **Wann ist ein Angebot besonders gut?** einstellen: **Mindestens über Marktwert (%)**, **Mindestens Preisvorteil (Ref)** und **Referenz höchstens Tage alt**.

Nicht handelbare Items stehen jetzt auch in der Liste (damit du dein ganzes Inventar siehst), lassen sich aber nicht auf Verkaufschancen prüfen. Items mit Farbe, Spell oder Strange-Parts und nicht zugeordnete Items kannst du auswählen und vergleichen, nur die automatische Verkaufsprüfung überspringt sie.

**Was du siehst:** Zuerst die Liste **Beste Deals**: nur Gebote, die über dem geschätzten Marktwert liegen, sortierbar nach Gesamtvorteil, Vorteil pro Stück oder Prozent, mit Quelle, Käufer und Stand. Die besten haben eine Karte mit Verkaufsbutton, der das Gebot vorher erneut prüft. Die Tabelle **Inventar und genaue Varianten** zeigt jedes Item mit Anzahl, SKU, Status und Zusatzmerkmalen.

**Regeln:** Nicht handelbare Items werden ausgeschlossen. Gleiche Varianten werden zusammengefasst. Items mit Farbe, Spell oder Strange-Parts verlangen eine manuelle Prüfung, weil der Basispreis nicht stimmt. Sheen und Killstreaker einer Killstreak-Waffe blockieren die Prüfung nicht, der Hinweis steht in der Tabelle.

### 4. Robo-Teile verkaufen: alle Robot Parts auf einmal

![Beispiel für einen Robo-Teile-Scan mit Gesamterlös, Stückzahlen und den besten Geboten pro Teil](docs/screenshots/robo-teile.png)

**Wofür:** Du hast Robo-Teile (Robot Parts) und willst wissen, wo du jedes Teil am teuersten loswirst und was alles zusammen bringt.

**So geht es:** **Inventar lesen und beste Angebote suchen** klicken. Die App liest dein Inventar, zählt die 8 Robo-Teile, die du hast, und sucht nur dafür Ankaufangebote. Mengen musst du nicht eintragen.

**Was du siehst:**
- **Gesamterlös, wenn du alles verkaufst:** jedes Stück geht an das höchste Gebot mit freier Menge, der Rest an das nächste. Dazu Stücke verkauft, Durchschnitt pro Stück und Wert in Keys.
- Tabelle pro Teil: Menge im Inventar, höchster Preis pro Stück, Käufer, Quelle, wie viel er abnimmt, Erlös, Stand, Link zum Angebot und unten eine Zeile **SUMME**.
- **Höhere Gebote, die nicht gezählt wurden:** Gebote, die mehr zahlen, aber zu alt oder ohne bestätigte Menge sind.
- **Welche Seiten wurden durchsucht?** Status je Quelle.

Teile ohne bestätigten Käufer stehen nicht in der Summe und werden ausgewiesen.

## Einstellungen

Rechts oben unter **Einstellungen**:

| Einstellung | Wirkung |
|---|---|
| **backpack.tf-Token** | Nimmt backpack.tf als Quelle dazu. Ohne Token wird diese Seite nicht gelesen. Der Token wird nur auf diesem PC gemerkt. |
| **Ton, wenn ein Scan fertig ist** / **Ton testen** | Schaltet den Fertig-Ton ein oder aus und spielt ihn zur Probe. |
| **backpack.tf-Tempo** | Standard (höchstens eine Abfrage alle 10 Sekunden) oder Premium (alle 1,5 Sekunden). Hat dein backpack.tf-Konto Premium, wähle Premium. |
| **backpack.tf in Scans** | „Nur wenn ein anderer Markt etwas hat“ (Standard), „Immer (langsam)“ oder „Nie“. Einzelabfragen (Preisvergleich, Robo-Teile) fragen backpack.tf immer. |
| **STN.Trading-API-Schlüssel** | Liest STN.Trading über die offizielle API statt über die Webseite (zuverlässiger, ohne Bot-Schutz). Die API kostet Credits. Schlüssel von stntrading.eu/dev/apikey. |
| **STN-API verwenden** | „Nur bei Einzelabfragen“ (Standard, spart Credits), „Immer, auch in Scans“ oder „Nie“. Unter 20 Credits Guthaben bleibt die API automatisch aus. |
| **Crate.tf-API-Schlüssel** | Liest den ganzen Crate.tf-Katalog über die offizielle API, mit wenigen Abfragen für beliebig viele Items. |
| **API-Schlüssel testen** | Prüft die eingetragenen Schlüssel und zeigt das STN-Guthaben. |
| **Steam-Web-API-Schlüssel** | Liest dein Inventar über die offizielle Steam-Schnittstelle, wenn die Steam-Webseite deine IP begrenzt. |
| **Vollständigen Bildkatalog laden** | Lädt fehlende Itembilder, damit die Screenshot-Erkennung besser arbeitet. |
| **Diesen Schlüssel entfernen** / **Gespeicherte Schlüssel löschen** | Entfernt einen bzw. beide gemerkten Schlüssel von diesem PC. |
| **Angebote öffnen in** | „Neuer Tab in diesem Browser“ (Standard) oder „Handelsbrowser (eigenes Fenster)“. |
| **Handelsbrowser schließen** | Schließt das Browserfenster der App. |

## Märkte, Handelsbrowser und Anmeldung

Der Bereich **Marktplätze & Anmeldungen** am Seitenende listet alle Märkte, mit Status, **Seite öffnen** und **Anmelden**. **Anmeldungen prüfen und Angebote neu laden** liest die Märkte nach einer Anmeldung neu.

| Markt | Wie die App ihn nutzt |
|---|---|
| **PriceDB** | Richtpreise und der Key-Kurs. Kein Handelsmarkt. |
| **everyday.tf** | Wird automatisch gelesen (Verkaufs- und Kaufangebote mit Bestand). |
| **STN.Trading** | Je nach Einstellung über die offizielle API oder die öffentliche Webseite. Die Übersicht zeigt, welche Quelle verwendet wurde. |
| **Crate.tf** | Automatische Preise über die offizielle API mit Schlüssel. Ohne verfügbaren API-Zugang führt der Itemlink zur manuellen Prüfung. Fehlt die Variante im API-Katalog, steht „Nicht gelistet“ in der Übersicht. |
| **scrap.tf** | Öffentliche Preisliste für einfache Items. Stranges, Unusuals und Killstreaks erst nach Steam-Anmeldung im Handelsbrowser. |
| **backpack.tf** | Nur mit Token. |
| **Quicksell, Marketplace.tf, Mannco** | Nur Links: Echtgeld-Märkte, die sich nicht in Keys und Ref vergleichen lassen. |

## Automatische Helfer

- **Schutz vor Sperren:** Die App hält Pausen zwischen den Abfragen ein, merkt sich Seiten kurz und lässt eine Seite in Ruhe, wenn sie Anfragen begrenzt. Sie wiederholt nichts automatisch. So bekommst du keine Sperre.
- **Ton:** Nach einem langen Scan spielt ein kurzer, unsichtbarer Klang (steigend: fertig, fallend: früh angehalten).
- **Schlüssel merken:** Token und Steam-Schlüssel musst du nur einmal eintragen. Unter Windows liegen sie standardmäßig DPAPI-verschlüsselt außerhalb des App-Ordners; der geprüfte Quelltext-Export schließt sie aus. Das Feld bleibt danach leer; ein leeres Feld löscht nichts.

## Was das Tool nicht tut

- Es **tauscht, kauft und verkauft nichts** und reserviert nichts. Du bestätigst jeden Handel selbst auf der Originalseite.
- Es gibt **keine Garantie auf den absolut besten Preis**: Es sieht nur die Märkte, die es lesen kann. Nicht lesbare Märkte stehen mit Grund in der Übersicht.
- Es **vergleicht keine Echtgeld-Preise** mit Keys und Ref.
- Es kann **nicht alle 95.000 Items in Echtzeit** abfragen. Es wählt vor und arbeitet den Katalog in Etappen ab.
- Ein Gewinn ist eine **Rechnung aus Momentaufnahmen**. Preis, Bestand und Handelbarkeit prüfst du vor dem Tausch erneut.

## Technische Details und Sonderfälle

Ab hier stehen die genauen Regeln, Messwerte und Sonderfälle zu den Funktionen oben.

## Mein Inventar und Verkaufschancen

Oben **Mein Inventar** auswählen. Die App schlägt nach Möglichkeit das aktive lokale Steam-Profil vor; alternativ Steam-Profillink oder SteamID64 eingeben. **TF2-Inventar einlesen** liest alle Seiten des TF2-Inventars (App 440, Kontext 2) in englischer Sprache. Bei privatem Inventar kann **Steam-Inventar im Handelsbrowser öffnen** zur Anmeldung auf Steam genutzt werden; anschließend erneut einlesen. Steam kann den Abruf vorübergehend begrenzen. Inventar und Asset-IDs werden nicht als Datei gespeichert.

**Steam antwortet nur mit „null“?** Das ist ein Anfrage-Limit (429) für deine IP-Adresse; es gilt auch im eigenen Browser. Dann Minuten warten und nichts mehr bei Steam anfragen. Alternativ unter **Einstellungen → Steam-Web-API-Schlüssel** einen kostenlosen Schlüssel eintragen ([steamcommunity.com/dev/apikey](https://steamcommunity.com/dev/apikey)): Das Inventar wird dann über die offizielle Steam-API mit eigenem Limit gelesen (`IEconService/GetInventoryItemsWithDescriptions`), das Inventar muss öffentlich sein oder dir gehören. Der Schlüssel wird auf diesem PC gemerkt (siehe „Schlüssel merken“); alternativ als Umgebungsvariable `STEAM_WEB_API_KEY`. backpack.tf eignet sich nicht: Dessen API liefert nur den Inventarwert, keine Item-Liste.

**Steam blockiert den Abruf (429)?** Steam begrenzt anonyme Inventar-Abrufe stark. Dann im Bereich **„Steam blockiert? Inventar aus deinem Browser einfügen“** den Link öffnen (in deinem normalen, bei Steam angemeldeten Browser), den angezeigten Text mit Strg + A und Strg + C kopieren und in der App einfügen oder als Datei hochladen. Dabei sendet die App selbst nichts an Steam. Hat das Inventar mehr als eine Seite, nennt die App die zweite Adresse; die Texte werden hintereinander eingefügt. Unvollständige Inventare werden abgelehnt. Die App fragt Steam sonst höchstens alle 3 Sekunden und merkt sich das Ergebnis 2 Minuten.

Nach der Prüfung steht oben die Liste **Beste Deals**: nur Gebote über dem geschätzten Marktwert, sortierbar nach Gesamtvorteil (Vorteil × Menge), Vorteil pro Stück oder Prozent, mit Quelle, Käufer und Angebotsstand. Die besten 15 Deals haben darunter eine Karte mit geprüftem Verkaufsbutton, weitere Gebote und Varianten ohne Gebot stehen in einklappbaren Bereichen.

Nicht handelbare Items werden ausgeschlossen. Handelbare Items werden mit genauer Qualität, Effekt und Craftability zugeordnet. Cases und Crates listen in ihrer Beschreibung alle möglichen Effekte ihres Inhalts; daraus wird kein Unusual gemacht, die Kiste wird als normale Kiste mit Seriennummer zugeordnet; identische Varianten werden mit ihrer Stückzahl zusammengefasst. Nicht eindeutig erkannte Varianten, unbekannter Handelsstatus und zusätzliche preisrelevante Merkmale wie Farbe, Zauber oder Strange-Parts werden zur manuellen Prüfung angezeigt (Sheen und Killstreaker einer Killstreak-Waffe blockieren die Prüfung nicht, siehe „Killstreak-Waffen im Inventar und im Scanner“) und nicht mit einem Basispreis verwechselt.

**Alle handelbaren Varianten auf Verkaufschancen prüfen** vergleicht jede eindeutig zugeordnete handelbare Variante mit aktuellen Ankaufangeboten der angebundenen Quellen. Es werden ausschließlich Keys und Refined Metal verglichen. Besonders gute Angebote stehen auffällig oben, wenn sowohl der einstellbare prozentuale als auch absolute Preisvorteil erreicht wird, die Referenz aktuell genug ist und Ankaufkapazität bestätigt ist. Fehlende oder alte Referenzen und nicht bestätigte Kapazität erzeugen keine Hervorhebung. Eigene erkennbare Kaufgesuche werden nicht als Verkaufschance verwendet.

Pro Item stehen Inventarmenge, genaue Variante, geschätzter Marktwert (Mitte zwischen PriceDB-Ankauf und -Verkauf), höchstes passendes Gebot, Vorteil in Ref und Prozent sowie das Originalangebot bereit. Der geprüfte Verkaufsbutton kontrolliert Preis und Menge erneut und öffnet anschließend den Handelsbrowser. Er bestätigt keinen Tausch. Ein auffälliges Angebot ist ein Vergleich mit einer Schätzung und keine Gewinn- oder Ausführungszusage. Unzugängliche Marktplätze bleiben im Quellenstatus sichtbar.

## Profit-Scanner

Oben **Profit-Scanner** auswählen. Es gibt zwei Suchearten:

- **Alle Items durchsuchen** (Standard): Der Scanner geht den ganzen TF2-Katalog (rund 95.000 Varianten) durch und läuft im Hintergrund, du kannst die Seite währenddessen benutzen. Er prüft jedes Item bei allen Marktplätzen gleichzeitig und sucht das beste Paar: dort günstig kaufen, woanders teurer verkaufen. Die Treffer erscheinen schon während des Scans als Tabelle (sortierbar nach Gewinn pro Stück, Spanne in % oder Gewinn bei Höchstmenge) und als Karten mit den Aktionsbuttons. **Scan anhalten** und **Fortsetzen** halten die Ergebnisse. Bei einem Anfragen-Limit aller Marktplätze wartet er selbst und macht danach weiter. Am Ende spielt der Ton.
- **Schnellscan (Auswahl)**: der bisherige Durchlauf mit bis zu 100 Items pro Klick und **Nächste Items prüfen**.

**Welche Items zuerst drankommen:** 95.000 Items einzeln abzufragen dauert bei den Pausen gegen Sperren Tage. Der Katalogpreis (backpack.tf) wählt deshalb nur vor: im Budget, ein Preis über dem Mindestgewinn und ein Preis, der in den letzten 7/30/90 Tagen aktualisiert wurde. Dann kommen die gehandelten Items zuerst (Key, Tour of Duty Ticket usw., danach nach Aktualität). Der Katalogpreis ist nie Käufer oder Verkäufer. Gemessen: etwa 4 Sekunden pro Item, also 500 Items in rund 35 Minuten. Es gibt keine Sammel-Preisliste der Marktplätze mit echten Angeboten; ein vollständiger Echtzeit-Vergleich aller 95.000 Items ist deshalb nicht möglich.

Eine Chance braucht für dieselbe exakte Variante einen Verkäufer und einen anderen Käufer mit bestätigtem Bestand bzw. Ankaufkapazität. Ein Referenzpreis ersetzt keinen echten Käufer. Maximalmenge und Budget gelten pro Angebotspaar. Zu alte datierte Listings werden ausgeschlossen; nicht datierte Live-Preis-/Bestandsseiten können als aktuell abgefragte Quelle zählen, ihr ursprünglicher Aktualisierungszeitpunkt bleibt unbekannt. Gleiche Key-Beträge auf beiden Handelsseiten heben sich auf; nötige Netto-Umrechnung nutzt den ungünstigeren Key-Kurs. Der Puffer wird pro Stück abgezogen.

Die Kauf- und Verkaufsbuttons prüfen beide Originalangebote vor dem Öffnen erneut. Bei Preisänderung oder fehlendem Bestand öffnet die App den alten Fund nicht. Die kleineren Links unter „Originalangebote“ dienen der manuellen Ansicht. Es werden keine Trades automatisch abgeschickt oder reserviert. Die Spanne ist keine Gewinnzusage; tatsächliche Konditionen und Handelbarkeit auf der Originalseite prüfen. Wenn keine Chance gefunden wird, zeigt die App das ausdrücklich. **Geprüfte Items und Quellen** dokumentiert den Suchumfang und ausgefallene Quellen.

## Killstreak-Waffen im Inventar und im Scanner

- **Inventar:** Sheen und Killstreaker einer Killstreak-Waffe (bei Kit Fabricators in Klammern, z. B. „(Sheen: Team Shine)“) blockieren die Preisprüfung nicht mehr; die Stufe steckt in der Variante (kt-1/2/3) und muss zur gefundenen Variante passen. In der Tabelle steht der Hinweis, dass ein besonderer Sheen oder Killstreaker den Preis erhöhen kann (die Ankaufpreise der Bots gelten für die Variante, nicht für den Sheen). **Farbe, Spell und Strange-Parts** verlangen weiter die manuelle Prüfung.
- **Scanner:** Neue Kategorien **Killstreak-Waffen**, **Professional Killstreak**, **Specialized Killstreak** und **Killstreak (Basis)**. Kits und Fabricators zählen nicht als Waffe.
- **Quellen:** Crate.tf und STN.Trading führen viele Killstreak-Waffen nicht; das steht dann als **Nicht gelistet** in der Quellenübersicht, nicht als „0 Angebote“. Liefert everyday.tf eine leere Seite, wird das als Fehler gemeldet und nicht als „keine Angebote“. Für Killstreak-Waffen sind backpack.tf (Token unter Einstellungen) und der Handelsbrowser die wichtigsten Quellen.

## Offizielle Schnittstellen (API)

Wo ein Markt eine öffentliche, dokumentierte API hat, nutzt die App sie, sobald du einen Schlüssel eingetragen hast. Ohne Schlüssel läuft alles wie bisher über die Webseiten; schlägt eine API fehl, liest die App die Seite und nennt den Grund.

| Markt | API | Wie die App sie nutzt |
|---|---|---|
| **STN.Trading** | `api.stntrading.eu`, Schlüssel per Query-Parameter, kostet Credits | `GetItemDetails` liefert Preise und Bestand eines Items. Der Bestand (`level`, `limit`) wird zu „im Lager“ (du kaufst) und „Platz zum Ankaufen“ (du verkaufst). `GetCredit` für das Guthaben. |
| **Crate.tf** | `api.crate.tf`, Schlüssel im Header `X-API-Key` | `/v1/items` liefert den ganzen Katalog (250 pro Seite) mit Preisen und Mengen. Er wird eine Minute lang gemerkt: ein Scan über tausende Items kostet keine weitere Abfrage, und was nicht im Katalog steht, ist sicher „Nicht gelistet“. |
| **backpack.tf** | Token, `api/classifieds/listings/snapshot` (v1) | Liefert die Angebote und Gesuche aller Händler. Das ist die einzige Quelle für Listen von Einzelhändlern. Die Schnittstelle ist laut backpack.tf veraltet und streng begrenzt (Berichte: etwa 6 Abfragen pro Minute, Premium etwa 60; bei 429 steht ein `Retry-After` in der Antwort). Die App fragt deshalb höchstens alle 10 Sekunden (Premium: 1,5), merkt sich eine Antwort 5 Minuten und wartet nach einem Limit die genannte Zeit. Ein Angebot zählt als ein Stück, außer die Antwort nennt eine Menge; so fließen backpack.tf-Gebote auch in Scans und in den Robo-Teile-Erlös ein. Welche Schreibweise des Parameters `sku` (Itemname oder SKU) funktioniert, merkt sich die App nach der ersten Antwort mit Einträgen und fragt danach nur noch so. |
| **PriceDB** | öffentlich, ohne Schlüssel | Richtpreise und Key-Kurs. |
| **everyday.tf** | `everyday.tf/api-docs` | Nicht genutzt: Die API ist für Bots und eigene Listings gedacht. Marktdaten gibt es nur als Live-Ereignisstrom ohne Momentaufnahme und mit eigener Item-Schreibweise. |
| **Mannco, Marketplace.tf** | Konto nötig, Echtgeld | Nicht genutzt (Echtgeld wird nicht mit Keys und Ref verglichen). |
| **scrap.tf** | keine öffentliche API gefunden | Nur die öffentliche Preisliste und der Handelsbrowser. |

- **Credits sparen:** Jede STN-Abfrage kostet Credits. Der Standard nutzt die STN-API nur bei Einzelabfragen (Preisvergleich, Robo-Teile), nicht in Scans. Scans über Profit-Scanner und Inventar lesen STN weiter über die Seite, außer du wählst „Immer“.
- **Fehler:** STN meldet Fehler als HTTP 200 mit `success: 0` (gemessen: „Invalid API Key“). Ein abgelehnter Schlüssel wird bis zur Änderung nicht mehr benutzt; fehlende Credits ebenso.
- **Sicherheit:** Die Schlüssel liegen verschlüsselt wie die anderen (siehe „Schlüssel merken“). Die App ruft keine Handels- oder Transaktions-Endpunkte auf.

## Alle Märkte im Überblick

Unter jedem Preisvergleich steht die Tabelle **Alle Märkte im Überblick**: eine Zeile pro Markt (everyday.tf, STN.Trading, scrap.tf, Crate.tf, backpack.tf, Quicksell, Marketplace.tf, Mannco) mit Status, Anzahl Angebote, dem Grund, falls nichts gelesen wurde, und einem Link **öffnen** zu genau diesem Item auf dem Markt. Ist kein Angebot gefunden, steht sie aufgeklappt da.

- **Bewusst nicht automatisch gelesen:** Quicksell, Marketplace.tf und Mannco (Echtgeld, nicht in Keys/Ref vergleichbar; Mannco verlangt außerdem ein Konto für seine Schnittstelle). backpack.tf hinter dem Cloudflare-Schutz wird nicht umgangen: es geht nur mit Token (Einstellungen). scrap.tf zeigt Stranges, Unusuals und Killstreaks erst nach Steam-Anmeldung im Handelsbrowser.
- **backpack.tf:** Die Schnittstelle bekommt zuerst den Itemnamen, danach (nur bei leerer Antwort) die SKU. In der Tabelle steht, wie viele Einträge kamen und warum welche verworfen wurden. Verworfen werden Angebote, die nicht in Keys/Ref ausgezeichnet sind (z. B. in US-Dollar), und **Kaufgesuche nur für Sonderstücke**: Gesuche, die einen bestimmten Spell, eine Farbe, Strange-Parts, einen bestimmten Killstreaker oder Sheen verlangen. Sie zahlen nur für dieses eine Sonderstück (z. B. 46 Keys für eine doppelt gespellte Professional Killstreak Rocket Launcher, die sonst rund 12 Keys wert ist). backpack.tf nennt keine Mengen; in der Tabelle steht dann „ohne Mengenangabe“.
- **Serverfehler:** Bei einem Fehler 5xx zeigt die Übersicht den Status der betroffenen Quelle. Wenn der Crate.tf-Katalog per API vorübergehend nicht abrufbar ist, steht der Link zur manuellen Prüfung bereit.

## Schutz vor Sperren (Anfragen-Limit)

Alle Abrufe laufen über eine gemeinsame Bremse (`throttle.py`):

- **Mindestabstand pro Marktplatz:** everyday.tf 1,5 s, Crate.tf-API 1 s, STN.Trading und scrap.tf 3 s, PriceDB 0,5 s, Steam 3 s. Der Abstand gilt über alle Threads und für automatisierte Abrufe über den Handelsbrowser.
- **Zwischenspeicher:** Dieselbe Seite wird 60 Sekunden lang nicht erneut abgerufen. Die Zuordnung Itemname → everyday.tf-Itemseite wird nur einmal pro Sitzung gesucht. Vor dem Öffnen eines Angebots (Neuprüfung) wird der Speicher geleert, damit der Preis frisch ist.
- **Automatische Pause:** Antwortet eine Seite mit 429, 403 oder 503, wird sie zunächst 2 Minuten (bei 403 10 Minuten) nicht mehr angefragt, bei jedem weiteren Limit doppelt so lange, höchstens 30 Minuten. Ein `Retry-After` der Seite wird beachtet. Während der Pause geht keine Anfrage raus; die Quelle steht schon ab der begrenzenden Antwort als „Pausiert“ mit Uhrzeit im Quellenstatus. Andere Seiten laufen weiter.
- **Scan-Stopp:** Sind alle Marktplätze pausiert, hält der Profit-Scanner an und setzt mit **Nächste Items prüfen** nach dem letzten geprüften Item fort.
- Es gibt keine automatischen Wiederholungen. Ein privates Steam-Inventar (403) löst keine Pause aus, nur 429.

Ein Scan von 20 Items braucht dadurch etwa eine Minute, 100 Items etwa fünf Minuten. Die Werte stehen in `throttle.py` (`POLICY`).

## Ton bei fertigem Scan

Wenn der Profit-Scanner oder die Verkaufschancen-Prüfung fertig ist, spielt die App von selbst einen kurzen, aufsteigenden Klang, ganz ohne sichtbaren Player oder Text. Wird ein Scan vorzeitig angehalten, weil Marktplätze Anfragen begrenzen, klingt es absteigend. Der Ton spielt nur einmal; Sortieren oder Filtern danach bleibt still. Unter **Einstellungen → Benachrichtigung** lässt er sich ausschalten und mit **Ton testen** prüfen. Der Browser spielt Ton nur, wenn du auf der Seite schon einmal geklickt hast (das tust du mit dem Start-Knopf des Scans); blockiert er ihn trotzdem, erlaube Ton für diese Seite.

## Schlüssel merken

Der backpack.tf-Token und der Steam-Web-API-Schlüssel müssen nur einmal unter **Einstellungen** eingetragen werden und sind beim nächsten Start wieder da. Gespeichert wird in `%LOCALAPPDATA%\TF2TradeDesk\keys.dat`, standardmäßig außerhalb des App-Ordners. Der geprüfte Quelltext-Export schließt die Schlüsseldatei aus; eigene Speicherorte und manuelle ZIPs müssen gesondert geprüft werden. Unter Windows ist die Datei mit DPAPI verschlüsselt und nur mit deinem Windows-Konto lesbar (auf anderen Systemen: Klartext, nur für den Besitzer lesbar). Ein gemerkter Schlüssel wird nicht ins Feld zurückgeschrieben: Das Feld zeigt „Gemerkt · zum Ersetzen neuen Schlüssel eingeben“ und bleibt leer, die App setzt den Schlüssel selbst ein. Ein neuer Wert ersetzt den alten. Entfernt wird nur über **Diesen Schlüssel entfernen** oder **Gespeicherte Schlüssel löschen**; ein leeres Feld löscht nie etwas. Umgebungsvariablen (`BACKPACK_TF_TOKEN`, `STEAM_WEB_API_KEY`) gelten als Vorgabe, wenn nichts gespeichert ist.

## Robo-Teile verkaufen

Oben **Robo-Teile verkaufen** auswählen und **Inventar lesen und beste Angebote suchen** klicken. Mengen musst du nicht eintragen: Die App liest dein TF2-Inventar (SteamID wird vorgeschlagen; gleiche Wege wie unter „Mein Inventar“, inklusive Steam-Web-API-Schlüssel), zählt die 8 Robot Parts (SKU 5700;6 bis 5707;6) und sucht nur für die Teile, die du hast, Ankaufangebote. Pro Teil steht in der Tabelle das **höchste Ankaufangebot** mit Preis pro Stück, Quelle, Käufer, Menge, Stand und Link **Zum Angebot**.

Oben steht der **Gesamterlös, wenn du alles verkaufst** (jedes Stück geht zum höchsten Käufer mit freier Menge, der Rest zum nächsten), dazu Stücke verkauft, Ø pro Stück und ≈ Keys. Die Tabelle hat eine Zeile SUMME. Stücke ohne bestätigten Käufer sind nicht in der Summe und werden ausgewiesen. Im Ausklapper **Höhere Gebote, die nicht gezählt wurden** siehst du Gebote, die mehr zahlen, aber zu alt oder ohne bestätigte Menge sind (am 2026-12-08 z. B. ein Bot mit 3,11 Ref je Pristine-Teil, 253 h alt). Der Scan verwendet die erreichbaren Quellen. Crate.tf wird bei verfügbarem API-Zugang einbezogen. Der angezeigte Erlös hängt von der Abdeckung dieser Quellen ab.

Es zählen nur echte Ankaufangebote mit bestätigter Menge (nur Keys und Ref, nicht älter als der gewählte Wert). Nimmt das höchste Angebot nicht deine ganze Menge, weist die App darauf hin; im Ausklapper steht die Verteilung auf weitere Käufer. Nicht craftbare und nicht handelbare Teile werden gezählt, aber nicht verglichen. Ist Steam nicht erreichbar und unter „Mein Inventar“ wurde schon eines eingelesen, wird dieses verwendet (mit Hinweis). Optional prüft „Preis erneut prüfen und im Handelsbrowser öffnen“ ein Angebot vor dem Öffnen. Es wird nichts automatisch verkauft. Am Ende spielt der Fertig-Ton.

## Start unter Windows

Entpacke den gesamten ZIP-Ordner und doppelklicke auf **Starten.cmd**. Benötigt wird Python 3.12 oder 3.11 (64 Bit). Die Startdatei wählt diese Version automatisch aus und sichert eine vorhandene inkompatible Umgebung als `.venv-backup-*`. Beim ersten Start richtet die App ihre eigene Python-Umgebung ein und lädt die benötigten Pakete. Lass das Fenster während der Nutzung geöffnet. Falls der Browser nicht aufgeht, öffne die dort angezeigte lokale Adresse.

Alternativer Start im Projektordner mit einer eigenen Python-Umgebung:

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
```

## Ein Item vergleichen

- **Screenshot** – Datei auswählen, ins Bildfeld ziehen oder dort mit Strg + V einfügen. PNG, JPG und WebP bis 15 MB. Die Erkennung läuft lokal und nutzt den Online-Itemkatalog. Am zuverlässigsten ist ein Ausschnitt mit lesbarem Namen und Effekt.
- **Itemname** – möglichst den englischen Namen eingeben und bei mehreren Treffern die genaue Variante wählen. Die Suche per Screenshot erkennt auch deutsche Itemnamen.
- **Killstreak-Waffen:** Im Reiter „Itemname“ gibt es die Auswahl **Killstreak** (Killstreak, Specialized, Professional). Die Stufe kannst du auch in den Namen schreiben, auch abgekürzt oder mit Tippfehler: `pro ks Rocket Launcher`, `spezialised Brass Beast`, `Strange Professional Killstreak Black Box`, `festivized pks Scattergun`. Die App baut daraus den Namen in der Reihenfolge der Preislisten (Qualität, Festivized, Stufe, Australium, Waffe). Gibst du nur den Waffennamen ein, werden die Killstreak-Versionen mitgesucht und stehen vor Skins und Kits. Auf Screenshots wird die Stufe aus dem Itemnamen erkannt.
- **Schnellauswahl** – Sapped Splitting Headache, Tour of Duty Ticket und Mann Co. Supply Crate Key direkt öffnen. Für alle drei werden Preise online abgerufen.
- Bei einem erkannten Unusual muss der genaue Effekt feststehen. **Anzahl** steuert die benötigte Menge. Unter **Anderes Item suchen** kannst du wechseln.

## Preise richtig lesen

**Geschätzter Marktwert** ist die auf einen Scrap gerundete Mitte zwischen PriceDB-Ankauf und -Verkauf. Die beiden Originalwerte, den Preisstand und den verwendeten Key-Kurs findest du unter **Preisquellen und Kurs**. „—“ bedeutet, dass für den jeweiligen Wert die Daten fehlen.

**Du kaufst ab** zeigt das günstigste passende Verkaufsangebot. **Beim Sofortverkauf erhältst du** zeigt das höchste Kaufgebot. Beide Zahlen gelten pro Stück. Für mehrere Stück zeigt die App zusätzlich die Gesamtsumme und berücksichtigt Angebote mit bestätigter ausreichender Menge. Für ein Stück kann der Bestand unbekannt sein. Unter **Alle passenden Angebote** siehst du die Händler nach Preis sortiert und kannst zwischen Kaufen und Verkaufen wechseln. Die Angaben sind auf die abgerufenen Quellen beschränkt. Der Händler kann Keys anders bewerten.

**Angebotsalter** begrenzt den Vergleich standardmäßig auf Angebote, die in den letzten 72 Stunden aktualisiert wurden; ausgeblendete ältere Angebote werden gezählt. Angebote ohne Zeitangabe (z. B. Preislisten) bleiben sichtbar. Preise, die für das Item nicht möglich sind (z. B. ein Key für „20 Keys“), und der Platzhalter-Bestand 65535 von everyday.tf zählen nicht als bestätigter Bestand.

## Marktplätze, Anmeldung und Bilderkennung

- **PriceDB** liefert Referenzpreise und den Key-Kurs. **everyday.tf**, **STN.Trading** und **scrap.tf** werden automatisch auf passende Angebote geprüft. **Crate.tf** wird über die offizielle API abgefragt, wenn ein Schlüssel verfügbar ist. Der Vergleich nutzt Keys und Refined Metal.
- **backpack.tf** kann über einen optionalen Token unter **Einstellungen** oder die Umgebungsvariable `BACKPACK_TF_TOKEN` einbezogen werden. **Quicksell.store**, **Marketplace.tf** und **Mannco.store** sind manuelle Links. Der Status jeder Quelle steht unter **Marktplätze & Anmeldungen**.
- Die Angebotsschaltflächen öffnen standardmäßig **einen neuen Tab in dem Browser, in dem du die App gerade benutzt**, mit dem verfügbaren Steam-Handelslink oder der Marktplatzseite. Es startet kein zweites Chrome-Fenster. Prüfe Items und Endsumme dort. Du bestätigst jeden Tausch selbst. Unter **Einstellungen → Angebote öffnen in** kannst du auf das frühere Verhalten (eigenes Handelsbrowser-Fenster, Chrome oder Edge unter Windows) umstellen. Der Handelsbrowser speichert seine eigenen Sitzungen lokal in `.market-browser`, Schließen beendet das Fenster, Abmelden erfolgt auf der jeweiligen Originalseite.
- **So wird der Tab geöffnet:** Die App führt im Browser einen kleinen Befehl aus, der den Tab öffnet. Browser erlauben das nur kurz nach deinem Klick (etwa 5 Sekunden). Bei Knöpfen, die vorher Preise neu prüfen (Profit-Scanner, Inventar), kann es länger dauern; dann blockiert dein Browser den Tab, und der Link **Hat sich kein Tab geöffnet? Hier klicken** unter der Meldung öffnet ihn sicher. Geöffnet werden nur die Seiten der bekannten Märkte, Steam-Handelslinks und die Steam-Inventarseite, keine anderen Adressen.
- Nach einer Anmeldung **Anmeldungen prüfen und Angebote neu laden** wählen. Ansonsten bleiben Abfragen bis zu 45 Sekunden zwischengespeichert. **Preise aktualisieren** stößt einen neuen Abruf an.
- Der Icon-Cache wird lokal bei Bedarf geladen und ist im GitHub-Paket nicht enthalten. Unter **Einstellungen → Vollständigen Bildkatalog laden** kannst du fehlende Bilder ergänzen. Unlesbare Namen, verdeckte Effekte und unbekannte Varianten erfordern eine manuelle Auswahl.


## GitHub-Veröffentlichung und Datenschutz

Nur das mit `python tools/prepare_release.py --output C:/Temp/tf2-github-ready.zip` erzeugte und geprüfte Quelltextpaket veröffentlichen. Keine Komplettkopie der lokalen Arbeitsumgebung hochladen. Es enthält keine persönlichen Anmeldungen, Schlüssel, Logs, heruntergeladenen Bilder oder virtuellen Umgebungen. `.gitignore` schützt ergänzend vor versehentlichen Commits.

[Datenschutz und Speicherorte](PRIVACY.md) · [Sicherheit und Veröffentlichung](SECURITY.md) · [Rechte und Drittanbieter](THIRD_PARTY_NOTICES.md)

Deutsche Itemnamen werden im veröffentlichten Paket aus einer lokal installierten TF2-Version gelesen. Bei abweichendem Speicherort `TF2_GAME_DIR` auf den Ordner `Team Fortress 2` setzen. Ohne Installation funktionieren englische Namen; für Effekte wird die öffentliche PriceDB-Liste verwendet. Der umfangreiche alte Valve-Übersetzungskatalog bleibt ausschließlich lokal.

Für den eigenen Projektcode wurde noch keine Open-Source-Lizenz gewählt. Vor einer Freigabe zur Weiterverwendung eine passende Lizenz ergänzen; Rechte an Valve-Ressourcen bleiben gesondert.

## backpack.tf-Links

Angebote von backpack.tf öffnen die **Seite des Items** auf backpack.tf in der Form `https://backpack.tf/stats/<Qualität>/<Name>/<Tradable>/<Craftable>/<Serie oder Effekt>`, zum Beispiel für eine Kiste `…/stats/Unique/Mann%20Co.%20Supply%20Crate/Tradable/Craftable/101`. Die Seite listet alle Angebote und Gebote; suche dort den genannten Händler. Hat der Händler einen gültigen Steam-Handelslink hinterlegt, öffnet die App stattdessen diesen. Reicht die Information für eine Item-Seite nicht, wird nur die Suche `…/classifieds?item=<Name>` geöffnet. Der frühere Link `…/classifieds?sku=…` ist entfernt: backpack.tf kennt diesen Parameter nicht und antwortete mit einem Fehler 500. Nicht geprüft: das Aufrufen der Seiten selbst (backpack.tf schützt sie mit einer Browser-Prüfung, die die Test-Umgebung nicht passiert); die Adressform stammt aus dem bekannten Aufbau der Seite.
