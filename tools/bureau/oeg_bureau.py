#!/usr/bin/env python3
"""Outils du bureau — Fiches de contrôle terrain (Office de l'Eau de Guyane).

Point d'entrée unique, en Python 3.9+ et bibliothèque standard seulement (PC Windows, Mac, Linux, tablette Android
avec Pydroid 3 ou Termux) :

    python oeg_bureau.py                  menu interactif (en français)
    python oeg_bureau.py recevoir         reçoit les fichiers déposés dans « a_importer » (.oegct des tablettes)
    python oeg_bureau.py synthese         classeur Excel + CSV (option --du AAAA-MM-JJ --au AAAA-MM-JJ)
    python oeg_bureau.py sauvegarde       sauvegarde datée de l'archive (--chiffrer, --garder N, --vers DOSSIER,
                                          --instructions : programmer la sauvegarde chaque soir)
    python oeg_bureau.py restaurer F      restaure une sauvegarde dans un dossier vide (--vers DOSSIER)
    python oeg_bureau.py etat             contenu de l'archive, réceptions par tablette, conflits, fichiers refusés
    python oeg_bureau.py aide             mode d'emploi

Dossier de travail : --dossier DOSSIER, sinon variable OEG_BUREAU_DOSSIER, sinon « donnees-bureau » à côté de ce
programme. Le mot de passe d'échange de l'équipe est demandé à chaque réception (saisie masquée) et n'est JAMAIS
enregistré. Rien n'est jamais renvoyé vers les tablettes. Guide : docs/OUTILS-BUREAU.md.
"""
import argparse
import datetime
import getpass
import hashlib
import os
import sys
import warnings

ICI = os.path.dirname(os.path.abspath(__file__))
if ICI not in sys.path:
    sys.path.insert(0, ICI)

from oegbureau import archive as arch          # noqa: E402
from oegbureau import crypto, echange, sauvegarde, synthese  # noqa: E402

VERSION = '1.0'
TITRE = 'OEG — outils du bureau (fiches de contrôle terrain)'


def _console():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors='replace')
        except Exception:
            pass


def dossier_par_defaut():
    return os.environ.get('OEG_BUREAU_DOSSIER') or os.path.join(ICI, arch.DOSSIER_DEFAUT)


class Saisie:
    """Questions posées à l'agent (console) ; mot de passe lu sur l'entrée standard avec --mot-de-passe-stdin."""

    def __init__(self, stdin_password=False, interactif=True):
        self.stdin_password = stdin_password
        self.interactif = interactif
        self._stdin_used = False

    def mot_de_passe(self, invite='Mot de passe d’échange de l’équipe (rien ne s’affiche, c’est normal) : '):
        if self.stdin_password:
            if self._stdin_used:
                return None
            self._stdin_used = True
            line = sys.stdin.readline()
            return line.rstrip('\r\n') or None
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            try:
                return getpass.getpass(invite)
            except (EOFError, KeyboardInterrupt):
                print()
                return None
            except Exception:
                print('(sur cet appareil, la saisie restera visible)')
                try:
                    return input(invite)
                except EOFError:
                    return None

    def question(self, invite, defaut=''):
        if not self.interactif:
            return defaut
        try:
            r = input(invite).strip()
        except EOFError:
            return defaut
        return r or defaut

    def oui(self, invite, defaut=False):
        r = self.question(invite + (' (O/n) ' if defaut else ' (o/N) '), 'o' if defaut else 'n')
        return r.lower().startswith(('o', 'y'))


def _ligne(c='─', n=72):
    return c * n


def _pl(n, un, plusieurs):
    return '%d %s' % (n, un if n <= 1 else plusieurs)


