# Guide d'utilisation

TLO calcule des plans de chargement pour camions, utilitaires et conteneurs et montre, étape par
étape, comment les charger. Ce guide s'adresse aux planificateurs qui établissent les plans, aux
caristes qui chargent au quai et aux particuliers qui veulent savoir quel utilitaire louer.

!!! warning "Aide à la décision, pas une certification"
    TLO vous aide à décider ; il ne décide pas à votre place. Une personne formée doit vérifier et
    approuver chaque plan et son arrimage avant le chargement et avant le départ du véhicule. TLO
    ne certifie pas l'arrimage. Le conducteur, le chargeur et l'expéditeur restent responsables d'un
    chargement sûr, chacun dans son rôle.

Les images montrent les écrans en anglais. Dans **Paramètres**, **Langue** passe du français à
l'anglais ou à l'allemand, **Unités** du système métrique au système impérial et **Thème** du
clair au sombre ou à **Comme l'appareil**. Sur les petits écrans, le menu affiche des noms
courts comme **Plans** et **Listes**, et dans un plan seulement des icônes.

## Qui peut faire quoi

| Vous voulez | Rôle nécessaire |
| --- | --- |
| Lire les plans, suivre les étapes, utiliser le mode quai | Planification, chargeur, conducteur, chef de quai, QHSE ou administration |
| Ajouter ou modifier des véhicules | Gestion des données ou administration |
| Établir des listes de chargement | Planification, gestion des données ou administration |
| Calculer des plans | Planification ou administration |
| Relier d’autres systèmes (clés d’API, webhooks) | Administration de tous les sites |
| Configurer la connexion d’entreprise (authentification unique) | Administration de tous les sites |

Les boutons que votre rôle ne peut pas utiliser ne sont pas affichés. Demandez un autre rôle à
votre administration.

## Votre premier plan en dix minutes

Il vous faut le numéro d'entreprise, votre nom d'utilisateur et votre mot de passe fournis par
votre administration, les dimensions et les poids de ce qui doit partir, et la carte grise du
véhicule.

### 1. Se connecter

Ouvrez TLO dans le navigateur. Remplissez les champs **Numéro d'entreprise**,
**Nom d'utilisateur** et **Mot de passe**, puis choisissez **Se connecter**. L'appareil retient
le numéro d'entreprise.

![La page de connexion](img/sign-in.png)

