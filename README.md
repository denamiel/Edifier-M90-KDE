# Edifier M90 KDE

Télécommande indépendante, locale et non affiliée à Edifier. Préversion 0.1.0-rc.2, destinée à Fedora KDE Plasma 6 (Wayland) et à l'enceinte M90. Qt 6/PySide6, BlueZ D-Bus, aucun compte, aucun service en ligne.

## Installation sur Fedora 45 (x86_64)

Les préversions sont distribuées dans [COPR](https://copr.fedorainfracloud.org/coprs/pdenams/Edifier-M90-KDE/).

```bash
sudo dnf copr enable pdenams/Edifier-M90-KDE
sudo dnf install --refresh edifier-m90-kde
```

Lancer **Edifier M90 KDE** depuis le menu des applications KDE. Les futures mises à jour seront distribuées par le même dépôt (`sudo dnf upgrade`).

La [construction Fedora 45 nº 11603056](https://copr.fedorainfracloud.org/coprs/pdenams/Edifier-M90-KDE/build/11603056/) a réussi les neuf tests de protocole et le test graphique Qt en simulation. Le paquet est présent dans les métadonnées du dépôt. Les changements de réglage sur le matériel réel restent à valider.

## Utilisation
Allumer les enceintes, fermer l'application EDIFIER ConneX si elle tient la liaison BLE, puis cliquer sur Actualiser. La connexion de réglage ne choisit pas de sortie audio et ne crée pas d'appairage. Les paramètres n'évoluent que lorsqu'on clique sur Appliquer. Une confirmation protège les changements de volume et de source. L'interface attend le résultat de la lecture après toute commande. En cas d'échec BLE, la RC2 effectue au plus trois tentatives de connexion ou de lecture. Une écriture n'est jamais répétée automatiquement ; en cas d'erreur ATT, seule une lecture de contrôle est effectuée après reconnexion. Si elle ne confirme pas le réglage, l'application indique l'état réel relu ou conserve les commandes grisées jusqu'à une nouvelle lecture.
Le mode Custom autorise les corrections individuelles de l'égaliseur ; la fréquence lue est préservée. La liaison BLE est fermée après chaque opération. Une seule opération simultanée. Appareil éteint/injoignable : aucun réglage affiché comme confirmé.
Aucune mise à jour de firmware, aucun reset, aucune commande de lecture audio, aucun arrêt forcé. Seul le firmware 2.5.1 permet les écritures ; les autres restent en lecture seule. La mise sous tension depuis la veille n'est pas implémentée.

## RC2 : fiabilité des connexions

Attente de la résolution GATT, temporisation entre les requêtes et nouvelles tentatives de lecture bornées. Six tests simulés supplémentaires vérifient la reprise sur erreur ATT `0x0e`, y compris quand une commande a été reçue malgré l'erreur : jamais de nouvelle écriture automatique. La correction doit encore être validée sur une enceinte réelle.

## Vérification
Sur une enceinte M90 réelle (micrologiciel 2.5.1), en source optique, obtention réelle du nom, de la version, de la source, du volume et du profil via BLE ; aucune écriture de réglage réelle effectuée. Les tests de la préversion simulent les écritures. L'égaliseur et les options supplémentaires doivent encore être validés sur le matériel.

`python3 -m unittest discover -s tests -v`

`python3 -m edifier_m90.ui --demo` (simulation sans Bluetooth). `--smoke-test` pour le test graphique automatisé.

## Référence protocolaire
Implémentation indépendante du protocole documenté sur https://github.com/kralonur/edifier-speakers-ble/blob/main/docs/edifier-m90-ble.md (MIT). Remerciements à l'auteur pour ses mesures sur M90. Le contrôle BLE ne mesure pas la qualité acoustique ni le codec réellement négocié.

Les données privées, les adresses des appareils et les jetons ne figurent pas dans les sources. Licence MIT.