# ---------------------------------------------------------------------------------------------------------------
# Recevoir
# ---------------------------------------------------------------------------------------------------------------
def recevoir(a, saisie, fichiers=None):
    """Reçoit les fichiers (par défaut : ceux d'« a_importer ») ; retourne le code de sortie (0 : tout est reçu)."""
    copie = bool(fichiers)
    fichiers = [os.path.abspath(f) for f in fichiers] if fichiers else a.fichiers_en_attente()
    if not fichiers:
        print('Aucun fichier à recevoir.')
        print('Déposez les fichiers reçus des tablettes (OEG-echange_….oegct, ou ….oegct.txt) dans :')
        print('  ' + a.chemin('a_importer'))
        return 0
    print('%s à recevoir :' % _pl(len(fichiers), 'fichier', 'fichiers'))
    for f in fichiers:
        print('  • ' + os.path.basename(f))
    nouveaux = [f for f in fichiers if not a.deja_recu(_sha_file(f))]
    mdp = None
    if nouveaux:
        mdp = saisie.mot_de_passe()
        if not mdp:
            print('Aucun mot de passe saisi : rien n’a été reçu.')
            return 1
    if crypto.accelerateur() == 'python':
        gros = sum(os.path.getsize(f) for f in nouveaux)
        if gros > 5 * 1024 * 1024:
            print('(gros fichiers : le déchiffrement en Python pur peut prendre jusqu’à une minute, patientez…)')
    final = {}                                     # dernier compte rendu de chaque fichier
    erreurs = 0
    for f in fichiers:
        print(_ligne())
        print(os.path.basename(f))
        try:
            b = a.recevoir_fichier(f, mdp, supprimer_source=not copie)
        except Exception as e:                     # erreur imprévue : la transaction est annulée
            print('  ERREUR inattendue (%s : %s) : rien n’a été modifié pour ce fichier.' % (type(e).__name__, e))
            erreurs += 1
            continue
        final[f] = b
        print('  → ' + arch.resume(b))
        if b['statut'] == 'refuse' and b.get('deplace_vers'):
            print('  Fichier mis de côté dans « %s ». Demandez un nouvel envoi à la tablette.' % b['deplace_vers'])
    mdp_refuse = lambda: [f for f, b in final.items() if b['statut'] == 'refuse' and b['code'] in ('password', 'password-backup')]
    while mdp_refuse() and saisie.interactif and saisie.oui('\n%s non ouvert(s) avec ce mot de passe. Essayer un autre mot de passe (ancien mot de passe d’échange par exemple) ?' % _pl(len(mdp_refuse()), 'fichier', 'fichiers')):
        autre = saisie.mot_de_passe('Autre mot de passe : ')
        if not autre:
            break
        for f in mdp_refuse():
            final[f] = a.recevoir_fichier(f, autre, autre, supprimer_source=not copie)
            print('%s → %s' % (os.path.basename(f), arch.resume(final[f])))
    print(_ligne('═'))
    res = list(final.values())
    ok = sum(1 for r in res if r['statut'] == 'integre')
    dup = sum(1 for r in res if r['statut'] == 'deja_recu')
    ref = sum(1 for r in res if r['statut'] == 'refuse')
    print('Bilan : %s, %s, %s%s.' % (_pl(ok, 'fichier intégré', 'fichiers intégrés'), _pl(dup, 'déjà reçu', 'déjà reçus'), _pl(ref, 'refusé', 'refusés'),
                                    ', %s' % _pl(erreurs, 'erreur', 'erreurs') if erreurs else ''))
    if mdp_refuse():
        print('Les fichiers non ouverts restent dans « a_importer » : relancez « Recevoir » avec le bon mot de passe.')
    codes = 1 if ref or erreurs else 0
    avertissements(a)
    return codes


def _sha_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for blk in iter(lambda: f.read(1 << 20), b''):
            h.update(blk)
    return h.hexdigest()


