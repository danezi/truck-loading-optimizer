# Lastenheft – Intelligentes System zur Optimierung der Lkw-Beladung

> **Übersetzung.** Dies ist eine deutsche Übersetzung der französischen Spezifikation (`SPECIFICATION_FR.md`), die verbindlich ist. Bei Abweichungen gilt die französische Fassung.

Nov 27, 2026 · @Yo · Version 1.0

## Zusammenfassung

Das System berechnet in wenigen Sekunden einen sicheren und optimalen Ladeplan für jedes Fahrzeug der Flotte und führt den Verlader anschließend Packstück für Packstück durch eine 3D-Simulation. Es erfasst das Know-how erfahrener Verlader und stellt es jedem neuen Mitarbeiter zur Verfügung.

**Problem.** Heute hängt die Qualität einer Beladung von der individuellen Erfahrung ab. Eine schlecht geplante Beladung verursacht Kosten auf drei Arten: verschenkter Laderaum (zusätzliche Lkw), beschädigte Ware (zerdrückte Kartons, zerbrochenes Glas, Leckagen) und rechtliche Risiken (Achslastüberschreitung, unzureichende Ladungssicherung, unzulässige Zusammenladung von Gefahrgütern).

**Lösung.** Eine Web- und Mobilplattform aus sechs Bausteinen:

1. **Flottenstammdaten**: Lkw, Anhänger und Container mit Abmessungen, Nutzlast, Achsen und Ausstattung erfasst.
2. **Warenstammdaten**: jede Art von Ladung (Kartons, Paletten, Rollen, Fässer, Langgut, Maschinen, verpacktes Schüttgut) mit Gewicht, Abmessungen, Inhalt und Handhabungsregeln.
3. **Intelligente Erfassung**: Import aus ERP/WMS, Dialogassistent, Messung der Abmessungen per Foto oder Tiefenkamera.
4. **Optimierungsmotor**: maximiert die Anzahl der Packstücke oder das geladene Volumen unter Einhaltung der physikalischen, rechtlichen und lieferbezogenen Randbedingungen.
5. **Schrittweise 3D-Simulation**: klare Ladeanweisungen, Schwerpunkt und Achslasten in Echtzeit.
6. **Dokumente und Lernen**: Ladeplan, Lastverteilungsplan, Hinweise zur Ladungssicherung, Rückmeldungen aus der Praxis, die das System verbessern.

**Zwei Zielgruppen, ein Motor.** Dasselbe Produkt bedient große Logistikkunden, kleine Lieferunternehmen und Privatpersonen. Wer privat umzieht, kann zum Beispiel vor der Buchung prüfen, welcher Mietkastenwagen (Carsharing wie cambio, klassischer Vermieter) für den gesamten Hausrat ausreicht.

**Angestrebter Nutzen** (in der Pilotphase zu validieren): höherer Füllgrad, weniger Bruch, null bei Kontrollen festgestellte Achslastüberschreitungen und kürzere Einarbeitungszeit neuer Verlader.

**Vorgehen.** Lieferung in vier Losen, vom bereits erstellten Prototyp bis zu einem industrialisierten Produkt, das in die IT-Landschaft großer Logistikkunden integriert ist.

## 1. Kontext, Herausforderungen und Ziele

Die Beladung von Lkw ist ein sehr schwieriges kombinatorisches Optimierungsproblem (3D-„Bin Packing“ bzw. „Container Loading Problem“), das heute überwiegend aus Erfahrung gelöst wird. Ziel des Projekts ist es, dieses implizite Wissen in ein zuverlässiges, erklärbares und für alle nutzbares Werkzeug zu überführen.

### 1.1 Beobachtungen aus der Praxis

- Das Know-how erfahrener Verlader ist nicht dokumentiert: Es geht mit ihnen verloren (Weggang, Krankheit, Zeitarbeit, Lastspitzen).
- Artikeldaten sind oft unvollständig: fehlende Abmessungen oder Gewichte, nicht klassifizierter Inhalt, unbekannte Verpackungsfestigkeit.
- Bestehende Planungswerkzeuge setzen saubere Daten voraus und sind wenig auf die Laderampe zugeschnitten (Tablet, Handschuhe, Lärm, Schnelligkeit).
- Fehler sind teuer: zusätzlicher Lkw, Schadensstreitigkeiten wegen Bruch, Bußgelder wegen Überladung, Stilllegung des Fahrzeugs bei einer Kontrolle der Ladungssicherung.

### 1.2 Messbare Ziele

| Nr. | Ziel | Kennzahl | Pilotziel (mit dem Kunden zu bestätigen) |
| --- | --- | --- | --- |
| O1 | Mehr pro Fahrt laden | Volumen- und Gewichtsfüllgrad | +5 bis +10 Prozentpunkte ggü. Kundenreferenz |
| O2 | Bruch reduzieren | Schadensreklamationen je 1 000 Packstücke | −30 % |
| O3 | Vorschriftsmäßig laden | Pläne mit Achslast- oder Nutzlastüberschreitung | 0 % |
| O4 | Schneller einarbeiten | Zeit, bis ein neuer Verlader selbstständig lädt | −50 % |
| O5 | Schneller planen | Rechenzeit für einen Sattelaufliegerplan | < 10 s (Standardfall) |
| O6 | Datenqualität sichern | Artikel mit vollständigen Abmessungen und Gewichten | > 98 % |

Die bezifferten Ziele sind Arbeitshypothesen: Sie werden mit jedem Kunden nach einer Messung der Ausgangssituation (4 bis 6 Wochen Daten) festgelegt.

## 2. Umfang, Beteiligte und Nutzer

Das System deckt die Vorbereitung der Beladung ab, vom Auftrag bis zur Abfahrt des Lkw. Tourenoptimierung (Routing) und Transportmanagement (TMS) bleiben außerhalb des Umfangs, das System ist jedoch über Schnittstellen mit ihnen verbunden.

### 2.1 Im Umfang

- Solo-Lkw, Sattelauflieger (Standard, Mega, Kühlfahrzeug), Lastzüge, Kastenwagen, ISO-Seecontainer, Wechselbrücken.
- Beladung mit mehreren Entladestellen (Lieferreihenfolge), mit mehreren Fahrzeugen (Aufteilung eines Auftrags auf mehrere Lkw).
- Alle Ladeeinheiten: Packstücke, Paletten, nicht palettierte Ware, Zylinder, Langgut, Maschinen.
- Erstellung der Ladedokumente und der Hinweise zur Ladungssicherung.

### 2.2 Außerhalb des Umfangs (Version 1)

- Flüssiges oder pulverförmiges Schüttgut im Tank, Schwertransporte (Übermaß), Luftfracht (ULD).
- Zertifizierte Berechnung der Ladungssicherung mit Haftung des Herstellers: Das System unterstützt, der Mensch gibt frei.
- Steuerung von Beladerobotern (als Erweiterung möglich).

### 2.3 Nutzerprofile

| Profil | Hauptbedarf | Nutzungskontext |
| --- | --- | --- |
| Staplerfahrer / Verlader | Wissen, welches Packstück wohin und wie zu stellen ist | Robustes Tablet oder Smartphone an der Rampe, Handschuhe, Lärm |
| Rampenleiter | Pläne freigeben, Ausnahmen bearbeiten | Arbeitsplatzrechner und Tablet |
| Transportdisponent | Fahrzeug wählen, Aufträge verteilen | Arbeitsplatz, in das TMS integriert |
| Sicherheitsverantwortlicher / QHSE | Konformität von Ladungssicherung, Achslasten, ADR | Berichte, Audits |
| Artikelstammdatenverwalter | Abmessungen, Gewichte, Regeln ergänzen | Backoffice, Fotos |
| Kundenadministrator | Flotte, Standorte, Rechte, Integrationen | Backoffice |
| Fahrer | Plan und Hinweise einsehen, unterschreiben | Smartphone |

### 2.4 Beteiligte

Logistikleitung (Sponsor), Lagerbetrieb, IT-Abteilung (Integration, Sicherheit), QHSE, Gefahrgutbeauftragter, Sozialpartner (Einführung eines Werkzeugs zur Arbeitsunterstützung), Warentransportversicherer.

### 2.5 Kundensegmente

Das Produkt ist als ein einziger Motor mit drei Oberflächenstufen konzipiert, von der umfassendsten bis zur einfachsten.

| Segment | Beispiel | Hauptbedarf | Vorgesehenes Modell |
| --- | --- | --- | --- |
| Große Logistikkunden | Logistikdienstleister, Händler, Industrieunternehmen | Füllgrad, Konformität, IT-Integration, mehrere Standorte | Jahreslizenz je Standort, Integration, Support |
| Transportunternehmen und Zusteller mit kleinen Lkw | Liefer-KMU, Handwerker, letzte Meile | Schnell und ohne Bruch laden, Reihenfolge der Stopps | Monatsabonnement je Fahrzeug oder Nutzer |
| Privatpersonen und Kleinstunternehmen | Umzug, Möbelkauf, Fachmesse | Wissen, welches Fahrzeug man mieten muss und wie alles hineinpasst | Kostenlos oder Bezahlung nach Nutzung |
| Partner aus Vermietung und Carsharing | cambio, Transportervermieter | Dem Kunden bei der Wahl der richtigen Kategorie helfen, weniger unpassende Buchungen | White-Label-Integration in den Buchungsprozess |