Si votre entreprise a configuré la connexion d'entreprise, saisissez le **Numéro d'entreprise**
et choisissez plutôt **Se connecter avec votre compte d'entreprise**. TLO affiche l'adresse de la
page de connexion de votre entreprise : si c'est celle qu'elle utilise, choisissez
**Continuer**. Vous vous connectez sur cette page, puis revenez dans TLO ; vos rôles viennent de l'annuaire de votre
entreprise. Si TLO affiche **Votre compte n'a pas encore accès à TLO**, demandez à votre
administration de donner un rôle à votre groupe. Les administrateurs trouvent la configuration
dans le [guide de connexion d'entreprise](../integration/sso.md) (en anglais).

### 2. Ajouter un véhicule

Passez cette étape si votre parc contient déjà le véhicule. Ouvrez **Parc** dans le menu, puis
**Nouveau véhicule**. Sous **Choisir un modèle**, prenez le modèle le plus proche de votre
véhicule et choisissez **Utiliser ce modèle**, ou choisissez **Saisir mon véhicule**.

Les valeurs du catalogue ne sont qu'un point de départ. Chaque valeur indique sa source :
**Vérifié**, **Non vérifié**, **Déduit**, **Votre valeur** ou **Manquant**. Comparez-les avec la
carte grise, corrigez ce qui diffère, cochez **J'ai comparé ces valeurs avec les papiers du
véhicule** s'il est affiché, et choisissez **Enregistrer**. Prenez le poids à vide sur la carte grise. Un
véhicule dont le poids à vide est estimé porte la mention **Poids à vide estimé** : ses charges par
essieu reposent alors sur une estimation et le plan affiche un avertissement. Ne vous fiez pas à ses
charges par essieu avant d'avoir saisi le poids à vide de la carte grise et les charges à vide
d'une pesée. Le poids à vide d'un modèle copié compte comme estimé : une fois le véhicule
enregistré, rouvrez-le, réglez **Poids à vide selon** sur **Carte grise** et saisissez le poids à vide de sa
carte grise.

Sous **Essieux et attelage**, indiquez pour chaque essieu la **Distance de la paroi avant**,
mesurée jusqu'au centre de l'essieu (négative si l'essieu est devant l'espace de chargement ; pour
un groupe d'essieux, jusqu'au centre du groupe), la **Charge autorisée** (carte grise ou plaque du
constructeur) et la **Charge à vide**. Cochez **Essieu directeur** pour l'essieu directeur et
**Essieu moteur** pour l'essieu moteur : sur la plupart des camions et utilitaires, l'essieu avant
et l'essieu arrière.

Les papiers ne donnent pas la charge à vide de chaque essieu. Prenez-la sur le certificat de pesée
du carrossier, ou pesez le véhicule essieu par essieu, prêt à rouler (plein fait, conducteur, hayon
et équipements à bord, comme pour le poids à vide de la carte grise). Ne la devinez jamais. TLO a
besoin de la charge à vide d'au moins un essieu pour contrôler les charges par essieu : sans elle,
il ne place rien et signale des données manquantes. Si un seul essieu est connu, TLO donne à l'autre
le reste du poids à vide : cette valeur ne vaut donc que ce que vaut le poids à vide.

Un camion à trois ou quatre groupes d'essieux (essieu suiveur ou poussé, double essieu avant)
doit aussi savoir comment chaque essieu supplémentaire partage la charge avec son voisin : le
rapport donné par le carrossier ou le fabricant de la suspension, ou une plage si la paire ne
s'équilibre pas, et si un essieu relevable se lève automatiquement, à la main ou d'une façon
inconnue. Ces valeurs arrivent avec les données du véhicule (import ou API) ; le formulaire ne les
affiche pas encore. Sans elles, TLO ne place rien sur ce véhicule et dit pourquoi. Avec elles, il
contrôle chaque rapport aux deux bouts de sa plage et, sauf si le conducteur garde l'essieu
relevable baissé à la main, aussi l'essieu relevé (avec une commande automatique, qui baisse
l'essieu sous charge, l'essieu voisin n'est alors pas jugé en surcharge).

![Choisir un modèle dans le catalogue](img/catalogue.png)

### 3. Établir une liste de chargement

Ouvrez **Listes de chargement**, puis **Nouvelle liste**, et remplissez le champ
**Nom de la liste**. Ajoutez ce qui doit partir :

- **Ajouter un objet** : désignation, dimensions et poids d'une pièce avec son emballage, et le
  nombre de pièces ;
- **Objets courants** : des objets de tous les jours avec des dimensions et des poids
  habituels. Ce sont des estimations : mesurez vos propres objets si vous le pouvez ;
- **Nos articles** : les articles enregistrés par votre entreprise ;
- **Importer un fichier** : un fichier CSV ou Excel.

Pour une tournée avec plusieurs arrêts, choisissez **Ajouter un arrêt** et nommez chaque arrêt.
Le premier arrêt est déchargé en premier, il est donc chargé en dernier.

**Vérifier les données** indique ce qui doit être corrigé avant l'enregistrement
(**À corriger**), ce qui semble incohérent (**À vérifier**) et ce qui est estimé (**Estimé**).
Choisissez le bouton de chaque constat pour le corriger, puis **Enregistrer**.

![Une liste de chargement avec sa vérification des données](img/load-list.png)

Un client peut exiger le sens de transport d'une marchandise : une face vers les portes
(étiquettes à scanner), un axe dans le sens de la marche (produits longs, vitrages sur chant),
ou qu'elle reste accessible pendant le trajet (contrôle, douane). Ces exigences et la valeur
déclarée arrivent uniquement par l'API (pas par l'import de fichier) ; l'éditeur les conserve
mais ne les affiche pas encore. Le plan les traite comme des règles strictes : une marchandise
impossible à charger ainsi reste à quai avec la raison, et une marchandise qui doit rester
accessible ne porte rien et garde un passage libre vers une ouverture arrière ou latérale. Une
ligne avec un sens de chargement n'est jamais démontée. Pour qu'un vitrage reste sur chant,
l'article doit aussi rester debout. La valeur déclarée est indiquée (totale, chargée, par arrêt)
et, si vous le choisissez, utilisée par l'objectif de valeur ; elle ne modifie aucun contrôle de
sécurité.

Si un objet est trop grand pour le véhicule ou ses portes et que la liste indique comment il se
démonte (un lit en cadres et sommier ; par l'API, l'éditeur ne l'affiche pas encore), le plan
le charge en pièces et vous indique, pour chaque ligne, de le démonter avant le chargement. Il
ne le fait pas si les pièces masquaient une règle de l'objet (pièces plus légères, plage de
température ou marchandise dangereuse que les pièces ne portent pas). Un objet voyage avec
toutes ses pièces ou pas du tout. Si vous déplacez des colis à la main puis recalculez, un
plan peut ne charger qu'une partie d'un objet ; il affiche alors un avertissement qui nomme
les pièces manquantes.

### 4. Calculer le plan

Dans la liste enregistrée, choisissez **Calculer un plan** ; ou ouvrez
**Plans de chargement** et choisissez **Nouveau plan de chargement**. Choisissez la
**Liste de chargement** et le **Véhicule**, remplissez le champ **Nom du plan** et indiquez, sous
**Si tout ne rentre pas**, ce qui compte le plus (par exemple **Charger le plus de volume**). Les
articles obligatoires sont toujours prioritaires : le plan écarte d'abord les autres articles. Choisissez ensuite **Calculer le plan**.

