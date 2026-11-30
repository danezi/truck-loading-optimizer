# Cahier des charges – Système intelligent d'optimisation du chargement de camions

Nov 27, 2026 · @Yo · Version 1.0

## Synthèse

Le système calcule en quelques secondes un plan de chargement sûr et optimal pour tout véhicule de la flotte, puis guide le cariste colis par colis dans une simulation 3D. Il capte le savoir-faire des chargeurs expérimentés et le rend disponible à chaque nouvel employé.

**Problème.** Aujourd'hui, la qualité d'un chargement dépend de l'expérience individuelle. Un chargement mal conçu coûte de trois façons : espace perdu (camions supplémentaires), marchandises endommagées (cartons écrasés, verre brisé, fuites) et risques juridiques (surcharge d'essieu, arrimage insuffisant, mélange interdit de marchandises dangereuses).

**Solution.** Une plateforme web et mobile composée de six briques :

1. **Référentiel flotte** : camions, remorques et conteneurs enregistrés avec dimensions, charge utile, essieux et équipements.
2. **Référentiel marchandises** : tout type de charge (cartons, palettes, rouleaux, fûts, marchandises longues, machines, vrac conditionné) avec poids, dimensions, contenu et règles de manutention.
3. **Saisie intelligente** : import ERP/WMS, assistant conversationnel, mesure des dimensions par photo ou caméra de profondeur.
4. **Moteur d'optimisation** : maximise le nombre de colis ou le volume chargé tout en respectant les contraintes physiques, réglementaires et de livraison.
5. **Simulation 3D pas à pas** : instructions de chargement claires, centre de gravité et charges par essieu en temps réel.
6. **Documents et apprentissage** : plan de chargement, plan de répartition des charges, consignes d'arrimage, retour terrain qui améliore le système.

**Deux publics, un seul moteur.** Le même produit sert les grands comptes logistiques, les petites entreprises de livraison et les particuliers. Un particulier qui déménage peut, par exemple, vérifier avant de réserver quel utilitaire de location (autopartage comme cambio, loueur classique) suffira pour toutes ses affaires.

**Bénéfices visés** (à valider en phase pilote) : un meilleur taux de remplissage, moins de casse, zéro surcharge d'essieu détectée au contrôle et un temps de formation des nouveaux caristes réduit.

**Approche.** Livraison en quatre lots, du prototype déjà réalisé jusqu'à un produit industrialisé et intégré au SI des grands comptes logistiques.

## 1. Contexte, enjeux et objectifs

Le chargement de camions est un problème d'optimisation combinatoire très difficile (« bin packing » ou « container loading problem » 3D), résolu aujourd'hui surtout à l'expérience. Le projet vise à transformer ce savoir implicite en un outil fiable, explicable et utilisable par tous.

### 1.1 Constats terrain

- Le savoir-faire des chargeurs expérimentés n'est pas documenté : il part avec eux (départ, maladie, intérim, pics d'activité).
- Les données articles sont souvent incomplètes : dimensions ou poids manquants, contenu non qualifié, résistance des emballages inconnue.
- Les outils de planification existants exigent des données propres et restent peu adaptés à la rampe de chargement (tablette, gants, bruit, rapidité).
- Les erreurs coûtent cher : camion supplémentaire, litiges pour casse, amendes pour surcharge, immobilisation du véhicule lors d'un contrôle d'arrimage.

### 1.2 Objectifs mesurables

| N° | Objectif | Indicateur | Cible pilote (à confirmer avec le client) |
| --- | --- | --- | --- |
| O1 | Charger plus par trajet | Taux de remplissage volumique et massique | +5 à +10 points vs référence client |
| O2 | Réduire la casse | Litiges pour dommages par 1 000 colis | −30 % |
| O3 | Charger en conformité | Plans avec surcharge d'essieu ou de charge utile | 0 % |
| O4 | Former plus vite | Temps pour qu'un nouveau cariste charge seul | −50 % |
| O5 | Planifier plus vite | Temps de calcul d'un plan semi-remorque | < 10 s (cas standard) |
| O6 | Fiabiliser les données | Articles avec dimensions et poids complets | > 98 % |

Les cibles chiffrées sont des hypothèses de travail : elles seront fixées avec chaque client après une mesure de la situation de départ (4 à 6 semaines de données).

## 2. Périmètre, parties prenantes et utilisateurs

Le système couvre la préparation du chargement, depuis la commande jusqu'au départ du camion. L'optimisation des tournées (routing) et la gestion du transport (TMS) restent hors périmètre, mais le système s'interface avec eux.

### 2.1 Dans le périmètre

