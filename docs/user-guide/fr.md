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

## Charger au quai avec une tablette

**Mode quai**, à côté du statut du plan (ou dans la palette de commandes, Ctrl+K), montre une étape
après l’autre au quai : une grande fiche avec la marchandise, où elle va, comment elle est tournée,
sur quoi elle repose et comment ses vides sont sécurisés, la vue 3D qui montre l’emplacement, et deux
grands boutons, **Précédent** et **Suivant**, utilisables avec des gants. Les flèches du clavier
avancent aussi. Après la dernière marchandise, l’écran rappelle de vérifier l’arrimage avant de
fermer les portes. **Au plan** en haut, et **Retour au plan** à la fin, reviennent au plan. L’écran reste allumé tant que le mode quai est
ouvert, si le navigateur le permet.

**Sans réseau.** Un plan ouvert reste à l’écran avec toutes ses étapes quand le réseau tombe : le
badge en haut indique **Pas de réseau**. Le calcul et l’enregistrement attendent le retour du
réseau. Ne rechargez pas la page sans réseau : pour la sécurité de vos données, TLO ne garde aucun
plan sur l’appareil, et après un rechargement il faut le réseau pour se connecter et rouvrir le
plan. Vous pouvez installer TLO sur l’écran d’accueil de la tablette (dans le menu du navigateur :
**Installer l’application** ou **Sur l’écran d’accueil**) : il s’ouvre alors dans sa propre
fenêtre, même sans réseau.

## Quel utilitaire me faut-il ?

**Louer un utilitaire** dans le menu vous aide pour un déménagement ou pour transporter vos propres
affaires. Choisissez la liste de vos affaires (les objets courants, comme les cartons de
déménagement ou un lave-linge, sont prêts à choisir avec des tailles habituelles), puis les
véhicules que vous pouvez louer, et indiquez si vous pouvez conduire des camions jusqu’à 7,5 t.
**Trouver mon véhicule** montre le plus petit véhicule qui prend tout et la part de l’espace qu’il
remplit, le plus petit que votre permis autorise s’il est différent, et deux trajets avec un
véhicule plus petit, avec ce qui va dans chaque trajet. Un véhicule que votre permis ne couvre
peut-être pas porte un avertissement : demandez au loueur avant de réserver. **Montrez-moi comment
charger** ouvre les étapes sur votre téléphone, en mots simples : où va chaque objet, comment il se
tient, sur quoi il est posé et quoi faire, par exemple combler un vide avec des cartons pleins ou
des couvertures, ou le maintenir avec une sangle accrochée aux anneaux. À la fin, vous trouvez
les vérifications à faire avant de partir. Les tailles habituelles sont des estimations : vérifiez
que chaque objet tient vraiment. Ce sont des conseils, pas une garantie : en tant que conducteur,
vous êtes responsable d’un chargement sûr.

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

L’onglet **Par unité** de la liste de chargement montre chaque unité dans l’ordre de chargement,
avec son poids, sa position, son orientation et ce sur quoi elle repose. Sélectionnez une unité
dans la liste ou cliquez-la dans la vue 3D : elle est entourée, ce sur quoi elle repose est entouré
finement, et le reste du chargement s’estompe. Le panneau de détails montre alors ses dimensions
telles que chargées, son poids, ce sur quoi elle repose, ce qu’elle porte, ses voisins et les
parois qu’elle touche, et la masse qui repose sur elle face au maximum qu’elle peut porter, en kg.
Le contrôle ajoute en plus une marge pour les chocs de la route ; le panneau l’indique.
Sélectionnez un numéro d’étape dans le panneau pour passer à cette unité, ou **Effacer la
sélection**. Pour un plan refusé, la liste ne montre que des positions : ce n’est pas une
instruction de chargement.

Filtrez la liste par arrêt, par type de marchandise ou pour les marchandises fragiles seulement.
Fragile signifie une fragilité moyenne ou élevée, du verre, ou une fragilité non déclarée, car le
contrôle suppose alors un gerbage limité. La vue 3D estompe ce que les filtres écartent ;
**Effacer les filtres** les annule. Sous **Affichage**, **Coupe à partir de** et **Coupe
jusqu’à** découpent une tranche du chargement dans sa longueur ; **Terminer la coupe** montre de
nouveau tout. **Dessus** et **Portes** montrent le chargement d’en haut et depuis les portes.

Sans étape sélectionnée, **Ce qui reste** donne le volume restant, le poids restant et les vides
non exploitables : trop petits, ou inaccessibles depuis une ouverture. Le volume restant est une
borne supérieure : remplir un espace peut en bloquer un autre. Le poids restant est la charge utile
qui reste ; les charges par essieu et ce que les marchandises du dessous peuvent porter limitent où
elle peut aller : planifiez de nouveau toute marchandise ajoutée.

## Utiliser l’espace libre

L’onglet **Espace libre** de la liste de chargement montre les espaces libres utilisables d’un
chargement terminé, classés : d’abord ceux qu’on atteint directement depuis une ouverture, puis
selon leur taille. Chacun indique ses dimensions, s’il est sur le plancher ou sur le chargement,
et combien une marchandise peut y peser. Les espaces qui ne peuvent recevoir aucune charge sont
listés à part, comme volume seulement. Le poids est une estimation de l’optimiseur pour une
marchandise posée sur toute la zone marquée : sur le chargement, il ne vaut souvent que pour une
partie de l’espace, et le texte donne alors la taille de cette zone, mise en évidence dans
l’espace. Chaque marchandise ajoutée est contrôlée selon toutes les règles du plan ; son arrimage
doit toujours être vérifié par une personne formée. L’espace choisi est mis en évidence dans la
vue 3D avec ses dimensions ; au départ, c’est le premier espace qui peut porter une charge.

**Vides à sécuriser** liste les vides que le contrôle demande de sécuriser, chacun avec son étape
et la mesure, par exemple coussin de calage ou cales, étayage, barre de blocage, poutre en bois,
cales de roue, arrimage direct ou déplacement d’unités. Sélectionnez une étape pour voir son
unité.

Sous **Ajouter une marchandise**, choisissez un exemplaire de plus d’un article chargé ou une pièce
que le plan n’a pas chargée, puis **Chercher des emplacements**. Chaque emplacement proposé a passé
le contrôle avec la marchandise. Choisissez-en un pour le voir en volume pâle dans la vue 3D, puis
**Charger ici** : le plan avec la marchandise est contrôlé de nouveau et enregistré comme nouveau
plan, qui s’ouvre avec un lien vers le premier. Rien de ce qui est déjà chargé ne bouge, et le
premier plan reste tel quel. Si le contrôle refuse le plan avec la marchandise, rien n’est chargé
et le panneau le dit. Seuls les
planificateurs peuvent ajouter des marchandises. Pour un nouvel article, modifiez la liste de
chargement.

## Ce que TLO fera pour vous

- **Planificateurs :** calculer un plan sûr et conforme pour un véhicule et une liste d'envois,
  en tenant compte des charges par essieu, de l'ordre de livraison et des marchandises
  dangereuses.
- **Caristes :** suivre le plan colis par colis sur une tablette au quai.
- **Particuliers :** savoir dans quel utilitaire de location vos affaires rentrent.

!!! warning "Aide à la décision"
    Un plan de chargement doit être vérifié par une personne formée avant le départ du véhicule.
    TLO ne certifie pas l'arrimage.
