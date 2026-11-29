"""Archive centrale du bureau : réception des fichiers d'échange des tablettes dans une base SQLite (bibliothèque
standard), sans jamais rien écrire vers les tablettes.

Dossier de travail (par défaut « donnees-bureau » à côté du programme ; jamais dans le dépôt public) :
  a_importer/   fichiers reçus des tablettes, à déposer ici (.oegct, .oegct.txt, anciens paquets .json) ;
  recus/        copie EXACTE de chaque fichier reçu et intégré (archive immuable, en lecture seule) ;
  refuses/      fichiers altérés ou illisibles mis de côté (un fichier au mauvais mot de passe reste dans a_importer) ;
  medias/       photos, signatures et documents, un dossier par tournée (AUD-2026-…), noms sûrs ;
  syntheses/    classeurs Excel et CSV produits ; sauvegardes/ : sauvegardes datées ;
  archive.sqlite  la base : fichiers reçus, versions de chaque donnée, données retenues, conflits, journal d'audit des
                tablettes, médias, refus, opérations.

Réception d'une donnée (même logique que l'application, js/domain/exchange.js, vecteurs de versions `_vv`) :
  - version déjà archivée, ou contenue dans une version archivée (fichier ancien, reçu deux fois) : ignorée ;
  - même contenu qu'une version archivée : versions réunies ;
  - version plus récente (contient toutes les versions archivées) : retenue, l'ancienne reste dans l'historique ;
  - versions CONCURRENTES (modifiées sur les deux tablettes sans échange entre elles) : toutes conservées et
    signalées « à examiner » ; la version affichée est la version signée (tournée), sinon la plus récente. Le
    signalement disparaît de lui-même quand arrive une version qui les contient toutes (après un échange entre les
    tablettes) ;
  - données antérieures aux vecteurs de versions (anciens paquets) : une version avec vecteur l'emporte sur une
    version sans vecteur ; entre deux versions sans vecteur, la date de modification ; dates égales : à examiner.
Journal d'audit des tablettes : entrées ajoutées une à une (empreinte vérifiée) ; les numéros d'ordre manquants
d'une tablette révèlent un fichier jamais transmis au bureau (état : « demandez « Tout envoyer » »).
Tout fichier est vérifié en entier AVANT la moindre écriture ; une réception se fait en une transaction.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import unicodedata
import zlib

from . import echange, jsjson

SCHEMA_VERSION = 1
DOSSIER_DEFAUT = 'donnees-bureau'
SOUS_DOSSIERS = ('a_importer', 'recus', 'refuses', 'medias', 'syntheses', 'sauvegardes')
LOCAL_ONLY = {'conflict', 'syncLog', 'localSecret', 'syncBase', 'exchangeLog', 'heldChange', 'xbase'}
CONTENT_IGNORE = {'_rev', '_lv', '_vv', 'createdAt', 'createdBy', 'createdByName', 'updatedAt', 'updatedBy', 'updatedByName', '_conflict'}
EXT_ACCEPTEES = ('.oegct', '.txt', '.json')
GUYANE = datetime.timezone(datetime.timedelta(hours=-3), 'Guyane')
MIME_EXT = {'image/jpeg': '.jpg', 'image/jpg': '.jpg', 'image/png': '.png', 'image/webp': '.webp', 'image/gif': '.gif',
            'image/heic': '.heic', 'application/pdf': '.pdf', 'image/svg+xml': '.svg', 'text/plain': '.txt'}
RESERVES = {'CON', 'PRN', 'AUX', 'NUL'} | {'COM%d' % i for i in range(1, 10)} | {'LPT%d' % i for i in range(1, 10)}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (cle TEXT PRIMARY KEY, valeur TEXT);
CREATE TABLE IF NOT EXISTS fichiers (
  id INTEGER PRIMARY KEY, sha256 TEXT UNIQUE NOT NULL, nom TEXT, chemin TEXT, taille INTEGER, recu_le TEXT,
  format TEXT, corps_id TEXT, tablette_id TEXT, tablette_nom TEXT, tablette_no INTEGER, envoye_par TEXT,
  cree_le TEXT, portee TEXT, portee_medias TEXT, version_app TEXT, nb_entites INTEGER, nb_medias INTEGER,
  nb_journal INTEGER, bilan TEXT);
CREATE TABLE IF NOT EXISTS versions (
  id INTEGER PRIMARY KEY, type TEXT NOT NULL, eid TEXT NOT NULL, empreinte TEXT NOT NULL, contenu TEXT NOT NULL,
  vv TEXT NOT NULL, maj_le TEXT, scelle_le TEXT, supprimee INTEGER, data BLOB NOT NULL, fichier_id INTEGER,
  recu_le TEXT, UNIQUE(type, eid, empreinte));
CREATE TABLE IF NOT EXISTS entites (
  type TEXT NOT NULL, eid TEXT NOT NULL, courante INTEGER NOT NULL, tetes TEXT NOT NULL,
  a_examiner INTEGER NOT NULL DEFAULT 0, supprimee INTEGER NOT NULL DEFAULT 0, libelle TEXT, maj_le TEXT,
  PRIMARY KEY (type, eid));
CREATE TABLE IF NOT EXISTS conflits (
  id INTEGER PRIMARY KEY, type TEXT, eid TEXT, libelle TEXT, versions TEXT, detecte_le TEXT, fichier_id INTEGER,
  resolu_le TEXT, resolution TEXT);
CREATE TABLE IF NOT EXISTS journal (
  id TEXT PRIMARY KEY, tablette_id TEXT, tablette_nom TEXT, seq INTEGER, at TEXT, hash TEXT, prev_hash TEXT,
  valide INTEGER, data BLOB, fichier_id INTEGER);
CREATE INDEX IF NOT EXISTS journal_seq ON journal (tablette_id, seq);
CREATE TABLE IF NOT EXISTS medias (
  id TEXT PRIMARY KEY, sha256 TEXT, taille INTEGER, chemin TEXT, fichier_id INTEGER, recu_le TEXT);
CREATE TABLE IF NOT EXISTS refus (
  sha256 TEXT PRIMARY KEY, nom TEXT, code TEXT, motif TEXT, premiere TEXT, derniere TEXT, tentatives INTEGER,
  deplace_vers TEXT);
CREATE TABLE IF NOT EXISTS operations (id INTEGER PRIMARY KEY, at TEXT, action TEXT, details TEXT);
"""