Un contrôle indépendant vérifie chaque plan avant que vous ne le voyiez. Un gros chargement peut
prendre quelques minutes. **Ne plus attendre** arrête seulement l'attente dans votre navigateur :
le serveur peut quand même terminer le plan, qui apparaît alors dans **Plans de chargement**.
Regardez-y avant de le calculer à nouveau.

![Le formulaire d'un nouveau plan de chargement](img/new-plan.png)

### 5. Lire le résultat

Le plan s'ouvre. Le badge à côté de son nom donne le résultat du contrôle indépendant :

- **Règles respectées** : le plan respecte toutes les règles que TLO contrôle. Lisez ses
  avertissements avant de charger, comme **Vides à sécuriser** et les valeurs estimées : ils
  demandent une action ou limitent ce que le contrôle a pu juger. Une personne formée doit quand
  même approuver le plan.
- **Incomplet** : ce qui est planifié respecte toutes les règles que TLO contrôle, mais un
  article obligatoire reste dehors. **Non planifié** dans la liste de chargement dit lequel et
  pourquoi. Une personne formée doit quand même approuver le plan ; l'article manquant demande un
  autre véhicule ou un autre voyage.
- **Refusé** : ne pas charger. Le contrôle a trouvé une règle enfreinte ; **Voir les constats**
  dit laquelle. Corrigez les données et calculez le plan à nouveau. Si le plan a été refusé parce
  que les règles ont changé après son calcul, **Recalculer** établit un nouveau plan selon les
  règles actuelles.
- **Non vérifié** : le plan n'a pas été contrôlé. Ne chargez pas d'après lui.

La barre du haut indique l'espace utilisé, la charge, la charge par essieu la plus élevée et le
nombre d'unités planifiées. Suivez ensuite les étapes de chargement, ou ouvrez le mode quai au
poste de chargement.

![Un plan dont les règles sont respectées](img/plan.png)

## Suivre les étapes de chargement

Dans la vue 3D d'un plan, appuyez sur le bouton de lecture ou sur la barre d'espace. Les unités entrent alors une
par une, dans l'ordre de chargement. Les flèches avancent ou reculent d'une étape, et la frise permet
d'aller à n'importe quelle étape. Le volume pâle montre où va l'unité suivante.

Pour chaque étape, le panneau de détails indique :

- où va l'unité, mesuré depuis la paroi avant, la paroi gauche et le plancher ;
- comment elle est tournée ;
- sur quoi elle repose ;
- quels vides combler et ce que la vérification a trouvé.

Le mouvement n'est qu'une illustration : seule la position finale fait partie du plan.

L'ordre de chargement peut être suivi par les ouvertures du véhicule : à chaque étape, l'unité a
un passage libre par les portes arrière, une ouverture latérale (bâché coulissant) ou une
ouverture de toit, et rien de ce qui a été chargé avant elle ne se trouve sur ce passage. Le plan
n'utilise que les ouvertures que vous pouvez ouvrir : dans la carte **Ouvertures utilisées** de
la liste, cochez les côtés qui peuvent être ouverts au chargement et à chaque arrêt. Sans choix,
seules les portes arrière sont utilisées, et le plan l'indique. Un véhicule bâché à rideaux
coulissants dont l'arrière est fermé a besoin de ses côtés cochés avant de recevoir un plan.
Les unités qui doivent rester accessibles (marchandises dangereuses, unités demandées par le
client) n'utilisent que l'arrière ou un côté ouvrable au chargement et à chaque arrêt, jamais le
toit ; s'il n'y en a aucun, elles restent à quai et le plan explique pourquoi. Ne cochez un côté
pour un arrêt que s'il peut être ouvert à l'écart de la circulation.

Une unité chargée par le toit a aussi besoin d'un engin de levage là où elle est chargée et, si
elle est livrée par le toit, à son arrêt.

Une unité portée à la main par les portes arrière est placée là où une personne peut la porter :
un couloir libre d'au moins 60 cm (15 cm de plus que l'unité, au moins 120 cm pour une unité portée à
deux) mène des portes à l'endroit où vous vous tenez, et de là l'unité est à portée (environ
60 cm si vous la poussez au sol, moins si vous la tenez ou la levez au-dessus des épaules) et à
25 cm au plus sur le côté. Par une porte latérale, une unité portée à la main reste à portée de
cette paroi, depuis un quai ou une plateforme au niveau du plancher ; le chargement ou le
déchargement depuis le sol n'est pas vérifié. Quand un côté est ouvert au chargement, le champ **Portée du chariot
depuis la paroi latérale** de la carte **Ouvertures utilisées** indique à quelle distance de
cette paroi votre chariot élévateur pose une unité ; vide, 120 cm sont supposés et le plan
l'indique. Lever une unité par-dessus d'autres plus basses n'est pas prévu.

