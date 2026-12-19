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

## An der Rampe mit dem Tablet laden

**Dock-Modus** neben dem Status des Plans (oder in der Befehlspalette, Strg+K) zeigt an der Rampe
einen Schritt nach dem anderen: eine große Karte mit der Ware, wohin sie kommt, wie sie gedreht ist,
worauf sie steht und wie ihre Lücken gesichert werden, die 3D-Ansicht mit dem Platz und zwei große
Tasten, **Zurück** und **Weiter**, die auch mit Handschuhen gehen. Die Pfeiltasten blättern ebenso.
Nach der letzten Ware erinnert der Bildschirm daran, die Ladungssicherung zu prüfen, bevor die Türen
schließen. **Zum Plan** oben und am Ende **Zurück zum Plan** führen zurück zum Plan. Der Bildschirm bleibt an, solange der Dock-Modus
offen ist, wo der Browser es erlaubt.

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
und der Maßnahme, zum Beispiel Staupolster oder Keile, Abstützung, Sperrstange, Holzbalken,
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

## Was TLO für Sie tun wird

- **Disponenten:** einen sicheren und rechtskonformen Plan für ein Fahrzeug und eine Liste von
  Sendungen berechnen, unter Berücksichtigung von Achslasten, Lieferreihenfolge und Gefahrgut.
- **Verlader:** dem Plan an der Rampe Stück für Stück auf einem Tablet folgen.
- **Privatpersonen:** herausfinden, in welchen Miettransporter Ihre Sachen passen.

!!! warning "Entscheidungshilfe"
    Ein Ladeplan muss vor der Abfahrt von einer geschulten Person geprüft werden. TLO zertifiziert
    keine Ladungssicherung.