def avertissements(a):
    """Rappels après une réception : journal incomplet (fichier jamais transmis), conflits à examiner."""
    for j in a.journal_par_tablette():
        if j['manquants']:
            plages = ', '.join(('n° %d' % x if x == y else 'n° %d à %d' % (x, y)) for x, y in j['manquants'][:6])
            print('⚠ Journal de « %s » incomplet (%s) : au moins un fichier de cette tablette n’a pas été transmis au bureau.' % (j['nom'], plages))
            print('  → Sur « %s » : Échanges entre tablettes › Envoyer › « Tout envoyer », puis partagez le fichier au bureau.' % j['nom'])
        if j['invalides'] or j['ruptures']:
            print('⚠ Journal de « %s » : %s à vérifier (empreinte ou chaînage incorrect).' % (j['nom'], _pl(j['invalides'] + j['ruptures'], 'entrée', 'entrées')))
    sans = a.medias_sans_contenu()
    if sans:
        print('⚠ %s connu(s) sans leur contenu (fichier envoyé sans les photos) : demandez « Tout envoyer » AVEC les photos (Quick Share ou clé USB si le fichier est gros).' % _pl(len(sans), 'photo ou document', 'photos ou documents'))
    n = a.db.execute('SELECT COUNT(*) FROM conflits WHERE resolu_le IS NULL').fetchone()[0]
    if n:
        print('⚠ %s « à examiner » (modifications faites sur deux tablettes sans échange entre elles) : voir « État ».' % _pl(n, 'donnée', 'données'))


# ---------------------------------------------------------------------------------------------------------------
# Synthèse, sauvegarde, état
# ---------------------------------------------------------------------------------------------------------------
def _date(s):
    if not s:
        return None
    s = s.strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError('date non reconnue : « %s » (attendu : JJ/MM/AAAA ou AAAA-MM-JJ)' % s)


def faire_synthese(a, du=None, au=None, sortie=None):
    r = synthese.ecrire(a, du, au, sortie)
    t = r['tables']
    print('Synthèse produite : %s, %s.' % (_pl(len(t['Tournées']) - 1, 'tournée', 'tournées'), _pl(len(t['Écarts']) - 1, 'écart', 'écarts')))
    print('  Excel : ' + r['xlsx'])
    print('  CSV   : ' + os.path.dirname(r['csv'][0]) + os.sep)
    exam = sum(1 for row in t['Tournées'][1:] if row[20] == 'Oui')
    if exam:
        print('  ⚠ %s « à examiner » (colonne « À examiner ») : voir « État ».' % _pl(exam, 'tournée', 'tournées'))
    return r


def faire_sauvegarde(a, saisie, chiffrer=False, garder=14, vers=None):
    mdp = None
    if chiffrer:
        mdp = saisie.mot_de_passe('Mot de passe d’échange (chiffrement de la sauvegarde) : ')
        if not mdp:
            print('Aucun mot de passe : sauvegarde annulée.')
            return None
    r = sauvegarde.sauvegarder(a, vers, chiffrer, mdp, garder)
    taille = r['taille'] / (1024 * 1024)
    print('Sauvegarde %s : %s (%.1f Mo, %s).' % ('chiffrée' if r['chiffree'] else 'non chiffrée', r['chemin'], taille, _pl(r['fichiers'], 'fichier', 'fichiers')))
    for p in r['supprimees']:
        print('  ancienne sauvegarde supprimée (%d gardées) : %s' % (garder, os.path.basename(p)))
    try:
        with open(os.path.join(os.path.dirname(r['chemin']), 'journal-sauvegardes.txt'), 'a', encoding='utf-8') as f:
            f.write('%s  %s  %.1f Mo%s\n' % (datetime.datetime.now().strftime('%d/%m/%Y %H:%M'), os.path.basename(r['chemin']), taille, '  (chiffrée)' if r['chiffree'] else ''))
    except OSError:
        pass
    print('Pensez à copier régulièrement une sauvegarde hors de cet ordinateur (clé USB, lecteur réseau de l’OEG).')
    return r


