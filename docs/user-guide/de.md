# Benutzerhandbuch

TLO berechnet Ladepläne für Lkw, Transporter und Container und zeigt Schritt für Schritt, wie sie
beladen werden. Dieses Handbuch richtet sich an Disponenten, die Pläne erstellen, an Verlader an
der Rampe und an Privatpersonen, die wissen möchten, welchen Transporter sie mieten sollen.

!!! warning "Entscheidungshilfe, keine Zertifizierung"
    TLO hilft Ihnen bei der Entscheidung, entscheidet aber nicht für Sie. Eine geschulte Person
    muss jeden Plan und seine Ladungssicherung vor dem Beladen und vor der Abfahrt prüfen und
    freigeben. TLO zertifiziert keine Ladungssicherung. Fahrer, Verlader und Absender bleiben für
    eine sichere Ladung verantwortlich, jeder in seiner Rolle.

Die Bilder zeigen die Bildschirme auf Englisch. Unter **Einstellungen** wechselt **Sprache**
zwischen Deutsch, Englisch und Französisch, **Einheiten** zwischen metrisch und imperial und
**Darstellung** zwischen hell, dunkel und **Wie das Gerät**. Auf kleinen Bildschirmen zeigt das Menü
Kurznamen wie **Pläne** und **Listen**, in einem Plan nur Symbole.

## Wer was darf

| Sie möchten | Benötigte Rolle |
| --- | --- |
| Pläne lesen, den Schritten folgen, den Dock-Modus nutzen | Disposition, Verlader, Fahrer, Rampenleitung, QHSE oder Administration |
| Fahrzeuge anlegen oder ändern | Stammdatenverwaltung oder Administration |
| Ladelisten erstellen | Disposition, Stammdatenverwaltung oder Administration |
| Pläne berechnen | Disposition oder Administration |
| Andere Systeme anbinden (API-Keys, Webhooks) | Administration aller Standorte |
| Firmenanmeldung einrichten (Single Sign-on) | Administration aller Standorte |

Schaltflächen, die Ihre Rolle nicht nutzen darf, werden nicht angezeigt. Fragen Sie Ihre
Administration nach einer anderen Rolle.

## Ihr erster Plan in zehn Minuten

Sie brauchen die Firmennummer, Ihren Benutzernamen und Ihr Passwort von Ihrer Administration,
Maße und Gewichte dessen, was mit muss, und die Fahrzeugpapiere.

### 1. Anmelden

Öffnen Sie TLO im Browser. Füllen Sie die Felder **Firmennummer**, **Benutzername** und
**Passwort** aus und wählen Sie **Anmelden**. Das Gerät merkt sich die Firmennummer.

![Die Anmeldeseite](img/sign-in.png)

Hat Ihre Firma die Firmenanmeldung eingerichtet, geben Sie die **Firmennummer** ein und wählen
stattdessen **Mit dem Firmenkonto anmelden**. TLO zeigt die Adresse der Anmeldeseite Ihrer
Firma: Ist es die Adresse, die Ihre Firma nutzt, wählen Sie **Weiter**. Sie melden sich dort an
und kommen zu TLO zurück; Ihre Rollen kommen aus dem Verzeichnis Ihrer Firma. Zeigt TLO **Ihr Konto
hat noch keinen Zugang zu TLO**, bitten Sie Ihre Administration, Ihrer Gruppe eine Rolle zu
geben. Administratoren finden die Einrichtung in der
[Anleitung zur Firmenanmeldung](../integration/sso.md) (Englisch).

### 2. Ein Fahrzeug anlegen

Überspringen Sie diesen Schritt, wenn Ihr Fuhrpark das Fahrzeug schon hat. Öffnen Sie
**Fuhrpark** im Menü, dann **Neues Fahrzeug**. Wählen Sie unter **Modell wählen** das Modell,
das Ihrem Fahrzeug am nächsten kommt, und dann **Dieses Modell verwenden**, oder wählen Sie
**Eigenes Fahrzeug erfassen**.

Katalogwerte sind nur ein Ausgangspunkt. Jeder Wert zeigt seine Quelle: **Geprüft**,
**Ungeprüft**, **Abgeleitet**, **Ihr Wert** oder **Fehlt**. Vergleichen Sie sie mit den
Fahrzeugpapieren, korrigieren Sie Abweichungen, haken Sie **Ich habe diese Werte mit den Papieren
des Fahrzeugs verglichen** an, wenn es angezeigt wird, und wählen Sie **Speichern**. Nehmen Sie das Leergewicht aus den
Papieren. Ein Fahrzeug mit geschätztem Leergewicht trägt den Hinweis **Leergewicht geschätzt**:
Seine Achslasten beruhen dann auf einer Schätzung, und der Plan zeigt eine Warnung. Verlassen Sie
sich nicht auf seine Achslasten, bevor Sie das Leergewicht aus den Papieren und die Lasten im
Leerzustand aus einer Wägung eingegeben haben. Das Leergewicht eines kopierten Modells gilt als
geschätzt: Öffnen Sie das Fahrzeug nach dem Speichern erneut, stellen Sie
**Leergewicht laut** auf **Fahrzeugpapiere** und geben Sie das Leergewicht aus seinen Papieren ein.

Geben Sie unter **Achsen und Kupplung** für jede Achse den **Abstand von der Stirnwand** bis zur
Achsmitte ein (negativ, wenn die Achse vor dem Laderaum liegt; bei einer Achsgruppe bis zur Mitte
der Gruppe), die **Zulässige Last** (Fahrzeugpapiere oder Typenschild) und die
**Last im Leerzustand**. Haken Sie **Gelenkt** für die Lenkachse und **Angetrieben** für die
Antriebsachse an: bei den meisten Lkw und Transportern die Vorder- und die Hinterachse.

Die Papiere nennen die Last im Leerzustand je Achse nicht. Nehmen Sie sie aus dem Wiegeschein des
Aufbauherstellers oder wiegen Sie das Fahrzeug achsweise im fahrbereiten Zustand (voller Tank,
Fahrer, Ladebordwand und Ausrüstung an Bord, wie beim Leergewicht in den Papieren). Schätzen Sie sie
nie. TLO braucht die Last im Leerzustand mindestens einer Achse, um die Achslasten zu prüfen: Ohne
sie plant TLO nichts ein und meldet fehlende Daten. Ist eine Achse bekannt, gibt TLO der anderen den
Rest des Leergewichts; dieser Wert ist also nur so gut wie das Leergewicht.

