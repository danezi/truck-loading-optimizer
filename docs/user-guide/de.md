# Benutzerhandbuch

!!! info "Verfügbar mit Phase 1"
    Die Anwendung wird gerade entwickelt. Dieses Handbuch beschreibt dann Schritt für Schritt,
    wie Sie eine Ladeliste erfassen, ein Fahrzeug wählen, den Plan lesen und der
    3D-Beladeanleitung folgen.

## Den Ladeschritten folgen

Drücken Sie in der 3D-Ansicht eines Plans **Abspielen** oder die Leertaste. Die Einheiten fahren dann
nacheinander in der Ladereihenfolge ein. Mit den Pfeiltasten gehen Sie einen Schritt vor oder zurück,
über die Zeitleiste springen Sie zu jedem Schritt. Der blasse Quader zeigt, wohin die nächste Einheit
kommt.

Zu jedem Schritt steht im Detailbereich:

- wohin die Einheit kommt, gemessen von der Stirnwand, der linken Wand und dem Boden;
- wie sie gedreht ist;
- worauf sie steht;
- welche Lücken zu füllen sind und was die Prüfung gefunden hat.

Die Bewegung ist nur eine Veranschaulichung: Zum Plan gehört nur die Endlage.

## Achslasten, Schwerpunkt und Farben

Während der Schritte zeigt der Detailbereich die Achslasten, die Ladung an Bord und den Schwerpunkt
der Ladung nach dem aktuellen Schritt. In der 3D-Ansicht markiert eine geviertelte Scheibe den
Schwerpunkt, mit einer gestrichelten Linie bis zum Boden. Während des Beladens dienen diese Werte zur
Information: Die Prüfung bewertet die volle Ladung und die Ladung nach jedem Stopp. Liegt eine Achse
in einem Schritt über ihrer Grenze oder hebt ab, sagt der Detailbereich das: Bewegen Sie das
Fahrzeug in diesem Zustand nicht und lassen Sie die Ladereihenfolge prüfen. Bei einem
Sattelauflieger gelten die Werte für den gekuppelten Zustand.

Unter **Anzeige → Farben** färben Sie die Waren nach Stopp, nach Warenart, nach Zerbrechlichkeit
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

## Was TLO für Sie tun wird

- **Disponenten:** einen sicheren und rechtskonformen Plan für ein Fahrzeug und eine Liste von
  Sendungen berechnen, unter Berücksichtigung von Achslasten, Lieferreihenfolge und Gefahrgut.
- **Verlader:** dem Plan an der Rampe Stück für Stück auf einem Tablet folgen.
- **Privatpersonen:** herausfinden, in welchen Miettransporter Ihre Sachen passen.

!!! warning "Entscheidungshilfe"
    Ein Ladeplan muss vor der Abfahrt von einer geschulten Person geprüft werden. TLO zertifiziert
    keine Ladungssicherung.