- Camions porteurs, semi-remorques (standard, méga, frigorifiques), trains routiers, fourgons, conteneurs maritimes ISO, caisses mobiles.
- Chargement multi-arrêts (ordre de livraison), multi-véhicules (répartition d'une commande sur plusieurs camions).
- Toutes les unités de charge : colis, palettes, marchandises non palettisées, cylindres, objets longs, machines.
- Génération des documents de chargement et des consignes d'arrimage.

### 2.2 Hors périmètre (version 1)

- Vrac liquide ou pulvérulent en citerne, transport exceptionnel (hors gabarit), fret aérien (ULD).
- Calcul certifié d'arrimage engageant la responsabilité de l'éditeur : le système assiste, l'humain valide.
- Pilotage de robots de chargement (possible en extension).

### 2.3 Profils d'utilisateurs

| Profil | Besoin principal | Contexte d'usage |
| --- | --- | --- |
| Cariste / chargeur | Savoir quel colis poser, où et comment | Tablette ou smartphone durci à la rampe, gants, bruit |
| Chef de quai | Valider les plans, gérer les exceptions | Poste fixe et tablette |
| Planificateur transport | Choisir le véhicule, répartir les commandes | Poste de travail, intégré au TMS |
| Responsable sécurité / QHSE | Conformité arrimage, essieux, ADR | Rapports, audits |
| Gestionnaire de données articles | Compléter dimensions, poids, règles | Back-office, photos |
| Administrateur client | Flotte, sites, droits, intégrations | Back-office |
| Chauffeur | Consulter le plan et les consignes, signer | Smartphone |

### 2.4 Parties prenantes

Direction logistique (sponsor), exploitation des entrepôts, DSI (intégration, sécurité), QHSE, conseiller sécurité ADR, partenaires sociaux (introduction d'un outil d'assistance au travail), assureur marchandises.

### 2.5 Segments de clients

Le produit est conçu en un seul moteur avec trois niveaux d'interface, du plus complet au plus simple.

| Segment | Exemple | Besoin principal | Formule envisagée |
| --- | --- | --- | --- |
| Grands comptes logistiques | Prestataires logistiques, distributeurs, industriels | Remplissage, conformité, intégration SI, multi-sites | Licence annuelle par site, intégration, support |
| Transporteurs et livreurs avec petits camions | PME de livraison, artisans, dernier kilomètre | Charger vite et sans casse, ordre des arrêts | Abonnement mensuel par véhicule ou utilisateur |
| Particuliers et très petites entreprises | Déménagement, achat de meubles, salon professionnel | Savoir quel véhicule louer et comment tout faire rentrer | Gratuit ou paiement à l'usage |
| Partenaires loueurs et autopartage | cambio, loueurs d'utilitaires | Aider le client à choisir la bonne catégorie, moins de réservations inadaptées | Intégration en marque blanche dans le parcours de réservation |

Pour les particuliers, l'interface masque les notions techniques (essieux, ADR, BCT) mais le moteur continue d'appliquer les mêmes règles de stabilité et de protection.

## 3. Exigences fonctionnelles

Chaque exigence porte un identifiant et une priorité MoSCoW : **M** = indispensable, **S** = important, **C** = souhaitable.

### 3.1 Référentiel flotte (FL)

| ID | Exigence | Prio |
| --- | --- | --- |
| FL-01 | Créer, modifier, archiver un véhicule : marque, modèle, immatriculation, type de carrosserie (bâché, fourgon, frigorifique, plateau, conteneur) | M |
| FL-02 | Dimensions intérieures utiles (L × l × h), dimensions et position des portes et ouvertures latérales | M |
| FL-03 | Poids : PTAC, tare, charge utile, charges admissibles par essieu ou groupe d'essieux, charge minimale sur essieu directeur et moteur | M |
| FL-04 | Géométrie : position des essieux et de la sellette ou du pivot, porte-à-faux | M |
| FL-05 | Plancher : charge admissible (kg/m², charge ponctuelle chariot), matériau, coefficient de frottement | S |
| FL-06 | Équipements : points d'arrimage (nombre, position, capacité), rails, barres, double plancher, hayon, certification de carrosserie (EN 12642 L/XL) | S |
| FL-07 | Zones interdites ou réduites : passages de roues, groupe froid, cloisons mobiles, multi-température | M |
| FL-08 | Bibliothèque de modèles standard (semi standard, méga, porteur 7,5 t, fourgon 3,5 t, conteneurs 20'/40'/40' HC), copiable et ajustable | M |
| FL-09 | Disponibilité du véhicule (site, date) et lien avec le TMS | C |

### 3.2 Référentiel marchandises (MA)

| ID | Exigence | Prio |
| --- | --- | --- |
| MA-01 | Fiche article : référence, désignation, type d'unité de charge, dimensions, poids brut, photo(s) | M |
| MA-02 | Contenu : catégorie (verre, électronique, alimentaire, liquide, chimique…), fragilité, sensibilité à l'humidité et à la température | M |
| MA-03 | Emballage : type (carton simple ou double cannelure, caisse bois, fût, film), résistance à la compression (BCT ou ECT), charge maximale supportable | M |
| MA-04 | Orientation : rotations autorisées, « haut » imposé, couché interdit | M |
| MA-05 | Gerbage : gerbable oui/non, nombre max de niveaux, poids max au-dessus, « rien dessus » | M |
| MA-06 | Centre de gravité excentré (machines, mobilier) et points de manutention | S |
| MA-07 | Marchandises dangereuses : n° ONU, classe ADR, groupe d'emballage, quantités | M |
| MA-08 | Valeur déclarée, exigences client (sens de chargement, accessibilité) | C |
| MA-09 | Historique : dommages constatés, corrections de dimensions | S |

### 3.3 Saisie et préparation de la commande (SA)

| ID | Exigence | Prio |
| --- | --- | --- |
| SA-01 | Import automatique des commandes depuis ERP, WMS ou TMS (API, EDI, fichier) | M |
| SA-02 | Saisie manuelle et import CSV/Excel avec contrôle de cohérence | M |
| SA-03 | Assistant conversationnel (texte et voix) pour ajouter, modifier, prioriser des colis et choisir le véhicule | S |
| SA-04 | Mesure des dimensions par photo (smartphone) ou par station de mesure (caméra de profondeur, dimensionneur) | S |
| SA-05 | Signalement des données manquantes ou suspectes avant calcul (ex. carton de 2 m³ pesant 0,5 kg) | M |
| SA-06 | Priorités : colis obligatoires, souhaités, facultatifs | M |
| SA-07 | Contraintes de position souhaitées : au sol, en haut, près des portes, côté gauche ou droit | S |

### 3.4 Calcul du plan (CA)

| ID | Exigence | Prio |
| --- | --- | --- |
| CA-01 | Calcul automatique du plan pour un véhicule choisi | M |
| CA-02 | Recommandation du véhicule le plus adapté parmi la flotte disponible | S |
| CA-03 | Répartition sur plusieurs véhicules en minimisant leur nombre | S |
| CA-04 | Objectif paramétrable : nombre de colis, volume, poids, valeur, priorité | M |
| CA-05 | Plusieurs variantes comparées (ex. remplissage max vs chargement le plus rapide) | C |
| CA-06 | Explication de chaque colis non chargé (raison précise) | M |
| CA-07 | Recalcul instantané après modification (colis ajouté, manquant, cassé) | M |
| CA-08 | Mode « chargement en cours » : recalculer le reste quand la réalité s'écarte du plan | S |

### 3.5 Simulation et guidage (SI)

| ID | Exigence | Prio |
| --- | --- | --- |
| SI-01 | Vue 3D interactive (rotation, zoom, coupe, vue depuis la porte) | M |
| SI-02 | Lecture pas à pas : lecture, pause, avance, retour, vitesse | M |
| SI-03 | Consigne textuelle et visuelle par colis : position, orientation, appui, arrimage | M |
| SI-04 | Couleurs par arrêt, par type ou par fragilité | M |
| SI-05 | Centre de gravité et charges par essieu mis à jour à chaque pas | M |
| SI-06 | Modification manuelle (déplacer, pivoter, exclure un colis) avec contrôle immédiat des règles | S |
| SI-07 | Validation par scan : le cariste scanne le colis, le système affiche sa place | S |
| SI-08 | Simulation du déchargement arrêt par arrêt | C |

### 3.6 Documents et traçabilité (DO)

| ID | Exigence | Prio |
| --- | --- | --- |
| DO-01 | Plan de chargement PDF (vues, liste ordonnée, consignes) | M |
| DO-02 | Plan de répartition des charges (selon VDI 2700 feuille 4) | M |
| DO-03 | Consignes d'arrimage : moyens recommandés, nombre de sangles indicatif, zones de calage | S |
| DO-04 | Photos de fin de chargement, signature chauffeur et chef de quai | S |
| DO-05 | Export vers TMS/ERP, archivage, piste d'audit des modifications | M |
| DO-06 | Tableau de bord : remplissage, casse, temps de chargement, écarts plan/réel | S |

### 3.7 Liste de chargement (LI)

L'utilisateur doit pouvoir décrire tout ce qu'il veut charger, de la façon qui lui convient, avant tout calcul.

| ID | Exigence | Prio |
| --- | --- | --- |
| LI-01 | Saisie d'une liste libre : un objet par ligne avec quantité, dimensions, poids, contenu et remarques | M |
| LI-02 | Catalogue d'objets courants avec dimensions et poids typiques modifiables (carton de déménagement, lave-linge, réfrigérateur, canapé, matelas, vélo, palette…) | M |
| LI-03 | Saisie par la voix, par l'assistant, par photo ou par import de fichier, toutes aboutissant à la même liste | S |
| LI-04 | Regroupement par pièce, client ou arrêt ; marquage des objets indispensables et des objets facultatifs | S |
| LI-05 | Objets démontables : saisie de la forme montée et de la forme démontée (ex. lit, armoire) ; le système indique quand le démontage est nécessaire | S |
| LI-06 | La liste reste modifiable à tout moment ; chaque modification relance le calcul | M |

### 3.8 Contrôle final et espaces libres (CF)

Une fois le plan terminé, l'utilisateur doit pouvoir tout contrôler en détail et voir exactement où il reste de la place, pour gérer les petits objets de dernière minute dans la vraie vie.

| ID | Exigence | Prio |
| --- | --- | --- |
| CF-01 | Vue de synthèse du chargement terminé : liste complète avec position, orientation, rang de pose, poids et appuis de chaque objet | M |
| CF-02 | Sélection d'un objet dans la vue 3D ou dans la liste : fiche détaillée (dimensions, poids, charge reçue / admissible, voisins) | M |
| CF-03 | Filtres et vues : par arrêt, par type, objets fragiles seuls, vue en coupe par tranche de longueur, vue de dessus, vue depuis la porte | M |
| CF-04 | Calcul et affichage des espaces libres : chaque vide est matérialisé en 3D avec ses dimensions utiles (L × l × h) et la charge qu'il peut recevoir | M |
| CF-05 | Classement des espaces libres par taille et par accessibilité depuis la porte | S |
| CF-06 | Indicateurs finaux : volume restant, poids restant, vides non exploitables (trop petits ou inaccessibles) | M |
| CF-07 | Mode « contrôle terrain » : l'utilisateur coche ou scanne chaque objet réellement chargé ; les écarts sont signalés | S |
| CF-08 | Photo de fin de chargement rattachée au plan (preuve, litiges) | S |

### 3.9 Remplissage des espaces restants (RP)

Le système doit aider à profiter de la place qui reste, sans casser les règles déjà respectées.

| ID | Exigence | Prio |
| --- | --- | --- |
| RP-01 | Ajout rapide d'un objet supplémentaire après le calcul : le système propose les emplacements possibles, classés, sans déplacer ce qui est déjà chargé | M |
| RP-02 | Question inverse : « qu'est-ce qui rentre encore ? » → liste des objets en attente ou du catalogue qui tiennent dans les vides | S |
| RP-03 | Si un objet ne tient nulle part, proposition minimale : déplacer peu d'objets, démonter, ou passer au véhicule supérieur | S |
| RP-04 | Les vides servent aussi à la sécurité : le système propose de les combler avec des objets souples ou du matériel de calage quand ils compromettent la stabilité | M |

### 3.10 Mode « Est-ce que ça rentre ? » pour la location (LO)

Un particulier ou une petite entreprise doit savoir, avant de réserver, quel véhicule de location suffit pour ses affaires. cambio, par exemple, propose des véhicules de la petite voiture jusqu'à l'utilitaire ([source](https://www.berlin.de/tourismus/infos/sharing/carsharing/6286438-5695777-cambio.html)), regroupés en classes de prix ([source](https://www.mivodo.com/carsharing/anbieter/cambio/)).

| ID | Exigence | Prio |
| --- | --- | --- |
| LO-01 | Catalogue des catégories de véhicules des loueurs partenaires : volume utile, dimensions intérieures, ouverture des portes, charge utile, permis requis | M |
| LO-02 | Calcul du plus petit véhicule dans lequel tout rentre, avec taux de remplissage, et de l'alternative « un véhicule plus petit en deux trajets » | M |
| LO-03 | Comparaison côte à côte de 2 ou 3 catégories : ce qui rentre, ce qui reste, place libre | S |
| LO-04 | Contrôle du passage par les portes (objets longs ou hauts, inclinaison nécessaire) et de la hauteur sous plafond | M |
| LO-05 | Contrôle du permis : alerte si la charge rend nécessaire un véhicule que le permis B ne permet pas de conduire | M |
| LO-06 | Instructions simples pas à pas pour charger soi-même, sans jargon, avec conseils de calage et de sanglage | M |
| LO-07 | Partage du plan par lien (amis qui aident au déménagement) | C |
| LO-08 | Lien direct vers la réservation chez le loueur partenaire, sans que le système gère le paiement de la location | C |
| LO-09 | Les données des véhicules viennent des loueurs (accord de partenariat ou relevé vérifié), jamais d'estimations non signalées | M |

## 4. Marchandises et protection contre les dommages

Le système doit charger tout type de marchandise, pas seulement des cartons, et garantir que ni l'emballage ni le contenu ne soient endommagés. Chaque unité de charge est décrite par un modèle géométrique, un modèle de résistance et des règles liées à son contenu.

### 4.1 Typologie des unités de charge

| Type | Modèle géométrique | Règles spécifiques à gérer |
| --- | --- | --- |
| Carton, colis | Parallélépipède | Résistance à la compression, orientation, gerbage, humidité |
| Palette (EPAL 1200 × 800, industrielle 1200 × 1000, demi-palette) | Parallélépipède avec embase | Prise par chariot (sens des fourches), gerbabilité palette sur palette, débord de la charge |
| Caisse bois, caisse-palette, conteneur plastique | Parallélépipède rigide | Forte résistance, poids propre important |
| Cylindre : rouleau, bobine, fût | Cylindre debout ou couché | Calage obligatoire si couché, sens de roulement transversal ou longitudinal, gerbage en nid |
| Objets longs : tubes, profilés, bois, panneaux | Parallélépipède allongé | Appuis multiples, porte-à-faux maximal, chargement latéral |
| Sacs, big bags | Boîte déformable | Hauteur de gerbage limitée, appui sur toute la surface |
| GRV / IBC 1 000 L | Parallélépipède | Liquide (effet de carène), au sol, ADR possible |
| Machines, équipements | Boîte englobante + centre de gravité excentré | Points d'arrimage propres, rien dessus, CdG déclaré |
| Rolls, cages roulantes | Boîte sur roues | Freins, blocage par barres, non gerbable |
| Mobilier, objets irréguliers | Boîte englobante ou forme composée | Zones fragiles (coins, vitres), protection, emboitement possible |

Le système doit accepter de nouveaux types définis par l'administrateur (forme, règles par défaut), sans développement.

### 4.2 Résistance des emballages en carton

Un carton écrasé est la première cause de casse en gerbage. Le système calcule pour chaque carton la charge maximale qu'il peut supporter, puis vérifie que la charge cumulée au-dessus ne la dépasse jamais.

**Estimation de la résistance (BCT).** Si le fournisseur ne donne pas la valeur mesurée, le système l'estime avec la formule simplifiée de McKee à partir de la résistance au chant du carton ondulé (ECT), de son épaisseur et du périmètre de la boîte ([source](https://research.gatech.edu/sites/default/files/2021-06/effects-of-moisture-content-on-box-compression-strength.pdf)) :

```latex
BCT = 5{,}87 \times ECT \times \sqrt{Z \times t}
```

Où Z est le périmètre de l'embase et t l'épaisseur du carton (unités d'origine : lb, lb/in, in ; conversion en N et mm dans le système).

**Charge admissible en transport.** La valeur de laboratoire est réduite par des facteurs : humidité, durée de stockage, débord sur la palette, gerbage croisé, comme le font les logiciels de palettisation du marché ([source](https://www.scribd.com/document/448642012/TOPS-pack-pdf)). L'humidité pèse lourd : un carton perd la moitié ou plus de sa résistance quand l'humidité relative passe de 50 % à 90 % ([source](https://repository.up.ac.za/server/api/core/bitstreams/6f377e8a-42a7-4ffe-991b-0671f2d64b90/content)).

```latex
F_{adm} = \frac{BCT \times k_{humidité} \times k_{durée} \times k_{débord} \times k_{gerbage}}{S}
```

Exigences associées :

- **EM-01 (M)** : ordre de priorité des données → BCT mesuré > BCT estimé (ECT connu) > valeur par défaut prudente selon la classe de carton (simple, double, triple cannelure).
- **EM-02 (M)** : le coefficient de sécurité S et les facteurs k sont paramétrables par client, par saison (humidité) et par type de transport (frigorifique = humide).
- **EM-03 (M)** : calcul de la charge transmise par chaque colis à ceux qui le portent, répartie au prorata des surfaces d'appui et propagée jusqu'au plancher.
- **EM-04 (S)** : pénalité si un carton repose à cheval sur deux colis ou déborde (perte de résistance des arêtes).
- **EM-05 (S)** : l'accélération verticale en roulage (chocs, nids-de-poule) est prise en compte par un facteur dynamique paramétrable.

### 4.3 Contenu et règles de protection

Le contenu détermine des règles par défaut, modifiables article par article.

| Catégorie de contenu | Règles par défaut |
| --- | --- |
| Verre, céramique, miroirs | « Haut » imposé, rien dessus ou charge très limitée, jamais en première rangée contre la porte, calage latéral |
| Liquides (boissons, huiles, produits d'entretien) | Debout, plutôt en bas, jamais au-dessus de produits sensibles (risque de fuite) |
| Électronique, équipements de valeur | Sensible aux chocs et à l'humidité, jamais sous des liquides, zone centrale (moins de vibrations) |
| Alimentaire | Séparation des produits chimiques, odorants et sales, respect de la température, propreté |
| Pharmaceutique | Température contrôlée, traçabilité du lot |
| Produits chimiques et marchandises dangereuses | Règles ADR (§ 5.4), accessibilité en cas d'incident |
| Charges lourdes, métal | Au sol, au centre et sur l'axe longitudinal, forte densité = faible gerbage par-dessus |
| Textiles, articles légers et volumineux | En haut, comblement des vides |
| Mobilier | Protection des angles et surfaces, « haut » souvent imposé |

- **CO-01 (M)** : matrice de compatibilité entre catégories (interdit, autorisé avec distance ou séparation, autorisé).
- **CO-02 (M)** : règle « jamais au-dessus de » et « jamais à côté de » entre catégories.
- **CO-03 (S)** : prise en compte du retour d'expérience : un article souvent endommagé reçoit des règles plus strictes (sur validation humaine).

### 4.4 Température et chaîne du froid

L'accord ATP définit des classes d'engins isothermes et frigorifiques, par exemple FRA ou FRC ([source](https://docshipper.com/glossary/atp-agreement-perishable-definition-logistique/)).

- **TE-01 (M)** : chaque article porte une plage de température ; le système refuse un véhicule dont la classe ou la température ne convient pas.
- **TE-02 (S)** : compartiments multi-température avec cloisons mobiles.
- **TE-03 (S)** : respect de la circulation d'air dans les frigorifiques : espace libre sous le plafond, devant le groupe et le long des parois, sans bloquer le retour d'air ([source](https://www.gcca.org/sites/default/files/GCCA%20Refrigerated%20Transportation%20Best%20Practices%20Guide%20_%20v3.0.pdf)).

### 4.5 Données manquantes

- **DM-01 (M)** : sans dimensions, l'article ne peut pas être placé ; le système propose la mesure par photo ou une saisie.
- **DM-02 (M)** : sans poids, une valeur estimée (densité type de la catégorie × volume) est utilisée, marquée « estimée » et signalée sur le plan.
- **DM-03 (M)** : sans information de fragilité, l'hypothèse prudente s'applique (gerbage limité), jamais l'hypothèse optimiste.

## 5. Contraintes physiques et réglementaires

Un plan n'est valide que s'il respecte les poids légaux, la répartition sur les essieux, la stabilité de chaque colis et les exigences d'arrimage. Les règles diffèrent selon les pays : elles sont stockées en jeux de règles versionnés, et le système applique la plus stricte des pays traversés.

### 5.1 Poids et dimensions légaux

- En trafic international, la directive 96/53/CE limite les ensembles de 5 ou 6 essieux à 40 tonnes ([source](https://questions.assemblee-nationale.fr/dyn/13/questions/QANR5L13QE112866.pdf)).
- 44 tonnes ne sont admises en international que pour les ensembles de 5 essieux et plus, avec un tracteur à 3 essieux, en transport intermodal de conteneurs ou caisses mobiles ([source](https://questions.assemblee-nationale.fr/q16/16-1666QE.htm)).
- Certains pays autorisent davantage sur leur territoire. Exemple : en France, entre 40 et 44 tonnes, l'essieu moteur est limité à 12 tonnes et un tridem à 27 tonnes ([source](https://www.normandie.developpement-durable.gouv.fr/IMG/pdf/Plaquette_ministere.pdf)).
- La directive est en cours de révision au niveau européen ([source](https://data.consilium.europa.eu/doc/document/ST-15611-2025-INIT/fr/pdf)) : les règles doivent pouvoir être mises à jour sans redéploiement.

| ID | Exigence | Prio |
| --- | --- | --- |
| RG-01 | Contrôle du poids total, de la charge utile et des charges par essieu selon le pays et le type d'opération | M |
| RG-02 | Jeux de règles par pays, versionnés et datés, maintenus par l'éditeur | M |
| RG-03 | Calcul avec tare réelle du véhicule et du tracteur, carburant et équipements | S |

### 5.2 Répartition des charges sur les essieux

La VDI 2700 feuille 4 décrit l'établissement des plans de répartition des charges ; sa version de janvier 2026 remplace celle de 2012 ([source](https://www.dinmedia.de/en/technical-rule/vdi-2700-blatt-4/395633030)). Elle vise à éviter le dépassement des charges admissibles et le manque de charge sur l'essieu directeur ou moteur ([source](https://www.verkehrsrundschau.de/nachrichten/recht-geld/vdi-aktualisiert-regeln-zur-ladungssicherung-im-lkw-3800826)).

Pour un véhicule à deux points d'appui (sellette et groupe d'essieux, ou essieu avant et arrière), la charge sur l'appui arrière se calcule à partir de la position du centre de gravité :

```latex
F_{arrière} = m \cdot g \cdot \frac{x_{G} - x_{A}}{x_{B} - x_{A}} \qquad F_{avant} = m \cdot g - F_{arrière}
```

- **RE-01 (M)** : calcul des charges par essieu pour le plan complet et après chaque arrêt de livraison (un déchargement partiel peut créer une surcharge ou délester l'essieu directeur).
- **RE-02 (M)** : position du centre de gravité en longueur, largeur et hauteur ; alerte en cas de décalage latéral ou de CdG haut (risque de renversement).
- **RE-03 (M)** : charges concentrées : une machine lourde de petite surface est contrôlée contre la courbe de charge admissible du véhicule (diagramme du constructeur).
- **RE-04 (S)** : véhicules à plus de deux appuis (porteur avec remorque, essieux relevables) : modèle statique généralisé.

### 5.3 Arrimage et sécurité du chargement

En Allemagne, la pratique de calcul retient 0,8 g vers l'avant et 0,5 g vers l'arrière et sur les côtés ; d'autres pays européens retiennent 1,0 g vers l'avant ([source](https://tis-gdv.de/?p=39087)). La norme EN 12195-1 encadre le calcul des forces de blocage et d'arrimage ([source](https://knowledge.bsigroup.com/products/load-restraining-on-road-vehicles-safety-calculation-of-securing-forces/standard)). Une carrosserie EN 12642 XL doit résister à 50 % de la charge utile en paroi avant, 40 % sur les côtés et 30 % à l'arrière ([source](https://www.tuev-nord.de/en/company/traffic/manufacturers/whole-vehicles/type-approvals-special-vehicles-commercial-vehicles-motorbikes/safety-of-loads/tests-of-vehicle-bodies)). Les tapis antidérapants courants offrent un coefficient de frottement d'au moins 0,6 ([source](https://spanset.com/uploads/cms-files/fr/ft-grip-g.pdf)).

**Critère de basculement** d'un colis soumis à une accélération de coefficient c (b = largeur dans la direction considérée, h\_G = hauteur du centre de gravité) :

```latex
\frac{b}{2\,h_{G}} \geq c \quad \Rightarrow \quad \text{colis stable sans arrimage contre le basculement}
```

| ID | Exigence | Prio |
| --- | --- | --- |
| AR-01 | Choix du jeu de coefficients d'accélération (VDI, CTU, pays) | M |
| AR-02 | Calcul du blocage par la paroi avant selon la certification de carrosserie (L, XL, valeur en daN) | M |
| AR-03 | Détection des vides : signaler tout vide supérieur à un seuil paramétrable, proposer coussins gonflables, cales ou barres | M |
| AR-04 | Contrôle du basculement colis par colis, vers l'avant et sur les côtés | M |
| AR-05 | Estimation indicative du nombre de sangles (arrimage par friction ou direct) selon EN 12195-1, avec coefficients de frottement paramétrables | S |
| AR-06 | Recommandation de tapis antidérapants, cornières, barres d'arrimage | S |
| AR-07 | Le résultat est une aide à la décision : validation obligatoire par une personne formée | M |

### 5.4 Marchandises dangereuses (ADR)

- Le tableau 7.5.2.1 de l'ADR fixe les interdictions de chargement en commun selon les étiquettes de danger ([source](https://www.techniques-ingenieur.fr/en/resources/article/ti593/transporting-dangerous-goods-what-are-your-obligations-fic1076/v1/our-advice-3)).
- Le § 7.5.4 impose des précautions vis-à-vis des denrées alimentaires pour les classes 6.1, 6.2 et certaines matières de classe 9 : cloison au moins aussi haute que les colis, séparation par d'autres colis, ou distance d'au moins 0,8 m ([source](https://www.hse.gov.uk/CDG/commonproblems/foodstuffs.htm)).

| ID | Exigence | Prio |
| --- | --- | --- |
| AD-01 | Matrice de chargement en commun ADR 7.5.2 intégrée et mise à jour à chaque édition de l'ADR | M |
| AD-02 | Séparation alimentaire selon 7.5.4 (cloison, colis intermédiaires ou 0,8 m) | M |
| AD-03 | Calcul des points ADR (exemption 1.1.3.6) et alerte sur la signalisation orange | S |
| AD-04 | Colis dangereux placés accessibles, « haut » respecté, jamais sous des charges lourdes | M |
| AD-05 | Validation obligatoire par le conseiller sécurité ou une personne habilitée | M |

### 5.5 Stabilité statique et manutention

| ID | Exigence | Prio |
| --- | --- | --- |
| ST-01 | Surface d'appui minimale paramétrable (par défaut 70 à 80 %) et appui des quatre coins pour les charges rigides | M |
| ST-02 | Charge au sol admissible (kg/m²) et charge ponctuelle du chariot élévateur sur le plancher | S |
| ST-03 | Faisabilité de la manutention : ordre de pose réalisable (pas de colis « flottant »), sens d'entrée des fourches, hauteur des portes | M |
| ST-04 | Ergonomie : hauteur maximale de pose manuelle selon le poids (seuils fixés par le client et la médecine du travail) | S |
| ST-05 | Chargement par l'arrière, par le côté (bâché coulissant) ou par le haut selon le véhicule | S |

## 6. Moteur d'optimisation

Le moteur combine une heuristique constructive rapide et une métaheuristique d'amélioration : c'est l'approche qui fonctionne en production, car le problème est fortement NP-difficile ([source](https://arxiv.org/html/2504.04421v3)) et doit intégrer de nombreuses contraintes réelles.

### 6.1 Objectifs

Les objectifs sont hiérarchisés, l'ordre étant paramétrable par client :

1. Respecter toutes les contraintes dures (sécurité, légal, protection des marchandises).
2. Charger tous les colis obligatoires.
3. Maximiser l'objectif choisi : nombre de colis, volume, poids ou valeur.
4. Optimiser les critères secondaires : centre de gravité bas et centré, peu de vides, chargement rapide (colis identiques regroupés), murs réguliers.

### 6.2 Contraintes dures et souples

| Contraintes dures (jamais violées) | Contraintes souples (pénalisées) |
| --- | --- |
| Dimensions du véhicule, non-chevauchement | Regroupement par référence |
| Charge utile, charges par essieu | Centre de gravité idéal |
| Orientation imposée, « rien dessus » | Position souhaitée (porte, haut, bas) |
| Résistance des emballages | Vides résiduels sous le seuil d'alerte |
| Surface d'appui minimale, basculement | Hauteur de pose ergonomique |
| Ordre de livraison (pas de colis bloqué) | Nombre de manipulations |
| Compatibilités ADR et alimentaire, température | Temps de chargement estimé |

### 6.3 Algorithmes

- **Construction** : placement sur « points extrêmes » (Crainic, Perboli, Tadei), une règle indépendante du problème qui accepte des contraintes supplémentaires ([source](https://iris.polito.it/retrieve/handle/11583/1512183/47303/extr-points-crainic-perboli-tadei-final.pdf)). C'est la base du prototype actuel.
- **Amélioration** : recherche à voisinage large adaptatif (ALNS), recherche en faisceau ou algorithme génétique sur l'ordre et l'orientation des colis, avec budget de temps.
- **Construction par murs ou par couches** pour les chargements homogènes (palettes, cartons identiques) : plus rapide à exécuter pour le cariste.
- **Modèle exact** (programmation linéaire en nombres entiers) pour les petites instances et pour mesurer l'écart à l'optimum ; la littérature propose des modèles avec stabilité et résistance à la charge ([source](https://www.scielo.br/j/pope/a/3Fcz83HRMVSZP7f6J6SNZLp/)).
- **Apprentissage par renforcement** en option (phase 4) : les travaux récents savent gérer plusieurs tailles de conteneur et des contraintes de stabilité ([source](https://www.ijcai.org/proceedings/2026/479)), mais beaucoup de modèles ne fonctionnent que pour la taille de conteneur vue à l'entraînement ([source](https://arxiv.org/html/2409.05344v2)).
- **Multi-véhicules** : affectation des commandes aux véhicules (minimiser le nombre ou le coût), puis chargement de chaque véhicule.
- **Réoptimisation en ligne** : si un colis manque, est cassé ou arrive en plus, recalcul du reste en gardant ce qui est déjà chargé.

### 6.4 Exigences de performance et de qualité

| ID | Exigence | Cible |
| --- | --- | --- |
| OP-01 | Temps de calcul, semi-remorque, jusqu'à 300 colis | < 10 s |
| OP-02 | Temps de calcul, jusqu'à 1 000 colis | < 60 s |
| OP-03 | Recalcul après modification mineure | < 3 s |
| OP-04 | Qualité sur jeux de test publics de la littérature et sur 50 cas réels du client | Écart publié, au niveau des outils du marché |
| OP-05 | Reproductibilité : mêmes données et paramètres = même plan | Graine fixée |
| OP-06 | Explicabilité : raison de chaque non-chargement et de chaque choix contraint | 100 % des colis non chargés |
| OP-07 | Validation indépendante : un module de contrôle séparé revérifie chaque plan avant publication | Obligatoire |

## 7. Intelligence artificielle

L'IA sert trois usages : comprendre les colis (vision), dialoguer avec l'utilisateur (assistant) et apprendre des experts. Elle ne décide jamais seule de la sécurité : tout plan est calculé et vérifié par le moteur déterministe.

### 7.1 Vision : dimensions, contenu, état

Une seule photo ne donne pas l'échelle. Il faut donc une référence connue ou une mesure de profondeur. Trois niveaux sont prévus :

| Niveau | Matériel | Principe | Précision visée (à valider en test) |
| --- | --- | --- | --- |
| N1 | Smartphone, marqueur imprimé (ArUco) ou feuille A4 | Homographie depuis la référence, détection automatique des arêtes | ± 2 cm |
| N2 | Smartphone avec capteur LiDAR | Nuage de points, boîte englobante minimale | ± 1 cm |
| N3 | Station fixe avec caméra de profondeur, en ligne avec la balance | Boîte englobante orientée et poids volumétrique, comme démontré avec une Intel RealSense D415 ([source](https://proceedings.spiedigitallibrary.org/profile/metin.kahraman-4005056)) | ± 0,5 cm |

Pour l'image seule, la recherche avance : Parcel3D (KIT/FZI) reconstruit la forme d'un colis, intact ou endommagé, à partir d'une seule image RGB, avec un jeu de données et un code publics ([source](https://a-nau.github.io/parcel3d)).

| ID | Exigence | Prio |
| --- | --- | --- |
| VI-01 | Mesure des trois dimensions avec indice de confiance ; validation humaine si la confiance est faible | M |
| VI-02 | Mode temps réel (caméra) et mode import d'image | M |
| VI-03 | Lecture des pictogrammes de manutention (fragile, haut, ne pas gerber, protéger de l'humidité) et des étiquettes ADR pour proposer les règles | S |
| VI-04 | Lecture des codes-barres et étiquettes (SSCC, référence) pour relier la photo à l'article | S |
| VI-05 | Détection d'un emballage endommagé à la réception, avec photo archivée (preuve en cas de litige) | C |
| VI-06 | Formes non parallélépipédiques (cylindres, objets irréguliers) : estimation de la forme et de la boîte englobante | S |
| VI-07 | Les mesures validées enrichissent le référentiel article (une mesure sert pour tous les envois suivants) | M |

### 7.2 Assistant conversationnel

Un modèle de langage traduit les demandes en actions structurées (ajouter un colis, changer de véhicule, imposer une position). Il ne calcule jamais lui-même le plan, car ces modèles se dégradent sur les grandes instances combinatoires ([source](https://arxiv.org/html/2601.06502)).

| ID | Exigence | Prio |
| --- | --- | --- |
| AS-01 | Compréhension en langage naturel : quantités, dimensions et unités, poids, contenu, arrêt, contraintes (« rien dessus », « à la porte ») | M |
| AS-02 | Appel de fonctions sur un schéma strict ; toute action est validée par le serveur et confirmée à l'utilisateur | M |
| AS-03 | Questions de relance quand une donnée manque | M |
| AS-04 | Explication des résultats : « pourquoi ce colis n'est pas chargé ? », « que faut-il retirer pour ajouter X ? » | S |
| AS-05 | Multilingue (au minimum français, allemand, anglais, polonais, roumain, turc) et commande vocale à la rampe | S |
| AS-06 | Fonctionnement dégradé sans IA : toutes les actions restent possibles par formulaire | M |

### 7.3 Apprentissage du savoir-faire

C'est la réponse directe au problème de départ : capter ce que font les meilleurs chargeurs.

- **AP-01 (M)** : enregistrement des corrections manuelles apportées aux plans (déplacement, rotation, refus) avec leur motif.
- **AP-02 (S)** : ajustement des poids de la fonction de score à partir de ces corrections, validé par un expert avant mise en production.
- **AP-03 (C)** : apprentissage par imitation sur les plans réalisés par les experts, utilisé pour proposer des variantes.
- **AP-04 (S)** : boucle de retour : chaque dommage déclaré est relié au plan et à la position du colis pour détecter les règles manquantes.
- **AP-05 (M)** : toute règle apprise est lisible, versionnée et réversible (pas de boîte noire).

## 8. Intégrations au système d'information

Un grand compte n'adopte l'outil que s'il s'insère dans ses flux existants sans ressaisie. L'intégration se fait par API REST documentée et par connecteurs standard.

| ID | Système | Flux | Prio |
| --- | --- | --- | --- |
| IN-01 | API REST publique (OpenAPI), webhooks | Toutes les fonctions accessibles par API ; notification « plan prêt », « chargement terminé » | M |
| IN-02 | ERP (ex. SAP S/4HANA) | Données articles, commandes, retour du plan | M |
| IN-03 | WMS | Vagues de préparation, ordre de mise à quai aligné sur l'ordre de chargement | M |
| IN-04 | TMS | Véhicules disponibles, tournées et ordre des arrêts, retour du taux de remplissage | M |
| IN-05 | EDI (EDIFACT, ex. avis d'expédition) | Import des envois des clients donneurs d'ordre | S |
| IN-06 | Fichiers CSV / Excel | Import et export pour les clients sans intégration | M |
| IN-07 | Terminaux de scan (codes-barres GS1/SSCC) | Validation colis par colis à la rampe | S |
| IN-08 | Dimensionneurs et balances | Dimensions et poids automatiques à la réception | S |
| IN-09 | Télématique véhicule | Charges d'essieu mesurées (si capteurs), position | C |
| IN-10 | Annuaire d'entreprise (SSO SAML / OpenID Connect) | Authentification et rôles | M |

## 9. Exigences non fonctionnelles

Pour une grande entreprise, la fiabilité, la sécurité et la conformité pèsent autant que les fonctions.

### 9.1 Performance et disponibilité

| ID | Exigence | Cible |
| --- | --- | --- |
| NF-01 | Disponibilité du service (heures d'exploitation) | ≥ 99,9 % |
| NF-02 | Temps de réponse des écrans | < 1 s pour 95 % des requêtes |
| NF-03 | Fluidité de la vue 3D sur tablette standard, 500 colis | ≥ 30 images/s |
| NF-04 | Mode hors ligne à la rampe : consultation du plan et validation par scan, synchronisation au retour du réseau | Obligatoire |
| NF-05 | Montée en charge : centaines de sites, milliers de plans par jour | Architecture horizontale |
| NF-06 | Sauvegardes et reprise : RPO / RTO | ≤ 1 h / ≤ 4 h |

### 9.2 Sécurité

- **SE-01 (M)** : chiffrement en transit (TLS 1.2+) et au repos, hébergement dans l'UE.
- **SE-02 (M)** : rôles et droits fins par site, client et fonction ; journal d'audit inaltérable.
- **SE-03 (M)** : tests d'intrusion annuels, gestion des vulnérabilités, développement sécurisé.
- **SE-04 (S)** : trajectoire de certification ISO/IEC 27001 (souvent exigée dans les appels d'offres) et conformité NIS2 pour les clients concernés.
- **SE-05 (M)** : isolation stricte des données entre clients (multi-tenant).

### 9.3 Protection des données (RGPD)

- **PD-01 (M)** : minimisation : le système traite surtout des données de marchandises ; les données personnelles se limitent aux comptes, aux signatures et aux journaux.
- **PD-02 (M)** : les photos ne doivent pas servir à identifier les personnes ; floutage automatique des visages et des plaques si besoin.
- **PD-03 (M)** : registre des traitements, contrat de sous-traitance (art. 28), durées de conservation paramétrables.

### 9.4 Règlement européen sur l'IA (AI Act)

L'annexe III classe à haut risque les systèmes qui allouent des tâches selon le comportement individuel ou qui surveillent et évaluent la performance des travailleurs ([source](https://ogletree.com/?p=89498)). Pour ces systèmes, les obligations s'appliqueront à partir du 2 décembre 2027 ([source](https://ogletree.com/insights-resources/blog-posts/eu-nears-approval-of-agreement-to-delay-rules-for-ai-use-in-employment-decisions/)).

- **IA-01 (M)** : choix de conception : le produit optimise le chargement, pas les personnes. Les indicateurs restent agrégés par quai ou par site, sans classement individuel des caristes, pour rester hors de la catégorie à haut risque.
- **IA-02 (M)** : si un client demande des indicateurs individuels, une analyse juridique préalable et l'information des représentants du personnel sont exigées.
- **IA-03 (M)** : transparence : l'utilisateur sait quand il parle à une IA et quelles données proviennent d'une estimation par IA.
- **IA-04 (S)** : formation des utilisateurs à l'usage de l'IA (obligation de maîtrise de l'IA déjà en vigueur).

### 9.5 Ergonomie et accessibilité

- **ER-01 (M)** : interface utilisable avec des gants : cibles tactiles d'au moins 44 px, contrastes élevés, lisible en plein soleil et dans un quai sombre.
- **ER-02 (M)** : un nouvel utilisateur réalise un plan simple sans formation en moins de 10 minutes (test utilisateur).
- **ER-03 (S)** : interface traduite dans les langues des sites ; unités métriques et impériales.
- **ER-04 (S)** : conformité WCAG 2.2 niveau AA pour les écrans de bureau.

### 9.6 Qualité logicielle

- **QL-01 (M)** : couverture de tests automatisés du moteur ≥ 85 %, banc de cas de référence rejoué à chaque version.
- **QL-02 (M)** : chaque plan est revérifié par un validateur indépendant du moteur (voir OP-07).
- **QL-03 (S)** : versionnement des règles et du moteur : un plan archivé peut être recalculé à l'identique.

## 10. Architecture technique et modèle de données

L'architecture sépare le calcul (moteur), le contrôle (validateur) et l'IA (vision, assistant), pour que chaque brique évolue sans remettre en cause la sécurité des plans.

[Schéma non exporté : architecture cible · 4 canaux, 6 services, 4 briques de données\]

Le moteur est la seule brique qui produit un plan ; le validateur le revérifie avant toute publication ; l'IA alimente les données mais ne décide jamais du placement.

### 10.1 Choix technologiques recommandés

| Couche | Recommandation | Raison |
| --- | --- | --- |
| Interface | React + TypeScript, Three.js, application web progressive (PWA) | Une seule base de code pour bureau, tablette et smartphone ; mode hors ligne |
| API métier | Java Spring Boot ou Python FastAPI | Standards en entreprise, écosystème d'intégration |
| Moteur | Prototype en Python, version de production en Rust ou C++ exposée en gRPC | Calcul intensif, temps de réponse garantis |
| Données | PostgreSQL, stockage objets compatible S3 hébergé dans l'UE, Redis | Fiabilité, requêtes complexes, cache |
| Événements | RabbitMQ ou Kafka | Découplage avec ERP/WMS/TMS, webhooks |
| Vision | PyTorch (détection, segmentation, reconstruction), ARKit / ARCore sur mobile, ONNX en périphérie | Modèles à jour, exécution locale possible |
| Assistant | Modèle de langage via une couche d'abstraction, appels de fonctions | Indépendance vis-à-vis du fournisseur |
| Exploitation | Kubernetes, CI/CD, OpenTelemetry | Montée en charge, observabilité |

### 10.2 Modèle de données (entités principales)

| Entité | Attributs clés |
| --- | --- |
| Site | Adresse, quais, fuseau horaire, jeux de règles par défaut |
| Modèle de véhicule | Type, dimensions utiles, portes, PTAC, tare, essieux, certification de carrosserie, points d'arrimage, courbe de charge |
| Véhicule | Immatriculation, modèle, site, disponibilité, écarts par rapport au modèle |
| Article | Référence, type d'unité, dimensions, poids, contenu, emballage, BCT/ECT, orientation, gerbage, ADR, plage de température, photos |
| Mesure | Article, source (photo, LiDAR, station), valeurs, confiance, validée par, date |
| Envoi | Lignes (article, quantité), arrêt, priorité, fenêtre de livraison, exigences client |
| Plan de chargement | Véhicule, envois, objectif, paramètres, version du moteur et des règles, statut, signatures |
| Placement | Plan, colis, position x/y/z, orientation, rang de pose, appuis, charge reçue, consigne d'arrimage |
| Jeu de règles | Pays ou client, version, date d'effet, contenu (poids, essieux, ADR, compatibilités) |
| Correction | Plan, utilisateur, action, motif, date |
| Dommage | Colis, plan, position, photo, cause déclarée |

## 11. Critères de recette et indicateurs

La recette se fait en trois temps : banc d'essai automatisé, pilote sur un site client, puis mesure du gain sur 3 mois comparée à la situation de départ.

### 11.1 Recette technique

| Domaine | Critère d'acceptation |
| --- | --- |
| Validité des plans | 0 chevauchement, 0 dépassement de charge utile ou d'essieu, 0 violation « rien dessus », ADR ou température sur 1 000 cas de test |
| Résistance des emballages | Charge cumulée ≤ charge admissible pour 100 % des colis ; essais physiques sur 10 références réelles |
| Qualité d'optimisation | Remplissage au moins égal à celui des chargeurs experts sur 50 chargements réels rejoués |
| Faisabilité terrain | 20 plans chargés réellement sans modification bloquante |
| Vision | Erreur de mesure dans la cible du niveau (§ 7.1) sur 200 colis de référence |
| Assistant | ≥ 95 % des demandes types comprises correctement sur un corpus de 300 phrases multilingues |
| Performance | Objectifs OP-01 à OP-03 et NF-01 à NF-03 atteints |

### 11.2 Indicateurs d'exploitation (tableau de bord)

| Indicateur | Définition |
| --- | --- |
| Taux de remplissage | Volume et poids chargés / capacité du véhicule |
| Camions évités | Différence de nombre de véhicules vs méthode précédente |
| Taux de casse | Dommages déclarés par 1 000 colis, par catégorie de contenu |
| Conformité | Plans avec alerte essieu, arrimage ou ADR / total |
| Respect du plan | Écarts entre plan et réalité (scans hors séquence) |
| Temps de chargement | Durée moyenne par quai et par type de véhicule (agrégée, jamais par personne) |
| Qualité des données | Articles complets / total, mesures par photo validées |
| CO₂ évité | Estimation à partir des trajets évités |

## 12. Planning, lots et livrables

Le projet avance en quatre lots d'environ 14 mois au total après le prototype. Chaque lot se termine par une porte de décision. Les durées sont des estimations pour une équipe type : un chef de produit, trois à quatre développeurs, un spécialiste vision, un expert logistique à temps partiel.

[Schéma non exporté : feuille de route · 4 lots, 3 portes de décision\]

Le pilote du lot 1 sur un vrai site client est la porte décisive : il fournit les chiffres de gain qui servent à vendre aux grands comptes.

| Lot | Livrables | Critère de passage |
| --- | --- | --- |
| Lot 0 · Prototype (réalisé) | Application web de démonstration : moteur points extrêmes, vue 3D pas à pas, assistant à règles, mesure par photo, ce cahier des charges | Démonstration à un premier client cible |
| Lot 1 · MVP pilote | Référentiels flotte et articles, moteur v1 (résistance cartons, essieux, ADR, température), plan PDF et plan de répartition, import CSV, PWA tablette | Pilote validé sur un site : 50 chargements réels, gains mesurés |
| Lot 2 · SI et IA | API publique, connecteurs ERP/WMS/TMS, SSO, assistant LLM multilingue, vision niveaux 1 et 2, multi-véhicules, sécurité et RGPD | Recette SI chez le client, tests d'intrusion réussis |
| Lot 3 · Expertise | Apprentissage des corrections d'experts, station de mesure, réoptimisation en ligne, tableaux de bord, retour casse | Gain confirmé sur 3 mois, déploiement multi-sites |

## 13. Risques, limites et responsabilités

Le risque principal n'est pas l'algorithme mais la qualité des données et l'adoption sur le terrain.

| Risque | Impact | Mesure de maîtrise |
| --- | --- | --- |
| Données articles fausses ou incomplètes | Plans irréalisables, casse | Contrôles de cohérence, valeurs prudentes par défaut, mesure par photo, campagne de nettoyage au démarrage |
| Colis réels différents du modèle (déformés, bombés, film) | Écarts au chargement | Tolérances paramétrables, mode « recalcul du reste » |
| Stabilité dynamique mal estimée (freinage, virages, vibrations) | Chute de colis, accident | Coefficients normatifs, contrôle du basculement, consignes d'arrimage, validation humaine |
| Résistance des cartons surestimée (humidité, stockage long) | Écrasement | Facteurs de réduction, coefficient de sécurité, retour d'expérience sur la casse |
| Rejet par les caristes (« je sais mieux ») | Outil non utilisé | Co-conception avec les experts, modification manuelle libre, apprentissage de leurs corrections |
| Erreur de l'IA (mesure, compréhension) | Donnée fausse | Indice de confiance, confirmation, l'IA ne décide jamais de la sécurité |
| Évolution réglementaire (96/53, ADR tous les deux ans, AI Act) | Non-conformité | Jeux de règles versionnés, veille réglementaire contractuelle |
| Dépendance à un fournisseur d'IA | Coût, disponibilité | Couche d'abstraction, mode dégradé sans IA |
| Responsabilité juridique en cas d'accident | Litige | Clauses contractuelles : outil d'aide à la décision, validation par le chargeur |

**Responsabilités.** Le chargeur, le transporteur et le conducteur restent responsables du chargement et de son arrimage selon le droit applicable. Le système fournit un plan, des contrôles et des recommandations documentés. Le plan validé et signé est archivé comme preuve de diligence.

**Limites assumées en version 1.** Pas de calcul certifié d'arrimage, pas de simulation dynamique par éléments finis, modèles géométriques approchés pour les objets très irréguliers.

## 14. Glossaire et références

### 14.1 Glossaire

| Terme | Définition |
| --- | --- |
| 3D-BPP / CLP | Problème de placement 3D d'objets dans un ou plusieurs contenants (bin packing, container loading) |
| ADR | Accord européen relatif au transport international des marchandises dangereuses par route |
| ALNS | Recherche à voisinage large adaptatif, métaheuristique d'amélioration |
| ATP | Accord sur le transport international des denrées périssables et les engins spéciaux |
| BCT / ECT | Résistance à la compression d'une boîte / résistance au chant du carton ondulé |
| CdG | Centre de gravité |
| Homographie | Transformation qui relie un plan de l'image à un plan réel, utilisée pour mesurer à partir d'une référence |
| Points extrêmes | Positions candidates de placement générées par projection des coins des colis déjà placés |
| SSCC | Numéro sériel GS1 d'une unité logistique |
| VDI 2700 | Série de directives allemandes sur la sécurisation des chargements |

### 14.2 Références principales

- Bortfeldt, Wäscher : [Constraints in container loading – a state-of-the-art review](https://www.bohrium.com/paper-details/constraints-in-container-loading-a-state-of-the-art-review/813261621777399809-12367), EJOR 2013.
- Crainic, Perboli, Tadei : [Extreme Point-based Heuristics for Three-Dimensional Bin Packing](https://iris.polito.it/retrieve/handle/11583/1512183/47303/extr-points-crainic-perboli-tadei-final.pdf), INFORMS JoC 2008.
- [Cargo Stability in the Container Loading Problem](https://rd.springer.com/chapter/10.1007/978-3-319-71583-4_23), Springer.
- [One4Many-StablePacker](https://www.ijcai.org/proceedings/2026/479), IJCAI 2026 ; [GOPT](https://arxiv.org/html/2409.05344v2) ; [Packing Configuration Trees](https://arxiv.org/html/2504.04421v3).
- [Parcel3D, KIT/FZI](https://a-nau.github.io/parcel3d), CVPR Workshops 2023.
- [VDI 2700 feuille 4 : 2026-01](https://www.dinmedia.de/en/technical-rule/vdi-2700-blatt-4/395633030) ; [EN 12195-1](https://knowledge.bsigroup.com/products/load-restraining-on-road-vehicles-safety-calculation-of-securing-forces/standard) ; [coefficients d'accélération (TIS-GDV)](https://tis-gdv.de/?p=39087) ; [EN 12642 (TÜV Nord)](https://www.tuev-nord.de/en/company/traffic/manufacturers/whole-vehicles/type-approvals-special-vehicles-commercial-vehicles-motorbikes/safety-of-loads/tests-of-vehicle-bodies).
- Directive 96/53/CE : [réponse ministérielle 2023](https://questions.assemblee-nationale.fr/q16/16-1666QE.htm) ; [conditions 44 t en France](https://www.normandie.developpement-durable.gouv.fr/IMG/pdf/Plaquette_ministere.pdf).
- ADR : [précautions alimentaires 7.5.4 (HSE)](https://www.hse.gov.uk/CDG/commonproblems/foodstuffs.htm).
- Formule de McKee et humidité : [Georgia Tech](https://research.gatech.edu/sites/default/files/2021-06/effects-of-moisture-content-on-box-compression-strength.pdf) ; [Université de Pretoria](https://repository.up.ac.za/server/api/core/bitstreams/6f377e8a-42a7-4ffe-991b-0671f2d64b90/content).
- AI Act : [calendrier reporté (Ogletree)](https://ogletree.com/insights-resources/blog-posts/eu-nears-approval-of-agreement-to-delay-rules-for-ai-use-in-employment-decisions/).
- Chaîne du froid : [GCCA, Refrigerated Transportation Best Practices Guide](https://www.gcca.org/sites/default/files/GCCA%20Refrigerated%20Transportation%20Best%20Practices%20Guide%20_%20v3.0.pdf).

Les normes citées sont payantes : les valeurs reprises ici proviennent de sources secondaires et doivent être vérifiées sur les textes officiels avant le développement.