Ein Lkw mit drei oder vier Achsgruppen (Nachlauf- oder Vorlaufachse, doppelte Vorderachse) muss
außerdem wissen, wie jede zusätzliche Achse die Last mit ihrer Nachbarachse teilt: das Verhältnis
vom Aufbauhersteller oder vom Hersteller der Federung, oder einen Bereich, wenn das Paar keinen
Ausgleich hat, und ob eine Liftachse automatisch, von Hand oder auf unbekannte Weise angehoben
wird. Diese Werte kommen mit den Fahrzeugdaten (Import oder API); das Formular zeigt sie noch
nicht. Ohne sie belädt TLO ein solches Fahrzeug nicht und nennt den Grund. Mit ihnen prüft es jedes
Verhältnis an beiden Enden seines Bereichs und, außer wenn der Fahrer die Liftachse von Hand unten
hält, auch die angehobene Achse (bei einer automatischen Steuerung, die die Achse unter Last
absenkt, wird die Achse daneben dann nicht auf Überlast geprüft).

![Ein Modell aus dem Katalog wählen](img/catalogue.png)

### 3. Eine Ladeliste erstellen

Öffnen Sie **Ladelisten**, dann **Neue Ladeliste**, und füllen Sie das Feld **Name der Liste**
aus.
Fügen Sie hinzu, was mit muss:

- **Gegenstand hinzufügen**: Bezeichnung, Maße und Gewicht eines Stücks mit Verpackung und die
  Stückzahl;
- **Typische Gegenstände**: Alltagsdinge mit typischen Maßen und Gewichten. Das sind
  Schätzwerte: Messen Sie Ihre eigenen Sachen, wenn Sie können;
- **Unsere Artikel**: die Artikel, die Ihre Firma gespeichert hat;
- **Datei importieren**: eine CSV- oder Excel-Datei.

Für eine Tour mit mehreren Stopps wählen Sie **Stopp hinzufügen** und benennen jeden Stopp. Der
erste Stopp wird zuerst entladen und daher zuletzt beladen.

**Daten prüfen** zeigt, was vor dem Speichern behoben werden muss (**Zu beheben**), was
auffällig ist (**Bitte prüfen**) und was geschätzt ist (**Geschätzt**). Wählen Sie die
Schaltfläche jedes Befunds, um ihn zu beheben, und dann **Speichern**.

![Eine Ladeliste mit ihrer Datenprüfung](img/load-list.png)

Ein Kunde kann verlangen, wie Ware fährt: eine Seite zu den Türen (Etiketten zum Scannen), eine
Achse in Fahrtrichtung (Langgut, hochkant stehende Scheiben) oder dass sie während der Fahrt
erreichbar bleibt (Kontrolle, Zoll). Diese Vorgaben und der deklarierte Warenwert kommen nur
über die API (nicht über den Dateiimport); der Editor behält sie, zeigt sie aber noch nicht.
Der Plan behandelt sie als strenge Regeln: Ware, die so nicht geladen werden kann, bleibt mit
Grund draußen, und Ware, die erreichbar bleiben muss, trägt nichts und behält einen freien Weg
zu einer Heck- oder Seitenöffnung. Eine Zeile mit Laderichtung wird nie zerlegt. Damit eine
Scheibe hochkant bleibt, muss der Artikel zudem aufrecht stehen bleiben. Der deklarierte Wert
wird ausgewiesen (gesamt, geladen, je Haltestelle) und, wenn Sie es wählen, vom Wertziel
genutzt; er ändert keine Sicherheitsprüfung.

Ist ein Gegenstand zu groß für das Fahrzeug oder seine Türen, und die Liste gibt an, wie er
zerlegt wird (ein Bett in Rahmen und Lattenrost; über die API, der Editor zeigt es noch
nicht), lädt der Plan ihn in Teilen und sagt Ihnen für jede Zeile, dass Sie ihn vor dem Laden
zerlegen müssen. Er tut es nicht, wenn die Teile eine Regel des Gegenstands verbergen würden
(leichtere Teile, ein Temperaturbereich oder Gefahrgut, das die Teile nicht tragen). Ein
Gegenstand fährt mit allen Teilen oder gar nicht. Wenn Sie Teile von Hand verschieben und neu
berechnen, kann ein Plan einen Gegenstand nur teilweise laden; er zeigt dann eine Warnung mit
den fehlenden Teilen.

### 4. Den Plan berechnen

Wählen Sie in der gespeicherten Liste **Plan berechnen**, oder öffnen Sie **Ladepläne** und
wählen Sie **Neuer Ladeplan**. Wählen Sie die **Ladeliste** und das **Fahrzeug**, füllen Sie das Feld
**Name des Plans** aus und wählen Sie unter **Wenn nicht alles passt**, was am meisten zählt
(zum Beispiel **Möglichst viel Volumen laden**). Pflichtteile haben immer Vorrang: Der Plan lässt zuerst andere Teile weg. Wählen Sie dann
**Plan berechnen**.

Eine unabhängige Prüfung kontrolliert jeden Plan, bevor Sie ihn sehen. Eine große Ladung kann
einige Minuten dauern. **Nicht mehr warten** beendet nur das Warten in Ihrem Browser: Der Server
kann den Plan trotzdem fertigstellen; er erscheint dann unter **Ladepläne**. Sehen Sie dort nach,
bevor Sie ihn erneut berechnen.

![Das Formular für einen neuen Ladeplan](img/new-plan.png)

### 5. Das Ergebnis lesen

Der Plan öffnet sich. Das Abzeichen neben seinem Namen zeigt das Ergebnis der unabhängigen
Prüfung:

- **Regeln erfüllt**: Der Plan erfüllt jede Regel, die TLO prüft. Lesen Sie vor dem Beladen seine
  Warnungen, etwa **Lücken sichern** und geschätzte Werte: Sie verlangen Maßnahmen oder begrenzen,
  was die Prüfung beurteilen konnte. Eine geschulte Person muss den Plan trotzdem freigeben.
- **Unvollständig**: Was geplant ist, erfüllt jede Regel, die TLO prüft, aber ein Pflichtteil
  bleibt draußen. **Nicht eingeplant** in der Ladeliste sagt, was und warum. Eine geschulte Person
  muss den Plan trotzdem freigeben; das fehlende Teil braucht ein anderes Fahrzeug oder eine
  weitere Fahrt.
- **Abgelehnt**: nicht so beladen. Die Prüfung hat einen Regelverstoß gefunden; **Befunde
  anzeigen** nennt ihn. Korrigieren Sie die Daten und berechnen Sie den Plan erneut. Wurde der Plan
  abgelehnt, weil sich die Regeln nach der Berechnung geändert haben, erstellt **Neu berechnen**
  einen neuen Plan nach den aktuellen Regeln.