def instructions_programmation(dossier):
    exe = sys.executable or 'python'
    prog = os.path.abspath(__file__)
    dos = '' if os.path.abspath(dossier) == os.path.abspath(os.path.join(ICI, arch.DOSSIER_DEFAUT)) else ' --dossier "%s"' % os.path.abspath(dossier)
    # (option placée avant la commande : « oeg_bureau.py --dossier … sauvegarde »)
    return '\n'.join([
        'PROGRAMMER LA SAUVEGARDE CHAQUE SOIR',
        _ligne(),
        'PC Windows (Planificateur de tâches) — le plus simple : ouvrez « Invite de commandes » et collez :',
        '',
        '  schtasks /Create /SC DAILY /ST 18:30 /TN "OEG sauvegarde du bureau" /TR "\\"%s\\" \\"%s\\"%s sauvegarde"' % (exe, prog, dos.replace('"', '\\"')),
        '',
        '  (vérification : schtasks /Query /TN "OEG sauvegarde du bureau" ; suppression : schtasks /Delete /TN "OEG sauvegarde du bureau" ;',
        '  commande refusée car trop longue — plus de 261 caractères après /TR — : utilisez la méthode à la souris ci-dessous)',
        '  Ou à la souris : Planificateur de tâches › Créer une tâche de base › « Tous les jours » 18:30 ›',
        '  « Démarrer un programme » : programme « %s », arguments « "%s"%s sauvegarde ».' % (exe, prog, dos),
        '  L’ordinateur doit être allumé à l’heure choisie (sinon cochez « Exécuter la tâche dès que possible… »).',
        '',
        'Mac / Linux : crontab -e, puis la ligne :',
        '  30 18 * * * "%s" "%s"%s sauvegarde' % (exe, prog, dos),
        '',
        'Tablette Android :',
        '  • Pydroid 3 : pas de programmation automatique ; chaque soir, menu « 3. Faire une sauvegarde ».',
        '  • Termux : pkg install cronie termux-services, puis sv-enable crond et crontab -e avec la ligne ci-dessus ;',
        '    ou l’application Termux:Tasker (script dans ~/.termux/tasker/) déclenché par Tasker à heure fixe.',
        '',
        'La sauvegarde programmée n’est pas chiffrée (aucun mot de passe enregistré) : elle reste sur cet ordinateur ou',
        'sur le lecteur réseau de l’OEG. Pour emporter une sauvegarde (clé USB), faites une sauvegarde CHIFFRÉE à la main.',
    ])


