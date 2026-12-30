# Edifier M90 KDE

Télécommande indépendante, locale et non affiliée à Edifier. Préversion 0.1.0-rc.9 publiée, destinée à Fedora KDE Plasma 6 (Wayland) et à l'enceinte M90. Qt 6/PySide6, BlueZ D-Bus, aucun compte, aucun service en ligne.

## Installation sur Fedora 45 (x86_64)

La RC9 (`0.1.0-0.9.rc9.fc45.noarch`) est disponible dans [COPR](https://copr.fedorainfracloud.org/coprs/pdenams/Edifier-M90-KDE/).

```bash
sudo dnf copr enable pdenams/Edifier-M90-KDE
sudo dnf install --refresh edifier-m90-kde
```

Lancer **Edifier M90 KDE** depuis le menu des applications KDE. Les futures mises à jour seront distribuées par le même dépôt (`sudo dnf upgrade`).

La [construction Fedora 45 nº 11619643](https://copr.fedorainfracloud.org/coprs/pdenams/Edifier-M90-KDE/build/11619643/) est disponible dans COPR. La qualification [GitHub Actions 52722258447](https://github.com/denamiel/Edifier-M90-KDE/actions/runs/52722258447) a vérifié la signature des deux RPM, leur présence dans le dépôt, la mise à niveau conjointe depuis RC8/RC4, les deux interfaces en simulation et le retour signé aux versions précédentes.

## Widget Plasma 6 (optionnel)

Le widget 0.1.0-rc.5 est disponible sur Fedora 45 x86_64 dans le même dépôt COPR. Il fonctionne aussi lorsque la fenêtre de l'application principale est fermée et partage la coordination locale avec la RC9.

```bash
sudo dnf install --refresh edifier-m90-kde-widget
```

Dans Plasma, ouvrir **Ajouter des composants graphiques**, rechercher **Edifier M90 KDE**, puis l'ajouter au bureau ou à un panneau. Dans ce dernier, cliquer sur l'icône pour ouvrir les commandes.

Dans **Configurer Edifier M90 KDE > Présentation et commandes**, choisir le style détaillé (libellés) ou minimaliste (icônes) et activer individuellement le titre, le volume, la source, le profil sonore, le caisson, le multipoint, l'économie d'énergie, le signal de connexion, l'arrêt programmé et l'égaliseur à neuf bandes. Sur le bureau, choisir également le fond Plasma standard, aucun fond ou le verre dépoli avec intensité réglable, exprimée en pourcentage actualisé pendant le déplacement du curseur. Le verre dépoli échantillonne uniquement le papier peint sous le widget, jamais l’écran. Dans un panneau ou si le rendu graphique est indisponible, le fond standard est conservé. Le profil Custom est nécessaire pour modifier les bandes EQ.

Les informations de lecture et les erreurs sont accessibles dans l’infobulle d’Actualiser ; l’icône d’avertissement indique un état non confirmé. La lecture est déclenchée au chargement sur le bureau, à l'ouverture du panneau si nécessaire, ou par Actualiser. Aucune commande automatique ; le moteur libère sa connexion après six secondes d'inactivité. Éviter les commandes simultanées depuis ConneX. L’application RC9 et le widget RC5 arbitrent les opérations locales (voir section coordination). Les hausses de volume importantes demandent confirmation et une lecture fraîche ; aucune écriture incertaine n'est répétée.

La [construction nº 11606570](https://copr.fedorainfracloud.org/coprs/pdenams/Edifier-M90-KDE/build/11606570/) a réussi les 57 tests de l'application, les cinq tests du pont Python, le test C++ du plugin et les tests d'intégration dans Plasma (bureau et panneau, configuration, modification simulée du profil et de l'EQ). Les tests graphiques OpenGL avec papier peint de synthèse ont confirmé la baisse du contraste au niveau de flou maximal, les modes transparent et standard et le repli en rendu logiciel. Le contrôle a également confirmé l’affichage exact du pourcentage (0 %, 55 %, 100 %), le maintien du détail de lecture dans l'infobulle et du défilement des commandes. L’installation, le chargement de la configuration, les pourcentages et l’égaliseur simulé ont été vérifiés avec le RPM signé RC5 (`edifier-m90-kde-widget-0.1.0-0.5.rc5.fc45.x86_64`, [construction nº 11619644](https://copr.fedorainfracloud.org/coprs/pdenams/Edifier-M90-KDE/build/11619644/)).

## Utilisation
Allumer les enceintes et fermer l'application EDIFIER ConneX si elle tient la liaison BLE. Depuis la RC4, l’application lit automatiquement les réglages au démarrage ; le bouton Actualiser permet de relancer une lecture. Les commandes restent grisées tant que les valeurs ne sont pas confirmées. La sortie caisson conserve les trois niveaux documentés, sans émulation de réglages intermédiaires. La connexion de réglage ne choisit pas de sortie audio et ne crée pas d'appairage. Les listes et interrupteurs réagissent immédiatement à une action de l'utilisateur. Les curseurs de volume et d'égaliseur transmettent un réglage seulement après le relâchement ou 300 ms de pause au clavier/à la molette. Une confirmation protège les augmentations soudaines de volume (12 pas ou plus). Le moteur relit le volume immédiatement avant l'envoi ; si le volume réel est inférieur à celui approuvé et que l'augmentation devient importante, la commande est bloquée et la valeur réelle affichée. L'interface attend le résultat de la lecture ciblée après toute commande, et tente de relire la source audio ; les autres réglages restent ceux de leurs lectures précédentes. Actualiser permet une lecture complète. En cas d'échec BLE, l'application effectue au plus trois tentatives de connexion ou de lecture. Une écriture n'est jamais répétée automatiquement ; en cas d'erreur ATT, seule une lecture de contrôle est effectuée après reconnexion. Si elle ne confirme pas le réglage, l'application indique l'état réel relu ou conserve les commandes grisées jusqu'à une nouvelle lecture.
Le mode Custom autorise les corrections individuelles de l'égaliseur ; la fréquence lue est préservée. La liaison BLE identifiée et établie par l’application peut être réutilisée pendant 15 secondes après une opération réussie. Elle est libérée automatiquement à l’expiration de ce délai, en cas d’erreur ou à la fermeture de l’application. Aucun sondage ni envoi de commande en arrière-plan. Une seule opération simultanée. Appareil éteint/injoignable : aucun réglage affiché comme confirmé.
Aucune mise à jour de firmware, aucun reset, aucune commande de lecture audio, aucun arrêt forcé. Seul le firmware 2.5.1 permet les écritures ; les autres restent en lecture seule. La mise sous tension depuis la veille n'est pas implémentée.

## RC9 (application) et RC5 (widget) : coordination locale

Ces versions corrigent le conflit E1 : la version antérieure gardait le verrou de connexion pendant une liaison inactive, et un deuxième client local échouait immédiatement. La coexistence de l’application et du widget a été confirmée sur une enceinte M90 réelle le 30 décembre 2026 ; les deux RPM signés sont distribués ensemble sur COPR.

Un verrou Linux partagé, borné à 30 secondes d'attente par requête, protège l'opération complète, y compris la lecture de contrôle et les reconnexions. Le verrou de liaison BLE d'origine reste acquis de la découverte jusqu'à la déconnexion et à la fermeture D-Bus ; une liaison inactive est libérée en cas de demande concurrente. En l'absence d'autre client, l'optimisation de réutilisation courte demeure. Aucun sondage Bluetooth supplémentaire, aucun service à démarrer, aucune prise de contrôle d'une liaison externe. Si le délai d'accès expire avant la première écriture, aucun envoi n'a lieu ; après une écriture incertaine, seules des lectures peuvent être répétées, jamais l'écriture. Les garde-fous de volume et d'égaliseur restent actifs.

Le mécanisme utilise des verrous de fichiers privés dans le répertoire d'exécution de la session (pas de suppression arbitraire de fichier de verrou). Linux les libère même en cas d'arrêt brutal du processus. Si BlueZ conserve encore l'indication d'une liaison occupée, le prochain client attend sa libération puis peut signaler l'indisponibilité sans déconnecter un appareil appartenant à un autre client.

Lors de la mise à niveau, fermer l'ancienne application et recharger Plasma pour arrêter les anciens processus du widget. Les deux paquets sont conçus pour fonctionner ensemble ; l'ancienne entrée logicielle du widget utilise aussi la coordination quand le nouveau moteur est déjà installé et rechargé. EDIFIER ConneX et les télécommandes externes ne passent pas par ces verrous ; ne pas les utiliser en même temps. Chaque interface affiche les dernières valeurs qu'elle a effectivement relues, pas un état partagé en temps réel : cliquer Actualiser après une modification faite sur l'autre interface.

Les tests de coordination utilisent deux vrais processus Linux, le pont Qt/asyncio de l'application et le pont JSON du widget, avec liaison M90 simulée. Ils vérifient le passage de relais sans attendre l'expiration normale, la relecture après incident ATT avant l'opération suivante, l'absence de répétition d'une écriture, les arrêts forcés des deux clients, l'attente bornée, l'annulation et la protection du volume. La coexistence des deux interfaces a été confirmée sur le matériel réel. Les arrêts forcés et les défaillances BlueZ restent qualifiés en simulation, pas sur l’enceinte réelle ; aucune configuration Bluetooth du système n'est modifiée par les paquets.

## RC8 : lecture de contrôle plus rapide et source audio

Après un réglage indépendant, première vérification après 250 ms au lieu de 750 ms ; si la valeur est encore différente, nouvelle lecture unique (jamais de répétition de l’écriture). La source est relue lorsque possible. La rupture de connexion au cours d’une lecture secondaire ne fait pas perdre le réglage déjà effectivement relu ; les valeurs secondaires non confirmées sont indiquées comme non lues. L’égaliseur n’est pas interrogé si un profil prédéfini est confirmé. Les instabilités du lien BLE constatées sur le matériel restent à diagnostiquer ; ces changements ne les corrigent pas nécessairement.

## RC7 : réutilisation courte de la connexion BLE et détection de secours

Une liaison locale confirmée est conservée au plus 15 secondes d’inactivité, afin d’éviter la découverte et la reconnexion pour deux réglages successifs. Le moteur vérifie l’état BlueZ avant de réutiliser sa propre connexion. Il libère la liaison à la fermeture, à l’expiration ou en cas d’échec ; aucune écriture incertaine n’est répétée. En l’absence d’annonce après 8 secondes de scan filtré, une découverte LE générale de 12 secondes sert de secours, en gardant la vérification stricte du candidat M90. Dix tests simulés supplémentaires vérifient ces comportements. La stabilité sur les enceintes réelles reste à confirmer.

## RC6 : connexion GATT plus réactive et sécurité du volume

Détection et résolution GATT sondées toutes les 250 ms, introspections de caractéristiques parallèles, suppression de l'attente fixe de 800 ms après découverte du service. La première requête part dès l'abonnement aux notifications ; l'espacement des requêtes suivantes reste limité. Le signal de rupture de BlueZ interrompt les lectures en attente et précise la cause. Une hausse importante du volume est protégée par une lecture fraîche pour éviter les écarts après usage de la télécommande. Douze tests simulés supplémentaires vérifient ces comportements. La fiabilité sur le matériel réel reste à confirmer.

## RC5 : vérification plus rapide et connexion

Après un changement de volume, de niveau caisson ou d'un autre réglage indépendant, seule la valeur modifiée est relue ; après une modification de source ou de profil, les valeurs dépendantes (volume, profil, égaliseur) sont aussi relues si nécessaire. Les contrôles précédemment confirmés restent affichés. L'application ignore les appareils uniquement mémorisés dans le cache BlueZ en exigeant un RSSI durant la découverte ; elle attend brièvement la libération d'une liaison occupée sans la prendre à un autre client. Huit nouveaux tests simulés couvrent ces comportements. La fiabilité et le temps de réponse réel restent à confirmer sur le matériel.

## RC4 : lecture au démarrage

Une lecture initiale est déclenchée à l'ouverture de la fenêtre. Elle ne modifie aucun réglage et ne se répète pas quand la fenêtre est masquée puis affichée. Les listes de sélection indiquent « Non lu » avant la première lecture.

## RC3 : commandes directes

Suppression des boutons Appliquer et OK. Les valeurs chargées depuis l'enceinte ne déclenchent jamais de commande ; une opération est exécutée à la fois et le résultat est relu. Six nouveaux tests graphiques simulent les interactions utilisateur sans Bluetooth.

## RC2 : fiabilité des connexions

Attente de la résolution GATT, temporisation entre les requêtes et nouvelles tentatives de lecture bornées. Six tests simulés supplémentaires vérifient la reprise sur erreur ATT `0x0e`, y compris quand une commande a été reçue malgré l'erreur : jamais de nouvelle écriture automatique. La correction doit encore être validée sur une enceinte réelle.

## Vérification
Sur une enceinte M90 réelle (micrologiciel 2.5.1), en source optique, obtention réelle du nom, de la version, de la source, du volume et du profil via BLE. La coexistence de l'application RC9 et du widget RC5 a été confirmée par un essai utilisateur sur matériel le 30 décembre 2026. La qualification automatisée simule la liaison BLE, les écritures, l'égaliseur et les incidents ; elle ne constitue pas un essai exhaustif des réglages, niveaux de volume ou arrêts forcés sur une enceinte physique.

`python3 -m unittest discover -s tests -v`

`python3 -m edifier_m90.ui --demo` (simulation sans Bluetooth). `--smoke-test` pour le test graphique automatisé.

## Référence protocolaire
Implémentation indépendante du protocole documenté sur https://github.com/kralonur/edifier-speakers-ble/blob/main/docs/edifier-m90-ble.md (MIT). Remerciements à l'auteur pour ses mesures sur M90. Le contrôle BLE ne mesure pas la qualité acoustique ni le codec réellement négocié.

Les données privées, les adresses des appareils et les jetons ne figurent pas dans les sources. Licence MIT.