- **Nicht geprüft**: Der Plan wurde nicht geprüft. Beladen Sie nicht danach.

Die obere Leiste zeigt den genutzten Raum, die Ladung, die höchste Achslast und wie viele
Einheiten eingeplant sind. Folgen Sie dann den Ladeschritten oder öffnen Sie an der Rampe den
Dock-Modus.

![Ein Plan, dessen Regeln erfüllt sind](img/plan.png)

## Den Ladeschritten folgen

Drücken Sie in der 3D-Ansicht eines Plans die Wiedergabetaste oder die Leertaste. Die Einheiten fahren dann
nacheinander in der Ladereihenfolge ein. Mit den Pfeiltasten gehen Sie einen Schritt vor oder zurück,
über die Zeitleiste springen Sie zu jedem Schritt. Der blasse Quader zeigt, wohin die nächste Einheit
kommt.

Zu jedem Schritt steht im Detailbereich:

- wohin die Einheit kommt, gemessen von der Stirnwand, der linken Wand und dem Boden;
- wie sie gedreht ist;
- worauf sie steht;
- welche Lücken zu füllen sind und was die Prüfung gefunden hat.

Die Bewegung ist nur eine Veranschaulichung: Zum Plan gehört nur die Endlage.

Die Ladereihenfolge lässt sich durch die Öffnungen des Fahrzeugs umsetzen: Bei jedem Schritt hat
die Einheit einen freien Weg durch die Hecktüren, eine Seitenöffnung (Planenaufbau) oder eine
Dachöffnung, und nichts, was vorher geladen wurde, steht in diesem Weg. Der Plan nutzt nur die
Öffnungen, die sich öffnen lassen: Kreuzen Sie in der Karte **Genutzte Öffnungen** der Ladeliste
die Seiten an, die sich beim Laden und an jedem Stopp öffnen lassen. Ohne Auswahl gelten nur die
Hecktüren, und der Plan sagt das. Ein Planenaufbau mit geschlossenem Heck braucht angekreuzte
Seiten, bevor er einen Plan erhält. Einheiten, die erreichbar bleiben müssen (Gefahrgut, vom
Kunden benötigte Einheiten), nutzen nur das Heck oder eine Seite, die sich beim Laden und an
jedem Stopp öffnen lässt, nie das Dach; gibt es keine, bleiben sie draußen, und der Plan sagt
warum. Kreuzen Sie eine Seite für einen Stopp nur an, wenn sie sich abseits des Verkehrs öffnen
lässt.

Eine Einheit, die durch das Dach geladen wird, braucht dort, wo sie geladen wird, ein Hebezeug,
und an ihrer Haltestelle ebenfalls, wenn sie über das Dach entladen wird.

Eine Einheit, die von Hand durch die Hecktüren getragen wird, wird dort geplant, wo eine Person
sie hintragen kann: Eine freie Gasse von mindestens 60 cm Breite (15 cm breiter als die Einheit,
mindestens 120 cm für eine Einheit, die zwei Personen tragen) führt von den Türen bis zu Ihrem Standplatz,
und von dort ist die Einheit in Reichweite (etwa 60 cm, wenn Sie sie auf dem Boden schieben,
weniger, wenn Sie sie halten oder über Schulterhöhe heben) und höchstens 25 cm seitlich
versetzt. Durch eine Seitentür bleibt eine von Hand getragene Einheit in Reichweite dieser Wand,
von einer Rampe oder Bühne auf Bodenhöhe; Laden oder Entladen vom Boden aus wird nicht
geprüft. Ist beim Laden
eine Seite offen, gibt das Feld **Reichweite des Staplers ab der Seitenwand** in der Karte
**Genutzte Öffnungen** an, wie weit Ihr Stapler eine Einheit von dieser Wand absetzt; leer gelten
120 cm, und der Plan sagt das. Ein Heben über niedrigere Einheiten wird nicht geplant.

In einem Mehrtemperatur-Fahrzeug mit verschiebbaren Trennwänden wählt der Plan die Position jeder
Trennwand aus den Positionen, die ihre Schiene zulässt, und stellt jede Einheit in ein Abteil,
dessen Temperatur zu ihr passt. Einheiten ohne Temperaturbereich kommen nicht in Tiefkühlabteile,
wenn ein anderes Abteil über 0 °C liegt: Geben Sie allem, was nicht gefrieren darf, einen Bereich.
Die App zeichnet jede Trennwand dort, wo der Plan sie setzt, in der 3D-Ansicht und in der Zeichnung,
ab dem Schritt, in dem sie gesetzt wird. Der Ladeschritt der ersten Einheit hinter einer Trennwand
beginnt mit der Anweisung, zum Beispiel "Trennwand B1 setzen. Vorderkante 560 cm ab der Stirnwand,
vor diesem Schritt."; eine Trennwand ohne Einheit dahinter wird im letzten Schritt und noch einmal
am Ende des Ladens genannt. Setzen Sie jede Trennwand kurz vor der ersten Einheit dahinter: Durch
die Hecktüren wird das vordere Abteil zuerst geladen. Eine Trennwand hält die Ladung nicht: Sichern
Sie die Einheiten in jedem Abteil für sich. Der Plan warnt vor den Einheiten, die an einer Trennwand
stehen, und nennt die Kraft, gegen die sie gesichert werden müssen; eine Lücke bis zu einer
Trennwand erscheint als „bis zu der Trennwand B1 (nicht daran abstützen)“ mit einem Sperrbalken in
den Seitenwandschienen oder Direktzurren, nie mit Polstern gegen die Trennwand. Sobald eine Einheit
hinter einer Trennwand steht, gilt die Trennwand im Plan als geschlossen; bei mehreren Haltestellen
braucht das vordere Abteil daher eine eigene Seitentür oder die letzten Lieferungen. Geben Sie jedem
Abteil seinen Verdampfer (für das vordere das Kühlaggregat an der Stirnwand, für die anderen den
Verdampfer unter der Decke) und jeder Trennwand ihren Rückluftspalt: Der Plan hält dann jeden
Verdampfer in seinem Abteil, hält die Luft darunter und an jeder Seite der Trennwand frei und warnt
nicht mehr, dass die Kühlung nicht geprüft ist. Ohne angegebenen Spalt hält der Plan an jeder Seite
den Luftspalt der Hecktüren frei (mindestens 10 cm); jede Trennwand kostet so etwa die doppelte
Länge an Ladefläche. Geben Sie jedem Abteil hinter einer Trennwand seine eigene ATP-Klasse aus dem
Zertifikat: Die Klasse des Fahrzeugs gilt nur für das vordere Abteil, und Einheiten mit
Temperaturbereich kommen hinter einer Trennwand nicht in einen Bereich unter 0 °C, wenn dieses
Abteil keine eigene Klasse hat (ein Verdampfer unter der Decke erreicht vielleicht nur Klasse A).
Geben Sie in den Fahrzeugdaten das Gewicht jeder Trennwand an, ob das eingetragene Leergewicht sie
enthält und, wenn bekannt, wo sie beim Wiegen stand: Der Plan rechnet dann, wie ihr Gewicht die
Achslasten verschiebt, auch die Mindestlast der Lenkachse. Unsicher, ob das Leergewicht sie enthält
oder wo sie stand? Lassen Sie es offen: Der Plan prüft dann beide Fälle und das ungünstigere Ende
des Laderaums. Eine Trennwand außerhalb des Leergewichts zählt als Ladung: Die Ladung in der oberen
Leiste enthält sie („Trennwand B1 80 kg enthalten“, auch wenn das Leergewicht offen ist), und die
Restnutzlast zieht sie ab; eine Trennwand im Leergewicht wird dort ebenfalls genannt, da sie nur die
Achslasten verschiebt. Ohne Gewicht warnt der Plan, dass sie nirgends zählt: Prüfen Sie dann
Nutzlast und Achslasten am Fahrzeug. Nur eine feste Trennwand gilt als Trennung zwischen Gefahrgut
und Lebensmitteln, ein Thermovorhang nicht. Kann im Fahrzeug keine Trennwand stehen (zum Beispiel
wegen einer Seitentür über die ganze Schiene), lädt der Plan nichts und sagt, warum.