def afficher_etat(a):
    e = a.etat()
    t = e['tournees']
    print(TITRE)
    print('Dossier de travail : ' + e['dossier'])
    print(_ligne('═'))
    print('Tournées : %d (signées : %d, en cours : %d, annulées : %d%s) ; écarts : %d ; agents : %d ; photos et documents : %d.' % (
        t['total'], t['signees'], t['en_cours'], t['annulees'], ', supprimées : %d' % t['supprimees'] if t['supprimees'] else '',
        e['entites'].get('deviation', 0), e['entites'].get('user', 0), e['medias']))
    print('Fichiers reçus : %d ; en attente dans « a_importer » : %d%s' % (e['fichiers'], len(e['en_attente']), (' (' + ', '.join(e['en_attente'][:5]) + ')') if e['en_attente'] else ''))
    if e['medias_sans_contenu']:
        print('⚠ %s sans leur contenu : demandez « Tout envoyer » avec les photos.' % _pl(len(e['medias_sans_contenu']), 'photo ou document connu', 'photos ou documents connus'))
    print(_ligne())
    print('DERNIÈRES RÉCEPTIONS PAR TABLETTE')
    if not e['tablettes']:
        print('  (aucun fichier reçu pour l’instant)')
    for tb in e['tablettes']:
        print('  • %s%s : %s ; dernier fichier créé le %s, reçu au bureau le %s' % (
            tb['nom'] or 'appareil inconnu', ' (n° %s)' % tb['no'] if tb['no'] else '', _pl(tb['fichiers'], 'fichier reçu', 'fichiers reçus'),
            _fr(tb['dernier_envoi']), arch.fr_local(tb['dernier_recu']) or '?'))
    for j in e['journal']:
        if j['manquants']:
            plages = ', '.join(('n° %d' % x if x == y else 'n° %d à %d' % (x, y)) for x, y in j['manquants'][:6])
            print('    ⚠ journal de « %s » incomplet (%s) : demandez « Tout envoyer » à cette tablette.' % (j['nom'], plages))
        else:
            print('    journal de « %s » : %s, complet (n° %s à %s)%s.' % (j['nom'], _pl(j['entrees'], 'entrée', 'entrées'), j['premier'], j['dernier'],
                                                                        ' — ⚠ %d entrée(s) à vérifier' % (j['invalides'] + j['ruptures']) if j['invalides'] or j['ruptures'] else ''))
    print(_ligne())
    print('À EXAMINER (données modifiées sur deux tablettes sans échange entre elles)')
    if not e['conflits']:
        print('  aucune')
    for c in e['conflits']:
        print('  • %s « %s » (signalé le %s) :' % ({'audit': 'tournée', 'deviation': 'écart', 'site': 'station', 'user': 'agent'}.get(c['type'], c['type']), c['libelle'], arch.fr_local(c['detecte_le'])))
        for v in c['versions']:
            print('      – version de %s, modifiée le %s par %s%s (fichier %s)' % (v['tablette'] or '?', _fr(v['modifie_le']), v['par'] or '?', ', SIGNÉE' if v['signee'] else '', v['fichier']))
        print('    → Faites un échange entre les deux tablettes (l’application fusionne les saisies), puis envoyez au bureau.')
    print(_ligne())
    print('FICHIERS REFUSÉS')
    if not e['refus']:
        print('  aucun')
    for r in e['refus']:
        print('  • %s — %s (%s, %s)%s' % (r['nom'], r['motif'], arch.fr_local(r['derniere']), _pl(r['tentatives'], 'tentative', 'tentatives'),
                                         ' — mis de côté : ' + r['deplace_vers'] if r['deplace_vers'] else ''))
    print(_ligne('═'))
    return e


def _fr(iso):
    d = arch.heure_guyane(iso)
    return d.strftime('%d/%m/%Y %H:%M') if d else (iso or '?')


AIDE = """MODE D’EMPLOI (détails : docs/OUTILS-BUREAU.md)

1. Recevoir : déposez les fichiers reçus des tablettes (Quick Share, e-mail, Teams, clé USB…) dans le dossier
   « a_importer » du dossier de travail, puis menu 1 (ou : python oeg_bureau.py recevoir). Le mot de passe
   d’échange de l’équipe est demandé ; il n’est jamais enregistré. Chaque fichier est vérifié en entier ; un
   fichier altéré ou au mauvais mot de passe est refusé sans rien modifier. Recevoir deux fois le même fichier
   ne change rien. Les photos sont rangées dans « medias/<numéro de tournée> ».
2. Synthèse : menu 2 (ou : python oeg_bureau.py synthese --du 01/09/2026 --au 31/12/2026). Le classeur Excel et
   les CSV sont dans « syntheses ».
3. Sauvegarde : menu 3 chaque soir (ou programmée : python oeg_bureau.py sauvegarde --instructions).
4. État : menu 4 — tournées, dernières réceptions par tablette, journal incomplet (fichier jamais transmis :
   demandez « Tout envoyer » à la tablette), données « à examiner », fichiers refusés.

IMPORTANT côté tablettes : l’envoi est INCRÉMENTAL (seulement ce qui a changé depuis le dernier envoi). Le bureau
doit donc recevoir CHAQUE fichier envoyé par CHAQUE tablette : partagez le même fichier à l’autre tablette ET au
bureau (« Enregistrer le fichier », puis partage du fichier enregistré aux deux ; ou un e-mail aux deux). En cas de
doute ou d’oubli : « Tout envoyer » vers le bureau (sans risque : rien n’est jamais compté deux fois)."""


