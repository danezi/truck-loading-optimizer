# Guide d'utilisation

!!! info "Disponible avec la phase 1"
    L'application est en cours de développement. Ce guide décrira pas à pas comment saisir une
    liste de chargement, choisir un véhicule, lire le plan et suivre le guidage 3D.

## Suivre les étapes de chargement

Dans la vue 3D d'un plan, appuyez sur **Lire** ou sur la barre d'espace. Les unités entrent alors une
par une, dans l'ordre de chargement. Les flèches avancent ou reculent d'une étape, et la frise permet
d'aller à n'importe quelle étape. Le volume pâle montre où va l'unité suivante.

Pour chaque étape, le panneau de détails indique :

- où va l'unité, mesuré depuis la paroi avant, la paroi gauche et le plancher ;
- comment elle est tournée ;
- sur quoi elle repose ;
- quels vides combler et ce que la vérification a trouvé.

Le mouvement n'est qu'une illustration : seule la position finale fait partie du plan.

## Charges par essieu, centre de gravité et couleurs

Pendant les étapes, le panneau de détails affiche les charges par essieu, la charge à bord et le
centre de gravité de la charge après l’étape en cours. Dans la vue 3D, un disque en quartiers marque
le centre de gravité, avec une ligne pointillée jusqu’au plancher. Pendant le chargement, ces valeurs
sont données à titre d’information : le contrôle juge le chargement complet et la charge restante
après chaque arrêt. Si un essieu dépasse sa limite ou se soulève à une étape, le panneau le dit : ne
déplacez pas le véhicule dans cet état et faites vérifier l’ordre de chargement. Pour une
semi-remorque, les valeurs supposent qu’elle est attelée à son tracteur.

Sous **Affichage → Couleurs**, vous pouvez colorer les marchandises par arrêt, par type de
marchandise, par fragilité ou selon la charge par rapport à la capacité : ce que chaque unité porte
avec le chargement complet, par rapport à la limite appliquée par le contrôle (déclarée ou
estimée). Une légende explique chaque couleur
par une icône et un texte.

## Contrôler le chargement terminé

L’onglet **Chaque unité** de la liste de chargement montre chaque unité dans l’ordre de
chargement, avec son poids, sa position, son orientation et ce sur quoi elle repose. Sélectionnez
une unité dans la liste ou cliquez-la dans la vue 3D : elle est entourée, ce sur quoi elle repose
est entouré finement, et le reste du chargement s’estompe. Le panneau de détails montre alors ses
dimensions telles que chargées, son poids, ce sur quoi elle repose, ce qu’elle porte, ses voisins
et la charge qu’elle reçoit face à ce qu’elle peut porter. Sélectionnez un numéro d’étape dans le
panneau pour passer à cette unité.

Filtrez la liste par arrêt, par type de marchandise ou pour les marchandises fragiles seulement.
Fragile signifie une fragilité moyenne ou élevée, ou non déclarée, car le contrôle traite une
marchandise non déclarée comme fragile. La vue 3D estompe ce que les filtres écartent ; la note
au-dessus de l’image les annule. Sous **Affichage**, **Coupe à partir de** et **Coupe** découpent
une tranche du chargement dans sa longueur. **Dessus** et **Portes** le montrent d’en haut et depuis
les portes.

Sans étape sélectionnée, **Ce qui reste** donne le volume restant, le poids restant et les vides
non exploitables : trop petits, ou inaccessibles depuis les portes. Le volume restant est une borne
supérieure : remplir un espace peut en bloquer un autre.

## Ce que TLO fera pour vous

- **Planificateurs :** calculer un plan sûr et conforme pour un véhicule et une liste d'envois,
  en tenant compte des charges par essieu, de l'ordre de livraison et des marchandises
  dangereuses.
- **Caristes :** suivre le plan colis par colis sur une tablette au quai.
- **Particuliers :** savoir dans quel utilitaire de location vos affaires rentrent.

!!! warning "Aide à la décision"
    Un plan de chargement doit être vérifié par une personne formée avant le départ du véhicule.
    TLO ne certifie pas l'arrimage.