Ein Kühlfahrzeug hält Platz für die Kaltluft frei: unter der Decke, vor dem Kühlaggregat und
vor den Türen sowie an glatten Seitenwänden. Geben Sie dem Fahrzeug seine eigenen Luftspalte (auch einem Kühlcontainer);
ohne sie nutzt der Plan vorsichtige Standardwerte (22,5 cm unter der Decke, 10 cm vorn und an
den Türen, keiner an gerippten Wänden) und weist darauf hin. Ware in einem Luftspalt macht den
Plan ungültig. Da die Ladung die Stirnwand nicht berührt, braucht sie dort eine eigene Sicherung.

## Mit Niederzurrgurten sichern (Pilot-Builds)

Ohne diesen Modus lässt der Plan nie einen Stapel stehen, der seitlich kippen könnte. In
Entwicklungs- und Pilot-Builds hat die Ladeliste eine Karte **Ladungssicherung** mit dem Schalter
**Niederzurren zulassen**; Release-Builds blenden ihn aus, bis die Gurtwerte mit EN 12195-1
abgeglichen sind. Beim Einschalten öffnet sich **Niederzurren zulassen?**. Erst wenn Sie drei
Punkte bestätigt haben, wirkt **Zulassen**: Gurte, deren Etikett mindestens die vom Plan genannten
STF und LC zeigt, sind vorhanden, einer für jeden aufgeführten Gurt; Kantenschutz und
Vorspannkraftanzeiger sind vorhanden; eine geschulte Person legt die Gurte an und prüft sie. Sie
können auch STF und LC von Ihrem Gurtetikett angeben. Sie zählen nur, wenn sie niedriger sind als
die Werte des Regelwerks: Eine niedrigere STF lässt den Plan mehr Gurte aufführen, eine niedrigere
LC lässt gar keinen Gurt zählen. Beim Ausschalten werden diese Werte verworfen.

Der Modus braucht Zurrpunkte mit mindestens der LC des Regelwerks auf beiden Seiten und gilt nie für
Transporter bis 3,5 t. Ist er eingeschaltet, darf die Prüfung einen einzelnen Stapel annehmen, der
nur seitlich kippen würde, aber nur mit den Gurten, die der Plan aufführt; die Planseite sagt dann
**Nur mit den aufgeführten Gurten gültig**. In den Schritten sagt die Karte der Einheit, die ein
Gurt hält, „Sobald diese Einheit steht: Gurte anlegen", vor den Angaben zur Einheit. Jeder Gurt hat
seine Stelle: quer zur Ladung, sein Abstand von der Stirnwand und die beiden Zurrpunkte, zwischen
denen er läuft. Kann er nicht genau dort liegen, ist der Plan nicht gültig. Die Karte nennt auch den
Bereich der Vorspannkraft, den der Anzeiger auf der Gegenseite zeigen muss, und wie der Gurt
angelegt wird: Ratsche nur auf einer Seite, die Seite von Gurt zu Gurt wechseln; Kantenschutz an
jeder Kante, über die der Gurt läuft; mit Handkraft am Ratschenhebel spannen, nie mit Verlängerung;
die Türöffnung für Einheiten freihalten, die an einem früheren Halt entladen werden; nach den ersten
Kilometern und nach jedem Halt prüfen und nachspannen. Gibt die Prüfung einem aufgeführten Gurt
keine Anrechnung, sagt die Karte es rot: Verlassen Sie sich nicht darauf, lassen Sie den Plan neu
berechnen. Die 3D-Ansicht zeichnet jeden Gurt ab seinem Schritt, und die einfachen Miet-Schritte
sagen dasselbe in Alltagssprache. Auch das PDF führt die Gurte auf: jeden mit Schritt, Lage,
Vorspannung und Anlegehinweisen, und in der Draufsicht eingezeichnet. Der Server nimmt den Modus nur
an, wo der Betreiber `TLO_LASHING_MODE=pilot` gesetzt hat; sonst lehnt er eine Liste mit
eingeschaltetem Modus ab. Eine Einheit, die allein seitlich kippt und die nichts anderes hält,
stellt der Plan mittig zwischen zwei Zurrpunkte, mit Platz daneben für die Gurttrume; eine Einheit
daneben muss zum selben Halt gehören und unter dem Gurt bleiben. Unter der Lage nennt die
Schrittkarte der untersten Einheit eines gegurteten Stapels, wie genau sie stehen muss: welche
Seite zu messen ist, ihren Abstand zur näheren Seitenwand vorne und hinten und einen Spielraum, zum
Beispiel „linke Seite 90 cm von der linken Wand, vorne und hinten gemessen, auf ±5 cm genau, quer
und längs". Die Prüfung hat die Gurte mit der Einheit so weit neben ihrer Lage gerechnet; der
Spielraum ist eine Projektannahme, kein Wert der EN 12195-1, und nicht geprüft. Steht ein anderer
gegurteter Stapel, ein anderer Gurt oder eine andere Einheit dicht daneben, nennt die Karte keinen
Spielraum, sagt, die Einheit genau aufzustellen, und warum. Eine Einheit oben auf einem gegurteten
Stapel kommt genau wie gezeigt auf die Einheit darunter, von ihr aus gemessen, nicht von den
Wänden. Das PDF sagt dasselbe in
jedem Schritt und in seiner Gurtliste. Schwere Einheiten auf blankem Holzboden brauchen oft noch mehr Gurte, als passen; ein
rutschhemmender Boden hilft, aber nur, wo Matten wirklich unter der ganzen Aufstandsfläche jeder
Einheit liegen. Eine geschulte Person muss jeden Gurt anlegen und prüfen; dies ist keine
Zertifizierung der Ladungssicherung.