Dans un véhicule multi-température à cloisons mobiles, le plan choisit la position de chaque cloison
parmi les positions que permet son rail et place chaque unité dans un compartiment dont la
température lui convient. Les unités sans plage de température ne vont pas dans un compartiment
surgelé quand un autre compartiment est au-dessus de 0 °C : donnez une plage à tout ce qui ne doit
pas geler. L'application dessine chaque cloison là où le plan la pose, dans la vue 3D et dans le
dessin, à partir de l'étape où elle est posée. L'étape de chargement de la première unité placée
derrière une cloison commence par la consigne, par exemple « Mettre en place la cloison B1. Face
avant à 560 cm de la paroi avant, avant cette étape. » ; une cloison sans rien derrière elle est
indiquée à la dernière étape et encore une fois à la fin du chargement. Posez chaque cloison juste
avant la première unité placée derrière elle : par les portes arrière, le compartiment avant est
chargé en premier. Une cloison ne retient pas la charge : arrimez les unités de chaque compartiment
séparément. Le plan signale les unités appuyées contre une cloison et donne la force contre laquelle
elles doivent être arrimées ; un vide jusqu'à une cloison est indiqué « vers la cloison B1 (ne pas
s'y appuyer) » avec une barre de blocage dans les rails des parois latérales ou un arrimage direct,
jamais un calage contre la cloison. Dès qu'une unité se trouve derrière une cloison, le plan
considère cette cloison comme fermée ; avec plusieurs arrêts, le compartiment avant a donc besoin de
sa propre porte latérale ou des dernières livraisons. Donnez à chaque compartiment son évaporateur
(le groupe froid en face avant pour le premier, l'évaporateur sous le plafond pour les autres) et à
chaque cloison son espace de retour d'air : le plan garde alors chaque évaporateur dans son
compartiment, laisse libre l'air dessous et de chaque côté de la cloison, et n'avertit plus que le
froid n'est pas vérifié. Sans espace déclaré, le plan garde de chaque côté l'espace d'air des portes
arrière (au moins 10 cm) ; chaque cloison prend ainsi environ deux fois cette longueur de plancher.
Donnez à chaque compartiment derrière une cloison sa propre classe ATP, celle du certificat : la
classe du véhicule ne vaut que pour le compartiment avant, et les unités avec une plage de
température ne vont pas derrière une cloison dans une plage au-dessous de 0 °C si ce compartiment
n'a pas sa propre classe (un évaporateur sous le plafond n'atteint peut-être que la classe A).
Indiquez dans les données du véhicule le poids de chaque cloison, si la tare inscrite la comprend
et, si vous le savez, où elle se trouvait à la pesée : le plan calcule alors comment son poids
déplace les charges à l'essieu, y compris le minimum sur l'essieu directeur. Vous ne savez pas si la
tare la comprend, ou où elle se trouvait ? Laissez-le inconnu : le plan vérifie alors les deux cas
et l'extrémité la plus défavorable de l'espace de chargement. Une cloison hors de la tare compte
comme chargement : la charge de la barre supérieure l'inclut (« cloison B1 80 kg incluse », aussi
quand la tare est laissée inconnue) et la charge utile restante la déduit ; une cloison dans la tare
y est aussi nommée, car elle ne fait que déplacer les charges à l'essieu. Sans poids, le plan
avertit qu'elle n'est comptée nulle part : vérifiez alors la charge utile et les charges à l'essieu
sur le véhicule. Seule une cloison rigide compte comme séparation entre marchandises dangereuses et
denrées alimentaires ; un rideau thermique ne compte pas. Si aucune cloison ne peut être posée dans
le véhicule (par exemple une porte latérale sur toute la longueur du rail), le plan ne charge rien
et indique pourquoi.

Un véhicule frigorifique garde de l'espace libre pour l'air froid : sous le plafond, devant le
groupe froid et devant les portes, ainsi que le long des parois lisses. Donnez au véhicule ses
propres espaces d'air (un conteneur frigorifique aussi) ; sans eux, le plan utilise des valeurs prudentes par défaut (22,5 cm sous
le plafond, 10 cm à l'avant et aux portes, aucun le long des parois nervurées) et le signale. Une
marchandise dans un espace d'air rend le plan invalide. Comme la charge ne touche pas la paroi
avant, elle doit y être arrimée séparément.

## Arrimer par sangles par-dessus (versions pilotes)

Sans ce mode, le plan ne laisse jamais debout une pile qui pourrait basculer sur le côté. Dans les
versions de développement et pilotes, la liste de chargement a une carte **Arrimage** avec
l'interrupteur **Autoriser l'arrimage par-dessus** ; les versions publiées le masquent tant que
les valeurs des sangles ne sont pas comparées à la norme EN 12195-1. L'activer ouvre **Autoriser
l'arrimage par-dessus ?**, où **Autoriser** ne fonctionne qu'après trois confirmations : des
sangles dont l'étiquette indique au moins la STF et la LC données par le plan sont disponibles, une
pour chaque sangle listée ; des cornières et des indicateurs de tension sont disponibles ; une
personne formée pose et vérifie les sangles. Vous pouvez aussi indiquer la STF et la LC de
l'étiquette de vos sangles. Elles ne comptent que si elles sont inférieures aux valeurs du jeu de
règles : une STF plus basse fait lister plus de sangles, une LC plus basse fait qu'aucune sangle ne
compte. Désactiver le mode efface ces valeurs.