def maintenant():
    """Date et heure locales de l'ordinateur, ISO à la seconde."""
    return datetime.datetime.now().replace(microsecond=0).isoformat(sep=' ')


def heure_guyane(iso):
    """Horodatage ISO (UTC, « Z ») → datetime à l'heure de Guyane (UTC-3), ou None."""
    if not iso or not isinstance(iso, str):
        return None
    try:
        d = datetime.datetime.fromisoformat(iso.replace('Z', '+00:00'))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d.astimezone(GUYANE)


def nom_sur(texte, longueur=60):
    """Nom de fichier sûr sur Windows, Mac, Linux et Android : ASCII, lettres, chiffres, « - », « _ », « . »."""
    t = unicodedata.normalize('NFKD', str(texte or '')).encode('ascii', 'ignore').decode('ascii')
    t = re.sub(r'[^A-Za-z0-9._-]+', '-', t).strip('-._')[:longueur].strip('-._')
    if not t:
        t = 'sans-nom'
    if t.split('.')[0].upper() in RESERVES:
        t = '_' + t
    return t


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _strip(e):
    return {k: v for k, v in e.items() if k not in ('_rev', '_lv')}


def _content(e):
    return {k: v for k, v in e.items() if k not in CONTENT_IGNORE}


def _vv_of(e):
    vv = e.get('_vv')
    if not isinstance(vv, dict):
        return {}
    out = {}
    for k, n in vv.items():
        try:
            out[str(k)] = int(n or 0)
        except (TypeError, ValueError):
            out[str(k)] = 0
    return out


def vv_leq(a, b):
    return all(n <= b.get(k, 0) for k, n in a.items())


def vv_compare(a, b):
    """Relation de a à b : 'equal', 'older' (a contenue dans b), 'newer' (a contient b), 'concurrent'."""
    le, ge = vv_leq(a, b), vv_leq(b, a)
    return 'equal' if le and ge else 'older' if le else 'newer' if ge else 'concurrent'


def vv_max(*lst):
    out = {}
    for vv in lst:
        for k, n in (vv or {}).items():
            out[k] = max(out.get(k, 0), n)
    return out


def _seal_moment(e):
    am = e.get('amendments') or []
    if am and isinstance(am[-1], dict):
        return str(am[-1].get('at') or '')
    lock = e.get('lock') or {}
    return str(lock.get('lockedAt') or '') if isinstance(lock, dict) else ''


def libelle(type_, e):
    for k in ('number', 'code', 'ref', 'reference', 'name', 'label', 'title', 'username'):
        v = e.get(k)
        if isinstance(v, str) and v:
            return v
    return str(e.get('id'))


def _pack(obj):
    return zlib.compress(jsjson.stringify(obj).encode('utf-8', 'surrogatepass'), 6)


def _unpack(blob):
    return json.loads(zlib.decompress(blob).decode('utf-8', 'surrogatepass'))