**Antirutschmatten.** Schwere Einheiten auf blankem Boden brauchen oft mehr Gurte, als Platz
haben. Bei eingeschaltetem Modus hat die Karte **Ladungssicherung** den Schalter
**Antirutschmatten sind vorhanden**. Der Plan darf dann eine Einheit am Boden auf einer
Antirutschmatte rechnen, wenn sie so weniger Gurte halten oder die Gurte sie überhaupt erst halten,
und listet jede Matte auf, auf die er sich stützt: Die Planseite zeigt **Nur mit den
aufgeführten Sicherungsmitteln gültig**, das PDF hat einen Abschnitt „Sicherungsmittel (erforderliche
Maßnahmen)“, und die Schrittkarte dieser Einheit sagt **Zuerst eine Antirutschmatte legen** mit
der Fläche, die die Matte abdecken muss, bevor die Einheit hineinkommt. Der Reibbeiwert einer
Matte (0,6) ist der Mindestwert der Hersteller, nicht verifiziert: Eine Matte wirkt nur trocken,
sauber und unbeschädigt, nie nass, ölig, vereist oder abgenutzt. Ein Plan, dessen Gurte nur mit
einer nicht aufgeführten Matte halten, wird abgelehnt, und die Prüfung sagt es. Bei einem Fahrzeug
mit als rutschhemmend angegebenem Boden sagt der Plan, dass er nur mit unbeschädigter, sauberer
und trockener Bodenfläche gilt. In Kühlfahrzeugen, unter einem Stapel, auf dem auch ein
anderer Stapel ruht, und unter dem Gurt eines anderen Stapels wird nie eine Matte verwendet.

**Kantenschutz.** Jede Einheit, über die ein aufgeführter Gurt läuft, bekommt an jeder oberen
Kante, über die der Gurt geht, einen Kantenschutz (Kantenschutzwinkel), außer Fässern und anderen
runden Gütern. Er schützt Kartons, Folie, unverpackte oder empfindliche Ware vor dem Gurt oder den
Gurt vor den scharfen Kanten von Kisten und Stahlrahmen: Ohne ihn verliert der Gurt seine Spannung
oder wird durchtrennt, und der Plan hält nicht. Der Plan führt je Einheit eine Zeile mit den Gurten
auf, unter derselben Überschrift **Nur mit den aufgeführten Sicherungsmitteln gültig**; die
Schrittkarte nennt die Einheiten unter jedem Gurt; das PDF führt sie unter „Sicherungsmittel
(erforderliche Maßnahmen)“ auf. Jeder Kantenschutz muss mindestens so lang sein, wie der Gurt breit
ist, plus den Platzierungsspielraum auf jeder Seite. Einen Plan, dem einer fehlt, lehnt die Prüfung
ab. Der Zurrmodus wird nur eingeschaltet, wenn Kantenschutz vorhanden ist.

**Sperrbalken.** Auf einem Fahrzeug mit Schienen in den Seitenwänden bekommt eine Reihe mit einer
tiefen Lücke zu den Türen hin einen Sperrbalken quer zum Aufbau, direkt an ihren Rückseiten, in
jedem Modus; gemeint ist ein Balken, der in den Schienen einrastet, keine Klemmstange, die nur durch
Reibung an den Wänden hält. Der Plan führt unter **Nur mit den aufgeführten Sicherungsmitteln
gültig** eine Zeile je Balken: hinter welchen Einheiten, nach welchem Schritt, wie weit von der
Stirnwand, in welcher Schiene und welche Kraft alle dort gesetzten Balken zusammen in daN aufnehmen
müssen. Diese Kraft mit der Blockierkraft (BC) auf den Etiketten der Balken (in daN) und der
Belastbarkeit der Schiene vergleichen: der Plan setzt keine voraus. Reicht ein Balken nicht, weitere
Balken in anderen Schienen an dieser Stelle setzen oder die Reihe direkt zurren. Jeden Balken an
beiden Enden ganz einsetzen und verriegeln, ohne Spiel, und nach den ersten Kilometern erneut
prüfen; Kartons, Folie und empfindliche Ware bekommen ein Lastverteilbrett zwischen Balken und
Ware. Ein Balken kommt nur in eine Schienenhöhe auf oder über dem Schwerpunkt jeder Einheit, an
der er anliegt; ist der Schwerpunkt nicht angegeben, nimmt der Plan die halbe Höhe an und sagt es.
Ohne angegebene Schienenhöhen nennt der Plan den Höhenbereich und sagt, Kantholzverbau zu nehmen,
wenn dort keine Schiene liegt. Die Schrittkarte sagt **Sobald diese Einheit steht: Sperrbalken
setzen**; das PDF führt die Balken unter „Sicherungsmittel (erforderliche Maßnahmen)“ auf. Einen
Plan, dem ein nötiger Balken fehlt, lehnt die Prüfung ab. Bei Lieferstopps prüft die Prüfung
auch die Ladung, die nach jedem Stopp bleibt: ein Balken, der nach dem Entladen an einem Stopp zu
setzen ist, steht mit „nach dem Entladen an Stopp …“ in der Liste (er ist kein Ladeschritt), eine
Lücke zu den Türen, die ein Stopp öffnet, ist ein Hinweis zu diesem Stopp, und jeder Balken sagt,
was an den Stopps mit ihm geschieht: vor der Weiterfahrt wieder an dieselbe Stelle, verstauen,
sobald seine Einheiten entladen sind, oder durch einen anderen Balken ersetzt.

## An der Rampe mit dem Tablet laden

**Dock-Modus** neben dem Status des Plans (oder in der Befehlspalette, Strg+K) zeigt an der Rampe
einen Schritt nach dem anderen: eine große Karte mit der Ware, wohin sie kommt, wie sie gedreht ist,
worauf sie steht und wie ihre Lücken gesichert werden, die 3D-Ansicht mit dem Platz und zwei große
Tasten, **Zurück** und **Weiter**, die auch mit Handschuhen gehen. Die Pfeiltasten blättern ebenso.
Nach der letzten Ware erinnert der Bildschirm daran, die Ladungssicherung zu prüfen, bevor die Türen
schließen. **Zum Plan** oben und am Ende **Zurück zum Plan** führen zurück zum Plan. Der Bildschirm bleibt an, solange der Dock-Modus
offen ist, wo der Browser es erlaubt.