# ---------------------------------------------------------------------------------------------------------------
# Menu interactif
# ---------------------------------------------------------------------------------------------------------------
def menu(a, saisie):
    while True:
        e = a.etat()
        print()
        print(_ligne('═'))
        print(TITRE)
        print('Dossier de travail : ' + a.dossier)
        print('Fichiers en attente dans « a_importer » : %d — tournées dans l’archive : %d (signées : %d)%s' % (
            len(e['en_attente']), e['tournees']['total'], e['tournees']['signees'],
            ' — ⚠ %d à examiner' % len(e['conflits']) if e['conflits'] else ''))
        print(_ligne())
        print('  1. Recevoir les fichiers déposés dans « a_importer »')
        print('  2. Produire la synthèse Excel (toutes les tournées ou une période)')
        print('  3. Faire une sauvegarde de l’archive')
        print('  4. État de l’archive (tournées, réceptions par tablette, à examiner, refus)')
        print('  5. Restaurer une sauvegarde')
        print('  6. Programmer la sauvegarde chaque soir (instructions)')
        print('  7. Aide')
        print('  0. Quitter')
        choix = saisie.question('Votre choix : ', '0')
        print()
        try:
            if choix == '1':
                recevoir(a, saisie)
            elif choix == '2':
                print('Période (laisser vide pour toutes les tournées).')
                du = _date(saisie.question('  Du (JJ/MM/AAAA) : '))
                au = _date(saisie.question('  Au (JJ/MM/AAAA) : '))
                faire_synthese(a, du, au)
            elif choix == '3':
                chiffrer = saisie.oui('Chiffrer la sauvegarde avec le mot de passe d’échange (pour l’emporter sur une clé USB) ?')
                faire_sauvegarde(a, saisie, chiffrer)
            elif choix == '4':
                afficher_etat(a)
            elif choix == '5':
                f = saisie.question('Chemin du fichier de sauvegarde : ').strip('"')
                if f:
                    cible = saisie.question('Dossier de restauration (vide) [%s] : ' % _cible_defaut(a), _cible_defaut(a)).strip('"')
                    faire_restauration(f, cible, saisie)
            elif choix == '6':
                print(instructions_programmation(a.dossier))
            elif choix == '7':
                print(AIDE)
            elif choix in ('0', 'q', 'Q'):
                return 0
            else:
                print('Choix inconnu.')
        except (ValueError, sauvegarde.SauvegardeErreur, echange.EchangeErreur) as err:
            print('⚠ ' + str(err))
        saisie.question('\n(Entrée pour revenir au menu) ')


def _cible_defaut(a):
    return a.dossier + '-restauree-' + datetime.datetime.now().strftime('%Y-%m-%d_%Hh%M')


def faire_restauration(fichier, cible, saisie):
    mdp = None
    if sauvegarde.est_chiffree(fichier):
        mdp = saisie.mot_de_passe('Mot de passe de la sauvegarde (mot de passe d’échange) : ')
    r = sauvegarde.restaurer(fichier, cible, mdp)
    print('Sauvegarde du %s restaurée (%s) dans : %s' % (r.get('cree_le') or '?', _pl(r['fichiers'], 'fichier', 'fichiers'), r['dossier']))
    print('Pour l’utiliser : python oeg_bureau.py --dossier "%s"' % r['dossier'])
    return r