Le mode exige des points d'arrimage d'au moins la LC du jeu de règles des deux côtés et ne
s'applique jamais aux fourgons de 3,5 t ou moins. Activé, il permet au contrôle d'accepter une pile
seule qui ne basculerait que sur le côté, mais seulement avec les sangles listées par le plan ; la
page du plan indique alors **Valable uniquement avec les sangles listées**. Dans les étapes, la
carte de l'unité qu'une sangle tient indique « Une fois cette unité en place : poser les sangles »,
avant le détail de l'unité. Chaque sangle a sa place : en travers du chargement, sa distance à la
paroi avant et les deux points d'arrimage entre lesquels elle passe. Si elle ne peut pas passer
exactement là, le plan n'est pas valable. La carte donne aussi la plage de tension que l'indicateur
du côté opposé doit afficher, et la façon de poser la sangle : cliquet d'un seul côté, en changeant
de côté d'une sangle à l'autre ; cornières sur chaque arête franchie ; tendre à la main sur le
levier du cliquet, jamais avec une rallonge ; garder l'ouverture des portes libre pour les unités
déchargées à un arrêt précédent ; vérifier et retendre après les premiers kilomètres et après chaque
arrêt. Si le contrôle ne compte pas une sangle listée, la carte le dit en rouge : ne vous y fiez
pas, faites recalculer le plan. La vue 3D dessine chaque sangle à partir de son étape, et les étapes
simples de location disent la même chose en mots de tous les jours. Le PDF liste aussi les sangles :
chacune avec son étape, sa position, la tension et les consignes, et dessinée dans la vue de dessus.
Le serveur n'accepte le mode que là où l'exploitant a réglé `TLO_LASHING_MODE=pilot` ; ailleurs, il
refuse une liste où le mode est activé. Une unité qui bascule seule sur le côté et que rien d'autre
ne retient est centrée entre deux points d'arrimage, avec de la place à côté pour les brins ; une
unité voisine doit appartenir au même arrêt et rester sous la sangle. Sous sa position, la carte
d'étape de l'unité du bas d'une pile sanglée dit avec quelle précision la placer : quel côté
mesurer, sa distance à la paroi latérale la plus proche à l'avant et à l'arrière, et une marge, par
exemple « son côté gauche à 90 cm de la paroi gauche à l'avant et à l'arrière, à ±5 cm près en
travers et en long ». Le contrôle a compté les sangles avec l'unité décalée d'autant ; la marge est
une hypothèse du projet, pas une valeur de l'EN 12195-1, et n'est pas vérifiée. Si une autre pile
sanglée, une autre sangle ou une autre unité est tout près, la carte ne donne aucune marge et dit de
placer l'unité exactement, avec la raison. Une unité posée sur une pile sanglée se pose exactement
comme indiqué sur l'unité du dessous, en mesurant depuis elle, pas depuis les parois. Le PDF dit la même chose à chaque étape et dans sa
liste des sangles. Les unités lourdes sur un plancher en bois nu demandent souvent plus de sangles qu'il n'en tient ;
un plancher antidérapant aide, mais seulement là où des tapis se trouvent vraiment sous toute la
surface d'appui de chaque unité. Une personne formée doit poser et vérifier chaque sangle ; ce n'est
pas une certification de l'arrimage.

**Tapis antidérapants.** Des unités lourdes sur un plancher nu demandent souvent plus de sangles
qu'il n'y a de place. Avec le mode activé, la carte **Arrimage** a l'interrupteur **Des tapis
antidérapants sont disponibles**. Le plan peut alors compter une unité posée au sol sur un tapis
antidérapant, si moins de sangles la retiennent ainsi ou si les sangles ne la retiennent qu'ainsi,
et liste chaque tapis dont il dépend : la page du plan indique **Valable uniquement avec les moyens
d'arrimage listés**, le PDF a une section « Moyens d'arrimage (actions requises) », et la carte de
l'étape de cette unité dit **Poser d'abord un tapis antidérapant** avec la surface que le tapis
doit couvrir, avant que l'unité n'entre. Le coefficient d'un tapis (0,6) est le minimum des
fabricants, non vérifié : un tapis n'agit que sec, propre et intact, jamais mouillé, gras, gelé ou
usé. Un plan dont les sangles ne tiennent qu'avec un tapis qu'il ne liste pas est refusé, et le
contrôle le dit. Sur un véhicule dont le plancher est déclaré antidérapant, le plan indique qu'il
n'est valable qu'avec une surface intacte, propre et sèche. Aucun tapis n'est utilisé dans
un véhicule frigorifique, sous une pile partagée avec une autre pile ou sous la sangle d'une
autre pile.