![Der Dock-Modus an der Rampe](img/dock.png)

**Ohne Netz.** Ein geöffneter Plan bleibt mit allen Schritten auf dem Bildschirm, wenn das Netz
wegfällt: Oben steht dann **Kein Netz**. Berechnen und Speichern warten, bis das Netz zurück ist.
Laden Sie die Seite ohne Netz nicht neu: Zum Schutz Ihrer Daten speichert TLO keinen Plan auf dem
Gerät, nach dem Neuladen brauchen Sie also das Netz, um sich anzumelden und den Plan wieder zu
öffnen. Sie können TLO auf dem Startbildschirm des Tablets installieren (im Menü des Browsers:
**App installieren** oder **Zum Startbildschirm**): Es öffnet dann in einem eigenen Fenster, auch
ohne Netz.

## Welchen Transporter brauche ich?

**Transporter mieten** im Menü hilft beim Umzug oder wenn Sie Ihre eigenen Sachen transportieren.
Wählen Sie die Liste Ihrer Sachen (übliche Dinge wie Umzugskartons oder eine Waschmaschine stehen
mit typischen Maßen zur Auswahl), dann die Fahrzeuge, die Sie mieten können, und geben Sie an, ob
Sie Lkw bis 7,5 t fahren dürfen. **Mein Fahrzeug finden** zeigt das kleinste Fahrzeug, in das alles
passt, und wie viel seines Laderaums es füllt, das kleinste, das Ihr Führerschein erlaubt, wenn das
ein anderes ist, und zwei Fahrten mit einem kleineren Fahrzeug, mit dem, was in jede Fahrt kommt.
Ein Fahrzeug, das Ihr Führerschein vielleicht nicht abdeckt, trägt eine Warnung: Fragen Sie vor der
Buchung bei der Vermietung nach. **Zeigen Sie mir, wie ich belade** öffnet die Schritte auf dem Handy in
Alltagssprache: wohin jedes Teil kommt, wie es steht, worauf es steht und was zu tun ist, etwa eine
Lücke mit vollen Kartons oder Decken füllen oder es mit einem Spanngurt an den Ösen festhalten. Am
Ende gibt es Prüfpunkte für vor der Abfahrt. Typische Maße sind Schätzungen: Prüfen Sie, ob jedes
Teil wirklich passt. Dies sind Tipps, keine Garantie: Als Fahrerin oder Fahrer sind Sie für eine
sichere Ladung verantwortlich.

![Die Antwort für Mietfahrzeuge](img/rental.png)

## Ladung auf mehrere Fahrzeuge aufteilen

Passt eine Ladeliste nicht in ein Fahrzeug, öffnen Sie **Ladepläne** und wählen
**Auf mehrere Fahrzeuge aufteilen**. Wählen Sie die **Ladeliste**, haken Sie unter **Fahrzeuge,
die genutzt werden dürfen** die Fahrzeuge an und wählen Sie unter **Was in ein Fahrzeug kommt**,
was zusammenbleibt: **Jeder Halt und jede Gruppe** (Standard), **Jeder Halt** oder **Nur die
Stücke jeder Position**. Wählen Sie dann **Ladung aufteilen**.

TLO nutzt so wenige der gewählten Fahrzeuge wie möglich, plant jedes und prüft jeden Plan
unabhängig. Das Ergebnis zeigt die Fahrzeuge nebeneinander, jedes mit Füllgrad, Gewicht und
Achslasten; **Plan öffnen** öffnet den Plan eines Fahrzeugs wie jeden anderen Plan, gespeichert
unter Ihrem Namen und dem Fahrzeug. **Manche Lieferungen verteilen sich auf mehrere Fahrzeuge** nennt
die Halte oder Gruppen, die kein gewähltes Fahrzeug ganz tragen konnte, und **Übrig** listet, was kein Fahrzeug
aufnimmt, mit dem Grund. Eine Aufteilung, die ihre Prüfung nicht besteht, speichert keinen Plan.
Wie jeder Plan muss jeder dieser Pläne vor dem Beladen von einer geschulten Person freigegeben
werden.

## Planvarianten vergleichen

Um mehrere Arten zu sehen, dieselbe Liste zu laden, öffnen Sie **Ladepläne** und wählen
**Varianten vergleichen**. Wählen Sie die **Ladeliste** und das **Fahrzeug**. Um auch die
Ladung auf möglichst wenigen Fahrzeugen zu sehen, haken Sie unter **Weitere Fahrzeuge
(optional)** ein oder mehrere Fahrzeuge an und wählen wie bei einer Aufteilung, was
zusammenbleibt. Wählen Sie dann **Varianten vergleichen**.

TLO plant die Liste auf bis zu drei Arten: **Maximale Füllung** (das größte Volumen im gewählten
Fahrzeug), **Schnelles Beladen** (gleiche Stücke in Wänden und Lagen) und **Wenigste Fahrzeuge**
(auf möglichst wenige der gewählten Fahrzeuge). Jede Variante wird unabhängig geprüft und als
Plan unter Ihrem Namen mit der Variante gespeichert; **Plan öffnen** öffnet ihn wie jeden anderen
Plan. Die Tabelle zeigt für jede Variante dieselben Kennzahlen: genutzte Fahrzeuge, geladene
Stücke, übrige Pflichtstücke, genutzter Raum, belegte Ladefläche, Gewicht, was übrig bleibt und
die höchste Achslast. **Artikel- oder Lagewechsel** zählt, wie oft entlang der Ladefolge zu einem
anderen Artikel gewechselt oder die Stücke gedreht werden: Weniger lädt sich schneller, ist aber
keine Zeitschätzung. **Bester** markiert den besten Wert einer Zeile, nur unter den Varianten,
die alle Pflichtstücke laden; die Achslast bekommt keine Markierung, weil jeder geprüfte Plan
innerhalb der Grenzen liegt. Restliche Nutzlast und Restraum sind Summen über die Fahrzeuge:
Platz in einem Fahrzeug nimmt keine Ware eines anderen auf. Eine Variante, die die Prüfung
ablehnt, speichert keinen Plan und wird als abgelehnt gezeigt; die anderen bleiben erhalten.
**Nicht berechnet** listet die Varianten, die nicht berechnet wurden, mit dem Grund. Wie jeder
Plan muss der gewählte Plan vor dem Beladen von einer geschulten Person freigegeben werden.

