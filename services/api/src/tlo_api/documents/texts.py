"""Fixed texts of the load plan document in English, German and French (DO-01, AR-07).

Texts that come from a plan (item names, rule messages) stay as stored; only the document's own
labels are translated here. Every language has every key (checked by a test).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

__all__ = ["TEXTS", "Language"]


class Language(StrEnum):
    """Languages of the document (CLAUDE.md 8: fr, de and en from the start)."""

    EN = "en"
    DE = "de"
    FR = "fr"


_EN: Final = {
    "title": "Load plan",
    "vehicle": "Vehicle",
    "interior": "Cargo space (L x W x H)",
    "status": "Status",
    "status.validated": "Checked by the independent validator",
    "status.incomplete": "INCOMPLETE: mandatory units are not loaded",
    "loaded": "Units loaded",
    "mass": "Load mass",
    "payload": "Payload",
    "fill": "Volume used",
    "engine": "Computed by",
    "notice": (
        "Decision support only: a trained person must check and approve this load plan and "
        "its load securing before loading. It is not a certification of load securing."
    ),
    "views": "Views",
    "view.top": "Top view (front wall on the left, doors on the right, left side at the bottom)",
    "view.side": "Side view from the left (front wall on the left)",
    "steps": "Loading steps",
    "steps.legend": (
        "Position: corner nearest to the front wall, the left wall and the floor, in cm from "
        "each. Load the units in this order."
    ),
    "col.step": "Step",
    "col.unit": "Unit",
    "col.item": "Item",
    "col.stop": "Stop",
    "col.position": "Position x / y / z",
    "col.orientation": "Orientation",
    "col.support": "Rests on",
    "col.notes": "Securing and notes",
    "col.reason": "Reason",
    "floor": "floor",
    "steps.on": "step",
    "upright": "upright",
    "lying": "lying on its side",
    "upside_down": "upside down",
    "along.L": "length along the vehicle",
    "along.W": "width along the vehicle",
    "along.H": "height along the vehicle",
    "estimated": "estimated values",
    "mandatory": "mandatory",
    "unplaced": "Units not loaded",
    "flags": "Estimated or missing data",
    "flags.none": "None: all sizes and weights were given.",
    "securing": "Securing hints",
    "securing.none": "No void above the allowed gap was found.",
    "securing.strapsListed": (
        "Valid only with the listed straps (see Top-over straps below); they do not replace the"
        " other securing hints above. A trained person must apply and check them; the strap "
        "values are not yet verified against EN 12195-1."
    ),
    "securing.straps": (
        "Lashing straps: where a warning gives an indicative count, it is a guide only. "
        "Dimension the lashing according to EN 12195-1 and have it checked by a trained person."
    ),
    "equipment": "Securing equipment (required actions)",
    "equipment.legend": (
        "The plan holds only with this equipment: mats are laid before the unit goes in, edge "
        "protectors are put on with the strap. A trained person must lay and check it; its "
        "values are not yet verified."
    ),
    "equipment.anti_slip_mat.line": (
        "Anti-slip mat under {unit} (step {step}), under the whole footprint ({length} x {width}"
        " cm), in one layer on a swept, dry floor; set the unit down on it, do not push it. Dry, "
        "clean and intact: not effective when wet, oily, icy or worn. It settles under the load:"
        " re-tension the straps after the first kilometres"
    ),
    "equipment.anti_slip_mat.step": (
        "first lay an anti-slip mat under the whole footprint ({length} x {width} cm)"
    ),
    "equipment.edge_protector.line": (
        "Edge protectors on {unit} (after step {step}, straps {straps}) on each top edge a "
        "strap bears on: {purpose}. Edge angles lying flat under the strap, each at least as "
        "long as the strap is wide plus the placement tolerance on each side; re-tension the "
        "straps after the first kilometres and after each stop"
    ),
    "equipment.edge_protector.step": "with edge protectors on {units}",
    "equipment.purpose.packaging": "they protect the goods or their packaging from the strap",
    "equipment.purpose.strap": "they protect the strap from the sharp edges",
    "equipment.locking_bar.line": (
        "Locking bar {number} behind {units} ({when}) at {position} cm from the headboard, "
        "{rail}: inserted fully at both ends and locked, with no play; {force}{board}.{fate} "
        "Re-check after the first kilometres"
    ),
    "equipment.locking_bar.after_step": "after step {step}",
    "equipment.locking_bar.after_stop": "after unloading at stop {stop}",
    "equipment.locking_bar.back": (
        " If it is taken out to unload at a stop, it goes back in the same rail and position, "
        "against the rear faces, with no play, before driving on."
    ),
    "equipment.locking_bar.stow": (
        " After unloading at stop {stop} it is no longer needed: stow it secured."
    ),
    "equipment.locking_bar.replaced": (
        " After unloading at stop {stop}, locking bar {by} replaces it at this position."
    ),
    "equipment.locking_bar.rail": "in the side-wall rails at {rail} cm",
    "equipment.locking_bar.band": (
        "in a side-wall rail between {low} and {high} cm above the floor, if there is one (rail "
        "heights not declared); otherwise timber bracing"
    ),
    "equipment.locking_bar.force": (
        "together, the bars set here must take {force} daN: check the rated blocking capacity "
        "(BC) on their labels and the rail's rating; this plan claims no capacity"
    ),
    "equipment.locking_bar.unsized": (
        "the force cannot be sized: the rule set lacks the rearward coefficient"
    ),
    "equipment.locking_bar.board": "; a spreader board between the bar and the rear faces",
    "equipment.locking_bar.problem": (
        "Locking bar {number} behind {units} ({when}): the check cannot use it as listed "
        "({problem})"
    ),
    "equipment.locking_bar.step": "then set locking bar {numbers}",
    "straps": "Top-over straps",
    "straps.legend": (
        "Apply each strap after its step, across the load over the top of the stack, between "
        "the two lashing points given. If a strap cannot go exactly there, the plan is not valid."
    ),
    "col.strap": "Strap",
    "col.after": "After step",
    "col.where": "Where (cm from the front wall)",
    "col.tension": "Tension",
    "col.strapCheck": "Check",
    "strap.where": "across at {x}; left lashing point {lp} at {left}, right point {rp} at {right}",
    "strap.opposite": (
        "across at {x}, between lashing points {lp} (left) and {rp} (right) opposite each other"
    ),
    "strap.tension": "far-side indicator at least {stf} daN, at most {max} daN",
    "strap.tensionExact": "far-side indicator {stf} daN",
    "strap.unknown": (
        "not stated: the rule set lacks the strap values. Do not drive: have the plan checked."
    ),
    "strap.problem": (
        "no credit: {problem}. Do not rely on this strap: have the plan computed again and checked."
    ),
    "strap.step": "then apply strap {numbers}",
    "strap.steps": "then apply straps {numbers}",
    "strap.guide.kind": (
        "Use only labelled straps (EN 12195-2) with an LC of at least {lc} daN and an STF of at"
        " least {stf} daN; no damaged straps, no knots."
    ),
    "strap.guide.ratchet": "Ratchet on one side only; change the side from strap to strap.",
    "strap.guide.edges": "Edge protectors on every edge the strap crosses.",
    "strap.guide.tension": (
        "Tension by hand on the ratchet lever, never with an extension bar, until the tension "
        "indicator on the far side shows the range given. Over the higher value: release and "
        "tension again. If the lower value cannot be reached, do not drive: have the plan "
        "checked."
    ),
    "strap.guide.doors": (
        "Keep the door opening clear: a strap must not block any unit that comes off before the"
        " strapped ones."
    ),
    "strap.guide.retension": (
        "After the first kilometres and after each stop: check the straps and tension them again."
    ),
    "strap.guide.tolerance": (
        "Placement: the strap check allowed for the floor unit of a strapped stack standing up "
        "to {tolerance} cm off its position, across and along; a step gives this margin only "
        "where no other strapped stack, strap or unit is near, else place the unit exactly. "
        "Units above it are placed on it as shown, measured from it. The margin is a project "
        "assumption, not a value of EN 12195-1, and is not verified."
    ),
    "strap.guide.noTolerance": (
        "Placement: no placement margin is known; place every strapped unit exactly where shown."
    ),
    "strap.place.within": (
        "strapped stack: {side} {distance} cm from the {wall} at its front and rear end, within"
        " ±{tolerance} cm across and along"
    ),
    "strap.place.exact": (
        "strapped stack: exactly here, {side} {distance} cm from the {wall} at its front and "
        "rear end, no margin across or along ({why})"
    ),
    "strap.place.flush": (
        "strapped stack of step {step}: place it on step {below} exactly as shown, measured "
        "from that unit, not from the walls"
    ),
    "strap.side.left wall": "its left side",
    "strap.side.right wall": "its right side",
    "strap.why.across": "another strapped stack stands close beside it",
    "strap.why.along": "a strap of another stack lies close to it",
    "strap.why.near": "a unit nearby stands close to it or to its straps",
    "strap.why.unknown": "the rule set gives no placement margin",
    "finding.antiSlipRequired": (
        "anti_slip_required: valid only with the listed anti-slip mat under {root}; see Securing "
        "equipment. Validator text: {message}"
    ),
    "finding.edgeProtectorRequired": (
        "edge_protector_required: valid only with the listed edge protectors; see Securing "
        "equipment. Validator text: {message}"
    ),
    "finding.lockingBarRequired": (
        "locking_bar_required: valid only with the listed locking bars; see Securing equipment. "
        "Validator text: {message}"
    ),
    "finding.lashingRequired": (
        "lashing_required: valid only with the {count} listed top-over straps ({required} "
        "required) on the stack of {root}; see Top-over straps. Validator text: {message}"
    ),
    "hint": "{unit}: void of {size} cm towards the {towards}: use {measure}",
    "findings": "Validator warnings",
    "findings.none": "None.",
    "distribution": "Load distribution plan (based on VDI 2700 Part 4)",
    "distribution.legend": (
        "Admissible load mass by the position of the load's centre of gravity, from the vehicle "
        "data and the rule set. Shaded: admissible area, drawn in steps that never exceed the "
        "computed limit. Numbered dots: the load's centre of gravity, full and after each "
        "stop, with the highest declared masses; the check itself uses the full mass ranges. "
        "Triangles: axles, kingpin or coupling. Example messages treat the load as a single "
        "mass at that position."
    ),
    "distribution.none": "The load distribution plan cannot be drawn: {reason}",
    "distribution.no_rules": "the plan was checked without its rule set",
    "distribution.nothing": "no admissible load",
    "distribution.x": "Distance of the load's centre of gravity from the front wall (cm)",
    "distribution.y": "Load mass (kg)",
    "distribution.min": (
        "Dashed lower line: the vehicle needs at least this load mass there (minimum axle "
        "load), e.g. {detail}"
    ),
    "distribution.data": "Data used for the plan",
    "distribution.weights": (
        "Payload {payload} kg, gross vehicle weight {gross} kg, tare {tare} kg ({source}). "
        "Operating masses are taken at their worst case. Rule sets: {rules}."
    ),
    "caveat.liftable": (
        "A liftable axle is drawn lowered; with the axle lifted the distribution differs and "
        "is not shown."
    ),
    "caveat.towing": (
        "The towing vehicle and its coupling limits are not included: check them separately."
    ),
    "caveat.coupling": (
        "The diagram requires the minimum coupling load cap at every mass, stricter than the "
        "check (minimum of 4 % of the mass and the cap): a load the check admits can lie "
        "outside the drawn area."
    ),
    "caveat.carrier": "The vehicle carrying this container or swap body is not included.",
    "caveat.tare": "The tare is estimated: the whole plan rests on an estimate.",
    "col.bearing": "Support",
    "col.x": "Position (cm)",
    "col.tare_load": "Empty load (kg)",
    "col.max_load": "Rated load (kg)",
    "col.min_load": "Minimum load",
    "col.state": "Load",
    "col.mass": "Mass",
    "col.cog": "Centre of gravity",
    "col.admissible": "Admissible there",
    "col.check": "Result",
    "state.full": "full load",
    "state.after": "after stop {stop}",
    "state.estimated": "(contains estimated masses)",
    "state.inside": "inside the admissible area",
    "state.outside": "OUTSIDE the admissible area",
    "limits": "What limits the load",
    "col.span": "Centre of gravity at",
    "col.limit": "Limit",
    "col.example": "Example a little above the limit (validator)",
    "limit.payload": "payload or permissible gross vehicle or combination weight",
    "limit.axle_overload": "permissible axle, kingpin or fifth-wheel load",
    "limit.axle_underload": "minimum axle load (steering or drive axle, coupling, lift-off)",
    "limit.load_curve": "manufacturer's load curve",
    "limit.none": "no limit reached",
    "page": "Page",
    "towards.headboard": "front wall",
    "towards.rear wall": "rear wall",
    "towards.left wall": "left wall",
    "towards.right wall": "right wall",
    "towards.unit": "unit {unit}",
    "towards.bulkhead": "bulkhead {label} (do not brace against it)",
    "measure.dunnage_bag_or_wedges": "a dunnage bag or wooden wedges",
    "measure.bracing_or_fill": "wooden bracing, empty pallets or fill material",
    "measure.reposition_or_fill": "repositioning, or fill material and bracing",
    "measure.locking_bar": "a locking bar in the rails",
    "measure.lash_directly": "direct lashing (no wall to brace against)",
    "measure.timber_bracing": "a timber beam bracing across the body",
    "measure.chocks": "wedges or chocks",
    "reason.no_space": "no space left",
    "reason.does_not_fit_vehicle": "larger than the cargo space",
    "reason.does_not_fit_door": "does not pass the doors",
    "reason.no_allowed_rotation": "no allowed orientation fits",
    "reason.payload": "payload exceeded",
    "reason.axle_load": "axle load exceeded",
    "reason.packaging_strength": "packaging too weak to carry the load",
    "reason.stacking": "stacking rules",
    "reason.support": "not enough support",
    "reason.tipping": "would tip over",
    "reason.delivery_order": "would block another delivery",
    "reason.incompatible_goods": "incompatible goods",
    "reason.temperature": "temperature zone",
    "reason.zone": "loading zone",
    "reason.floor_load": "floor load exceeded",
    "reason.missing_data": "data missing",
    "reason.lower_priority": "lower priority",
    "reason.no_way_in": "no free way in through an opening",
}

_DE: Final = {
    "title": "Ladeplan",
    "vehicle": "Fahrzeug",
    "interior": "Laderaum (L x B x H)",
    "status": "Status",
    "status.validated": "Vom unabhängigen Prüfer geprüft",
    "status.incomplete": "UNVOLLSTÄNDIG: Pflicht-Ladeeinheiten sind nicht geladen",
    "loaded": "Geladene Einheiten",
    "mass": "Ladungsmasse",
    "payload": "Nutzlast",
    "fill": "Genutztes Volumen",
    "engine": "Berechnet mit",
    "notice": (
        "Nur Entscheidungshilfe: Eine geschulte Person muss diesen Ladeplan und die "
        "Ladungssicherung vor dem Beladen prüfen und freigeben. Er ist keine Bescheinigung "
        "der Ladungssicherung."
    ),
    "views": "Ansichten",
    "view.top": "Draufsicht (Stirnwand links, Türen rechts, linke Seite unten)",
    "view.side": "Seitenansicht von links (Stirnwand links)",
    "steps": "Ladeschritte",
    "steps.legend": (
        "Position: Ecke zur Stirnwand, zur linken Wand und zum Boden, jeweils in cm Abstand. "
        "Die Einheiten in dieser Reihenfolge laden."
    ),
    "col.step": "Schritt",
    "col.unit": "Einheit",
    "col.item": "Artikel",
    "col.stop": "Stopp",
    "col.position": "Position x / y / z",
    "col.orientation": "Ausrichtung",
    "col.support": "Steht auf",
    "col.notes": "Sicherung und Hinweise",
    "col.reason": "Grund",
    "floor": "Boden",
    "steps.on": "Schritt",
    "upright": "aufrecht",
    "lying": "liegend",
    "upside_down": "auf dem Kopf",
    "along.L": "Länge in Fahrzeuglängsrichtung",
    "along.W": "Breite in Fahrzeuglängsrichtung",
    "along.H": "Höhe in Fahrzeuglängsrichtung",
    "estimated": "geschätzte Werte",
    "mandatory": "Pflicht",
    "unplaced": "Nicht geladene Einheiten",
    "flags": "Geschätzte oder fehlende Daten",
    "flags.none": "Keine: alle Maße und Gewichte waren angegeben.",
    "securing": "Hinweise zur Ladungssicherung",
    "securing.none": "Keine Lücke über dem zulässigen Spalt gefunden.",
    "securing.strapsListed": (
        "Nur mit den aufgeführten Gurten gültig (siehe Niederzurrgurte unten); sie ersetzen die"
        " übrigen Sicherungshinweise oben nicht. Eine geschulte Person muss sie anlegen und "
        "prüfen; die Gurtwerte sind noch nicht gegen EN 12195-1 geprüft."
    ),
    "securing.straps": (
        "Zurrgurte: wo eine Warnung eine Richtzahl nennt, ist sie nur ein Anhalt. Die Zurrung "
        "nach EN 12195-1 bemessen und von einer geschulten Person prüfen lassen."
    ),
    "equipment": "Sicherungsmittel (erforderliche Maßnahmen)",
    "equipment.legend": (
        "Der Plan hält nur mit diesen Sicherungsmitteln: Matten werden vor der Einheit gelegt, "
        "Kantenschutz wird mit dem Gurt angelegt. Eine unterwiesene Person muss sie legen und "
        "prüfen; ihre Werte sind noch nicht verifiziert."
    ),
    "equipment.anti_slip_mat.line": (
        "Antirutschmatte unter {unit} (Schritt {step}), unter der ganzen Aufstandsfläche "
        "({length} x {width} cm); trocken, sauber und unbeschädigt: nass, ölig, vereist oder "
        "abgenutzt wirkt sie nicht. In einer Lage auf gefegten, trockenen Boden legen; die Einheit "
        "darauf absetzen, nicht darauf schieben. Sie setzt sich unter der Last: die Gurte nach den "
        "ersten Kilometern nachspannen"
    ),
    "equipment.anti_slip_mat.step": (
        "zuerst eine Antirutschmatte unter die ganze Aufstandsfläche legen ({length} x {width} cm)"
    ),
    "equipment.edge_protector.line": (
        "Kantenschutz an {unit} (nach Schritt {step}, Gurte {straps}) an jeder oberen Kante, "
        "über die ein Gurt läuft: {purpose}. Kantenschutzwinkel flach unter dem Gurt, jeder "
        "mindestens so lang wie der Gurt breit ist plus den Platzierungsspielraum auf jeder "
        "Seite; die Gurte nach den ersten Kilometern und nach jedem Halt nachspannen"
    ),
    "equipment.edge_protector.step": "mit Kantenschutz an {units}",
    "equipment.purpose.packaging": "er schützt die Ware oder ihre Verpackung vor dem Gurt",
    "equipment.purpose.strap": "er schützt den Gurt vor den scharfen Kanten",
    "equipment.locking_bar.line": (
        "Sperrbalken {number} hinter {units} ({when}) bei {position} cm von der Stirnwand, "
        "{rail}: an beiden Enden ganz eingesetzt und verriegelt, ohne Spiel; {force}{board}."
        "{fate} Nach den ersten Kilometern prüfen"
    ),
    "equipment.locking_bar.after_step": "nach Schritt {step}",
    "equipment.locking_bar.after_stop": "nach dem Entladen an Stopp {stop}",
    "equipment.locking_bar.back": (
        " Wird er an einem Stopp zum Entladen herausgenommen, kommt er vor der Weiterfahrt "
        "wieder in dieselbe Schiene und Position, an die Rückseiten, ohne Spiel."
    ),
    "equipment.locking_bar.stow": (
        " Nach dem Entladen an Stopp {stop} wird er nicht mehr gebraucht: gesichert verstauen."
    ),
    "equipment.locking_bar.replaced": (
        " Nach dem Entladen an Stopp {stop} ersetzt ihn Sperrbalken {by} an dieser Stelle."
    ),
    "equipment.locking_bar.rail": "in den Seitenwandschienen auf {rail} cm",
    "equipment.locking_bar.band": (
        "in einer Seitenwandschiene zwischen {low} und {high} cm über dem Boden, falls vorhanden "
        "(Schienenhöhen nicht angegeben); sonst Kantholzverbau"
    ),
    "equipment.locking_bar.force": (
        "alle hier gesetzten Balken zusammen müssen {force} daN aufnehmen: die Blockierkraft "
        "(BC) auf ihren Etiketten und die Belastbarkeit der Schiene prüfen; dieser Plan setzt "
        "keine voraus"
    ),
    "equipment.locking_bar.unsized": (
        "die Kraft ist nicht bestimmbar: dem Regelwerk fehlt der Beiwert nach hinten"
    ),
    "equipment.locking_bar.board": "; ein Lastverteilbrett zwischen Balken und Rückseiten",
    "equipment.locking_bar.problem": (
        "Sperrbalken {number} hinter {units} ({when}): die Prüfung kann ihn so nicht verwenden "
        "({problem})"
    ),
    "equipment.locking_bar.step": "dann Sperrbalken {numbers} setzen",
    "straps": "Niederzurrgurte",
    "straps.legend": (
        "Jeden Gurt nach seinem Schritt anlegen, quer zur Ladung über den Stapel, zwischen den "
        "beiden angegebenen Zurrpunkten. Kann ein Gurt nicht genau dort liegen, ist der Plan "
        "nicht gültig."
    ),
    "col.strap": "Gurt",
    "col.after": "Nach Schritt",
    "col.where": "Lage (cm von der Stirnwand)",
    "col.tension": "Vorspannung",
    "col.strapCheck": "Prüfung",
    "strap.where": (
        "quer bei {x}; linker Zurrpunkt {lp} bei {left}, rechter Zurrpunkt {rp} bei {right}"
    ),
    "strap.opposite": (
        "quer bei {x}, zwischen den gegenüberliegenden Zurrpunkten {lp} (links) und {rp} (rechts)"
    ),
    "strap.tension": "Anzeiger auf der Gegenseite mindestens {stf} daN, höchstens {max} daN",
    "strap.tensionExact": "Anzeiger auf der Gegenseite {stf} daN",
    "strap.unknown": (
        "nicht angegeben: dem Regelwerk fehlen die Gurtwerte. Nicht losfahren: Plan prüfen lassen."
    ),
    "strap.problem": (
        "keine Anrechnung: {problem}. Nicht auf diesen Gurt verlassen: Plan neu berechnen und "
        "prüfen lassen."
    ),
    "strap.step": "danach Gurt {numbers} anlegen",
    "strap.steps": "danach Gurte {numbers} anlegen",
    "strap.guide.kind": (
        "Nur gekennzeichnete Gurte (EN 12195-2) mit einer LC von mindestens {lc} daN und einer "
        "STF von mindestens {stf} daN verwenden; keine beschädigten Gurte, keine Knoten."
    ),
    "strap.guide.ratchet": "Ratsche nur auf einer Seite; die Seite von Gurt zu Gurt wechseln.",
    "strap.guide.edges": "Kantenschutz an jeder Kante, über die der Gurt läuft.",
    "strap.guide.tension": (
        "Mit Handkraft am Ratschenhebel spannen, nie mit Verlängerung, bis der "
        "Vorspannkraftanzeiger auf der Gegenseite den angegebenen Bereich zeigt. Über dem "
        "oberen Wert: lösen und neu spannen. Wird der untere Wert nicht erreicht, nicht "
        "losfahren: Plan prüfen lassen."
    ),
    "strap.guide.doors": (
        "Türöffnung freihalten: kein Gurt darf eine Einheit versperren, die vor den gegurteten "
        "entladen wird."
    ),
    "strap.guide.retension": (
        "Nach den ersten Kilometern und nach jedem Halt: Gurte prüfen und nachspannen."
    ),
    "strap.guide.tolerance": (
        "Aufstellung: Die Gurtprüfung lässt zu, dass die Bodeneinheit eines gegurteten Stapels "
        "bis zu {tolerance} cm quer und längs neben ihrer Lage steht; ein Schritt nennt diesen "
        "Spielraum nur, wo kein anderer gegurteter Stapel, kein anderer Gurt und keine andere "
        "Einheit nahe ist, sonst die Einheit genau aufstellen. Einheiten darüber wie gezeigt "
        "daraufsetzen, von ihr aus gemessen. Der Spielraum ist eine Projektannahme, kein Wert "
        "der EN 12195-1, und nicht geprüft."
    ),
    "strap.guide.noTolerance": (
        "Aufstellung: Kein Spielraum bekannt; jede gegurtete Einheit genau wie gezeigt aufstellen."
    ),
    "strap.place.within": (
        "gegurteter Stapel: {side} {distance} cm von der {wall}, vorne und hinten gemessen, auf"
        " ±{tolerance} cm genau, quer und längs"
    ),
    "strap.place.exact": (
        "gegurteter Stapel: genau hier, {side} {distance} cm von der {wall}, vorne und hinten "
        "gemessen, ohne Spielraum quer und längs ({why})"
    ),
    "strap.place.flush": (
        "gegurteter Stapel von Schritt {step}: genau wie gezeigt auf Schritt {below} setzen, "
        "von dieser Einheit aus gemessen, nicht von den Wänden"
    ),
    "strap.side.left wall": "linke Seite",
    "strap.side.right wall": "rechte Seite",
    "strap.why.across": "ein anderer gegurteter Stapel steht dicht daneben",
    "strap.why.along": "ein Gurt eines anderen Stapels liegt dicht daran",
    "strap.why.near": "eine Einheit daneben steht dicht am Stapel oder an seinen Gurten",
    "strap.why.unknown": "das Regelwerk gibt keinen Spielraum an",
    "finding.antiSlipRequired": (
        "anti_slip_required: nur mit der aufgeführten Antirutschmatte unter {root} gültig; siehe "
        "Sicherungsmittel. Text der Prüfung: {message}"
    ),
    "finding.edgeProtectorRequired": (
        "edge_protector_required: nur mit dem aufgeführten Kantenschutz gültig; siehe "
        "Sicherungsmittel. Text der Prüfung: {message}"
    ),
    "finding.lockingBarRequired": (
        "locking_bar_required: nur mit den aufgeführten Sperrbalken gültig; siehe "
        "Sicherungsmittel. Text der Prüfung: {message}"
    ),
    "finding.lashingRequired": (
        "lashing_required: nur mit den {count} aufgeführten Niederzurrgurten gültig ({required} "
        "erforderlich) am Stapel auf {root}; siehe Niederzurrgurte. Text des Prüfers "
        "(englisch): {message}"
    ),
    "hint": "{unit}: Lücke von {size} cm zur {towards}: {measure} verwenden",
    "findings": "Warnungen des Prüfers",
    "findings.none": "Keine.",
    "distribution": "Lastverteilungsplan (nach VDI 2700 Blatt 4)",
    "distribution.legend": (
        "Zulässige Ladungsmasse je nach Lage des Ladungsschwerpunkts, aus den Fahrzeugdaten "
        "und dem Regelwerk. Schattiert: zulässiger Bereich, in Stufen gezeichnet, die die "
        "berechnete Grenze nie überschreiten. Nummerierte Punkte: Schwerpunkt der Ladung, voll "
        "beladen und nach jedem Stopp, mit den höchsten angegebenen Massen; die Prüfung selbst "
        "nutzt die vollen Massenbereiche. Dreiecke: Achsen, Königszapfen oder Zugöse. Die "
        "Beispielmeldungen behandeln die Ladung als eine Masse an dieser Stelle."
    ),
    "distribution.none": "Der Lastverteilungsplan kann nicht gezeichnet werden: {reason}",
    "distribution.no_rules": "der Plan wurde ohne sein Regelwerk geprüft",
    "distribution.nothing": "keine zulässige Ladungsmasse",
    "distribution.x": "Abstand des Ladungsschwerpunkts von der Stirnwand (cm)",
    "distribution.y": "Ladungsmasse (kg)",
    "distribution.min": (
        "Gestrichelte untere Linie: Das Fahrzeug braucht dort mindestens diese Ladungsmasse "
        "(Mindestachslast), z. B. {detail}"
    ),
    "distribution.data": "Grundlagen des Plans",
    "distribution.weights": (
        "Nutzlast {payload} kg, zulässige Gesamtmasse {gross} kg, Leergewicht {tare} kg "
        "({source}). Betriebsmassen im ungünstigsten Fall. Regelwerke: {rules}."
    ),
    "caveat.liftable": (
        "Eine Liftachse ist abgesenkt gerechnet; bei angehobener Achse ist die Verteilung "
        "anders und nicht dargestellt."
    ),
    "caveat.towing": (
        "Das Zugfahrzeug und seine Kupplungsgrenzen sind nicht enthalten: getrennt prüfen."
    ),
    "caveat.coupling": (
        "Das Diagramm verlangt bei jeder Masse die volle Mindeststützlast (Obergrenze), "
        "strenger als die Prüfung (kleinerer Wert aus 4 % der Masse und Obergrenze): eine "
        "Ladung, die die Prüfung zulässt, kann außerhalb der Fläche liegen."
    ),
    "caveat.carrier": (
        "Das Trägerfahrzeug dieses Containers oder Wechselbehälters ist nicht enthalten."
    ),
    "caveat.tare": "Das Leergewicht ist geschätzt: der ganze Plan beruht auf einer Schätzung.",
    "col.bearing": "Auflager",
    "col.x": "Lage (cm)",
    "col.tare_load": "Leer (kg)",
    "col.max_load": "Zulässig (kg)",
    "col.min_load": "Mindestlast",
    "col.state": "Ladung",
    "col.mass": "Masse",
    "col.cog": "Schwerpunkt",
    "col.admissible": "Dort zulässig",
    "col.check": "Ergebnis",
    "state.full": "voll beladen",
    "state.after": "nach Stopp {stop}",
    "state.estimated": "(enthält geschätzte Massen)",
    "state.inside": "im zulässigen Bereich",
    "state.outside": "AUSSERHALB des zulässigen Bereichs",
    "limits": "Was die Ladungsmasse begrenzt",
    "col.span": "Schwerpunkt bei",
    "col.limit": "Grenze",
    "col.example": "Beispiel knapp über der Grenze (Prüfer)",
    "limit.payload": "Nutzlast oder zulässige Gesamtmasse (Fahrzeug oder Zug)",
    "limit.axle_overload": "zulässige Achs-, Königszapfen- oder Sattellast",
    "limit.axle_underload": "Mindestachslast (Lenk- oder Antriebsachse, Stützlast, Abheben)",
    "limit.load_curve": "Nutzlastkurve des Herstellers",
    "limit.none": "keine Grenze erreicht",
    "page": "Seite",
    "towards.headboard": "Stirnwand",
    "towards.rear wall": "Rückwand",
    "towards.left wall": "linken Wand",
    "towards.right wall": "rechten Wand",
    "towards.unit": "Einheit {unit}",
    "towards.bulkhead": "Trennwand {label} (nicht daran abstützen)",
    "measure.dunnage_bag_or_wedges": "ein Staupolster oder Holzkeile",
    "measure.bracing_or_fill": "Holzversteifung, Leerpaletten oder Füllmaterial",
    "measure.reposition_or_fill": "Umsetzen der Einheiten oder Füllmaterial und Versteifung",
    "measure.locking_bar": "einen Sperrbalken in den Schienen",
    "measure.lash_directly": "Direktzurren (keine Wand zum Abstützen)",
    "measure.timber_bracing": "einen Holzbalken quer zum Aufbau",
    "measure.chocks": "Keile",
    "reason.no_space": "kein Platz mehr",
    "reason.does_not_fit_vehicle": "größer als der Laderaum",
    "reason.does_not_fit_door": "passt nicht durch die Türen",
    "reason.no_allowed_rotation": "keine zulässige Ausrichtung passt",
    "reason.payload": "Nutzlast überschritten",
    "reason.axle_load": "Achslast überschritten",
    "reason.packaging_strength": "Verpackung trägt die Last nicht",
    "reason.stacking": "Stapelregeln",
    "reason.support": "nicht genug Auflage",
    "reason.tipping": "würde kippen",
    "reason.delivery_order": "würde eine andere Lieferung blockieren",
    "reason.incompatible_goods": "unverträgliche Güter",
    "reason.temperature": "Temperaturzone",
    "reason.zone": "Ladezone",
    "reason.floor_load": "Bodenlast überschritten",
    "reason.missing_data": "Daten fehlen",
    "reason.lower_priority": "niedrigere Priorität",
    "reason.no_way_in": "kein freier Weg durch eine Öffnung",
}

_FR: Final = {
    "title": "Plan de chargement",
    "vehicle": "Véhicule",
    "interior": "Espace de chargement (L x l x H)",
    "status": "Statut",
    "status.validated": "Vérifié par le contrôleur indépendant",
    "status.incomplete": "INCOMPLET : des unités obligatoires ne sont pas chargées",
    "loaded": "Unités chargées",
    "mass": "Masse chargée",
    "payload": "Charge utile",
    "fill": "Volume utilisé",
    "engine": "Calculé par",
    "notice": (
        "Aide à la décision uniquement : une personne formée doit vérifier et approuver ce plan "
        "de chargement et l'arrimage avant le chargement. Ce n'est pas une certification de "
        "l'arrimage."
    ),
    "views": "Vues",
    "view.top": "Vue de dessus (paroi avant à gauche, portes à droite, côté gauche en bas)",
    "view.side": "Vue de côté depuis la gauche (paroi avant à gauche)",
    "steps": "Étapes de chargement",
    "steps.legend": (
        "Position : coin le plus proche de la paroi avant, de la paroi gauche et du plancher, "
        "en cm de chacun. Charger les unités dans cet ordre."
    ),
    "col.step": "Étape",
    "col.unit": "Unité",
    "col.item": "Article",
    "col.stop": "Arrêt",
    "col.position": "Position x / y / z",
    "col.orientation": "Orientation",
    "col.support": "Repose sur",
    "col.notes": "Arrimage et remarques",
    "col.reason": "Raison",
    "floor": "plancher",
    "steps.on": "étape",
    "upright": "debout",
    "lying": "couché",
    "upside_down": "à l'envers",
    "along.L": "longueur dans le sens du véhicule",
    "along.W": "largeur dans le sens du véhicule",
    "along.H": "hauteur dans le sens du véhicule",
    "estimated": "valeurs estimées",
    "mandatory": "obligatoire",
    "unplaced": "Unités non chargées",
    "flags": "Données estimées ou manquantes",
    "flags.none": "Aucune : toutes les dimensions et masses étaient données.",
    "securing": "Conseils d'arrimage",
    "securing.none": "Aucun vide au-delà du jeu admis n'a été trouvé.",
    "securing.strapsListed": (
        "Valable uniquement avec les sangles listées (voir Sangles par-dessus ci-dessous) ; "
        "elles ne remplacent pas les autres conseils d'arrimage ci-dessus. Une personne formée "
        "doit les poser et les vérifier ; les valeurs des sangles ne sont pas encore vérifiées "
        "par rapport à la norme EN 12195-1."
    ),
    "securing.straps": (
        "Sangles d'arrimage : lorsqu'un avertissement donne un nombre indicatif, ce n'est qu'un"
        " repère. Dimensionner l'arrimage selon la norme EN 12195-1 et le faire vérifier par "
        "une personne formée."
    ),
    "equipment": "Moyens d'arrimage (actions requises)",
    "equipment.legend": (
        "Le plan ne tient qu'avec ces moyens : les tapis sont posés avant l'unité, les "
        "cornières avec la sangle. Une personne formée doit les poser et les contrôler ; leurs "
        "valeurs ne sont pas encore vérifiées."
    ),
    "equipment.anti_slip_mat.line": (
        "Tapis antidérapant sous {unit} (étape {step}), sous toute la surface d'appui ({length} x"
        " {width} cm) ; sec, propre et intact : mouillé, gras, gelé ou usé, il n'agit pas. En une "
        "seule couche sur un plancher balayé et sec ; poser l'unité dessus, ne pas la pousser. Il "
        "se tasse sous la charge : retendre les sangles après les premiers kilomètres"
    ),
    "equipment.anti_slip_mat.step": (
        "poser d'abord un tapis antidérapant sous toute la surface d'appui ({length} x {width} cm)"
    ),
    "equipment.edge_protector.line": (
        "Cornières sur {unit} (après l'étape {step}, sangles {straps}) sur chaque arête "
        "supérieure où passe une sangle : {purpose}. Cornières à plat sous la sangle, chacune "
        "au moins aussi longue que la sangle est large plus la marge de placement de chaque "
        "côté ; retendre les sangles après les premiers kilomètres et après chaque arrêt"
    ),
    "equipment.edge_protector.step": "avec des cornières sur {units}",
    "equipment.purpose.packaging": "elles protègent la marchandise ou son emballage de la sangle",
    "equipment.purpose.strap": "elles protègent la sangle des arêtes vives",
    "equipment.locking_bar.line": (
        "Barre de blocage {number} derrière {units} ({when}) à {position} cm de la face avant, "
        "{rail} : enfoncée à fond aux deux bouts et verrouillée, sans jeu ; {force}{board}."
        "{fate} Contrôler après les premiers kilomètres"
    ),
    "equipment.locking_bar.after_step": "après l'étape {step}",
    "equipment.locking_bar.after_stop": "après le déchargement à l'arrêt {stop}",
    "equipment.locking_bar.back": (
        " Si elle est retirée pour décharger à un arrêt, la remettre dans le même rail et à la "
        "même position, contre les faces arrière, sans jeu, avant de repartir."
    ),
    "equipment.locking_bar.stow": (
        " Après le déchargement à l'arrêt {stop}, elle n'est plus nécessaire : la ranger arrimée."
    ),
    "equipment.locking_bar.replaced": (
        " Après le déchargement à l'arrêt {stop}, la barre de blocage {by} la remplace à cet "
        "endroit."
    ),
    "equipment.locking_bar.rail": "dans les rails des parois latérales à {rail} cm",
    "equipment.locking_bar.band": (
        "dans un rail de paroi latérale entre {low} et {high} cm du plancher, s'il y en a un "
        "(hauteurs des rails non déclarées) ; sinon un calage en bois"
    ),
    "equipment.locking_bar.force": (
        "ensemble, les barres posées ici doivent reprendre {force} daN : vérifier la capacité "
        "de blocage (BC) sur leurs étiquettes et celle du rail ; ce plan n'en suppose aucune"
    ),
    "equipment.locking_bar.unsized": (
        "l'effort ne peut pas être calculé : il manque le coefficient vers l'arrière"
    ),
    "equipment.locking_bar.board": (
        " ; une planche de répartition entre la barre et les faces arrière"
    ),
    "equipment.locking_bar.problem": (
        "Barre de blocage {number} derrière {units} ({when}) : le contrôle ne peut pas "
        "l'utiliser telle que listée ({problem})"
    ),
    "equipment.locking_bar.step": "puis poser la barre de blocage {numbers}",
    "straps": "Sangles par-dessus",
    "straps.legend": (
        "Poser chaque sangle après son étape, en travers du chargement par-dessus la pile, entre "
        "les deux points d'arrimage indiqués. Si une sangle ne peut pas passer exactement là, "
        "le plan n'est pas valable."
    ),
    "col.strap": "Sangle",
    "col.after": "Après l'étape",
    "col.where": "Position (cm de la paroi avant)",
    "col.tension": "Tension",
    "col.strapCheck": "Contrôle",
    "strap.where": "en travers à {x} ; point d'arrimage gauche {lp} à {left}, droit {rp} à {right}",
    "strap.opposite": (
        "en travers à {x}, entre les points d'arrimage face à face {lp} (gauche) et {rp} (droite)"
    ),
    "strap.tension": "indicateur du côté opposé au moins {stf} daN, au plus {max} daN",
    "strap.tensionExact": "indicateur du côté opposé {stf} daN",
    "strap.unknown": (
        "non indiquée : le jeu de règles n'a pas les valeurs des sangles. Ne pas partir : faire"
        " vérifier le plan."
    ),
    "strap.problem": (
        "non comptée : {problem}. Ne pas compter sur cette sangle : faire recalculer et "
        "vérifier le plan."
    ),
    "strap.step": "puis poser la sangle {numbers}",
    "strap.steps": "puis poser les sangles {numbers}",
    "strap.guide.kind": (
        "N'utiliser que des sangles étiquetées (EN 12195-2) d'une LC d'au moins {lc} daN et "
        "d'une STF d'au moins {stf} daN ; aucune sangle abîmée, aucun nœud."
    ),
    "strap.guide.ratchet": "Cliquet d'un seul côté ; changer de côté d'une sangle à l'autre.",
    "strap.guide.edges": "Cornières de protection sur chaque arête que la sangle franchit.",
    "strap.guide.tension": (
        "Tendre à la main sur le levier du cliquet, jamais avec une rallonge, jusqu'à ce que "
        "l'indicateur de tension du côté opposé affiche la plage indiquée. Au-delà de la valeur"
        " haute : relâcher et retendre. Si la valeur basse n'est pas atteinte, ne pas partir : "
        "faire vérifier le plan."
    ),
    "strap.guide.doors": (
        "Garder l'ouverture des portes libre : aucune sangle ne doit bloquer une unité "
        "déchargée avant les unités sanglées."
    ),
    "strap.guide.retension": (
        "Après les premiers kilomètres et après chaque arrêt : vérifier les sangles et les "
        "retendre."
    ),
    "strap.guide.tolerance": (
        "Mise en place : le contrôle des sangles admet que l'unité au sol d'une pile sanglée se"
        " trouve jusqu'à {tolerance} cm à côté de sa position, en travers et en long ; une "
        "étape ne donne cette marge que si aucune autre pile sanglée, sangle ou unité n'est "
        "proche, sinon placer l'unité exactement. Les unités au-dessus se posent dessus comme "
        "indiqué, en mesurant depuis elle. La marge est une hypothèse du projet, pas une valeur"
        " de l'EN 12195-1, et n'est pas vérifiée."
    ),
    "strap.guide.noTolerance": (
        "Mise en place : aucune marge n'est connue ; placer chaque unité sanglée exactement "
        "comme indiqué."
    ),
    "strap.place.within": (
        "pile sanglée : {side} à {distance} cm de {wall} à l'avant et à l'arrière, à "
        "±{tolerance} cm près en travers et en long"
    ),
    "strap.place.exact": (
        "pile sanglée : exactement ici, {side} à {distance} cm de {wall} à l'avant et à "
        "l'arrière, sans marge en travers ni en long ({why})"
    ),
    "strap.place.flush": (
        "pile sanglée de l'étape {step} : poser l'unité exactement comme indiqué sur l'étape "
        "{below}, en mesurant depuis celle-ci, pas depuis les parois"
    ),
    "strap.side.left wall": "son côté gauche",
    "strap.side.right wall": "son côté droit",
    "strap.why.across": "une autre pile sanglée est juste à côté",
    "strap.why.along": "une sangle d'une autre pile passe tout près",
    "strap.why.near": "une unité voisine est tout près de la pile ou de ses sangles",
    "strap.why.unknown": "le jeu de règles ne donne aucune marge",
    "finding.antiSlipRequired": (
        "anti_slip_required : valable uniquement avec le tapis antidérapant listé sous {root} ; "
        "voir Moyens d'arrimage. Texte du contrôle : {message}"
    ),
    "finding.edgeProtectorRequired": (
        "edge_protector_required : valable uniquement avec les cornières listées ; voir Moyens "
        "d'arrimage. Texte du contrôle : {message}"
    ),
    "finding.lockingBarRequired": (
        "locking_bar_required : valable uniquement avec les barres de blocage listées ; voir "
        "Moyens d'arrimage. Texte du contrôle : {message}"
    ),
    "finding.lashingRequired": (
        "lashing_required : valable uniquement avec les {count} sangles par-dessus listées "
        "({required} requises) sur la pile de {root} ; voir Sangles par-dessus. Texte du "
        "contrôleur (en anglais) : {message}"
    ),
    "hint": "{unit} : vide de {size} cm vers {towards} : utiliser {measure}",
    "findings": "Avertissements du contrôleur",
    "findings.none": "Aucun.",
    "distribution": "Plan de répartition des charges (d'après VDI 2700 feuille 4)",
    "distribution.legend": (
        "Masse de chargement admissible selon la position du centre de gravité du chargement, "
        "d'après les données du véhicule et le jeu de règles. Zone grisée : zone admissible, "
        "tracée en paliers qui ne dépassent jamais la limite calculée. Points numérotés : centre "
        "de gravité du chargement, complet et après chaque arrêt, avec les masses déclarées les "
        "plus hautes ; la vérification utilise les plages de masse complètes. Triangles : "
        "essieux, pivot d'attelage ou anneau d'attelage. Les messages d'exemple traitent le "
        "chargement comme une seule masse à cet endroit."
    ),
    "distribution.none": "Le plan de répartition des charges ne peut pas être tracé : {reason}",
    "distribution.no_rules": "le plan a été vérifié sans son jeu de règles",
    "distribution.nothing": "aucune masse de chargement admissible",
    "distribution.x": "Distance du centre de gravité à la paroi avant (cm)",
    "distribution.y": "Masse de chargement (kg)",
    "distribution.min": (
        "Ligne inférieure en tirets : le véhicule a besoin d'au moins cette masse à cet endroit "
        "(charge minimale d'essieu), par exemple {detail}"
    ),
    "distribution.data": "Données utilisées pour le plan",
    "distribution.weights": (
        "Charge utile {payload} kg, PTAC {gross} kg, tare {tare} kg ({source}). Masses "
        "d'exploitation prises au cas le plus défavorable. Jeux de règles : {rules}."
    ),
    "caveat.liftable": (
        "Un essieu relevable est calculé abaissé ; essieu relevé, la répartition diffère et "
        "n'est pas montrée."
    ),
    "caveat.towing": (
        "Le véhicule tracteur et ses limites d'attelage ne sont pas inclus : les vérifier à part."
    ),
    "caveat.coupling": (
        "Le diagramme exige à chaque masse la charge d'attelage minimale plafonnée, plus "
        "strict que la vérification (le plus petit de 4 % de la masse et du plafond) : un "
        "chargement admis par la vérification peut se trouver hors de la zone tracée."
    ),
    "caveat.carrier": (
        "Le véhicule porteur de ce conteneur ou de cette caisse mobile n'est pas inclus."
    ),
    "caveat.tare": "La tare est estimée : tout le plan repose sur une estimation.",
    "col.bearing": "Appui",
    "col.x": "Position (cm)",
    "col.tare_load": "À vide (kg)",
    "col.max_load": "Admissible (kg)",
    "col.min_load": "Charge minimale",
    "col.state": "Chargement",
    "col.mass": "Masse",
    "col.cog": "Centre de gravité",
    "col.admissible": "Admissible à cet endroit",
    "col.check": "Résultat",
    "state.full": "chargement complet",
    "state.after": "après l'arrêt {stop}",
    "state.estimated": "(contient des masses estimées)",
    "state.inside": "dans la zone admissible",
    "state.outside": "HORS de la zone admissible",
    "limits": "Ce qui limite la masse de chargement",
    "col.span": "Centre de gravité à",
    "col.limit": "Limite",
    "col.example": "Exemple juste au-dessus de la limite (validateur)",
    "limit.payload": "charge utile ou PTAC / PTRA",
    "limit.axle_overload": "charge admissible sur l'essieu, le pivot d'attelage ou la sellette",
    "limit.axle_underload": "charge minimale d'essieu (directeur ou moteur, attelage, décollement)",
    "limit.load_curve": "courbe de charge du constructeur",
    "limit.none": "aucune limite atteinte",
    "page": "Page",
    "towards.headboard": "la paroi avant",
    "towards.rear wall": "la paroi arrière",
    "towards.left wall": "la paroi gauche",
    "towards.right wall": "la paroi droite",
    "towards.unit": "l'unité {unit}",
    "towards.bulkhead": "la cloison {label} (ne pas s'y appuyer)",
    "measure.dunnage_bag_or_wedges": "un coussin de calage ou des cales en bois",
    "measure.bracing_or_fill": "un étayage en bois, des palettes vides ou du matériau de calage",
    "measure.reposition_or_fill": "un repositionnement, ou du calage et un étayage",
    "measure.locking_bar": "une barre de blocage dans les rails",
    "measure.lash_directly": "un arrimage direct (aucune paroi pour s'appuyer)",
    "measure.timber_bracing": "une poutre en bois en travers de la caisse",
    "measure.chocks": "des cales",
    "reason.no_space": "plus de place",
    "reason.does_not_fit_vehicle": "plus grand que l'espace de chargement",
    "reason.does_not_fit_door": "ne passe pas par les portes",
    "reason.no_allowed_rotation": "aucune orientation admise ne convient",
    "reason.payload": "charge utile dépassée",
    "reason.axle_load": "charge à l'essieu dépassée",
    "reason.packaging_strength": "emballage trop faible pour la charge",
    "reason.stacking": "règles de gerbage",
    "reason.support": "appui insuffisant",
    "reason.tipping": "risque de basculement",
    "reason.delivery_order": "bloquerait une autre livraison",
    "reason.incompatible_goods": "marchandises incompatibles",
    "reason.temperature": "zone de température",
    "reason.zone": "zone de chargement",
    "reason.floor_load": "charge au sol dépassée",
    "reason.missing_data": "données manquantes",
    "reason.lower_priority": "priorité inférieure",
    "reason.no_way_in": "aucun accès libre par une ouverture",
}

#: Every text by language and key.
TEXTS: Final = {Language.EN: _EN, Language.DE: _DE, Language.FR: _FR}