**Cornières.** Chaque unité sur laquelle passe une sangle listée reçoit une cornière sur chaque
arête supérieure que la sangle franchit, sauf les fûts et autres marchandises rondes. Elle protège
les cartons, le film, la marchandise nue ou fragile de la sangle, ou la sangle des arêtes vives des
caisses et des cadres en acier : sans elle, la sangle perd sa tension ou est coupée, et le plan ne
tient pas. Le plan liste une ligne par unité avec les sangles, sous le même titre **Valable
uniquement avec les moyens d'arrimage listés** ; la carte de l'étape nomme les unités sous chaque
sangle ; le PDF les liste dans « Moyens d'arrimage (actions requises) ». Chaque cornière doit être
au moins aussi longue que la sangle est large, plus la marge de placement de chaque côté. Un plan
où il en manque une est refusé par le contrôle. Le mode d'arrimage ne s'active que si des cornières
sont disponibles.

**Barres de blocage.** Sur un véhicule avec des rails dans les parois latérales, une rangée suivie
d'un vide profond vers les portes reçoit une barre de blocage en travers de la caisse, juste contre
ses faces arrière, dans tous les modes. Le plan liste une ligne par barre sous **Valable uniquement
avec les moyens d'arrimage listés** : derrière quelles unités, après quelle étape, à quelle distance
de la face avant, dans quel rail, et l'effort en daN que les barres posées là doivent reprendre ensemble (les étiquettes l'indiquent
en daN).
Comparer cet effort à la capacité de blocage (BC) sur les étiquettes des barres et à celle du rail :
le plan n'en suppose aucune. Enfoncer chaque barre à fond aux deux bouts et la verrouiller, sans
jeu, puis la contrôler après les premiers kilomètres ; les cartons, films et marchandises fragiles
reçoivent une planche de répartition entre la barre et la marchandise. Une barre ne va qu'à une
hauteur de rail égale ou supérieure au centre de gravité de chaque unité contre laquelle elle
s'appuie ; si un centre de gravité n'est pas déclaré, le plan le prend à mi-hauteur et le dit. Si
une barre est moins résistante que l'effort, poser d'autres barres dans d'autres rails au même
endroit ou arrimer la rangée directement. Sans
hauteurs de rails déclarées, le plan donne la plage de hauteur et dit de caler en bois si aucun rail
n'y passe. La carte d'étape dit **Une fois cette unité en place : poser les barres de blocage** ; le
PDF liste les barres dans « Moyens d'arrimage (actions requises) ». Un plan où manque une barre
nécessaire est refusé par le contrôle. Avec des arrêts de livraison, le contrôle lit aussi le
chargement restant après chaque arrêt : une barre à poser une fois un arrêt déchargé est listée
« après le déchargement à l'arrêt … » (ce n'est pas une étape de chargement), un vide vers les
portes qu'un arrêt ouvre est un avertissement pour cet arrêt, et chaque barre dit ce qu'elle devient
aux arrêts : remise à la même place avant de repartir, rangée une fois ses unités déchargées, ou
remplacée par une autre barre.

## Charger au quai avec une tablette

**Mode quai**, à côté du statut du plan (ou dans la palette de commandes, Ctrl+K), montre une étape
après l’autre au quai : une grande fiche avec la marchandise, où elle va, comment elle est tournée,
sur quoi elle repose et comment ses vides sont sécurisés, la vue 3D qui montre l’emplacement, et deux
grands boutons, **Précédent** et **Suivant**, utilisables avec des gants. Les flèches du clavier
avancent aussi. Après la dernière marchandise, l’écran rappelle de vérifier l’arrimage avant de
fermer les portes. **Au plan** en haut, et **Retour au plan** à la fin, reviennent au plan. L’écran reste allumé tant que le mode quai est
ouvert, si le navigateur le permet.

![Le mode quai au poste de chargement](img/dock.png)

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

![La réponse pour la location](img/rental.png)

## Répartir un chargement sur plusieurs véhicules

Quand une liste de chargement ne tient pas dans un véhicule, ouvrez **Plans de chargement** et
choisissez **Répartir sur plusieurs véhicules**. Choisissez la **Liste de chargement**, cochez
sous **Véhicules utilisables** les véhicules permis et choisissez sous **Ce qui va dans un même
véhicule** ce qui reste ensemble : **Chaque arrêt et chaque groupe** (par défaut), **Chaque
arrêt** ou **Seulement les pièces de chaque ligne**. Choisissez ensuite **Répartir le
chargement**.