## Achslasten, Schwerpunkt und Farben

Während der Schritte zeigt der Detailbereich die Achslasten, die Ladung an Bord und den Schwerpunkt
der Ladung nach dem aktuellen Schritt. In der 3D-Ansicht markiert eine geviertelte Scheibe den
Schwerpunkt, mit einer gestrichelten Linie bis zum Boden. Während des Beladens dienen diese Werte zur
Information: Die Prüfung bewertet die volle Ladung und die Ladung nach jedem Stopp. Liegt eine Achse
in einem Schritt über ihrer Grenze, trägt sie zu wenig (die Lenkachse braucht einen Mindestanteil,
um zu lenken und zu bremsen) oder hebt sie ab, sagt der Detailbereich das: Bewegen Sie das
Fahrzeug in diesem Zustand nicht und lassen Sie die Ladereihenfolge prüfen. Bei einem
Sattelauflieger gelten die Werte für den gekuppelten Zustand. Steht der Sattelauflieger auf seinen
Stützen, prüft TLO ihn nicht: Halten Sie sich an die Regeln des Standorts (Auflieger-Stütze,
Abstützung unter dem Bug).

Unter **Anzeige** → **Farben** färben Sie die Waren nach Stopp, nach Warenart, nach Zerbrechlichkeit
oder nach Last gegenüber Tragfähigkeit: wie viel jede Einheit bei voller Ladung trägt, gegenüber der
Grenze, die die Prüfung anwendet (angegeben oder geschätzt). Eine Legende erklärt jede Farbe mit einem Symbol und einem Text.

## Die fertige Ladung kontrollieren

Der Reiter **Nach Einheit** in der Ladeliste zeigt jede Einheit in Ladereihenfolge, mit Gewicht,
Position, Ausrichtung und dem, worauf sie steht. Wählen Sie dort eine Einheit oder klicken Sie sie
in der 3D-Ansicht an: Sie wird umrandet, das, worauf sie steht, dünn umrandet, und die übrige
Ladung wird blass. Der Detailbereich zeigt dann ihre Maße wie geladen, ihr Gewicht, worauf sie
steht, was sie trägt, ihre Nachbarn und die Wände, die sie berührt, und die Masse auf ihr gegenüber
dem, was sie höchstens tragen darf, in kg. Die Prüfung rechnet zusätzlich einen Zuschlag für Stöße
auf der Straße; der Detailbereich nennt ihn. Wählen Sie im Detailbereich eine Schrittnummer, um zu
dieser Einheit zu gehen, oder **Auswahl aufheben**. Bei einem abgelehnten Plan zeigt die Liste nur
Positionen: Sie sind keine Ladeanweisung.

Filtern Sie die Liste nach Stopp, nach Warenart oder nur nach zerbrechlicher Ware. Zerbrechlich
heißt: mittlere oder hohe Zerbrechlichkeit, Glas oder nicht angegeben, denn die Prüfung nimmt dann
begrenzte Stapelbarkeit an. Die 3D-Ansicht zeigt blass, was die Filter weglassen; **Filter
zurücksetzen** beendet sie. Unter **Anzeige** schneiden **Schnitt ab** und **Schnitt bis** eine
Scheibe der Ladung entlang ihrer Länge heraus; **Schnitt beenden** zeigt wieder alles. **Oben** und
**Türen** zeigen die Ladung von oben und von den Türen.

Ohne gewählten Schritt nennt **Was übrig bleibt** das Restvolumen, das Restgewicht und die Lücken,
die sich nicht nutzen lassen: zu klein oder von keiner Öffnung erreichbar. Das Restvolumen ist eine
Obergrenze: Wer einen Raum füllt, kann einen anderen versperren. Das Restgewicht ist die übrige
Nutzlast; Achslasten und das, was die Ware darunter tragen darf, begrenzen, wohin sie kann. Planen
Sie jede zusätzliche Ware neu.

## Den freien Raum nutzen

Der Reiter **Freiraum** in der Ladeliste zeigt die nutzbaren Freiräume einer fertigen Ladung,
geordnet: zuerst die, die direkt von einer Öffnung erreichbar sind, dann nach Größe. Jeder nennt
seine Maße, ob er auf dem Boden oder auf der Ladung liegt und wie schwer eine Ware darin sein
darf. Freiräume ohne zulässige Last stehen getrennt, als reines Volumen. Das Gewicht schätzt der
Optimierer für eine Ware, die auf der ganzen markierten Fläche aufliegt: Auf der Ladung gilt es
oft nur für einen Teil des Freiraums, dann nennt der Text die Größe dieser Fläche, die im
Freiraum leuchtet. Jede Ware, die Sie hinzufügen, wird gegen alle Regeln des Plans geprüft; die
Ladungssicherung muss weiterhin eine fachkundige Person prüfen. Der gewählte Freiraum leuchtet in
der 3D-Ansicht mit seinen Maßen; zu Beginn ist es der erste, der eine Last tragen darf.

**Lücken sichern** nennt die Lücken, die die Prüfung gesichert haben will, jede mit ihrem Schritt
und der Maßnahme, zum Beispiel Staupolster oder Keile, Abstützung, Sperrbalken, Holzbalken,
Unterlegkeile, Direktzurren oder Umsetzen von Einheiten. Wählen Sie einen Schritt, um seine
Einheit zu sehen.

Unter **Ware hinzufügen** wählen Sie ein weiteres Stück eines geladenen Artikels oder ein Stück,
das der Plan nicht geladen hat, dann **Ladeplätze suchen**. Jeder angebotene Ladeplatz hat die
Prüfung mit der Ware bestanden. Wählen Sie einen, um ihn als blassen Quader in der 3D-Ansicht zu sehen, dann
**Hier laden**: Der Plan mit der Ware wird erneut geprüft und als neuer Plan gespeichert, der sich
mit einem Link zurück zum ersten öffnet. Nichts, was schon geladen ist, wird bewegt, und der erste
Plan bleibt, wie er ist. Lehnt die Prüfung den Plan mit der Ware ab, wird nichts geladen, und der
Bereich sagt es. Nur Planer können Ware
hinzufügen. Einen neuen Artikel fügen Sie über die Ladeliste hinzu.

## Geschätzte Werte und KI

TLO zeigt immer, woher ein Wert stammt, damit Sie einen gemessenen Wert von einer Annahme
unterscheiden können:

- Maße und Gewichte unter **Typische Gegenstände** und der Mietfahrzeuge sind typische Werte. Ein
  Gewicht, das niemand genau kennt, erscheint als Spanne mit **(geschätzt)**, und die Prüfung
  nimmt für jede Regel das Gewicht der Spanne, das für diese Regel am ungünstigsten ist;