def trail_hash(entry):
    rest = {k: v for k, v in entry.items() if k not in ('hash', '_rev', '_lv')}
    return _sha(((entry.get('prevHash') or '') + '|' + jsjson.canonical(rest)).encode('utf-8', 'surrogatepass'))


class Archive:
    """Archive centrale (dossier de travail + base SQLite)."""

    def __init__(self, dossier):
        self.dossier = os.path.abspath(dossier)
        for d in SOUS_DOSSIERS:
            os.makedirs(os.path.join(self.dossier, d), exist_ok=True)
        self.base = os.path.join(self.dossier, 'archive.sqlite')
        self.db = sqlite3.connect(self.base)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if not self.meta('schema'):
            self.set_meta('schema', str(SCHEMA_VERSION))
            self.set_meta('cree_le', maintenant())
            self.db.commit()

    def close(self):
        try:
            self.db.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def chemin(self, *parts):
        return os.path.join(self.dossier, *parts)

    def meta(self, cle, defaut=None):
        r = self.db.execute('SELECT valeur FROM meta WHERE cle = ?', (cle,)).fetchone()
        return r[0] if r else defaut

    def set_meta(self, cle, valeur):
        self.db.execute('INSERT OR REPLACE INTO meta (cle, valeur) VALUES (?, ?)', (cle, valeur))

    def log(self, action, details):
        self.db.execute('INSERT INTO operations (at, action, details) VALUES (?, ?, ?)', (maintenant(), action, json.dumps(details, ensure_ascii=False)))

    # ----------------------------------------------------------------------------------------------------------
    # Lecture des données retenues
    # ----------------------------------------------------------------------------------------------------------
    def courante(self, type_, eid, avec_supprimees=False):
        if not eid:
            return None
        r = self.db.execute('SELECT v.data, e.supprimee FROM entites e JOIN versions v ON v.id = e.courante WHERE e.type = ? AND e.eid = ?', (type_, eid)).fetchone()
        if not r or (r['supprimee'] and not avec_supprimees):
            return None
        return _unpack(r['data'])

    def toutes(self, type_, avec_supprimees=False):
        sql = 'SELECT v.data FROM entites e JOIN versions v ON v.id = e.courante WHERE e.type = ?' + ('' if avec_supprimees else ' AND e.supprimee = 0')
        return [_unpack(r['data']) for r in self.db.execute(sql + ' ORDER BY e.eid', (type_,))]

    def lookup(self):
        """lookup(type, id) mémorisé (synthèses, notes)."""
        cache = {}

        def f(type_, eid):
            if not eid or not isinstance(eid, str):
                return None
            k = (type_, eid)
            if k not in cache:
                cache[k] = self.courante(type_, eid)
            return cache[k]
        return f

    def a_examiner(self):
        return {(r['type'], r['eid']) for r in self.db.execute('SELECT type, eid FROM entites WHERE a_examiner = 1')}

    def version(self, vid):
        r = self.db.execute('SELECT * FROM versions WHERE id = ?', (vid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d['data'] = _unpack(r['data'])
        return d

    # ----------------------------------------------------------------------------------------------------------
    # Réception
    # ----------------------------------------------------------------------------------------------------------
    def fichiers_en_attente(self):
        dossier = self.chemin('a_importer')
        out = []
        for nom in sorted(os.listdir(dossier)):
            p = os.path.join(dossier, nom)
            if not os.path.isfile(p) or nom.startswith(('.', '~$')):
                continue
            if not nom.lower().endswith(EXT_ACCEPTEES):
                continue
            out.append(p)
        return out

    def deja_recu(self, sha):
        return self.db.execute('SELECT * FROM fichiers WHERE sha256 = ?', (sha,)).fetchone()

    def recevoir_fichier(self, chemin, mot_de_passe, mot_de_passe_paquet=None, nom=None, supprimer_source=True):
        """Reçoit un fichier. Retourne un compte rendu {statut: 'integre' | 'deja_recu' | 'refuse', …}.
        Fichier refusé (mauvais mot de passe, altéré, illisible) : aucune donnée n'est modifiée."""
        nom = nom or os.path.basename(chemin)
        with open(chemin, 'rb') as f:
            data = f.read()
        sha = _sha(data)
        prev = self.deja_recu(sha)
        if prev:
            if supprimer_source and os.path.exists(self.chemin(prev['chemin'] or '')):
                _supprimer(chemin)
            return {'statut': 'deja_recu', 'nom': nom, 'sha256': sha, 'recu_le': prev['recu_le'], 'fichier': dict(prev)}
        try:
            body, media, fmt = echange.read_any(data, mot_de_passe, mot_de_passe_paquet)
        except echange.EchangeErreur as e:
            dest = None
            if e.code not in ('password', 'password-backup') and supprimer_source:
                dest = self._mettre_de_cote(chemin, nom, sha)
            self._noter_refus(sha, nom, e.code, str(e), dest)
            return {'statut': 'refuse', 'nom': nom, 'sha256': sha, 'code': e.code, 'motif': str(e), 'deplace_vers': dest}
        bilan = self._integrer(data, sha, nom, body, media, fmt)
        if supprimer_source:
            _supprimer(chemin)
        return bilan

    def _mettre_de_cote(self, chemin, nom, sha):
        jour = datetime.date.today().isoformat()
        dest = os.path.join('refuses', '%s_%s_%s' % (jour, sha[:8], nom_sur(nom, 100)))
        try:
            if os.path.exists(self.chemin(dest)):          # le même fichier, déjà mis de côté
                os.remove(chemin)
            else:
                shutil.move(chemin, self.chemin(dest))
        except OSError:
            return None
        return dest

    def _noter_refus(self, sha, nom, code, motif, dest):
        now = maintenant()
        self.db.execute("""INSERT INTO refus (sha256, nom, code, motif, premiere, derniere, tentatives, deplace_vers)
                           VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                           ON CONFLICT(sha256) DO UPDATE SET code = excluded.code, motif = excluded.motif, derniere = excluded.derniere,
                           tentatives = refus.tentatives + 1, deplace_vers = COALESCE(excluded.deplace_vers, refus.deplace_vers)""",
                        (sha, nom, code, motif, now, now, dest))
        self.db.commit()

    def _integrer(self, data, sha, nom, body, media, fmt):
        now = maintenant()
        frm = body.get('from') or {}
        sent = body.get('sentBy') or {}
        jour = (heure_guyane(body.get('createdAt')) or datetime.datetime.now()).date().isoformat()
        rel = os.path.join('recus', jour[:7], '%s_%s_%s' % (jour, sha[:8], nom_sur(nom, 100)))
        # Copie exacte du fichier reçu (archive immuable), avant toute écriture dans la base.
        os.makedirs(os.path.dirname(self.chemin(rel)), exist_ok=True)
        if not os.path.exists(self.chemin(rel)):
            tmp = self.chemin(rel) + '.tmp'
            with open(tmp, 'wb') as f:
                f.write(data)
            os.replace(tmp, self.chemin(rel))
            try:
                os.chmod(self.chemin(rel), 0o444)
            except OSError:
                pass
        ents = body.get('entities') or {}
        bilan = {'statut': 'integre', 'nom': nom, 'sha256': sha, 'chemin': rel, 'format': fmt, 'corps_id': body.get('id'),
                 'tablette': frm.get('name') or '', 'tablette_no': frm.get('number'), 'envoye_par': sent.get('name') or '',
                 'cree_le': body.get('createdAt'), 'portee': body.get('scope'), 'ajouts': {}, 'remplacements': {}, 'identiques': 0,
                 'ignorees': 0, 'concurrentes': [], 'resolus': [], 'journal': 0, 'journal_invalide': 0, 'medias': 0,
                 'tournees': {'nouvelles': [], 'mises_a_jour': []}}
        medias_ecrits = []
        try:
            cur = self.db.execute("""INSERT INTO fichiers (sha256, nom, chemin, taille, recu_le, format, corps_id, tablette_id, tablette_nom,
                tablette_no, envoye_par, cree_le, portee, portee_medias, version_app, nb_entites, nb_medias, nb_journal)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (sha, nom, rel, len(data), now, fmt, body.get('id'), frm.get('id'), frm.get('name'), frm.get('number'), sent.get('name'),
                 body.get('createdAt'), body.get('scope'), body.get('mediaScope'), body.get('appVersion'),
                 sum(len(v or []) for t, v in ents.items() if t != 'trail' and isinstance(v, list)), len(media),
                 len(ents.get('trail') or [])))
            fid = cur.lastrowid
            for type_, lst in ents.items():
                if type_ in LOCAL_ONLY or not isinstance(lst, list):
                    continue
                for e in lst:
                    if not isinstance(e, dict) or not e.get('id') or not isinstance(e.get('id'), str):
                        continue
                    if type_ == 'trail':
                        self._journal(e, fid, bilan)
                    else:
                        self._recevoir_entite(type_, e, fid, now, bilan)
            media_ents = {m.get('id'): m for m in ents.get('media') or [] if isinstance(m, dict)}
            for mid, octets in media.items():
                if not mid or self.db.execute('SELECT 1 FROM medias WHERE id = ?', (mid,)).fetchone():
                    continue
                ent = media_ents.get(mid) or self.courante('media', mid, avec_supprimees=True)
                chemin = self._ecrire_media(mid, octets, ent)
                medias_ecrits.append(chemin)
                self.db.execute('INSERT INTO medias (id, sha256, taille, chemin, fichier_id, recu_le) VALUES (?, ?, ?, ?, ?, ?)',
                                (mid, _sha(octets), len(octets), chemin, fid, now))
                bilan['medias'] += 1
            self.db.execute('UPDATE fichiers SET bilan = ? WHERE id = ?', (json.dumps(bilan, ensure_ascii=False), fid))
            self.db.execute('DELETE FROM refus WHERE sha256 = ?', (sha,))        # refusé plus tôt (mot de passe) : réglé
            self.log('reception', {'fichier': nom, 'sha256': sha, 'resume': resume(bilan)})
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.ranger_medias()
        return bilan

    def _journal(self, e, fid, bilan):
        if self.db.execute('SELECT 1 FROM journal WHERE id = ?', (e['id'],)).fetchone():
            return
        ok = 1 if trail_hash(e) == e.get('hash') else 0
        seq = e.get('seq') if isinstance(e.get('seq'), int) else None
        self.db.execute('INSERT INTO journal (id, tablette_id, tablette_nom, seq, at, hash, prev_hash, valide, data, fichier_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                        (e['id'], e.get('deviceId'), e.get('deviceName'), seq, e.get('at'), e.get('hash'), e.get('prevHash'), ok, _pack(e), fid))
        bilan['journal'] += 1
        if not ok:
            bilan['journal_invalide'] += 1

    def _heads(self, type_, eid):
        r = self.db.execute('SELECT * FROM entites WHERE type = ? AND eid = ?', (type_, eid)).fetchone()
        if not r:
            return None, []
        ids = json.loads(r['tetes'])
        rows = {x['id']: x for x in self.db.execute('SELECT id, vv, contenu, maj_le, scelle_le, supprimee FROM versions WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}
        return r, [dict(rows[i], vv=json.loads(rows[i]['vv'])) for i in ids if i in rows]

    def _recevoir_entite(self, type_, e, fid, now, bilan):
        e = _strip(e)
        eid = e['id']
        emp = _sha(jsjson.canonical(e).encode('utf-8', 'surrogatepass'))
        if self.db.execute('SELECT 1 FROM versions WHERE type = ? AND eid = ? AND empreinte = ?', (type_, eid, emp)).fetchone():
            bilan['ignorees'] += 1
            return
        ent, heads = self._heads(type_, eid)
        rv = _vv_of(e)
        contenu = _sha(jsjson.canonical(_content(e)).encode('utf-8', 'surrogatepass'))
        maj = str(e.get('updatedAt') or '')
        if ent is None:
            vid = self._inserer_version(type_, e, emp, contenu, rv, fid, now)
            self._ecrire_entite(type_, eid, [vid], now, None, fid, bilan, e)
            bilan['ajouts'][type_] = bilan['ajouts'].get(type_, 0) + 1
            if type_ == 'audit':
                bilan['tournees']['nouvelles'].append(libelle(type_, e))
            return
        anomalie = False
        for h in heads:
            if rv and h['vv']:
                rel = vv_compare(rv, h['vv'])
                if rel == 'older' or (rel == 'equal' and contenu == h['contenu']):
                    bilan['ignorees'] += 1
                    return
                if rel == 'equal':
                    anomalie = True                    # même version, contenus différents : à examiner
            elif not rv and h['vv']:
                bilan['ignorees'] += 1                # version sans vecteur : antérieure aux versions numérotées
                return
            elif not rv and not h['vv'] and contenu != h['contenu'] and maj < str(h['maj_le'] or ''):
                bilan['ignorees'] += 1
                return
        same = next((h for h in heads if h['contenu'] == contenu), None)
        if same is not None and not anomalie:
            vv = vv_max(same['vv'], rv)
            if vv != same['vv']:
                self.db.execute('UPDATE versions SET vv = ? WHERE id = ?', (jsjson.canonical(vv), same['id']))
                same['vv'] = vv
            keep = [h['id'] for h in heads if h['id'] == same['id'] or not (h['vv'] and vv and vv_compare(vv, h['vv']) == 'newer')]
            self._ecrire_entite(type_, eid, keep, now, ent, fid, bilan, e)
            bilan['identiques'] += 1
            return
        keep = []
        for h in heads:
            if rv and h['vv']:
                if vv_compare(rv, h['vv']) != 'newer':      # concurrente (ou même version au contenu différent)
                    keep.append(h['id'])
            elif rv and not h['vv']:
                continue                              # remplacée par une version numérotée
            elif not rv and not h['vv']:
                if maj == str(h['maj_le'] or ''):
                    keep.append(h['id'])
        vid = self._inserer_version(type_, e, emp, contenu, rv, fid, now)
        keep.append(vid)
        self._ecrire_entite(type_, eid, keep, now, ent, fid, bilan, e)
        if len(keep) == 1:
            bilan['remplacements'][type_] = bilan['remplacements'].get(type_, 0) + 1
            if type_ == 'audit':
                bilan['tournees']['mises_a_jour'].append(libelle(type_, e))
        else:
            bilan['concurrentes'].append({'type': type_, 'id': eid, 'libelle': libelle(type_, e)})

    def _inserer_version(self, type_, e, emp, contenu, vv, fid, now):
        cur = self.db.execute("""INSERT INTO versions (type, eid, empreinte, contenu, vv, maj_le, scelle_le, supprimee, data, fichier_id, recu_le)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (type_, e['id'], emp, contenu, jsjson.canonical(vv), str(e.get('updatedAt') or ''), _seal_moment(e) if type_ == 'audit' else '',
             1 if e.get('_deleted') else 0, _pack(e), fid, now))
        return cur.lastrowid

    def _ecrire_entite(self, type_, eid, heads, now, ent, fid, bilan, e):
        rows = [dict(r) for r in self.db.execute('SELECT id, vv, maj_le, scelle_le, supprimee, data FROM versions WHERE id IN (%s)' % ','.join('?' * len(heads)), heads)]
        rows.sort(key=lambda r: (1 if r['scelle_le'] else 0, r['scelle_le'] or '', r['maj_le'] or '', sum(json.loads(r['vv']).values()), r['id']))
        best = rows[-1]
        data = _unpack(best['data'])
        lib = libelle(type_, data)
        multiple = 1 if len(heads) > 1 else 0
        self.db.execute("""INSERT INTO entites (type, eid, courante, tetes, a_examiner, supprimee, libelle, maj_le) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(type, eid) DO UPDATE SET courante = excluded.courante, tetes = excluded.tetes, a_examiner = excluded.a_examiner,
            supprimee = excluded.supprimee, libelle = excluded.libelle, maj_le = excluded.maj_le""",
            (type_, eid, best['id'], json.dumps(sorted(heads)), multiple, best['supprimee'], lib, now))
        ouvert = self.db.execute('SELECT id FROM conflits WHERE type = ? AND eid = ? AND resolu_le IS NULL', (type_, eid)).fetchone()
        if multiple:
            if ouvert:
                self.db.execute('UPDATE conflits SET versions = ?, libelle = ? WHERE id = ?', (json.dumps(sorted(heads)), lib, ouvert['id']))
            else:
                self.db.execute('INSERT INTO conflits (type, eid, libelle, versions, detecte_le, fichier_id) VALUES (?, ?, ?, ?, ?, ?)',
                                (type_, eid, lib, json.dumps(sorted(heads)), now, fid))
        elif ouvert:
            self.db.execute('UPDATE conflits SET resolu_le = ?, resolution = ? WHERE id = ?',
                            (now, 'version plus récente reçue : elle contient les versions concurrentes', ouvert['id']))
            bilan['resolus'].append({'type': type_, 'id': eid, 'libelle': lib})

    # ----------------------------------------------------------------------------------------------------------
    # Médias
    # ----------------------------------------------------------------------------------------------------------
    def chemin_media(self, mid, ent):
        """Chemin relatif attendu d'un média : medias/<tournée>/<date>_<nature>_<nom>_<id>.<ext>."""
        ent = ent or {}
        link = ent.get('link') if isinstance(ent.get('link'), dict) else {}
        audit_id = ent.get('auditId') or (link.get('id') if link.get('type') in ('audit', 'signature') else None)
        if not audit_id and link.get('type') == 'deviation':
            d = self.courante('deviation', link.get('id'), avec_supprimees=True)
            audit_id = (d or {}).get('auditId')
        if audit_id:
            a = self.courante('audit', audit_id, avec_supprimees=True)
            dossier = nom_sur(a.get('number')) if a and a.get('number') else 'tournee-' + nom_sur(str(audit_id)[:8])
        elif link.get('type') == 'site':
            s = self.courante('site', link.get('id'), avec_supprimees=True)
            dossier = os.path.join('stations', nom_sur((s or {}).get('code') or link.get('id')))
        elif link.get('type') == 'setting':
            dossier = 'logo'
        else:
            dossier = 'autres'
        d = heure_guyane(ent.get('takenAt'))
        jour = d.strftime('%Y-%m-%d_%Hh%M') if d else 'date-inconnue'
        nom = str(ent.get('name') or '')
        base, ext = os.path.splitext(nom)
        ext = MIME_EXT.get(str(ent.get('mime') or '').lower()) or (ext.lower() if re.fullmatch(r'\.[A-Za-z0-9]{1,5}', ext or '') else '.bin')
        fichier = '%s_%s_%s%s' % (jour, nom_sur(ent.get('kind') or 'media', 20), nom_sur(base or 'sans-nom', 40) + '_' + nom_sur(mid[:8], 8), ext)
        return os.path.join('medias', dossier, fichier)

    def _ecrire_media(self, mid, octets, ent):
        rel = self.chemin_media(mid, ent)
        p = self.chemin(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if os.path.exists(p):
            with open(p, 'rb') as f:
                if f.read() == octets:
                    return rel
            root, ext = os.path.splitext(rel)
            rel = '%s_%s%s' % (root, _sha(octets)[:6], ext)
            p = self.chemin(rel)
        tmp = p + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(octets)
        os.replace(tmp, p)
        return rel

    def ranger_medias(self):
        """Range dans le dossier de leur tournée les médias reçus avant la tournée (ou son numéro)."""
        moves = 0
        for r in self.db.execute('SELECT id, chemin FROM medias').fetchall():
            ent = self.courante('media', r['id'], avec_supprimees=True)
            if not ent:
                continue
            voulu = self.chemin_media(r['id'], ent)
            if os.path.dirname(voulu) == os.path.dirname(r['chemin'] or ''):
                continue
            src = self.chemin(r['chemin'])
            if not os.path.exists(src):
                continue
            dest = self.chemin(voulu)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if os.path.exists(dest):
                continue
            os.replace(src, dest)
            self.db.execute('UPDATE medias SET chemin = ? WHERE id = ?', (voulu, r['id']))
            moves += 1
        if moves:
            self.db.commit()
        return moves

    # ----------------------------------------------------------------------------------------------------------
    # État
    # ----------------------------------------------------------------------------------------------------------
    def journal_par_tablette(self):
        """Journal d'audit reçu, par tablette : [{tablette_id, nom, entrees, premier, dernier, manquants: [(a, b)],
        invalides, ruptures}] — `manquants` : numéros d'ordre jamais reçus (fichier non transmis au bureau)."""
        out = []
        for r in self.db.execute('SELECT tablette_id, MAX(tablette_nom) AS nom, COUNT(*) AS n, MIN(seq) AS mn, MAX(seq) AS mx, SUM(1 - valide) AS inval FROM journal GROUP BY tablette_id'):
            seqs = [x[0] for x in self.db.execute('SELECT seq FROM journal WHERE tablette_id IS ? AND seq IS NOT NULL ORDER BY seq', (r['tablette_id'],))]
            manquants, prev = [], 0
            for s in seqs:
                if s > prev + 1:
                    manquants.append((prev + 1, s - 1))
                prev = max(prev, s)
            ruptures = 0
            rows = self.db.execute('SELECT seq, hash, prev_hash FROM journal WHERE tablette_id IS ? AND seq IS NOT NULL ORDER BY seq', (r['tablette_id'],)).fetchall()
            for a, b in zip(rows, rows[1:]):
                if b['seq'] == a['seq'] + 1 and b['prev_hash'] != a['hash']:
                    ruptures += 1
            out.append({'tablette_id': r['tablette_id'], 'nom': r['nom'] or '?', 'entrees': r['n'], 'premier': r['mn'], 'dernier': r['mx'],
                        'manquants': manquants, 'invalides': r['inval'] or 0, 'ruptures': ruptures})
        return out

    def medias_sans_contenu(self):
        """Photos et documents connus (fiche reçue) dont le contenu n'a jamais été reçu au bureau."""
        return [r[0] for r in self.db.execute("""SELECT e.libelle FROM entites e WHERE e.type = 'media' AND e.supprimee = 0
                                                 AND e.eid NOT IN (SELECT id FROM medias) ORDER BY e.libelle""")]

    def etat(self):
        """Résumé de l'archive (écran « État »)."""
        audits = self.toutes('audit', avec_supprimees=True)
        exam = self.a_examiner()
        tours = {'total': 0, 'signees': 0, 'en_cours': 0, 'annulees': 0, 'supprimees': 0, 'a_examiner': 0}
        for a in audits:
            if a.get('_deleted'):
                tours['supprimees'] += 1
                continue
            tours['total'] += 1
            if (a.get('lock') or {}).get('lockedAt'):
                tours['signees'] += 1
            elif a.get('status') == 'abandonne':
                tours['annulees'] += 1
            else:
                tours['en_cours'] += 1
            if ('audit', a['id']) in exam:
                tours['a_examiner'] += 1
        tablettes = [dict(r) for r in self.db.execute("""SELECT tablette_id, MAX(tablette_nom) AS nom, MAX(tablette_no) AS no, COUNT(*) AS fichiers,
            MAX(recu_le) AS dernier_recu, MAX(cree_le) AS dernier_envoi FROM fichiers GROUP BY tablette_id ORDER BY no, nom""")]
        derniers = [dict(r) for r in self.db.execute('SELECT nom, recu_le, tablette_nom, envoye_par, cree_le, portee, bilan FROM fichiers ORDER BY id DESC LIMIT 10')]
        conflits = []
        for c in self.db.execute('SELECT * FROM conflits WHERE resolu_le IS NULL ORDER BY detecte_le'):
            vers = []
            for vid in json.loads(c['versions']):
                v = self.version(vid)
                if not v:
                    continue
                f = self.db.execute('SELECT tablette_nom, nom FROM fichiers WHERE id = ?', (v['fichier_id'],)).fetchone()
                d = v['data']
                vers.append({'version': vid, 'modifie_le': d.get('updatedAt'), 'par': d.get('updatedByName') or '', 'tablette': f['tablette_nom'] if f else '',
                             'fichier': f['nom'] if f else '', 'signee': bool((d.get('lock') or {}).get('lockedAt')) if c['type'] == 'audit' else False})
            conflits.append({'type': c['type'], 'id': c['eid'], 'libelle': c['libelle'], 'detecte_le': c['detecte_le'], 'versions': vers})
        refus = [dict(r) for r in self.db.execute('SELECT * FROM refus ORDER BY derniere DESC')]
        nb = {r['type']: r['n'] for r in self.db.execute('SELECT type, COUNT(*) AS n FROM entites WHERE supprimee = 0 GROUP BY type')}
        return {'dossier': self.dossier, 'tournees': tours, 'tablettes': tablettes, 'derniers': derniers, 'conflits': conflits,
                'refus': refus, 'journal': self.journal_par_tablette(), 'en_attente': [os.path.basename(p) for p in self.fichiers_en_attente()],
                'entites': nb, 'medias': self.db.execute('SELECT COUNT(*) FROM medias').fetchone()[0],
                'medias_sans_contenu': self.medias_sans_contenu(),
                'fichiers': self.db.execute('SELECT COUNT(*) FROM fichiers').fetchone()[0]}


def fr_local(s):
    """« 2026-11-29 11:50:09 » (heure de l'ordinateur) → « 29/11/2026 11:50 »."""
    try:
        return datetime.datetime.fromisoformat(str(s)).strftime('%d/%m/%Y %H:%M') if s else ''
    except ValueError:
        return str(s)


def _supprimer(chemin):
    try:
        os.remove(chemin)
    except OSError:
        pass


def _pl(n, un, plusieurs):
    return '%d %s' % (n, un if n <= 1 else plusieurs)


def resume(b):
    """Compte rendu d'une réception en une phrase."""
    if b.get('statut') == 'deja_recu':
        return 'déjà reçu le %s : rien à faire' % fr_local(b.get('recu_le'))
    if b.get('statut') == 'refuse':
        return 'REFUSÉ : %s' % b.get('motif')
    parts = []
    t = b['tournees']
    if t['nouvelles']:
        parts.append(_pl(len(t['nouvelles']), 'nouvelle tournée', 'nouvelles tournées') + ' (' + ', '.join(t['nouvelles']) + ')')
    if t['mises_a_jour']:
        parts.append(_pl(len(t['mises_a_jour']), 'tournée mise à jour', 'tournées mises à jour') + ' (' + ', '.join(t['mises_a_jour']) + ')')
    autres = sum(b['ajouts'].values()) + sum(b['remplacements'].values()) - len(t['nouvelles']) - len(t['mises_a_jour'])
    if autres > 0:
        parts.append(_pl(autres, 'autre donnée ajoutée ou mise à jour', 'autres données ajoutées ou mises à jour'))
    if b['medias']:
        parts.append(_pl(b['medias'], 'photo ou document', 'photos ou documents'))
    if b['journal']:
        parts.append(_pl(b['journal'], 'entrée du journal', 'entrées du journal'))
    if b['concurrentes']:
        parts.append(_pl(len(b['concurrentes']), 'donnée modifiée sur deux tablettes : à examiner', 'données modifiées sur deux tablettes : à examiner')
                     + ' (' + ', '.join(c['libelle'] for c in b['concurrentes'][:5]) + ')')
    if b['resolus']:
        parts.append(_pl(len(b['resolus']), 'conflit réglé', 'conflits réglés'))
    if b['journal_invalide']:
        parts.append('ATTENTION : %s du journal à l’empreinte incorrecte' % _pl(b['journal_invalide'], 'entrée', 'entrées'))
    if b['ignorees'] and not parts:
        parts.append('aucun changement (données déjà à jour)')
    elif b['ignorees']:
        parts.append(_pl(b['ignorees'], 'donnée déjà connue ignorée', 'données déjà connues ignorées'))
    return ', '.join(parts) or 'fichier vide'
