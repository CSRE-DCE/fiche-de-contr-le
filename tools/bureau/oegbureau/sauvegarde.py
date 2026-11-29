"""Sauvegarde et restauration de l'archive du bureau (bibliothèque standard).

Sauvegarde : fichier ZIP daté « sauvegarde-oeg-bureau_AAAA-MM-JJ_HHhMM.zip » contenant une copie cohérente de la base
(API de sauvegarde de SQLite, même si l'outil est ouvert ailleurs), les fichiers reçus (recus/), les fichiers mis de
côté (refuses/), les médias (medias/) et un MANIFESTE (taille et SHA-256 de chaque fichier). Option chiffrée
(« ….zip.oegsauv ») : AES-256-GCM avec une clé dérivée du mot de passe d'échange (PBKDF2-SHA256, 310 000 itérations,
sel aléatoire), comme les fichiers des tablettes. Les N dernières sauvegardes sont conservées (14 par défaut).
Restauration : dans un dossier vide (jamais par-dessus une archive), après vérification de l'authentification du
chiffrement, de chaque empreinte du manifeste et de l'intégrité de la base (PRAGMA integrity_check).
"""
import base64
import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile

from . import crypto

MAGIC = b'OEG-BUREAU-SAUVEGARDE 1\n'
FORMAT = 'oeg-bureau-sauvegarde'
PREFIXE = 'sauvegarde-oeg-bureau_'
MOTIF = re.compile(r'^sauvegarde-oeg-bureau_\d{4}-\d{2}-\d{2}_\d{2}h\d{2}(-\d+)?\.zip(\.oegsauv)?$')
CONTENU = ('recus', 'refuses', 'medias')
DEJA_COMPRESSE = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.heic', '.pdf', '.zip')
MORCEAU = 1024 * 1024


class SauvegardeErreur(Exception):
    pass


def _sha_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(MORCEAU), b''):
            h.update(b)
    return h.hexdigest()


def _nom_libre(dossier, stamp, chiffre):
    ext = '.zip.oegsauv' if chiffre else '.zip'
    nom, k = PREFIXE + stamp + ext, 2
    while os.path.exists(os.path.join(dossier, nom)):
        nom = '%s%s-%d%s' % (PREFIXE, stamp, k, ext)
        k += 1
    return os.path.join(dossier, nom)


def sauvegardes(dossier):
    """Sauvegardes présentes dans un dossier, de la plus ancienne à la plus récente."""
    if not os.path.isdir(dossier):
        return []
    lst = [os.path.join(dossier, n) for n in os.listdir(dossier) if MOTIF.match(n)]
    return sorted(lst, key=lambda p: (os.path.getmtime(p), p))


