# Fiche réflexe — contrôle terrain d’un prestataire (une page)

Office de l’Eau de Guyane — application « Fiches de contrôle terrain ». À imprimer ou à garder sur la tablette.

## La veille ou le matin

- [ ] Tablette chargée, application ouverte **avec une connexion** au moins une fois (mise à jour).
- [ ] L’autre tablette a travaillé depuis le dernier échange ? **« Recevoir un fichier »** (Échanges entre tablettes).
- [ ] Zone de la tournée préchargée sur la carte (Carte › « Précharger la zone affichée ») si la couverture réseau est faible.
- [ ] Fiches vierges papier de secours (fiche station › « Fiches vierges (PDF) »).

## Sur place : six gestes

| | Geste | Où |
|---|---|---|
| 1 | **Créer la tournée** : type, prestataire, date, stations dans l’ordre de passage → **« Démarrer la tournée »** (barre du bas). Contrôleurs, compartiments et préleveurs sont pré-remplis et modifiables ensuite. | Planning (prestations cochées) ou Stations › « Nouvelle tournée » |
| 2 | **Vérifier les informations reprises** (« repris de … ») : date, météo, niveau d’eau, contrôleurs, préleveurs. | Feuille Organisation (F2), fiche station (F1) |
| 3 | **Coter** chaque point : **C / P / NC / N/A** ; observation obligatoire pour P et NC ; photo si utile (« Prendre une photo » ou « Importer depuis la galerie »). | Feuilles de la station |
| 4 | **Gagner du temps** : « **Coter C les points restants** » en tête de section → décocher ce qui n’a pas été vérifié ou n’est pas conforme → « Coter C les points cochés ». Les points **majeurs (×2)** et les points **en alerte** se cotent toujours un par un. | Chaque section |
| 5 | **Ne rien oublier** : le bouton « **À renseigner** » (bas de l’écran) mène au point suivant sans réponse ; quand il affiche « Tout est renseigné », passer aux signatures. | Pied d’écran |
| 6 | **Clore** : « **Terminer et signer** » (l’heure de fin est prise à la signature) → « Faire signer le représentant » (ou « Refus / absence de signature », motif obligatoire) → « **Valider et verrouiller** » proposé aussitôt. | Onglet Signatures |

## Les bons réflexes

- **P ou NC** : décrire le constat factuellement ; « Créer un écart » si une action est attendue du prestataire.
- **Station suivante** : « Reprendre les réponses de la station précédente » complète les points encore vides (à vérifier sur place).
- **Alerte** (position GPS, température, étalonnage) : elle ne crée jamais d’écart seule ; « Créer un écart » ou « Ne pas retenir ».
- **Interruption** : onglet Infos › « Continuer plus tard » ; la tournée se reprend depuis l’accueil.
- **Collègue sur la même tablette** : « Changer d’agent » (en-tête) ; il « Rejoint la tournée » et ses saisies lui sont attribuées.
- **Tournée impossible** (crue, accès, report) : « Annuler la tournée », motif obligatoire.

## Au retour

- [ ] **« Envoyer à l’autre tablette »** (fichier `.oegct`) et, au bureau, **« Recevoir »** dans les outils Python (`oeg_bureau.py recevoir`).
- [ ] PDF si besoin : « Fiches de contrôle (PDF) », « Rapport d’audit détaillé (PDF) » (onglet Signatures).