# ---------------------------------------------------------------------------------------------------------------
def main(argv=None):
    _console()
    p = argparse.ArgumentParser(prog='oeg_bureau.py', description=TITRE + ' — sans commande : menu interactif.')
    p.add_argument('--dossier', help='dossier de travail (défaut : « donnees-bureau » à côté du programme)')
    p.add_argument('--mot-de-passe-stdin', action='store_true', help='lire le mot de passe sur la première ligne de l’entrée standard (scripts)')
    p.add_argument('--version', action='version', version='%(prog)s ' + VERSION)
    # Les options générales sont aussi acceptées après la commande (« sauvegarde --dossier … »).
    commun = argparse.ArgumentParser(add_help=False)
    commun.add_argument('--dossier', default=argparse.SUPPRESS, help='dossier de travail')
    commun.add_argument('--mot-de-passe-stdin', action='store_true', default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest='commande')
    r = sub.add_parser('recevoir', parents=[commun], help='recevoir les fichiers d’« a_importer » (ou les fichiers donnés, copiés sans être retirés)')
    r.add_argument('fichiers', nargs='*')
    s = sub.add_parser('synthese', parents=[commun], help='classeur Excel et CSV')
    s.add_argument('--du')
    s.add_argument('--au')
    s.add_argument('--sortie', help='dossier des fichiers produits (défaut : syntheses)')
    v = sub.add_parser('sauvegarde', parents=[commun], help='sauvegarde datée de l’archive')
    v.add_argument('--chiffrer', action='store_true')
    v.add_argument('--garder', type=int, default=14, help='nombre de sauvegardes conservées (défaut 14)')
    v.add_argument('--vers', help='dossier des sauvegardes (défaut : sauvegardes)')
    v.add_argument('--instructions', action='store_true', help='comment la programmer chaque soir')
    t = sub.add_parser('restaurer', parents=[commun], help='restaurer une sauvegarde dans un dossier vide')
    t.add_argument('fichier')
    t.add_argument('--vers', help='dossier de restauration (vide)')
    sub.add_parser('etat', parents=[commun], help='état de l’archive')
    sub.add_parser('aide', parents=[commun], help='mode d’emploi')
    args = p.parse_args(argv)
    dossier = os.path.abspath(args.dossier or dossier_par_defaut())
    saisie = Saisie(args.mot_de_passe_stdin, interactif=args.commande is None)
    if args.commande == 'aide':
        print(AIDE)
        return 0
    if args.commande == 'sauvegarde' and args.instructions:
        print(instructions_programmation(dossier))
        return 0
    if args.commande == 'restaurer':
        try:
            faire_restauration(args.fichier, args.vers or dossier + '-restauree-' + datetime.datetime.now().strftime('%Y-%m-%d_%Hh%M'), saisie)
            return 0
        except sauvegarde.SauvegardeErreur as e:
            print('⚠ Restauration impossible : %s' % e)
            return 1
    try:
        a = arch.Archive(dossier)
    except Exception as e:
        print('⚠ Impossible d’ouvrir le dossier de travail « %s » : %s' % (dossier, e))
        return 1
    with a:
        try:
            if args.commande is None:
                return menu(a, saisie)
            if args.commande == 'recevoir':
                return recevoir(a, saisie, args.fichiers)
            if args.commande == 'synthese':
                faire_synthese(a, _date(args.du), _date(args.au), args.sortie)
                return 0
            if args.commande == 'sauvegarde':
                return 0 if faire_sauvegarde(a, saisie, args.chiffrer, args.garder, args.vers) else 1
            if args.commande == 'etat':
                afficher_etat(a)
                return 0
        except (ValueError, sauvegarde.SauvegardeErreur) as e:
            print('⚠ ' + str(e))
            return 2
        except KeyboardInterrupt:
            print('\nInterrompu.')
            return 130
    return 0


if __name__ == '__main__':
    code = main()
    if len(sys.argv) == 1 and os.name == 'nt' and not os.environ.get('PROMPT'):
        try:
            input('Entrée pour fermer la fenêtre… ')
        except EOFError:
            pass
    sys.exit(code)