def sauvegarder(archive, dossier=None, chiffrer=False, mot_de_passe=None, garder=14, horodatage=None):
    """Crée une sauvegarde ; retourne {'chemin', 'taille', 'fichiers', 'supprimees': [chemins]}."""
    if chiffrer and not mot_de_passe:
        raise SauvegardeErreur('mot de passe nécessaire pour une sauvegarde chiffrée')
    dossier = os.path.abspath(dossier or archive.chemin('sauvegardes'))
    os.makedirs(dossier, exist_ok=True)
    stamp = horodatage or datetime.datetime.now().strftime('%Y-%m-%d_%Hh%M')
    final = _nom_libre(dossier, stamp, chiffrer)
    tmpdir = tempfile.mkdtemp(prefix='oeg-sauvegarde-')
    try:
        base = os.path.join(tmpdir, 'archive.sqlite')
        dst = sqlite3.connect(base)
        with dst:
            archive.db.backup(dst)
        dst.close()
        manifest = {'format': FORMAT, 'v': 1, 'cree_le': datetime.datetime.now().replace(microsecond=0).isoformat(), 'dossier': archive.dossier,
                    'chiffree': bool(chiffrer), 'fichiers': {}}
        entries = [('archive.sqlite', base)]
        for sub in CONTENU:
            root = archive.chemin(sub)
            for d, _dirs, files in os.walk(root):
                for n in sorted(files):
                    if n.endswith('.tmp'):
                        continue
                    p = os.path.join(d, n)
                    entries.append((os.path.relpath(p, archive.dossier).replace(os.sep, '/'), p))
        zpath = os.path.join(tmpdir, 'sauvegarde.zip')
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            for arc, p in entries:
                manifest['fichiers'][arc] = {'taille': os.path.getsize(p), 'sha256': _sha_file(p)}
                z.write(p, arc, compress_type=zipfile.ZIP_STORED if arc.lower().endswith(DEJA_COMPRESSE) else zipfile.ZIP_DEFLATED)
            z.writestr('MANIFESTE.json', json.dumps(manifest, ensure_ascii=False, indent=1))
        tmp_final = final + '.tmp'
        if chiffrer:
            _chiffrer_fichier(zpath, tmp_final, mot_de_passe)
        else:
            shutil.move(zpath, tmp_final)
        os.replace(tmp_final, final)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    supprimees = []
    if garder and garder > 0:
        lst = sauvegardes(dossier)
        for p in lst[:-garder]:
            try:
                os.remove(p)
                supprimees.append(p)
            except OSError:
                pass
    archive.log('sauvegarde', {'chemin': final, 'chiffree': bool(chiffrer), 'fichiers': len(manifest['fichiers']), 'supprimees': [os.path.basename(p) for p in supprimees]})
    archive.db.commit()
    return {'chemin': final, 'taille': os.path.getsize(final), 'fichiers': len(manifest['fichiers']), 'supprimees': supprimees, 'chiffree': bool(chiffrer)}


def _b64(b):
    return base64.b64encode(b).decode('ascii')


def _chiffrer_fichier(src, dst, mot_de_passe):
    salt, iv, civ = os.urandom(16), os.urandom(12), os.urandom(12)
    key = crypto.pbkdf2_sha256(mot_de_passe, salt, crypto.KDF_ITERATIONS)
    check = crypto.gcm_encrypt(key, civ, b'OEG-BUREAU-SAUVEGARDE')
    header = {'format': FORMAT + '-chiffree', 'v': 1, 'kdf': 'PBKDF2-SHA256', 'iterations': crypto.KDF_ITERATIONS, 'salt': _b64(salt), 'iv': _b64(iv),
              'check': {'iv': _b64(civ), 'ct': _b64(check)}}
    g = crypto.GcmFlux(key, iv, True, taille_prevue=os.path.getsize(src))
    with open(src, 'rb') as a, open(dst, 'wb') as b:
        b.write(MAGIC + json.dumps(header, separators=(',', ':')).encode('ascii') + b'\n')
        for blk in iter(lambda: a.read(MORCEAU), b''):
            b.write(g.update(blk))
        b.write(g.finalize())


def est_chiffree(chemin):
    with open(chemin, 'rb') as f:
        return f.read(len(MAGIC)) == MAGIC


