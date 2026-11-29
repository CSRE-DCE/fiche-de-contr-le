# Outils du bureau : archive centrale, synthèses Excel et sauvegardes

Ces outils servent **au bureau**, sur un **PC** (Windows, Mac ou Linux) ou sur une **tablette Android**. Ils lisent les fichiers d’échange que les tablettes s’envoient (`OEG-echange_….oegct`), les rangent dans une **archive centrale**, produisent des **classeurs Excel de synthèse** (notes sur 20, écarts par prestataire et par réseau…) et font les **sauvegardes**.

- **Rien à installer à part Python** (gratuit) : aucun autre logiciel, aucun compte, aucune connexion Internet pour les données.
- **Rien ne repart vers les tablettes** : le bureau lit les fichiers, il n’en produit jamais pour elles.
- Le **mot de passe d’échange de l’équipe** est demandé à chaque réception ; il n’est **jamais enregistré**.

## Sommaire

1. [En bref](#1-en-bref)
2. [Installation sur un PC Windows](#2-installation-sur-un-pc-windows)
3. [Installation sur une tablette Android](#3-installation-sur-une-tablette-android) (Pydroid 3, ou Termux)
4. [Côté tablettes : le bureau doit recevoir chaque fichier](#4-côté-tablettes--le-bureau-doit-recevoir-chaque-fichier)
5. [Usage quotidien](#5-usage-quotidien) : recevoir, synthèse Excel, état
6. [La sauvegarde du soir](#6-la-sauvegarde-du-soir) (et la restauration)
7. [Que faire si…](#7-que-faire-si)
8. [Sécurité](#8-sécurité)
9. [Pour les informaticiens](#9-pour-les-informaticiens)

---

## 1. En bref

1. Installez Python (une fois) et copiez le dossier des outils sur l’ordinateur.
2. Les tablettes partagent **chaque** fichier d’échange avec le bureau (en plus de l’autre tablette) : e-mail, Teams, clé USB…
3. Au bureau, déposez les fichiers reçus dans le dossier **`a_importer`**.
4. Lancez **`oeg_bureau.py`** : menu **1. Recevoir**, puis **2. Synthèse Excel**.
5. Chaque soir : menu **3. Sauvegarde** (ou sauvegarde programmée).

Le menu (le même partout) :

```text
  1. Recevoir les fichiers déposés dans « a_importer »
  2. Produire la synthèse Excel (toutes les tournées ou une période)
  3. Faire une sauvegarde de l’archive
  4. État de l’archive (tournées, réceptions par tablette, à examiner, refus)
  5. Restaurer une sauvegarde
  6. Programmer la sauvegarde chaque soir (instructions)
  7. Aide
  0. Quitter
```

Tapez le numéro puis **Entrée**.

---

## 2. Installation sur un PC Windows

### Installer Python (une seule fois)

1. Ouvrez <https://www.python.org/downloads/> et cliquez sur le bouton jaune **« Download Python 3.… »** (toute version **3.9 ou plus récente** convient).
2. Lancez le fichier téléchargé. **Sur la première fenêtre, cochez en bas « Add python.exe to PATH »**, puis cliquez sur **« Install Now »**. Acceptez la demande d’autorisation de Windows.
3. À la fin, cliquez sur **« Close »**.

> Si votre poste est géré par le service informatique et que l’installation est refusée, demandez-lui d’installer « Python 3 depuis python.org, avec Add python.exe to PATH ».

### Copier les outils

Les outils sont dans le dossier `tools/bureau` de ce dépôt (le fichier `oeg_bureau.py` et le dossier `oegbureau`).

1. Sur la page GitHub du dépôt, **« Code » › « Download ZIP »**, puis ouvrez le fichier ZIP téléchargé.
2. Copiez le dossier `fiche-de-contr-le-…\tools\bureau` dans **`Documents`** et renommez-le, par exemple, **`OEG-bureau`**. Vous obtenez :

```text
Documents\OEG-bureau\
    oeg_bureau.py      ← le programme (double-clic)
    oegbureau\         ← ses modules (ne pas toucher)
```

Le dossier de travail **`donnees-bureau`** (archive, fichiers reçus, photos, synthèses, sauvegardes) se crée tout seul à côté, au premier lancement.

### Lancer les outils

- **Double-cliquez sur `oeg_bureau.py`** : une fenêtre noire s’ouvre avec le menu. (Si Windows demande avec quel programme ouvrir le fichier : choisissez **Python**.)
- Ou bien : menu Démarrer › tapez **`cmd`** › **Invite de commandes**, puis :

```bat
cd %USERPROFILE%\Documents\OEG-bureau
python oeg_bureau.py
```

(Si « python n’est pas reconnu », tapez `py oeg_bureau.py`, ou réinstallez Python en cochant « Add python.exe to PATH ».)

**Mac / Linux** : Python 3 est souvent déjà présent. Dans le Terminal : `cd ~/Documents/OEG-bureau` puis `python3 oeg_bureau.py`.

---

## 3. Installation sur une tablette Android

### Avec Pydroid 3 (le plus simple)

1. Dans le **Play Store**, installez **« Pydroid 3 – IDE for Python 3 »** (gratuit).
2. Copiez le dossier des outils (`oeg_bureau.py` et le dossier `oegbureau`) dans la mémoire de la tablette, par exemple dans **`Documents/OEG-bureau`** : par câble USB depuis le PC, ou en téléchargeant le ZIP du dépôt sur la tablette puis en l’extrayant avec l’application **Fichiers**.
3. Ouvrez Pydroid 3 › menu **☰** › **« Open »** › `Documents/OEG-bureau/oeg_bureau.py`. **Autorisez l’accès aux fichiers** si Pydroid le demande.
4. Touchez le bouton **▶** (jaune) : le menu s’affiche dans la console. Tapez le numéro, puis **Entrée** sur le clavier.
5. Le dossier de travail est **`Documents/OEG-bureau/donnees-bureau`** : déposez les fichiers reçus dans `donnees-bureau/a_importer` avec l’application Fichiers ; le classeur Excel s’ouvre ensuite depuis `donnees-bureau/syntheses` (Excel, Google Sheets ou WPS Office).

> Dans la console de Pydroid, le mot de passe peut rester **visible** pendant la saisie : assurez-vous que personne ne regarde l’écran.

### Avec Termux (variante)

Termux (F-Droid) offre une vraie console Linux, utile pour programmer la sauvegarde :

```sh
pkg install python
termux-setup-storage                       # autoriser l'accès à la mémoire partagée
cd ~/storage/shared/Documents/OEG-bureau
python oeg_bureau.py
```

---

## 4. Côté tablettes : le bureau doit recevoir chaque fichier

« Envoyer à l’autre tablette » produit un fichier **incrémental** : il ne contient que **ce qui a changé depuis le dernier envoi**, et une tablette **ne renvoie pas** ce qu’elle a reçu de l’autre. Conséquence (vérifiée par les tests) : **si un fichier part seulement vers l’autre tablette, le bureau rate son contenu** — par exemple un écart créé ce jour-là — tant que la même donnée n’est pas modifiée à nouveau.

**La règle simple : chaque fichier envoyé par une tablette va AUSSI au bureau.** Au choix :

- **un e-mail à deux destinataires** : « Partager » › Gmail (ou Outlook), avec l’adresse du collègue **et** celle du bureau ;
- ou **« Enregistrer le fichier »** (il reste dans Téléchargements) : partagez-le à l’autre tablette (Quick Share), puis, le soir ou en fin de semaine, envoyez au bureau **tous** les fichiers `OEG-echange_…` de Téléchargements (e-mail, Teams, clé USB). L’ordre n’a aucune importance et un fichier reçu deux fois ne compte qu’une fois ;
- **en cas de doute ou d’oubli : « Tout envoyer »** vers le bureau (Échanges entre tablettes › Envoyer › « Tout envoyer ») depuis chaque tablette. C’est sans risque : ce que le bureau connaît déjà est ignoré. À faire aussi **la première fois**, pour que le bureau reçoive le référentiel (stations, prestataires, réseaux).

Le bureau **repère les oublis** : chaque tablette numérote son journal d’audit ; s’il manque des numéros, le menu **4. État** affiche « journal de « Tablette 2 » incomplet : demandez « Tout envoyer » à cette tablette ». Aucune modification de l’application n’est nécessaire.

> Gros fichier « Tout envoyer » (beaucoup de photos, plus de 20 Mo) : préférez une clé USB ou Quick Share vers un téléphone ou un PC, plutôt que « Envoyer sans les photos déjà envoyées », sinon le bureau n’aura pas ces photos (l’état les signale : « photos connues sans leur contenu »).

---

## 5. Usage quotidien

### Recevoir les fichiers des tablettes (menu 1)

1. Enregistrez les fichiers reçus (`OEG-echange_Tablette-1_2026-11-29_17h05.oegct`, ou `….oegct.txt`) dans **`donnees-bureau\a_importer`**.
2. Menu **1**, puis tapez le **mot de passe d’échange de l’équipe** (rien ne s’affiche pendant la frappe : c’est normal) et **Entrée**.
3. Pour chaque fichier, une ligne de compte rendu : « 1 nouvelle tournée (AUD-2026-010003), 3 photos ou documents, 25 entrées du journal ».

Ce que fait l’outil :

- il **vérifie tout le fichier avant d’écrire quoi que ce soit** (chiffrement, empreintes SHA-256 du contenu et de chaque photo) ;
- **mauvais mot de passe** : rien n’est modifié, le fichier reste dans `a_importer` ; le menu propose d’essayer un autre mot de passe (par exemple l’ancien, après un changement) ;
- **fichier altéré ou incomplet** : refusé, rien n’est modifié, le fichier est mis de côté dans `donnees-bureau\refuses` (demandez un nouvel envoi) ;
- **fichier déjà reçu** : « déjà reçu le … : rien à faire » ;
- chaque fichier intégré est **conservé tel quel** dans `donnees-bureau\recus` (archive non modifiable), puis retiré de `a_importer` ;
- les **photos, signatures et documents** sont rangés dans **`donnees-bureau\medias\AUD-2026-…`** (un dossier par tournée), avec la date, la nature et le nom de la photo ;
- une donnée **modifiée sur les deux tablettes sans échange entre elles** (par exemple la même tournée) est signalée **« à examiner »** : les deux versions sont gardées ; la version signée (sinon la plus récente) est utilisée dans les synthèses. Le signalement disparaît tout seul quand le bureau reçoit le fichier envoyé **après** un échange entre les deux tablettes.

### Produire la synthèse Excel (menu 2)

Menu **2**, puis la période (« Du », « Au », au format JJ/MM/AAAA ; laissez vide pour tout). Le classeur est créé dans **`donnees-bureau\syntheses\synthese_AAAA-MM-JJ_HHhMM.xlsx`**, avec un dossier `…_csv` contenant les mêmes tableaux en CSV (séparateur « ; »).

| Feuille | Contenu |
|---|---|
| **Tournées** | numéro, date, type, prestataire, réseau(x), stations, contrôleurs, statut, **note /20 et appréciation**, état et mode de calcul de la note, points, écarts (dont ouverts), « à examiner », date de signature, **sceau vérifié au bureau**, tablette(s) d’origine |
| **Notes par feuille** | pour chaque tournée : la tournée, le commun à la tournée, chaque station et chaque feuille (C, P, NC, N/A, points, note) |
| **Écarts** | numéro, tournée, criticité, statut, échéance, en retard, actions demandées et actions correctives |
| **Moyennes** | moyennes des **tournées signées** : ensemble, par prestataire, par réseau, prestataire × réseau (comme le tableau de bord de l’application) |
| **Stations contrôlées** | une ligne par station : tournées, dernière tournée, note de la station à la dernière tournée signée |
| **Informations** | date, période, mode de calcul des notes |

**Les notes** : pour une tournée **signée**, c’est la note **figée à la signature** (enregistrée dans la tournée, avec les seuils de ce jour-là) ; pour une tournée non signée, la note **provisoire**, recalculée par l’outil **exactement comme l’application** (règles validées par l’OEG : C = 1, P = 0,5, NC = 0, N/A non compté, points majeurs × 2). La colonne « Calcul de la note » l’indique ; si des données manquent au bureau (station inconnue, par exemple), elle indique « approximative » et pourquoi.

**« Sceau vérifié au bureau » = Oui** : le contenu de la tournée signée est identique à celui qui a été signé (empreinte recalculée au bureau).

### Vérifier l’état (menu 4)

- **Tournées** (signées, en cours, annulées), fichiers reçus, fichiers en attente ;
- **dernières réceptions par tablette** et **journal d’audit** de chaque tablette : « complet » ou « incomplet » (fichier jamais transmis : demandez « Tout envoyer ») ;
- **données à examiner**, avec les deux versions (tablette, date, agent) ;
- **fichiers refusés** et leur motif.

---

## 6. La sauvegarde du soir

Menu **3**. La sauvegarde est un fichier ZIP daté dans **`donnees-bureau\sauvegardes`** : `sauvegarde-oeg-bureau_2026-11-29_18h30.zip`. Elle contient la base, les fichiers reçus, les photos et un manifeste d’empreintes. Les **14 dernières** sont gardées (les plus anciennes sont supprimées).

- **Chiffrée ou non** : l’outil le demande. Choisissez **chiffrée** (avec le mot de passe d’échange) pour une sauvegarde qui quitte le bureau (clé USB, envoi) : fichier `….zip.oegsauv`, illisible sans le mot de passe.
- **Copiez régulièrement une sauvegarde hors de l’ordinateur** (clé USB rangée ailleurs, lecteur réseau de l’OEG).

### Programmer la sauvegarde chaque soir

Le menu **6** affiche les commandes **adaptées à votre ordinateur** (chemins compris). En résumé :

- **PC Windows** : Invite de commandes, puis la commande `schtasks /Create /SC DAILY /ST 18:30 /TN "OEG sauvegarde du bureau" /TR …` affichée par le menu 6 ; ou, à la souris : **Planificateur de tâches** › « Créer une tâche de base » › « Tous les jours », 18:30 › « Démarrer un programme » : programme = `python.exe` (chemin affiché), arguments = `"…\oeg_bureau.py" sauvegarde`. L’ordinateur doit être allumé à l’heure choisie.
- **Mac / Linux** : `crontab -e`, ligne `30 18 * * * python3 …/oeg_bureau.py sauvegarde`.
- **Tablette** : avec **Pydroid 3**, pas de programmation : faites le menu 3 chaque soir ; avec **Termux** : `pkg install cronie termux-services`, `sv-enable crond`, puis `crontab -e` ; ou l’application **Termux:Tasker**.

La sauvegarde programmée **n’est pas chiffrée** (aucun mot de passe n’est enregistré) : elle reste sur l’ordinateur ou le lecteur réseau. Un fichier `journal-sauvegardes.txt` dans le dossier des sauvegardes en garde la trace.

### Restaurer une sauvegarde (menu 5)

Indiquez le fichier de sauvegarde et un **dossier vide** (proposé : `donnees-bureau-restauree-<date>`). L’outil vérifie le chiffrement, chaque empreinte et la base avant de restaurer ; il ne restaure **jamais par-dessus** une archive existante. Pour travailler ensuite sur la copie restaurée : `python oeg_bureau.py --dossier "<dossier restauré>"`, ou renommez-la en `donnees-bureau` (après avoir mis l’ancienne de côté).

---

## 7. Que faire si…

| Message | Que faire |
|---|---|
| « mot de passe d’échange incorrect » | Vérifiez le mot de passe (majuscules, accents). Après un changement du mot de passe d’échange, les anciens fichiers demandent l’**ancien** : le menu propose d’essayer un autre mot de passe. Le fichier attend dans `a_importer`. |
| « fichier altéré ou incomplet » / « empreinte d’intégrité incorrecte » | Le fichier a été abîmé (transfert interrompu, pièce jointe tronquée) ou modifié : demandez un nouvel envoi à la tablette. |
| « journal de « Tablette … » incomplet » | Un fichier de cette tablette n’est jamais arrivé au bureau : sur la tablette, « Tout envoyer », puis transmettez le fichier au bureau. |
| « à examiner » | Une même donnée a été modifiée sur les deux tablettes sans échange entre elles : faites un échange entre les deux tablettes (l’application fusionne les saisies), puis envoyez le fichier suivant au bureau. Si le signalement reste (la fusion a donné raison à l’une des tablettes, rien n’est reparti), un « Tout envoyer » de la tablette qui a reçu en dernier le règle. |
| « photos connues sans leur contenu » | Le fichier est parti sans les photos : « Tout envoyer » avec les photos (clé USB ou Quick Share si le fichier est gros). |
| C’est lent (gros fichiers) | Le déchiffrement en Python pur traite quelques Mo par seconde : patientez. Sur un PC, l’informaticien peut installer le paquet facultatif `cryptography` (`python -m pip install cryptography`) : l’outil s’en sert alors automatiquement. |
| « python n’est pas reconnu » | Réinstallez Python en cochant « Add python.exe to PATH », ou utilisez `py` au lieu de `python`. |

---

## 8. Sécurité

- **Mot de passe d’échange** : demandé à chaque réception, **jamais enregistré** par l’outil (ni sur le disque, ni dans la base, ni dans les synthèses). Ne l’écrivez pas dans un fichier, ni dans l’e-mail qui transporte un fichier.
- **L’archive du bureau n’est pas chiffrée** sur l’ordinateur (base, photos, synthèses) : elle contient les tournées et les noms des agents. Protégez la session Windows par un mot de passe, rangez `donnees-bureau` sur un disque protégé (BitLocker, lecteur réseau à accès restreint), ne la mettez **jamais** dans un dossier partagé publiquement ni dans le dépôt GitHub public (le dossier `tools/bureau/donnees-bureau*` est exclu par `.gitignore`).
- Les **fichiers reçus** conservés dans `recus` restent chiffrés (mot de passe d’échange) ; les **sauvegardes chiffrées** aussi (AES-256-GCM, clé dérivée du mot de passe par PBKDF2-SHA256, 310 000 itérations, comme les tablettes).
- **Tablette perdue** : changez le mot de passe d’échange sur les tablettes ; au bureau, saisissez le nouveau pour les nouveaux fichiers (l’ancien reste nécessaire pour les fichiers antérieurs).
- L’outil **n’envoie rien** : ni vers les tablettes, ni vers Internet.

---

## 9. Pour les informaticiens

### Commandes

```sh
python oeg_bureau.py                                   # menu interactif
python oeg_bureau.py recevoir [FICHIER…]               # a_importer (ou fichiers donnés, copiés sans être retirés)
python oeg_bureau.py synthese [--du 2026-09-01] [--au 2026-12-31] [--sortie DOSSIER]
python oeg_bureau.py sauvegarde [--chiffrer] [--garder 14] [--vers DOSSIER] [--instructions]
python oeg_bureau.py restaurer FICHIER [--vers DOSSIER_VIDE]
python oeg_bureau.py etat
python oeg_bureau.py aide
```

Options générales : `--dossier DOSSIER` (dossier de travail ; sinon variable `OEG_BUREAU_DOSSIER`, sinon `donnees-bureau` à côté du programme) ; `--mot-de-passe-stdin` (mot de passe lu sur la première ligne de l’entrée standard, pour les scripts et les tests — ne laissez jamais le mot de passe dans un fichier). Variable `OEG_BUREAU_PUR=1` : AES-GCM en Python pur même si `cryptography` est installé. Codes de sortie : 0 (succès), 1 (fichier refusé, erreur), 2 (option invalide).

### Dossier de travail

```text
donnees-bureau/
  archive.sqlite     base SQLite : fichiers reçus, versions de chaque donnée, données retenues, conflits,
                     journal d'audit des tablettes, médias, refus, opérations du bureau
  a_importer/        fichiers à recevoir
  recus/AAAA-MM/     copie exacte (lecture seule) de chaque fichier intégré : AAAA-MM-JJ_<empreinte>_<nom>
  refuses/           fichiers altérés ou illisibles mis de côté
  medias/<AUD-…>/    photos, signatures, documents (stations/<code>, logo, autres)
  syntheses/         synthese_<date>[_du_…_au_…].xlsx et dossier _csv
  sauvegardes/       sauvegarde-oeg-bureau_<date>.zip[.oegsauv], journal-sauvegardes.txt
```

### Fonctionnement

- **Bibliothèque standard seulement** (Python 3.9+) : `sqlite3`, `zipfile`, `hashlib`, `gzip`, `json`, `csv`.
- **Format** : celui de `js/app/exchange-file.js` (voir [DEVELOPPEMENT.md, section 10](DEVELOPPEMENT.md#10-échanges-entre-tablettes-par-fichier)) et les anciens paquets JSON. **AES-256-GCM en Python pur** (`tools/bureau/oegbureau/crypto.py`) : AES par tables pour un bloc, mode compteur calculé « par octets » sur des milliers de blocs à la fois (`bytes.translate`, entiers Python), GHASH par tables de 16 bits ; quelques Mo/s. Vérifié sur les vecteurs officiels (FIPS 197, spécification GCM / NIST) et sur des fichiers produits par l’application. Le paquet `cryptography`, s’il est installé et fonctionne, sert d’accélérateur. PBKDF2 : `hashlib.pbkdf2_hmac`.
- **Empreintes** : JSON identique à `JSON.stringify` / `canonicalJSON` (`oegbureau/jsjson.py` : nombres comme JavaScript, clés triées en unités UTF-16) ; empreinte du corps, de chaque média, du journal d’audit (chaînage) et du **sceau** des tournées signées (`auditContent`).
- **Versions** (`oegbureau/archive.py`) : vecteurs `_vv` comme `planEntity` (`js/domain/exchange.js`) — plus ancienne ou identique ignorée, plus récente retenue, concurrentes toutes gardées « à examiner » (sans fusion : c’est le rôle des tablettes) ; historique de toutes les versions retenues.
- **Notes** (`oegbureau/notes.py`) : portage fidèle de `grading.js`, de la grille effective (`expandGrid`, conditions, tournées mixtes) et des portées de `summary.js` ; note figée à la signature reprise telle quelle (`resolveGrades`).
- **Tests** : `tests/test_outils_bureau.py` (dans `python -m pytest -q`) : vecteurs NIST et RFC, fichiers produits par l’application dans Chromium (tournée avec photo, signature et écart ; tournée mixte), notes identiques à l’application, mauvais mot de passe, fichier altéré, double réception, versions concurrentes de deux tablettes, fichier manquant puis « Tout envoyer », Excel (XML, openpyxl et LibreOffice s’ils sont présents), menu en console, sauvegarde et restauration.
