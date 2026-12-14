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
    "securing.straps": (
        "The number of lashing straps is not computed yet: dimension the lashing according "
        "to EN 12195-1."
    ),
    "hint": "{unit}: void of {size} cm towards the {towards}: use {measure}",
    "findings": "Validator warnings",
    "findings.none": "None.",
    "page": "Page",
    "towards.headboard": "front wall",
    "towards.rear wall": "rear wall",
    "towards.left wall": "left wall",
    "towards.right wall": "right wall",
    "towards.unit": "unit {unit}",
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
    "reason.missing_data": "data missing",
    "reason.lower_priority": "lower priority",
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
    "securing.straps": (
        "Die Anzahl der Zurrgurte wird noch nicht berechnet: die Zurrung nach EN 12195-1 bemessen."
    ),
    "hint": "{unit}: Lücke von {size} cm zur {towards}: {measure} verwenden",
    "findings": "Warnungen des Prüfers",
    "findings.none": "Keine.",
    "page": "Seite",
    "towards.headboard": "Stirnwand",
    "towards.rear wall": "Rückwand",
    "towards.left wall": "linken Wand",
    "towards.right wall": "rechten Wand",
    "towards.unit": "Einheit {unit}",
    "measure.dunnage_bag_or_wedges": "ein Staupolster oder Holzkeile",
    "measure.bracing_or_fill": "Holzversteifung, Leerpaletten oder Füllmaterial",
    "measure.reposition_or_fill": "Umsetzen der Einheiten oder Füllmaterial und Versteifung",
    "measure.locking_bar": "eine Sperrstange in den Schienen",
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
    "reason.missing_data": "Daten fehlen",
    "reason.lower_priority": "niedrigere Priorität",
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
    "securing.straps": (
        "Le nombre de sangles n'est pas encore calculé : dimensionner l'arrimage selon la "
        "norme EN 12195-1."
    ),
    "hint": "{unit} : vide de {size} cm vers {towards} : utiliser {measure}",
    "findings": "Avertissements du contrôleur",
    "findings.none": "Aucun.",
    "page": "Page",
    "towards.headboard": "la paroi avant",
    "towards.rear wall": "la paroi arrière",
    "towards.left wall": "la paroi gauche",
    "towards.right wall": "la paroi droite",
    "towards.unit": "l'unité {unit}",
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
    "reason.missing_data": "données manquantes",
    "reason.lower_priority": "priorité inférieure",
}

#: Every text by language and key.
TEXTS: Final = {Language.EN: _EN, Language.DE: _DE, Language.FR: _FR}