def _dechiffrer_fichier(src, dst, mot_de_passe):
    with open(src, 'rb') as a:
        if a.read(len(MAGIC)) != MAGIC:
            raise SauvegardeErreur('ce fichier n’est pas une sauvegarde chiffrée des outils du bureau')
        line = a.readline()
        try:
            header = json.loads(line)
            salt, iv = base64.b64decode(header['salt']), base64.b64decode(header['iv'])
            key = crypto.pbkdf2_sha256(mot_de_passe or '', salt, int(header.get('iterations') or crypto.KDF_ITERATIONS))
            crypto.gcm_decrypt(key, base64.b64decode(header['check']['iv']), base64.b64decode(header['check']['ct']))
        except crypto.TagInvalide:
            raise SauvegardeErreur('mot de passe incorrect pour cette sauvegarde chiffrée') from None
        except (ValueError, KeyError, TypeError):
            raise SauvegardeErreur('en-tête de la sauvegarde illisible : fichier abîmé') from None
        start = a.tell()
        total = os.path.getsize(src) - start
        if total < 16:
            raise SauvegardeErreur('sauvegarde incomplète')
        g = crypto.GcmFlux(key, iv, False, taille_prevue=total - 16)
        reste = total - 16
        with open(dst, 'wb') as b:
            while reste > 0:
                blk = a.read(min(MORCEAU, reste))
                if not blk:
                    raise SauvegardeErreur('sauvegarde incomplète')
                reste -= len(blk)
                b.write(g.update(blk))
        tag = a.read(16)
        try:
            g.finalize(tag)
        except crypto.TagInvalide:
            os.remove(dst)
            raise SauvegardeErreur('sauvegarde altérée (contrôle d’intégrité du chiffrement en échec) : rien n’a été restauré') from None


def restaurer(chemin, cible, mot_de_passe=None):
    """Restaure une sauvegarde dans le dossier `cible` (vide ou inexistant). Retourne {'dossier', 'fichiers'}."""
    cible = os.path.abspath(cible)
    if os.path.isdir(cible) and os.listdir(cible):
        raise SauvegardeErreur('le dossier de restauration doit être vide (jamais de restauration par-dessus une archive) : %s' % cible)
    tmpdir = tempfile.mkdtemp(prefix='oeg-restauration-')
    zpath = chemin
    try:
        if est_chiffree(chemin):
            if not mot_de_passe:
                raise SauvegardeErreur('sauvegarde chiffrée : mot de passe nécessaire')
            zpath = os.path.join(tmpdir, 'sauvegarde.zip')
            _dechiffrer_fichier(chemin, zpath, mot_de_passe)
        try:
            z = zipfile.ZipFile(zpath)
        except zipfile.BadZipFile:
            raise SauvegardeErreur('fichier de sauvegarde illisible (ZIP abîmé)') from None
        with z:
            try:
                manifest = json.loads(z.read('MANIFESTE.json'))
            except (KeyError, ValueError):
                raise SauvegardeErreur('manifeste absent ou illisible : ce n’est pas une sauvegarde des outils du bureau') from None
            if manifest.get('format') != FORMAT:
                raise SauvegardeErreur('ce n’est pas une sauvegarde des outils du bureau')
            stage = os.path.join(tmpdir, 'contenu')
            os.makedirs(stage)
            for arc, info in manifest.get('fichiers', {}).items():
                if arc.startswith(('/', '\\')) or '..' in arc.replace('\\', '/').split('/') or ':' in arc:
                    raise SauvegardeErreur('chemin suspect dans la sauvegarde : %s' % arc)
                dest = os.path.join(stage, *arc.split('/'))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                h = hashlib.sha256()
                with z.open(arc) as src, open(dest, 'wb') as out:
                    for blk in iter(lambda: src.read(MORCEAU), b''):
                        h.update(blk)
                        out.write(blk)
                if h.hexdigest() != info.get('sha256'):
                    raise SauvegardeErreur('empreinte incorrecte pour %s : sauvegarde abîmée, rien n’a été restauré' % arc)
            db = sqlite3.connect(os.path.join(stage, 'archive.sqlite'))
            try:
                ok = db.execute('PRAGMA integrity_check').fetchone()[0]
            finally:
                db.close()
            if ok != 'ok':
                raise SauvegardeErreur('base de données de la sauvegarde abîmée : %s' % ok)
        os.makedirs(os.path.dirname(cible) or '.', exist_ok=True)
        if os.path.isdir(cible):
            os.rmdir(cible)
        shutil.move(stage, cible)
        return {'dossier': cible, 'fichiers': len(manifest.get('fichiers', {})), 'cree_le': manifest.get('cree_le')}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