TLO utilise le moins possible des véhicules choisis, planifie chacun et contrôle chaque plan de
façon indépendante. Le résultat montre les véhicules côte à côte, chacun avec son taux de
remplissage, son poids et ses charges par essieu ; **Ouvrir le plan** ouvre le plan d'un véhicule
comme tout autre plan, enregistré sous votre nom suivi du véhicule. **Certaines livraisons
sont réparties sur plusieurs véhicules** nomme les arrêts ou groupes qu'aucun véhicule choisi ne pouvait porter en
entier, et **Restant** liste ce qu'aucun véhicule ne prend, avec la raison. Une répartition qui
échoue à son contrôle n'enregistre aucun plan. Comme pour tout plan, une personne formée doit
valider chaque plan avant le chargement.

## Comparer des variantes de plan

Pour voir plusieurs façons de charger la même liste, ouvrez **Plans de chargement** et
choisissez **Comparer des variantes**. Choisissez la **Liste de chargement** et le
**Véhicule**. Pour voir aussi le chargement sur le moins de véhicules possible, cochez un ou
plusieurs véhicules sous **Autres véhicules (facultatif)** et choisissez ce qui reste ensemble,
comme pour une répartition. Choisissez ensuite **Comparer les variantes**.

TLO planifie la liste de trois façons au plus : **Remplissage maximal** (le plus de volume dans
le véhicule choisi), **Chargement rapide** (colis identiques en murs et en couches) et **Moins de
véhicules** (sur le moins possible des véhicules choisis). Chaque variante est contrôlée de façon
indépendante et enregistrée comme plan sous votre nom suivi de la variante ; **Ouvrir le plan**
l'ouvre comme tout autre plan. Le tableau montre les mêmes indicateurs pour chaque variante :
véhicules utilisés, colis chargés, colis obligatoires restants, volume utilisé, plancher occupé,
poids, ce qui reste et la charge à l'essieu la plus élevée. **Changements de référence ou
d’orientation** compte combien de fois, le long de la séquence de chargement, on passe à une autre
référence ou on tourne les colis : moins, c'est plus rapide à charger, mais ce n'est pas une
estimation de temps. **Meilleur** marque la meilleure valeur d'une ligne, seulement parmi les
variantes qui chargent tous les colis obligatoires ; la charge à l'essieu n'est pas marquée, car
tout plan contrôlé reste dans les limites. La charge utile et le volume restants sont des sommes
sur les véhicules : la place libre d'un véhicule ne peut pas prendre les marchandises d'un autre.
Une variante refusée par le contrôle n'enregistre aucun plan et apparaît comme refusée ; les
autres sont conservées. **Non calculées** liste les variantes non calculées, avec la raison. Comme
pour tout plan, une personne formée doit valider le plan choisi avant le chargement.

## Charges par essieu, centre de gravité et couleurs

Pendant les étapes, le panneau de détails affiche les charges par essieu, la charge à bord et le
centre de gravité de la charge après l’étape en cours. Dans la vue 3D, un disque en quartiers marque
le centre de gravité, avec une ligne pointillée jusqu’au plancher. Pendant le chargement, ces valeurs
sont données à titre d’information : le contrôle juge le chargement complet et la charge restante
après chaque arrêt. Si un essieu dépasse sa limite, porte trop peu (l'essieu directeur a besoin d'une part minimale
pour diriger et freiner) ou se soulève à une étape, le panneau le dit : ne
déplacez pas le véhicule dans cet état et faites vérifier l’ordre de chargement. Pour une
semi-remorque, les valeurs supposent qu’elle est attelée à son tracteur. Quand la semi-remorque
repose sur ses béquilles, TLO ne la contrôle pas : suivez les règles du site (chandelle, appui sous
le nez).

Sous **Affichage** → **Couleurs**, vous pouvez colorer les marchandises par arrêt, par type de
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

## Valeurs estimées et IA

TLO indique toujours d'où vient une valeur, pour que vous distinguiez une valeur mesurée d'une
supposition :

- les dimensions et poids des **Objets courants** et des véhicules de location sont des valeurs
  habituelles. Un poids que personne ne connaît exactement s'affiche comme une fourchette avec
  **(estimé)**, et le contrôle retient, pour chaque règle, le poids de la fourchette le plus défavorable
  pour cette règle ;
- les valeurs du catalogue portent leur source, et les valeurs **Non vérifié** doivent être
  comparées avec les papiers du véhicule ;
- un véhicule sans poids à vide connu porte la mention **Poids à vide estimé**, et le plan
  affiche un avertissement : ses charges par essieu reposent sur une estimation ;
- quand une valeur manque, le contrôle retient le cas prudent : par exemple, il limite le
  gerbage tant que la fragilité d'un objet n'est pas connue.

**L'IA est désactivée par défaut.** Toutes les parties de TLO fonctionnent avec les seuls
formulaires, et l'application web n'a pas encore de fonction d'IA. L'exploitant de votre
installation TLO pourra activer un assistant IA ou la mesure des objets par photo. Dans ce cas :