Für Privatpersonen blendet die Oberfläche technische Begriffe (Achsen, ADR, BCT) aus, der Motor wendet jedoch weiterhin dieselben Stabilitäts- und Schutzregeln an.

## 3. Funktionale Anforderungen

Jede Anforderung trägt eine Kennung und eine MoSCoW-Priorität: **M** = unverzichtbar, **S** = wichtig, **C** = wünschenswert.

### 3.1 Flottenstammdaten (FL)

| ID | Anforderung | Prio |
| --- | --- | --- |
| FL-01 | Fahrzeug anlegen, ändern, archivieren: Marke, Modell, Kennzeichen, Aufbauart (Planenauflieger/Curtainsider, Kastenwagen, Kühlfahrzeug, Pritsche, Container) | M |
| FL-02 | Nutzbare Innenabmessungen (L × B × H), Abmessungen und Lage der Türen und seitlichen Öffnungen | M |
| FL-03 | Gewichte: zulässiges Gesamtgewicht (zGG), Leergewicht, Nutzlast, zulässige Lasten je Achse oder Achsgruppe, Mindestlast auf Lenk- und Antriebsachse | M |
| FL-04 | Geometrie: Lage der Achsen und der Sattelkupplung bzw. des Königszapfens, Überhang | M |
| FL-05 | Ladeboden: zulässige Belastung (kg/m², Punktlast durch Stapler), Material, Reibbeiwert | S |
| FL-06 | Ausstattung: Zurrpunkte (Anzahl, Lage, Belastbarkeit), Schienen, Sperrstangen, Doppelstockboden, Ladebordwand, Aufbauzertifizierung (EN 12642 L/XL) | S |
| FL-07 | Gesperrte oder eingeschränkte Bereiche: Radkästen, Kühlaggregat, verschiebbare Trennwände, Mehrtemperatur | M |
| FL-08 | Bibliothek von Standardmodellen (Standard-Sattelauflieger, Mega, Solo-Lkw 7,5 t, Kastenwagen 3,5 t, Container 20'/40'/40' HC), kopierbar und anpassbar | M |
| FL-09 | Verfügbarkeit des Fahrzeugs (Standort, Datum) und Verknüpfung mit dem TMS | C |

### 3.2 Warenstammdaten (MA)

| ID | Anforderung | Prio |
| --- | --- | --- |
| MA-01 | Artikelstammblatt: Referenz, Bezeichnung, Art der Ladeeinheit, Abmessungen, Bruttogewicht, Foto(s) | M |
| MA-02 | Inhalt: Kategorie (Glas, Elektronik, Lebensmittel, Flüssigkeit, Chemikalie …), Zerbrechlichkeit, Feuchte- und Temperaturempfindlichkeit | M |
| MA-03 | Verpackung: Art (einwelliger oder zweiwelliger Karton, Holzkiste, Fass, Folie), Stauchwiderstand (BCT oder ECT), maximal zulässige Auflast | M |
| MA-04 | Ausrichtung: zulässige Drehungen, „oben“ vorgeschrieben, Liegen verboten | M |
| MA-05 | Stapeln: stapelbar ja/nein, maximale Anzahl Lagen, maximales Gewicht darüber, „nichts darauf“ | M |
| MA-06 | Außermittiger Schwerpunkt (Maschinen, Möbel) und Anschlagpunkte | S |
| MA-07 | Gefahrgut: UN-Nummer, ADR-Klasse, Verpackungsgruppe, Mengen | M |
| MA-08 | Deklarierter Warenwert, Kundenanforderungen (Laderichtung, Zugänglichkeit) | C |
| MA-09 | Historie: festgestellte Schäden, Korrekturen der Abmessungen | S |

### 3.3 Erfassung und Auftragsvorbereitung (SA)

| ID | Anforderung | Prio |
| --- | --- | --- |
| SA-01 | Automatischer Import der Aufträge aus ERP, WMS oder TMS (API, EDI, Datei) | M |
| SA-02 | Manuelle Erfassung und CSV/Excel-Import mit Plausibilitätsprüfung | M |
| SA-03 | Dialogassistent (Text und Sprache), um Packstücke hinzuzufügen, zu ändern, zu priorisieren und das Fahrzeug zu wählen | S |
| SA-04 | Messung der Abmessungen per Foto (Smartphone) oder per Messstation (Tiefenkamera, Dimensionierungsgerät) | S |
| SA-05 | Hinweis auf fehlende oder verdächtige Daten vor der Berechnung (z. B. Karton von 2 m³ mit 0,5 kg) | M |
| SA-06 | Prioritäten: Pflicht-, Wunsch- und optionale Packstücke | M |
| SA-07 | Gewünschte Positionsvorgaben: am Boden, oben, nahe den Türen, linke oder rechte Seite | S |

### 3.4 Planberechnung (CA)

| ID | Anforderung | Prio |
| --- | --- | --- |
| CA-01 | Automatische Berechnung des Plans für ein gewähltes Fahrzeug | M |
| CA-02 | Empfehlung des am besten geeigneten Fahrzeugs aus der verfügbaren Flotte | S |
| CA-03 | Aufteilung auf mehrere Fahrzeuge bei Minimierung ihrer Anzahl | S |
| CA-04 | Einstellbares Ziel: Anzahl Packstücke, Volumen, Gewicht, Wert, Priorität | M |
| CA-05 | Mehrere Varianten im Vergleich (z. B. maximaler Füllgrad vs. schnellste Beladung) | C |
| CA-06 | Erklärung für jedes nicht geladene Packstück (genauer Grund) | M |
| CA-07 | Sofortige Neuberechnung nach einer Änderung (Packstück hinzugefügt, fehlend, beschädigt) | M |
| CA-08 | Modus „Beladung läuft“: den Rest neu berechnen, wenn die Realität vom Plan abweicht | S |

### 3.5 Simulation und Führung (SI)

| ID | Anforderung | Prio |
| --- | --- | --- |
| SI-01 | Interaktive 3D-Ansicht (Drehen, Zoomen, Schnitt, Ansicht von der Tür) | M |
| SI-02 | Schrittweise Wiedergabe: Abspielen, Pause, vor, zurück, Geschwindigkeit | M |
| SI-03 | Text- und Bildanweisung je Packstück: Position, Ausrichtung, Auflage, Ladungssicherung | M |
| SI-04 | Farben nach Entladestelle, nach Art oder nach Zerbrechlichkeit | M |
| SI-05 | Schwerpunkt und Achslasten bei jedem Schritt aktualisiert | M |
| SI-06 | Manuelle Änderung (Packstück verschieben, drehen, ausschließen) mit sofortiger Regelprüfung | S |
| SI-07 | Bestätigung per Scan: Der Verlader scannt das Packstück, das System zeigt dessen Platz an | S |
| SI-08 | Simulation der Entladung Stopp für Stopp | C |

### 3.6 Dokumente und Rückverfolgbarkeit (DO)

| ID | Anforderung | Prio |
| --- | --- | --- |
| DO-01 | Ladeplan als PDF (Ansichten, geordnete Liste, Anweisungen) | M |
| DO-02 | Lastverteilungsplan (nach VDI 2700 Blatt 4) | M |
| DO-03 | Hinweise zur Ladungssicherung: empfohlene Mittel, Richtwert für die Anzahl der Zurrgurte, Bereiche für Formschluss/Stauholz | S |
| DO-04 | Fotos nach Abschluss der Beladung, Unterschrift von Fahrer und Rampenleiter | S |
| DO-05 | Export an TMS/ERP, Archivierung, Audit-Trail der Änderungen | M |
| DO-06 | Dashboard: Füllgrad, Bruch, Ladezeit, Abweichungen Plan/Ist | S |

### 3.7 Ladeliste (LI)

Der Nutzer muss alles, was er laden möchte, vor jeder Berechnung auf die für ihn passende Weise beschreiben können.

| ID | Anforderung | Prio |
| --- | --- | --- |
| LI-01 | Erfassung einer freien Liste: ein Objekt pro Zeile mit Menge, Abmessungen, Gewicht, Inhalt und Bemerkungen | M |
| LI-02 | Katalog gängiger Objekte mit typischen, änderbaren Abmessungen und Gewichten (Umzugskarton, Waschmaschine, Kühlschrank, Sofa, Matratze, Fahrrad, Palette …) | M |
| LI-03 | Erfassung per Sprache, über den Assistenten, per Foto oder per Dateiimport, die alle zur selben Liste führen | S |
| LI-04 | Gruppierung nach Raum, Kunde oder Entladestelle; Kennzeichnung unverzichtbarer und optionaler Objekte | S |
| LI-05 | Zerlegbare Objekte: Erfassung der aufgebauten und der zerlegten Form (z. B. Bett, Schrank); das System zeigt an, wann ein Zerlegen nötig ist | S |
| LI-06 | Die Liste bleibt jederzeit änderbar; jede Änderung löst die Berechnung neu aus | M |

### 3.8 Endkontrolle und freie Räume (CF)

Nach Fertigstellung des Plans muss der Nutzer alles im Detail kontrollieren und genau sehen können, wo noch Platz ist, um kleine Objekte der letzten Minute in der Praxis unterzubringen.

| ID | Anforderung | Prio |
| --- | --- | --- |
| CF-01 | Übersichtsansicht der abgeschlossenen Beladung: vollständige Liste mit Position, Ausrichtung, Laderang, Gewicht und Auflagen jedes Objekts | M |
| CF-02 | Auswahl eines Objekts in der 3D-Ansicht oder in der Liste: Detailblatt (Abmessungen, Gewicht, aufgenommene / zulässige Last, Nachbarn) | M |
| CF-03 | Filter und Ansichten: nach Entladestelle, nach Art, nur zerbrechliche Objekte, Schnittansicht je Längenabschnitt, Draufsicht, Ansicht von der Tür | M |
| CF-04 | Berechnung und Anzeige der freien Räume: Jeder Hohlraum wird in 3D mit seinen nutzbaren Abmessungen (L × B × H) und der aufnehmbaren Last dargestellt | M |
| CF-05 | Sortierung der freien Räume nach Größe und nach Zugänglichkeit von der Tür | S |
| CF-06 | Abschlusskennzahlen: Restvolumen, Restgewicht, nicht nutzbare Hohlräume (zu klein oder unzugänglich) | M |
| CF-07 | Modus „Kontrolle vor Ort“: Der Nutzer hakt jedes tatsächlich geladene Objekt ab oder scannt es; Abweichungen werden gemeldet | S |
| CF-08 | Foto nach Abschluss der Beladung, dem Plan zugeordnet (Nachweis, Streitfälle) | S |

### 3.9 Auffüllen der Resträume (RP)

Das System muss helfen, den verbleibenden Platz zu nutzen, ohne die bereits eingehaltenen Regeln zu verletzen.

| ID | Anforderung | Prio |
| --- | --- | --- |
| RP-01 | Schnelles Hinzufügen eines zusätzlichen Objekts nach der Berechnung: Das System schlägt mögliche, nach Rang sortierte Plätze vor, ohne bereits Geladenes zu verschieben | M |
| RP-02 | Umgekehrte Frage: „Was passt noch hinein?“ → Liste der wartenden Objekte oder Katalogobjekte, die in die Hohlräume passen | S |
| RP-03 | Passt ein Objekt nirgends hinein, minimaler Vorschlag: wenige Objekte verschieben, zerlegen oder auf das nächstgrößere Fahrzeug wechseln | S |
| RP-04 | Hohlräume dienen auch der Sicherheit: Das System schlägt vor, sie mit weichen Objekten oder Staumaterial zu füllen, wenn sie die Stabilität gefährden | M |

### 3.10 Modus „Passt das hinein?“ für die Vermietung (LO)

Eine Privatperson oder ein kleines Unternehmen muss vor der Buchung wissen, welches Mietfahrzeug für die eigenen Sachen ausreicht. cambio bietet beispielsweise Fahrzeuge vom Kleinwagen bis zum Transporter an ([source](https://www.berlin.de/tourismus/infos/sharing/carsharing/6286438-5695777-cambio.html)), gruppiert in Preisklassen ([source](https://www.mivodo.com/carsharing/anbieter/cambio/)).

| ID | Anforderung | Prio |
| --- | --- | --- |
| LO-01 | Katalog der Fahrzeugkategorien der Partnervermieter: Nutzvolumen, Innenabmessungen, Türöffnung, Nutzlast, erforderliche Fahrerlaubnis | M |
| LO-02 | Berechnung des kleinsten Fahrzeugs, in das alles passt, mit Füllgrad, sowie der Alternative „ein kleineres Fahrzeug in zwei Fahrten“ | M |
| LO-03 | Direkter Vergleich von 2 oder 3 Kategorien: was hineinpasst, was übrig bleibt, freier Platz | S |
| LO-04 | Prüfung der Durchfahrt durch die Türen (lange oder hohe Objekte, nötige Schräglage) und der Innenhöhe | M |
| LO-05 | Prüfung der Fahrerlaubnis: Warnung, wenn die Ladung ein Fahrzeug erfordert, das mit der Fahrerlaubnis Klasse B nicht gefahren werden darf | M |
| LO-06 | Einfache Schritt-für-Schritt-Anweisungen zum Selbstbeladen, ohne Fachjargon, mit Tipps zum Verstauen und Verzurren | M |
| LO-07 | Teilen des Plans per Link (Freunde, die beim Umzug helfen) | C |
| LO-08 | Direkter Link zur Buchung beim Partnervermieter, ohne dass das System die Bezahlung der Miete abwickelt | C |
| LO-09 | Die Fahrzeugdaten stammen von den Vermietern (Partnerschaftsvereinbarung oder geprüfte Erhebung), niemals aus nicht gekennzeichneten Schätzungen | M |

## 4. Waren und Schutz vor Schäden

Das System muss jede Art von Ware laden, nicht nur Kartons, und sicherstellen, dass weder die Verpackung noch der Inhalt beschädigt werden. Jede Ladeeinheit wird durch ein geometrisches Modell, ein Festigkeitsmodell und inhaltsbezogene Regeln beschrieben.

### 4.1 Typologie der Ladeeinheiten

| Art | Geometrisches Modell | Zu berücksichtigende spezifische Regeln |
| --- | --- | --- |
| Karton, Packstück | Quader | Stauchwiderstand, Ausrichtung, Stapeln, Feuchte |
| Palette (EPAL 1200 × 800, Industriepalette 1200 × 1000, Halbpalette) | Quader mit Unterbau | Aufnahme durch Stapler (Gabelrichtung), Stapelbarkeit Palette auf Palette, Überstand der Ladung |
| Holzkiste, Gitterbox, Kunststoffbehälter | Starrer Quader | Hohe Festigkeit, hohes Eigengewicht |
| Zylinder: Rolle, Coil, Fass | Zylinder stehend oder liegend | Verkeilen bei liegender Lage zwingend, Rollrichtung quer oder längs, Stapeln in der Mulde (Nestlage) |
| Langgut: Rohre, Profile, Holz, Platten | Langgestreckter Quader | Mehrfache Auflagepunkte, maximaler Überhang, seitliche Beladung |
| Säcke, Big Bags | Verformbare Box | Begrenzte Stapelhöhe, vollflächige Auflage |
| IBC 1 000 L | Quader | Flüssigkeit (Schwappeffekt), am Boden, ADR möglich |
| Maschinen, Ausrüstung | Hüllquader + außermittiger Schwerpunkt | Eigene Zurrpunkte, nichts darauf, Schwerpunkt angegeben |
| Rollbehälter, Rollcontainer | Box auf Rollen | Bremsen, Sicherung durch Sperrstangen, nicht stapelbar |
| Möbel, unregelmäßige Objekte | Hüllquader oder zusammengesetzte Form | Empfindliche Bereiche (Ecken, Glasflächen), Schutz, Ineinanderstellen möglich |

Das System muss neue, vom Administrator definierte Arten (Form, Standardregeln) ohne Entwicklungsaufwand akzeptieren.

### 4.2 Festigkeit von Kartonverpackungen

Ein zerdrückter Karton ist die häufigste Bruchursache beim Stapeln. Das System berechnet für jeden Karton die maximale Last, die er tragen kann, und prüft anschließend, dass die darüber kumulierte Last diesen Wert niemals überschreitet.

**Schätzung der Festigkeit (BCT).** Gibt der Lieferant keinen gemessenen Wert an, schätzt das System ihn mit der vereinfachten McKee-Formel aus dem Kantenstauchwiderstand der Wellpappe (ECT), ihrer Dicke und dem Umfang der Schachtel ([source](https://research.gatech.edu/sites/default/files/2021-06/effects-of-moisture-content-on-box-compression-strength.pdf)):

```latex
BCT = 5{,}87 \times ECT \times \sqrt{Z \times t}
```

Dabei ist Z der Umfang der Grundfläche und t die Dicke der Pappe (Ursprungseinheiten: lb, lb/in, in; Umrechnung in N und mm im System).

**Zulässige Last im Transport.** Der Laborwert wird durch Faktoren reduziert: Feuchte, Lagerdauer, Überstand auf der Palette, Kreuzstapelung, wie es die marktüblichen Palettierungsprogramme tun ([source](https://www.scribd.com/document/448642012/TOPS-pack-pdf)). Die Feuchte wiegt schwer: Ein Karton verliert die Hälfte oder mehr seiner Festigkeit, wenn die relative Luftfeuchte von 50 % auf 90 % steigt ([source](https://repository.up.ac.za/server/api/core/bitstreams/6f377e8a-42a7-4ffe-991b-0671f2d64b90/content)).

```latex
F_{adm} = \frac{BCT \times k_{humidité} \times k_{durée} \times k_{débord} \times k_{gerbage}}{S}
```

Zugehörige Anforderungen:

- **EM-01 (M)**: Rangfolge der Daten → gemessener BCT > geschätzter BCT (ECT bekannt) > vorsichtiger Standardwert je Kartonklasse (einwellig, zweiwellig, dreiwellig).
- **EM-02 (M)**: Der Sicherheitsfaktor S und die Faktoren k sind je Kunde, je Jahreszeit (Feuchte) und je Transportart (Kühlfahrzeug = feucht) einstellbar.
- **EM-03 (M)**: Berechnung der Last, die jedes Packstück auf die tragenden Packstücke überträgt, anteilig nach Auflageflächen verteilt und bis zum Ladeboden weitergeleitet.
- **EM-04 (S)**: Abschlag, wenn ein Karton überbrückend auf zwei Packstücken aufliegt oder übersteht (Verlust der Kantenfestigkeit).
- **EM-05 (S)**: Die vertikale Beschleunigung während der Fahrt (Stöße, Schlaglöcher) wird über einen einstellbaren dynamischen Faktor berücksichtigt.

### 4.3 Inhalt und Schutzregeln

Der Inhalt bestimmt Standardregeln, die je Artikel änderbar sind.

| Inhaltskategorie | Standardregeln |
| --- | --- |
| Glas, Keramik, Spiegel | „Oben“ vorgeschrieben, nichts darauf oder sehr begrenzte Auflast, niemals in der ersten Reihe an der Tür, seitliche Formschlusssicherung |
| Flüssigkeiten (Getränke, Öle, Reinigungsmittel) | Stehend, möglichst unten, niemals über empfindlichen Produkten (Leckagegefahr) |
| Elektronik, wertvolle Geräte | Stoß- und feuchteempfindlich, niemals unter Flüssigkeiten, mittlerer Bereich (weniger Vibrationen) |
| Lebensmittel | Trennung von Chemikalien, geruchsintensiven und verschmutzten Produkten, Einhaltung der Temperatur, Sauberkeit |
| Pharmazeutika | Kontrollierte Temperatur, Rückverfolgbarkeit der Charge |
| Chemikalien und Gefahrgüter | ADR-Regeln (§ 5.4), Zugänglichkeit im Störfall |
| Schwere Lasten, Metall | Am Boden, mittig und auf der Längsachse, hohe Dichte = geringe Auflast von oben |
| Textilien, leichte und sperrige Artikel | Oben, Füllen von Hohlräumen |
| Möbel | Schutz von Ecken und Flächen, „oben“ häufig vorgeschrieben |

- **CO-01 (M)**: Verträglichkeitsmatrix zwischen Kategorien (verboten, zulässig mit Abstand oder Trennung, zulässig).
- **CO-02 (M)**: Regel „niemals über“ und „niemals neben“ zwischen Kategorien.
- **CO-03 (S)**: Berücksichtigung von Erfahrungswerten: Ein häufig beschädigter Artikel erhält strengere Regeln (nach menschlicher Freigabe).

### 4.4 Temperatur und Kühlkette

Das ATP-Übereinkommen definiert Klassen von isothermen Fahrzeugen und Kühlfahrzeugen, zum Beispiel FRA oder FRC ([source](https://docshipper.com/glossary/atp-agreement-perishable-definition-logistique/)).

- **TE-01 (M)**: Jeder Artikel trägt einen Temperaturbereich; das System lehnt ein Fahrzeug ab, dessen Klasse oder Temperatur nicht passt.
- **TE-02 (S)**: Mehrtemperatur-Abteile mit verschiebbaren Trennwänden.
- **TE-03 (S)**: Einhaltung der Luftzirkulation in Kühlfahrzeugen: freier Raum unter der Decke, vor dem Aggregat und entlang der Wände, ohne die Rückluft zu blockieren ([source](https://www.gcca.org/sites/default/files/GCCA%20Refrigerated%20Transportation%20Best%20Practices%20Guide%20_%20v3.0.pdf)).

### 4.5 Fehlende Daten

- **DM-01 (M)**: Ohne Abmessungen kann der Artikel nicht platziert werden; das System schlägt die Messung per Foto oder eine Eingabe vor.
- **DM-02 (M)**: Ohne Gewicht wird ein geschätzter Wert (typische Dichte der Kategorie × Volumen) verwendet, als „geschätzt“ gekennzeichnet und im Plan ausgewiesen.
- **DM-03 (M)**: Ohne Angabe zur Zerbrechlichkeit gilt die vorsichtige Annahme (begrenztes Stapeln), niemals die optimistische.

## 5. Physikalische und rechtliche Randbedingungen

Ein Plan ist nur gültig, wenn er die gesetzlichen Gewichte, die Verteilung auf die Achsen, die Stabilität jedes Packstücks und die Anforderungen an die Ladungssicherung einhält. Die Regeln unterscheiden sich je nach Land: Sie werden in versionierten Regelsätzen gespeichert, und das System wendet die strengste Regel der durchfahrenen Länder an.

### 5.1 Gesetzliche Gewichte und Abmessungen

- Im grenzüberschreitenden Verkehr begrenzt die Richtlinie 96/53/EG Fahrzeugkombinationen mit 5 oder 6 Achsen auf 40 Tonnen ([source](https://questions.assemblee-nationale.fr/dyn/13/questions/QANR5L13QE112866.pdf)).
- 44 Tonnen sind im grenzüberschreitenden Verkehr nur für Fahrzeugkombinationen mit 5 und mehr Achsen mit dreiachsiger Zugmaschine im intermodalen Transport von Containern oder Wechselbrücken zulässig ([source](https://questions.assemblee-nationale.fr/q16/16-1666QE.htm)).
- Einige Länder erlauben auf ihrem Gebiet mehr. Beispiel: In Frankreich ist zwischen 40 und 44 Tonnen die Antriebsachse auf 12 Tonnen und ein Dreiachsaggregat (Tridem) auf 27 Tonnen begrenzt ([source](https://www.normandie.developpement-durable.gouv.fr/IMG/pdf/Plaquette_ministere.pdf)).
- Die Richtlinie wird auf europäischer Ebene überarbeitet ([source](https://data.consilium.europa.eu/doc/document/ST-15611-2025-INIT/fr/pdf)): Die Regeln müssen ohne erneutes Deployment aktualisiert werden können.

| ID | Anforderung | Prio |
| --- | --- | --- |
| RG-01 | Prüfung von Gesamtgewicht, Nutzlast und Achslasten je nach Land und Art des Vorgangs | M |
| RG-02 | Regelsätze je Land, versioniert und datiert, vom Hersteller gepflegt | M |
| RG-03 | Berechnung mit dem tatsächlichen Leergewicht von Fahrzeug und Zugmaschine, Kraftstoff und Ausstattung | S |

### 5.2 Lastverteilung auf die Achsen

Die VDI 2700 Blatt 4 beschreibt die Erstellung von Lastverteilungsplänen; ihre Fassung vom Januar 2026 ersetzt die von 2012 ([source](https://www.dinmedia.de/en/technical-rule/vdi-2700-blatt-4/395633030)). Sie soll das Überschreiten der zulässigen Lasten und eine zu geringe Last auf der Lenk- oder Antriebsachse verhindern ([source](https://www.verkehrsrundschau.de/nachrichten/recht-geld/vdi-aktualisiert-regeln-zur-ladungssicherung-im-lkw-3800826)).

Für ein Fahrzeug mit zwei Auflagepunkten (Sattelkupplung und Achsgruppe oder Vorder- und Hinterachse) berechnet sich die Last auf dem hinteren Auflagepunkt aus der Lage des Schwerpunkts:

```latex
F_{arrière} = m \cdot g \cdot \frac{x_{G} - x_{A}}{x_{B} - x_{A}} \qquad F_{avant} = m \cdot g - F_{arrière}
```

- **RE-01 (M)**: Berechnung der Achslasten für den vollständigen Plan und nach jeder Entladestelle (eine Teilentladung kann eine Überlastung verursachen oder die Lenkachse entlasten).
- **RE-02 (M)**: Lage des Schwerpunkts in Länge, Breite und Höhe; Warnung bei seitlichem Versatz oder hohem Schwerpunkt (Kippgefahr).
- **RE-03 (M)**: Konzentrierte Lasten: Eine schwere Maschine mit kleiner Aufstandsfläche wird gegen die Kurve der zulässigen Last des Fahrzeugs (Herstellerdiagramm) geprüft.
- **RE-04 (S)**: Fahrzeuge mit mehr als zwei Auflagepunkten (Solo-Lkw mit Anhänger, Liftachsen): verallgemeinertes statisches Modell.

### 5.3 Ladungssicherung und Sicherheit der Ladung

In Deutschland werden in der Berechnungspraxis 0,8 g nach vorn sowie 0,5 g nach hinten und zur Seite angesetzt; andere europäische Länder setzen 1,0 g nach vorn an ([source](https://tis-gdv.de/?p=39087)). Die Norm EN 12195-1 regelt die Berechnung der Blockier- und Sicherungskräfte ([source](https://knowledge.bsigroup.com/products/load-restraining-on-road-vehicles-safety-calculation-of-securing-forces/standard)). Ein Aufbau nach EN 12642 XL muss an der Stirnwand 50 % der Nutzlast, an den Seiten 40 % und am Heck 30 % standhalten ([source](https://www.tuev-nord.de/en/company/traffic/manufacturers/whole-vehicles/type-approvals-special-vehicles-commercial-vehicles-motorbikes/safety-of-loads/tests-of-vehicle-bodies)). Gängige Antirutschmatten bieten einen Reibbeiwert von mindestens 0,6 ([source](https://spanset.com/uploads/cms-files/fr/ft-grip-g.pdf)).

**Kippkriterium** für ein Packstück unter einer Beschleunigung mit dem Beiwert c (b = Breite in der betrachteten Richtung, h\_G = Höhe des Schwerpunkts):

```latex
\frac{b}{2\,h_{G}} \geq c \quad \Rightarrow \quad \text{colis stable sans arrimage contre le basculement}
```

| ID | Anforderung | Prio |
| --- | --- | --- |
| AR-01 | Wahl des Satzes von Beschleunigungsbeiwerten (VDI, CTU, Land) | M |
| AR-02 | Berechnung der Blockierung durch die Stirnwand gemäß Aufbauzertifizierung (L, XL, Wert in daN) | M |
| AR-03 | Erkennung von Hohlräumen: jeden Hohlraum oberhalb eines einstellbaren Schwellwerts melden, Staupolster, Keile oder Sperrstangen vorschlagen | M |
| AR-04 | Prüfung auf Kippen Packstück für Packstück, nach vorn und zur Seite | M |
| AR-05 | Orientierende Schätzung der Anzahl der Zurrgurte (Niederzurren oder Direktzurren) nach EN 12195-1, mit einstellbaren Reibbeiwerten | S |
| AR-06 | Empfehlung von Antirutschmatten, Kantenschützern, Sperrbalken | S |
| AR-07 | Das Ergebnis ist eine Entscheidungshilfe: Freigabe durch eine geschulte Person zwingend | M |

### 5.4 Gefahrgüter (ADR)

- Die Tabelle 7.5.2.1 des ADR legt die Zusammenladeverbote nach Gefahrzetteln fest ([source](https://www.techniques-ingenieur.fr/en/resources/article/ti593/transporting-dangerous-goods-what-are-your-obligations-fic1076/v1/our-advice-3)).
- Der § 7.5.4 schreibt Vorsichtsmaßnahmen gegenüber Nahrungsmitteln für die Klassen 6.1, 6.2 und bestimmte Stoffe der Klasse 9 vor: Trennwand mindestens so hoch wie die Versandstücke, Trennung durch andere Versandstücke oder ein Abstand von mindestens 0,8 m ([source](https://www.hse.gov.uk/CDG/commonproblems/foodstuffs.htm)).

| ID | Anforderung | Prio |
| --- | --- | --- |
| AD-01 | Integrierte ADR-Zusammenlade-Matrix 7.5.2, bei jeder Ausgabe des ADR aktualisiert | M |
| AD-02 | Trennung von Nahrungsmitteln nach 7.5.4 (Trennwand, dazwischenliegende Versandstücke oder 0,8 m) | M |
| AD-03 | Berechnung der ADR-Punkte (Freistellung 1.1.3.6) und Warnung zur orangefarbenen Kennzeichnung | S |
| AD-04 | Gefährliche Versandstücke zugänglich platziert, „oben“ beachtet, niemals unter schweren Lasten | M |
| AD-05 | Freigabe durch den Gefahrgutbeauftragten oder eine befugte Person zwingend | M |

### 5.5 Statische Stabilität und Handhabung

| ID | Anforderung | Prio |
| --- | --- | --- |
| ST-01 | Einstellbare Mindestauflagefläche (standardmäßig 70 bis 80 %) und Auflage aller vier Ecken bei starren Lasten | M |
| ST-02 | Zulässige Bodenbelastung (kg/m²) und Punktlast des Gabelstaplers auf dem Ladeboden | S |
| ST-03 | Durchführbarkeit der Handhabung: realisierbare Ladereihenfolge (kein „schwebendes“ Packstück), Einfahrrichtung der Gabeln, Türhöhe | M |
| ST-04 | Ergonomie: maximale Höhe für manuelles Absetzen je nach Gewicht (Schwellwerte vom Kunden und der Arbeitsmedizin festgelegt) | S |
| ST-05 | Beladung von hinten, von der Seite (Schiebeplane) oder von oben je nach Fahrzeug | S |

## 6. Optimierungsmotor

Der Motor kombiniert eine schnelle konstruktive Heuristik mit einer verbessernden Metaheuristik: Dieser Ansatz funktioniert im Produktivbetrieb, da das Problem stark NP-schwer ist ([source](https://arxiv.org/html/2504.04421v3)) und zahlreiche reale Randbedingungen berücksichtigen muss.

### 6.1 Ziele

Die Ziele sind hierarchisch geordnet, wobei die Reihenfolge je Kunde einstellbar ist:

1. Alle harten Randbedingungen einhalten (Sicherheit, Recht, Schutz der Ware).
2. Alle Pflicht-Packstücke laden.
3. Das gewählte Ziel maximieren: Anzahl Packstücke, Volumen, Gewicht oder Wert.
4. Sekundärkriterien optimieren: niedriger und mittiger Schwerpunkt, wenig Hohlräume, schnelle Beladung (gleiche Packstücke gruppiert), gleichmäßige Wände.

### 6.2 Harte und weiche Randbedingungen

| Harte Randbedingungen (niemals verletzt) | Weiche Randbedingungen (mit Strafkosten belegt) |
| --- | --- |
| Fahrzeugabmessungen, keine Überlappung | Gruppierung nach Referenz |
| Nutzlast, Achslasten | Idealer Schwerpunkt |
| Vorgeschriebene Ausrichtung, „nichts darauf“ | Gewünschte Position (Tür, oben, unten) |
| Festigkeit der Verpackungen | Resthohlräume unterhalb des Warnschwellwerts |
| Mindestauflagefläche, Kippen | Ergonomische Absetzhöhe |
| Lieferreihenfolge (kein blockiertes Packstück) | Anzahl der Handhabungen |
| ADR- und Lebensmittelverträglichkeit, Temperatur | Geschätzte Ladezeit |

### 6.3 Algorithmen

- **Konstruktion**: Platzierung auf „Extrempunkten“ (Crainic, Perboli, Tadei), eine problemunabhängige Regel, die zusätzliche Randbedingungen zulässt ([source](https://iris.polito.it/retrieve/handle/11583/1512183/47303/extr-points-crainic-perboli-tadei-final.pdf)). Sie ist die Grundlage des aktuellen Prototyps.
- **Verbesserung**: adaptive Large Neighbourhood Search (ALNS), Beam Search oder genetischer Algorithmus über Reihenfolge und Ausrichtung der Packstücke, mit Zeitbudget.
- **Konstruktion in Wänden oder Lagen** für homogene Ladungen (Paletten, gleiche Kartons): für den Verlader schneller auszuführen.
- **Exaktes Modell** (ganzzahlige lineare Programmierung) für kleine Instanzen und zur Messung des Abstands zum Optimum; die Literatur bietet Modelle mit Stabilität und Tragfähigkeit ([source](https://www.scielo.br/j/pope/a/3Fcz83HRMVSZP7f6J6SNZLp/)).
- **Bestärkendes Lernen** optional (Phase 4): Neuere Arbeiten können mehrere Containergrößen und Stabilitätsbedingungen behandeln ([source](https://www.ijcai.org/proceedings/2026/479)), viele Modelle funktionieren jedoch nur für die im Training gesehene Containergröße ([source](https://arxiv.org/html/2409.05344v2)).
- **Mehrere Fahrzeuge**: Zuordnung der Aufträge zu den Fahrzeugen (Anzahl oder Kosten minimieren), danach Beladung jedes Fahrzeugs.
- **Online-Reoptimierung**: Fehlt ein Packstück, ist es beschädigt oder kommt zusätzlich hinzu, wird der Rest neu berechnet und das bereits Geladene beibehalten.

### 6.4 Leistungs- und Qualitätsanforderungen

| ID | Anforderung | Ziel |
| --- | --- | --- |
| OP-01 | Rechenzeit, Sattelauflieger, bis 300 Packstücke | < 10 s |
| OP-02 | Rechenzeit, bis 1 000 Packstücke | < 60 s |
| OP-03 | Neuberechnung nach geringfügiger Änderung | < 3 s |
| OP-04 | Qualität auf öffentlichen Testdatensätzen der Literatur und auf 50 realen Fällen des Kunden | Abstand veröffentlicht, auf dem Niveau marktüblicher Werkzeuge |
| OP-05 | Reproduzierbarkeit: gleiche Daten und Parameter = gleicher Plan | Fester Seed |
| OP-06 | Erklärbarkeit: Grund jeder Nichtverladung und jeder durch Randbedingungen erzwungenen Wahl | 100 % der nicht geladenen Packstücke |
| OP-07 | Unabhängige Validierung: Ein separates Prüfmodul prüft jeden Plan vor der Veröffentlichung erneut | Zwingend |

## 7. Künstliche Intelligenz

Die KI dient drei Zwecken: die Packstücke verstehen (Vision), mit dem Nutzer kommunizieren (Assistent) und von Experten lernen. Sie entscheidet niemals allein über die Sicherheit: Jeder Plan wird vom deterministischen Motor berechnet und geprüft.

### 7.1 Vision: Abmessungen, Inhalt, Zustand

Ein einzelnes Foto liefert keinen Maßstab. Es braucht daher eine bekannte Referenz oder eine Tiefenmessung. Drei Stufen sind vorgesehen:

| Stufe | Hardware | Prinzip | Angestrebte Genauigkeit (im Test zu validieren) |
| --- | --- | --- | --- |
| N1 | Smartphone, gedruckter Marker (ArUco) oder A4-Blatt | Homographie ausgehend von der Referenz, automatische Kantenerkennung | ± 2 cm |
| N2 | Smartphone mit LiDAR-Sensor | Punktwolke, minimaler Hüllquader | ± 1 cm |
| N3 | Feste Station mit Tiefenkamera, in Reihe mit der Waage | Orientierter Hüllquader und Volumengewicht, wie mit einer Intel RealSense D415 gezeigt ([source](https://proceedings.spiedigitallibrary.org/profile/metin.kahraman-4005056)) | ± 0,5 cm |

Für das reine Bild schreitet die Forschung voran: Parcel3D (KIT/FZI) rekonstruiert die Form eines intakten oder beschädigten Pakets aus einem einzigen RGB-Bild, mit öffentlichem Datensatz und Code ([source](https://a-nau.github.io/parcel3d)).

| ID | Anforderung | Prio |
| --- | --- | --- |
| VI-01 | Messung der drei Abmessungen mit Konfidenzwert; menschliche Freigabe bei geringer Konfidenz | M |
| VI-02 | Echtzeitmodus (Kamera) und Bildimportmodus | M |
| VI-03 | Erkennen der Handhabungssymbole (zerbrechlich, oben, nicht stapeln, vor Nässe schützen) und der ADR-Gefahrzettel, um Regeln vorzuschlagen | S |
| VI-04 | Lesen von Barcodes und Etiketten (SSCC, Referenz), um das Foto mit dem Artikel zu verknüpfen | S |
| VI-05 | Erkennung einer beschädigten Verpackung beim Wareneingang, mit archiviertem Foto (Nachweis im Streitfall) | C |
| VI-06 | Nicht quaderförmige Formen (Zylinder, unregelmäßige Objekte): Schätzung der Form und des Hüllquaders | S |
| VI-07 | Freigegebene Messungen ergänzen die Artikelstammdaten (eine Messung gilt für alle folgenden Sendungen) | M |

### 7.2 Dialogassistent

Ein Sprachmodell übersetzt Anfragen in strukturierte Aktionen (Packstück hinzufügen, Fahrzeug wechseln, Position vorgeben). Es berechnet den Plan niemals selbst, da diese Modelle bei großen kombinatorischen Instanzen nachlassen ([source](https://arxiv.org/html/2601.06502)).

| ID | Anforderung | Prio |
| --- | --- | --- |
| AS-01 | Verständnis natürlicher Sprache: Mengen, Abmessungen und Einheiten, Gewichte, Inhalt, Entladestelle, Randbedingungen („nichts darauf“, „an die Tür“) | M |
| AS-02 | Funktionsaufrufe nach einem strikten Schema; jede Aktion wird vom Server validiert und dem Nutzer bestätigt | M |
| AS-03 | Rückfragen, wenn eine Angabe fehlt | M |
| AS-04 | Erklärung der Ergebnisse: „Warum wird dieses Packstück nicht geladen?“, „Was muss ich herausnehmen, um X hinzuzufügen?“ | S |
| AS-05 | Mehrsprachig (mindestens Französisch, Deutsch, Englisch, Polnisch, Rumänisch, Türkisch) und Sprachsteuerung an der Rampe | S |
| AS-06 | Eingeschränkter Betrieb ohne KI: Alle Aktionen bleiben über Formulare möglich | M |

### 7.3 Lernen des Know-hows

Dies ist die direkte Antwort auf das Ausgangsproblem: erfassen, was die besten Verlader tun.

- **AP-01 (M)**: Aufzeichnung der manuellen Korrekturen an den Plänen (Verschieben, Drehen, Ablehnen) mit ihrem Grund.
- **AP-02 (S)**: Anpassung der Gewichte der Bewertungsfunktion auf Basis dieser Korrekturen, vor der Inbetriebnahme von einem Experten freigegeben.
- **AP-03 (C)**: Imitationslernen anhand der von Experten umgesetzten Pläne, genutzt zum Vorschlagen von Varianten.
- **AP-04 (S)**: Rückkopplungsschleife: Jeder gemeldete Schaden wird mit dem Plan und der Position des Packstücks verknüpft, um fehlende Regeln zu erkennen.
- **AP-05 (M)**: Jede erlernte Regel ist lesbar, versioniert und umkehrbar (keine Blackbox).

## 8. Integrationen in die IT-Landschaft

Ein Großkunde übernimmt das Werkzeug nur, wenn es sich ohne Doppelerfassung in seine bestehenden Abläufe einfügt. Die Integration erfolgt über eine dokumentierte REST-API und über Standardkonnektoren.

| ID | System | Datenfluss | Prio |
| --- | --- | --- | --- |
| IN-01 | Öffentliche REST-API (OpenAPI), Webhooks | Alle Funktionen per API zugänglich; Benachrichtigung „Plan bereit“, „Beladung abgeschlossen“ | M |
| IN-02 | ERP (z. B. SAP S/4HANA) | Artikeldaten, Aufträge, Rückmeldung des Plans | M |
| IN-03 | WMS | Kommissionierwellen, Bereitstellungsreihenfolge an der Rampe abgestimmt auf die Ladereihenfolge | M |
| IN-04 | TMS | Verfügbare Fahrzeuge, Touren und Reihenfolge der Stopps, Rückmeldung des Füllgrads | M |
| IN-05 | EDI (EDIFACT, z. B. Lieferavis) | Import der Sendungen der auftraggebenden Kunden | S |
| IN-06 | CSV- / Excel-Dateien | Import und Export für Kunden ohne Integration | M |
| IN-07 | Scanterminals (Barcodes GS1/SSCC) | Bestätigung Packstück für Packstück an der Rampe | S |
| IN-08 | Dimensionierungsgeräte und Waagen | Automatische Abmessungen und Gewichte beim Wareneingang | S |
| IN-09 | Fahrzeugtelematik | Gemessene Achslasten (falls Sensoren vorhanden), Position | C |
| IN-10 | Unternehmensverzeichnis (SSO SAML / OpenID Connect) | Authentifizierung und Rollen | M |

## 9. Nicht funktionale Anforderungen

Für ein Großunternehmen wiegen Zuverlässigkeit, Sicherheit und Konformität ebenso schwer wie die Funktionen.

### 9.1 Leistung und Verfügbarkeit

| ID | Anforderung | Ziel |
| --- | --- | --- |
| NF-01 | Verfügbarkeit des Dienstes (Betriebszeiten) | ≥ 99,9 % |
| NF-02 | Antwortzeit der Bildschirme | < 1 s für 95 % der Anfragen |
| NF-03 | Flüssigkeit der 3D-Ansicht auf einem Standard-Tablet, 500 Packstücke | ≥ 30 Bilder/s |
| NF-04 | Offline-Modus an der Rampe: Planansicht und Bestätigung per Scan, Synchronisierung bei Wiederkehr des Netzes | Zwingend |
| NF-05 | Skalierbarkeit: Hunderte Standorte, Tausende Pläne pro Tag | Horizontale Architektur |
| NF-06 | Datensicherung und Wiederherstellung: RPO / RTO | ≤ 1 h / ≤ 4 h |

### 9.2 Sicherheit

- **SE-01 (M)**: Verschlüsselung bei der Übertragung (TLS 1.2+) und im Ruhezustand, Hosting in der EU.
- **SE-02 (M)**: Feingranulare Rollen und Rechte je Standort, Kunde und Funktion; unveränderliches Audit-Protokoll.
- **SE-03 (M)**: Jährliche Penetrationstests, Schwachstellenmanagement, sichere Entwicklung.
- **SE-04 (S)**: Weg zur Zertifizierung nach ISO/IEC 27001 (in Ausschreibungen häufig gefordert) und NIS2-Konformität für betroffene Kunden.
- **SE-05 (M)**: Strikte Datentrennung zwischen Kunden (Mandantenfähigkeit).

### 9.3 Datenschutz (DSGVO)

- **PD-01 (M)**: Datenminimierung: Das System verarbeitet überwiegend Warendaten; personenbezogene Daten beschränken sich auf Konten, Unterschriften und Protokolle.
- **PD-02 (M)**: Fotos dürfen nicht der Identifizierung von Personen dienen; bei Bedarf automatische Unkenntlichmachung von Gesichtern und Kennzeichen.
- **PD-03 (M)**: Verzeichnis von Verarbeitungstätigkeiten, Auftragsverarbeitungsvertrag (Art. 28), einstellbare Aufbewahrungsfristen.

### 9.4 Europäische KI-Verordnung (AI Act)

Anhang III stuft Systeme als hochriskant ein, die Aufgaben auf Grundlage des individuellen Verhaltens zuweisen oder die Leistung von Beschäftigten überwachen und bewerten ([source](https://ogletree.com/?p=89498)). Für diese Systeme gelten die Pflichten ab dem 2. Dezember 2027 ([source](https://ogletree.com/insights-resources/blog-posts/eu-nears-approval-of-agreement-to-delay-rules-for-ai-use-in-employment-decisions/)).

- **IA-01 (M)**: Gestaltungsentscheidung: Das Produkt optimiert die Beladung, nicht die Menschen. Die Kennzahlen bleiben je Rampe oder Standort aggregiert, ohne individuelle Rangfolge der Verlader, um außerhalb der Hochrisikokategorie zu bleiben.
- **IA-02 (M)**: Fordert ein Kunde individuelle Kennzahlen, sind eine vorherige rechtliche Prüfung und die Information der Arbeitnehmervertretung erforderlich.
- **IA-03 (M)**: Transparenz: Der Nutzer weiß, wann er mit einer KI kommuniziert und welche Daten aus einer KI-Schätzung stammen.
- **IA-04 (S)**: Schulung der Nutzer im Umgang mit KI (Pflicht zur KI-Kompetenz bereits in Kraft).

### 9.5 Ergonomie und Barrierefreiheit

- **ER-01 (M)**: Oberfläche mit Handschuhen bedienbar: Touch-Ziele von mindestens 44 px, hohe Kontraste, lesbar in praller Sonne und an einer dunklen Rampe.
- **ER-02 (M)**: Ein neuer Nutzer erstellt ohne Schulung in weniger als 10 Minuten einen einfachen Plan (Nutzertest).
- **ER-03 (S)**: Oberfläche in die Sprachen der Standorte übersetzt; metrische und imperiale Einheiten.
- **ER-04 (S)**: Konformität mit WCAG 2.2 Stufe AA für die Desktop-Bildschirme.

### 9.6 Softwarequalität

- **QL-01 (M)**: Abdeckung des Motors durch automatisierte Tests ≥ 85 %, Satz von Referenzfällen bei jeder Version erneut durchlaufen.
- **QL-02 (M)**: Jeder Plan wird von einem vom Motor unabhängigen Validator erneut geprüft (siehe OP-07).
- **QL-03 (S)**: Versionierung der Regeln und des Motors: Ein archivierter Plan kann identisch neu berechnet werden.

## 10. Technische Architektur und Datenmodell

Die Architektur trennt Berechnung (Motor), Prüfung (Validator) und KI (Vision, Assistent), damit sich jeder Baustein weiterentwickeln kann, ohne die Sicherheit der Pläne in Frage zu stellen.

[Diagramm nicht exportiert: Zielarchitektur · 4 Kanäle, 6 Dienste, 4 Datenbausteine\]

Der Motor ist der einzige Baustein, der einen Plan erzeugt; der Validator prüft ihn vor jeder Veröffentlichung erneut; die KI liefert Daten, entscheidet aber niemals über die Platzierung.

### 10.1 Empfohlene Technologieauswahl

| Schicht | Empfehlung | Begründung |
| --- | --- | --- |
| Oberfläche | React + TypeScript, Three.js, Progressive Web App (PWA) | Eine einzige Codebasis für Desktop, Tablet und Smartphone; Offline-Modus |
| Fach-API | Java Spring Boot oder Python FastAPI | Unternehmensstandards, Integrationsökosystem |
| Motor | Prototyp in Python, Produktivversion in Rust oder C++ über gRPC bereitgestellt | Rechenintensiv, garantierte Antwortzeiten |
| Daten | PostgreSQL, S3-kompatibler Objektspeicher mit Hosting in der EU, Redis | Zuverlässigkeit, komplexe Abfragen, Cache |
| Ereignisse | RabbitMQ oder Kafka | Entkopplung von ERP/WMS/TMS, Webhooks |
| Vision | PyTorch (Erkennung, Segmentierung, Rekonstruktion), ARKit / ARCore auf Mobilgeräten, ONNX am Edge | Aktuelle Modelle, lokale Ausführung möglich |
| Assistent | Sprachmodell über eine Abstraktionsschicht, Funktionsaufrufe | Unabhängigkeit vom Anbieter |
| Betrieb | Kubernetes, CI/CD, OpenTelemetry | Skalierbarkeit, Beobachtbarkeit |

### 10.2 Datenmodell (Hauptentitäten)

| Entität | Schlüsselattribute |
| --- | --- |
| Standort | Adresse, Rampen, Zeitzone, Standardregelsätze |
| Fahrzeugmodell | Typ, nutzbare Abmessungen, Türen, zGG, Leergewicht, Achsen, Aufbauzertifizierung, Zurrpunkte, Lastkurve |
| Fahrzeug | Kennzeichen, Modell, Standort, Verfügbarkeit, Abweichungen vom Modell |
| Artikel | Referenz, Art der Einheit, Abmessungen, Gewicht, Inhalt, Verpackung, BCT/ECT, Ausrichtung, Stapeln, ADR, Temperaturbereich, Fotos |
| Messung | Artikel, Quelle (Foto, LiDAR, Station), Werte, Konfidenz, freigegeben von, Datum |
| Sendung | Positionen (Artikel, Menge), Entladestelle, Priorität, Lieferzeitfenster, Kundenanforderungen |
| Ladeplan | Fahrzeug, Sendungen, Ziel, Parameter, Version von Motor und Regeln, Status, Unterschriften |
| Platzierung | Plan, Packstück, Position x/y/z, Ausrichtung, Laderang, Auflagen, aufgenommene Last, Sicherungshinweis |
| Regelsatz | Land oder Kunde, Version, Gültigkeitsdatum, Inhalt (Gewichte, Achsen, ADR, Verträglichkeiten) |
| Korrektur | Plan, Nutzer, Aktion, Grund, Datum |
| Schaden | Packstück, Plan, Position, Foto, gemeldete Ursache |

## 11. Abnahmekriterien und Kennzahlen

Die Abnahme erfolgt in drei Stufen: automatisierter Prüfstand, Pilot an einem Kundenstandort, danach Messung des Nutzens über 3 Monate im Vergleich zur Ausgangssituation.

### 11.1 Technische Abnahme

| Bereich | Abnahmekriterium |
| --- | --- |
| Gültigkeit der Pläne | 0 Überlappungen, 0 Überschreitungen von Nutzlast oder Achslast, 0 Verstöße gegen „nichts darauf“, ADR oder Temperatur bei 1 000 Testfällen |
| Festigkeit der Verpackungen | Kumulierte Last ≤ zulässige Last für 100 % der Packstücke; physische Versuche an 10 realen Referenzen |
| Optimierungsqualität | Füllgrad mindestens gleich dem erfahrener Verlader bei 50 nachgespielten realen Beladungen |
| Praxistauglichkeit | 20 tatsächlich geladene Pläne ohne blockierende Änderung |
| Vision | Messfehler innerhalb des Ziels der Stufe (§ 7.1) bei 200 Referenzpackstücken |
| Assistent | ≥ 95 % der typischen Anfragen korrekt verstanden bei einem Korpus von 300 mehrsprachigen Sätzen |
| Leistung | Ziele OP-01 bis OP-03 und NF-01 bis NF-03 erreicht |

### 11.2 Betriebskennzahlen (Dashboard)

| Kennzahl | Definition |
| --- | --- |
| Füllgrad | Geladenes Volumen und Gewicht / Kapazität des Fahrzeugs |
| Eingesparte Lkw | Differenz der Fahrzeuganzahl ggü. der bisherigen Methode |
| Bruchquote | Gemeldete Schäden je 1 000 Packstücke, je Inhaltskategorie |
| Konformität | Pläne mit Achslast-, Ladungssicherungs- oder ADR-Warnung / gesamt |
| Planeinhaltung | Abweichungen zwischen Plan und Realität (Scans außerhalb der Reihenfolge) |
| Ladezeit | Durchschnittliche Dauer je Rampe und je Fahrzeugtyp (aggregiert, niemals je Person) |
| Datenqualität | Vollständige Artikel / gesamt, freigegebene Fotomessungen |
| Eingespartes CO₂ | Schätzung auf Basis der eingesparten Fahrten |

## 12. Zeitplan, Lose und Lieferobjekte

Das Projekt schreitet nach dem Prototyp in vier Losen mit insgesamt rund 14 Monaten voran. Jedes Los endet mit einem Entscheidungstor. Die Dauern sind Schätzungen für ein typisches Team: ein Produktmanager, drei bis vier Entwickler, ein Vision-Spezialist, ein Logistikexperte in Teilzeit.

[Diagramm nicht exportiert: Roadmap · 4 Lose, 3 Entscheidungstore\]

Der Pilot von Los 1 an einem echten Kundenstandort ist das entscheidende Tor: Er liefert die Nutzenkennzahlen, mit denen sich das Produkt an Großkunden verkaufen lässt.

| Los | Lieferobjekte | Übergangskriterium |
| --- | --- | --- |
| Los 0 · Prototyp (erstellt) | Demo-Webanwendung: Extrempunkt-Motor, schrittweise 3D-Ansicht, regelbasierter Assistent, Messung per Foto, dieses Lastenheft | Vorführung bei einem ersten Zielkunden |
| Los 1 · MVP Pilot | Flotten- und Artikelstammdaten, Motor v1 (Kartonfestigkeit, Achsen, ADR, Temperatur), PDF-Plan und Lastverteilungsplan, CSV-Import, Tablet-PWA | Pilot an einem Standort validiert: 50 reale Beladungen, gemessener Nutzen |
| Los 2 · IT und KI | Öffentliche API, ERP/WMS/TMS-Konnektoren, SSO, mehrsprachiger LLM-Assistent, Vision Stufen 1 und 2, mehrere Fahrzeuge, Sicherheit und DSGVO | IT-Abnahme beim Kunden, bestandene Penetrationstests |
| Los 3 · Expertise | Lernen aus Expertenkorrekturen, Messstation, Online-Reoptimierung, Dashboards, Bruchrückmeldung | Nutzen über 3 Monate bestätigt, Rollout auf mehrere Standorte |

## 13. Risiken, Grenzen und Verantwortlichkeiten

Das Hauptrisiko ist nicht der Algorithmus, sondern die Datenqualität und die Akzeptanz in der Praxis.

| Risiko | Auswirkung | Gegenmaßnahme |
| --- | --- | --- |
| Falsche oder unvollständige Artikeldaten | Undurchführbare Pläne, Bruch | Plausibilitätsprüfungen, vorsichtige Standardwerte, Messung per Foto, Bereinigungskampagne zum Start |
| Reale Packstücke weichen vom Modell ab (verformt, gewölbt, Folie) | Abweichungen bei der Beladung | Einstellbare Toleranzen, Modus „Rest neu berechnen“ |
| Falsch eingeschätzte dynamische Stabilität (Bremsen, Kurven, Vibrationen) | Herabfallende Packstücke, Unfall | Normative Beiwerte, Kippprüfung, Hinweise zur Ladungssicherung, menschliche Freigabe |
| Überschätzte Kartonfestigkeit (Feuchte, lange Lagerung) | Zerdrücken | Reduktionsfaktoren, Sicherheitsfaktor, Erfahrungswerte aus Bruchfällen |
| Ablehnung durch die Verlader („Ich weiß es besser“) | Werkzeug wird nicht genutzt | Gemeinsame Gestaltung mit den Experten, freie manuelle Änderung, Lernen aus ihren Korrekturen |
| Fehler der KI (Messung, Verständnis) | Falsche Angabe | Konfidenzwert, Bestätigung, die KI entscheidet niemals über die Sicherheit |
| Regulatorische Änderungen (96/53, ADR alle zwei Jahre, AI Act) | Nichtkonformität | Versionierte Regelsätze, vertraglich vereinbarte Beobachtung der Rechtslage |
| Abhängigkeit von einem KI-Anbieter | Kosten, Verfügbarkeit | Abstraktionsschicht, eingeschränkter Betrieb ohne KI |
| Rechtliche Haftung bei einem Unfall | Rechtsstreit | Vertragsklauseln: Werkzeug zur Entscheidungsunterstützung, Freigabe durch den Verlader |

**Verantwortlichkeiten.** Verlader, Frachtführer und Fahrer bleiben nach geltendem Recht für die Beladung und deren Sicherung verantwortlich. Das System liefert einen Plan, Prüfungen und dokumentierte Empfehlungen. Der freigegebene und unterschriebene Plan wird als Sorgfaltsnachweis archiviert.

**Bewusste Grenzen in Version 1.** Keine zertifizierte Berechnung der Ladungssicherung, keine dynamische Simulation mit finiten Elementen, angenäherte geometrische Modelle für sehr unregelmäßige Objekte.

## 14. Glossar und Quellen

### 14.1 Glossar

| Begriff | Definition |
| --- | --- |
| 3D-BPP / CLP | Problem der 3D-Platzierung von Objekten in einem oder mehreren Behältern (Bin Packing, Container Loading) |
| ADR | Europäisches Übereinkommen über die internationale Beförderung gefährlicher Güter auf der Straße |
| ALNS | Adaptive Large Neighbourhood Search, verbessernde Metaheuristik |
| ATP | Übereinkommen über internationale Beförderungen leicht verderblicher Lebensmittel und über die besonderen Beförderungsmittel, die für diese Beförderungen zu verwenden sind |
| BCT / ECT | Stauchwiderstand einer Schachtel / Kantenstauchwiderstand der Wellpappe |
| CdG | Schwerpunkt (centre de gravité) |
| Homographie | Transformation, die eine Bildebene mit einer realen Ebene verknüpft, verwendet zur Messung anhand einer Referenz |
| Extrempunkte | Kandidatenpositionen für die Platzierung, erzeugt durch Projektion der Ecken bereits platzierter Packstücke |
| SSCC | Serielle GS1-Nummer einer logistischen Einheit |
| VDI 2700 | Deutsche Richtlinienreihe zur Ladungssicherung |

### 14.2 Wichtigste Quellen

- Bortfeldt, Wäscher: [Constraints in container loading – a state-of-the-art review](https://www.bohrium.com/paper-details/constraints-in-container-loading-a-state-of-the-art-review/813261621777399809-12367), EJOR 2013.
- Crainic, Perboli, Tadei: [Extreme Point-based Heuristics for Three-Dimensional Bin Packing](https://iris.polito.it/retrieve/handle/11583/1512183/47303/extr-points-crainic-perboli-tadei-final.pdf), INFORMS JoC 2008.
- [Cargo Stability in the Container Loading Problem](https://rd.springer.com/chapter/10.1007/978-3-319-71583-4_23), Springer.
- [One4Many-StablePacker](https://www.ijcai.org/proceedings/2026/479), IJCAI 2026; [GOPT](https://arxiv.org/html/2409.05344v2); [Packing Configuration Trees](https://arxiv.org/html/2504.04421v3).
- [Parcel3D, KIT/FZI](https://a-nau.github.io/parcel3d), CVPR Workshops 2023.
- [VDI 2700 Blatt 4: 2026-01](https://www.dinmedia.de/en/technical-rule/vdi-2700-blatt-4/395633030); [EN 12195-1](https://knowledge.bsigroup.com/products/load-restraining-on-road-vehicles-safety-calculation-of-securing-forces/standard); [Beschleunigungsbeiwerte (TIS-GDV)](https://tis-gdv.de/?p=39087); [EN 12642 (TÜV Nord)](https://www.tuev-nord.de/en/company/traffic/manufacturers/whole-vehicles/type-approvals-special-vehicles-commercial-vehicles-motorbikes/safety-of-loads/tests-of-vehicle-bodies).
- Richtlinie 96/53/EG: [Antwort des Ministeriums 2023](https://questions.assemblee-nationale.fr/q16/16-1666QE.htm); [Bedingungen für 44 t in Frankreich](https://www.normandie.developpement-durable.gouv.fr/IMG/pdf/Plaquette_ministere.pdf).
- ADR: [Vorsichtsmaßnahmen für Nahrungsmittel 7.5.4 (HSE)](https://www.hse.gov.uk/CDG/commonproblems/foodstuffs.htm).
- McKee-Formel und Feuchte: [Georgia Tech](https://research.gatech.edu/sites/default/files/2021-06/effects-of-moisture-content-on-box-compression-strength.pdf); [Universität Pretoria](https://repository.up.ac.za/server/api/core/bitstreams/6f377e8a-42a7-4ffe-991b-0671f2d64b90/content).
- AI Act: [verschobener Zeitplan (Ogletree)](https://ogletree.com/insights-resources/blog-posts/eu-nears-approval-of-agreement-to-delay-rules-for-ai-use-in-employment-decisions/).
- Kühlkette: [GCCA, Refrigerated Transportation Best Practices Guide](https://www.gcca.org/sites/default/files/GCCA%20Refrigerated%20Transportation%20Best%20Practices%20Guide%20_%20v3.0.pdf).

Die zitierten Normen sind kostenpflichtig: Die hier übernommenen Werte stammen aus Sekundärquellen und müssen vor der Entwicklung anhand der offiziellen Texte überprüft werden.