- Katalogwerte tragen ihre Quelle, und Werte mit **Ungeprüft** müssen mit den Fahrzeugpapieren
  verglichen werden;
- ein Fahrzeug ohne bekanntes Leergewicht trägt den Hinweis **Leergewicht geschätzt**, und der
  Plan zeigt eine Warnung: Seine Achslasten beruhen auf einer Schätzung;
- fehlt ein Wert, nimmt die Prüfung den vorsichtigen Fall an: Solange zum Beispiel die
  Zerbrechlichkeit unbekannt ist, wird nur begrenzt gestapelt.

**KI ist standardmäßig ausgeschaltet.** Jeder Teil von TLO funktioniert nur mit Formularen, und die
Web-App hat noch keine KI-Funktionen. Der Betreiber Ihrer TLO-Installation kann später einen
KI-Assistenten oder die Vermessung von Gegenständen per Foto einschalten. Dann gilt:

- Sie wissen immer, wann Sie mit einer KI sprechen;
- die KI füllt nur Formulare mit Vorschlägen aus. Werte aus einer KI sind als KI-Schätzung
  gekennzeichnet, und nichts wird verwendet, bevor Sie es geprüft und bestätigt haben;
- die KI berechnet, ändert oder genehmigt nie einen Ladeplan. Jeder Plan wird vom Optimierer
  berechnet und von der unabhängigen Prüfung kontrolliert, egal was eine KI vorgeschlagen hat.

Ist die KI nicht verfügbar, funktionieren die Formulare wie gewohnt.

## Andere Systeme anbinden

Ein ERP, WMS oder TMS kann selbst Ladelisten senden und Pläne lesen. Die Administration aller
Standorte richtet das unter **Einstellungen**, Punkt **API-Keys und Webhooks verwalten**, ein; die
Administration eines einzelnen Standorts sieht diesen Punkt nicht, weil ein Key oder ein Webhook
für alle Standorte gilt.

- Reiter **API-Keys**: **Key erstellen** fragt nach dem Namen des Systems (z. B. *SAP ERP
  production*, nie der Name einer Person), seinen Rechten und seiner Gültigkeit. Der Key wird
  nur einmal angezeigt: Kopieren Sie ihn in das andere System und schließen Sie dann das
  Fenster mit **Ich habe ihn gespeichert** und leeren Sie die Zwischenablage, deren Verlauf ihn
  sonst behalten kann. TLO kann ihn nicht erneut anzeigen. **Rotieren** erzeugt einen neuen Key,
  während der alte für die gewählte Zeit weiter funktioniert; **Widerrufen** sperrt einen Key
  sofort.
- Reiter **Webhooks**: **Webhook hinzufügen** sendet Ereignisse (*Plan fertig*, *Beladung
  abgeschlossen*) an die HTTPS-Adresse des anderen Systems. Sein Signatur-Secret wird ebenfalls
  nur einmal angezeigt. Öffnen Sie einen Webhook: Dort lesen Sie sein **Zustellprotokoll**,
  senden ein nicht zugestelltes Ereignis mit **Erneut senden** noch einmal, geben ihm mit
  **Neues Secret** ein neues Secret oder schalten ihn mit **Deaktivieren** ab.

Die Entwickler des anderen Systems finden alles Nötige im
[Integrationsleitfaden](../integration/index.md) (auf Englisch).

## Firmenanmeldung einrichten

Mitarbeitende können sich mit dem Firmenkonto statt mit einem TLO-Passwort anmelden. Die
Administration aller Standorte richtet das unter **Einstellungen**, Punkt **Single Sign-on
einrichten**, ein. Die Angaben zum Anbieter bekommen Sie von Ihrer IT; was TLO braucht, steht für
sie in der [Anleitung zur Firmenanmeldung](../integration/sso.md) (Englisch).

1. Wählen Sie den **Anbietertyp**: **OpenID Connect** oder **SAML 2.0**.
2. OpenID Connect: Geben Sie den **Issuer**, die **Client-ID** und, falls der Anbieter eines
   vergeben hat, das Secret im Feld **Neues Client-Secret** ein. TLO speichert das Secret
   verschlüsselt und zeigt es nie wieder an, auch Ihnen nicht. SAML 2.0: Geben Sie die **Metadaten-Adresse** an oder fügen
   Sie das **Metadaten-Dokument** ein, dazu das **Gruppen-Attribut**.
3. Unter **Rollenregeln** gibt jede Regel den Personen, deren Gruppe der **Wert** ist, eine **Rolle**.
   Beschränken Sie eine Regel mit den Feldern **Standort** und **Kunde** auf einen Standort oder
   Kunden, um weniger Rechte zu geben. Eine Regel, die eine ganze Gruppe zur Administration
   aller Standorte und Kunden macht, wird hervorgehoben: Halten Sie diese Gruppe klein. Mit **Regel hinzufügen** kommen weitere Gruppen dazu. Wer zu keiner Regel passt, kann
   sich nicht anmelden.
4. Wählen Sie **Speichern**. TLO prüft den Anbieter sofort und zeigt dann die Adressen unter
   **Beim Anbieter eintragen**: Kopieren Sie sie in die Einstellungen des Anbieters. Ein neuer
   Anbieter wird ausgeschaltet gespeichert.
5. Sobald die Adressen eingetragen sind, schalten Sie **Anmeldung mit diesem Anbieter erlauben**
   ein und wählen erneut **Speichern**.

Schalten Sie sie wieder aus, um die Firmenanmeldung eine Zeit lang zu stoppen, ohne die
Einstellungen zu verlieren; **Anbieter entfernen** löscht sie. Beides sperrt alle aus, die sich
nur über den Anbieter anmelden, möglicherweise auch Sie: Behalten Sie für mindestens eine
Administratorin oder einen Administrator einen TLO-Benutzernamen und ein Passwort.

## Personenbezogene Daten schützen

Geben Sie nur ein, was zum Laden nötig ist. Schreiben Sie in **Bemerkungen** und in die Namen von
Listen, Stopps und Plänen keine Namen von Personen und keine Privatadressen: Ein Ort oder eine
Kundennummer genügt. TLO erfasst keine Leistungsdaten einzelner Beschäftigter.

!!! warning "Entscheidungshilfe"
    Ein Ladeplan muss vor der Abfahrt von einer geschulten Person geprüft werden. TLO zertifiziert
    keine Ladungssicherung.

Siehe auch das [Skript für den Usability-Test](usability-test.md), mit dem geprüft wird, ob neue
Nutzer mit diesem Handbuch zurechtkommen.