- vous savez toujours quand vous parlez à une IA ;
- l'IA ne fait que remplir des formulaires avec des propositions. Les valeurs issues d'une IA sont
  signalées comme estimations de l'IA, et rien n'est utilisé avant que vous l'ayez vérifié et
  confirmé ;
- l'IA ne calcule, ne modifie ni n'approuve jamais un plan de chargement. Chaque plan est calculé
  par l'optimiseur et vérifié par le contrôle indépendant, quelle que soit la proposition d'une
  IA.

Quand l'IA n'est pas disponible, les formulaires fonctionnent comme d'habitude.

## Relier d’autres systèmes

Un ERP, un WMS ou un TMS peut envoyer lui-même des listes de chargement et lire les plans.
L’administration de tous les sites le configure dans **Paramètres**, à l’entrée **Gérer les clés
d’API et les webhooks** ; l’administration d’un seul site ne voit pas cette entrée, car une clé ou un webhook
vaut pour tous les sites.

- Onglet **Clés d’API** : **Créer une clé** demande le nom du système (p. ex. *SAP ERP
  production*, jamais le nom d’une personne), ses droits et sa durée de validité. La clé n’est
  affichée qu’une seule fois : copiez-la dans l’autre système, puis fermez la fenêtre avec
  **Je l’ai enregistré** et videz le presse-papiers, dont l’historique peut la conserver. TLO ne
  peut plus l’afficher. **Renouveler** crée une nouvelle clé pendant que l’ancienne fonctionne
  encore le temps choisi ; **Révoquer** arrête une clé immédiatement.
- Onglet **Webhooks** : **Ajouter un webhook** envoie des événements (*Plan prêt*, *Chargement
  terminé*) à l’adresse HTTPS de l’autre système. Son secret de signature n’est lui aussi affiché
  qu’une seule fois. Ouvrez un webhook : vous y lisez son **Journal des envois**, renvoyez un
  événement non livré avec **Renvoyer**, lui donnez un **Nouveau secret** ou l’arrêtez avec
  **Désactiver**.

Les développeurs de l’autre système trouvent tout ce qu’il leur faut dans le
[guide d’intégration](../integration/index.md) (en anglais).

## Configurer la connexion d’entreprise

Votre personnel peut se connecter avec le compte de l’entreprise au lieu d’un mot de passe TLO.
L’administration de tous les sites le configure dans **Paramètres**, à l’entrée **Configurer
l’authentification unique**. Votre service informatique vous donne les informations du
fournisseur ; le [guide de l’authentification unique](../integration/sso.md) (en anglais) lui
indique ce dont TLO a besoin.

1. Choisissez le **Type de fournisseur** : **OpenID Connect** ou **SAML 2.0**.
2. OpenID Connect : saisissez l’**Émetteur (issuer)**, l’**ID client** et, si le fournisseur en
   a donné un, le **Nouveau secret client**. TLO enregistre le secret chiffré et ne l’affiche plus
   jamais, même à vous. SAML 2.0 : donnez l’**Adresse des métadonnées** ou collez le **Document de
   métadonnées**, ainsi que l’**Attribut des groupes**.
3. Sous **Règles de rôles**, chaque règle donne un **Rôle** aux personnes dont le groupe est la
   **Valeur**. Limitez une règle à un **Site** ou à un **Client** pour donner moins de droits.
   Une règle qui fait d’un groupe entier l’administration de tous les sites et clients est
   signalée : gardez ce groupe restreint.
   **Ajouter une règle** sert pour d’autres groupes. Les personnes qu’aucune règle ne couvre ne
   peuvent pas se connecter.
4. Choisissez **Enregistrer**. TLO vérifie aussitôt le fournisseur, puis affiche les adresses
   **À déclarer chez votre fournisseur** : copiez-les dans les réglages du fournisseur. Un
   nouveau fournisseur est enregistré désactivé.
5. Une fois les adresses déclarées, activez **Autoriser la connexion avec ce fournisseur** et
   choisissez de nouveau **Enregistrer**.

Désactivez-la pour arrêter un temps la connexion d’entreprise sans perdre les réglages ;
**Retirer le fournisseur** les supprime. Les deux bloquent les personnes qui se connectent
uniquement par le fournisseur, peut-être vous aussi : gardez un nom d’utilisateur et un mot de
passe TLO pour au moins une personne de l’administration.

## Protéger les données personnelles

Ne saisissez que ce qui est utile au chargement. Dans **Remarques** et dans les noms des listes,
des arrêts et des plans, n'écrivez ni noms de personnes ni adresses privées : une ville ou un
numéro de client suffit. TLO n'enregistre aucune donnée de performance des salariés pris
individuellement.

!!! warning "Aide à la décision"
    Un plan de chargement doit être vérifié par une personne formée avant le départ du véhicule.
    TLO ne certifie pas l'arrimage.

Voir aussi le [script du test d'utilisabilité](usability-test.md), qui vérifie que ce guide
permet à un nouvel utilisateur de réussir.
