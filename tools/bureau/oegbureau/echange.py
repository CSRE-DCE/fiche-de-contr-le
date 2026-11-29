"""Lecture (et écriture, pour les tests) des fichiers d'échange des tablettes, en Python : même format que
js/app/exchange-file.js (fichier « .oegct ») et anciens paquets de données JSON (js/app/exports.js).

Fichier .oegct (texte ASCII ; fins de ligne CRLF et espaces tolérés ; nom en « .oegct.txt » accepté : seul le contenu
compte) :
  ligne 1 : « OEG-CT-ECHANGE 1 » ;
  ligne 2 : en-tête JSON non secret { format, v, kdf, iterations, salt, iv, check: { iv, ct }, z } ;
  suite   : contenu chiffré AES-GCM 256 (clé PBKDF2-SHA256 du mot de passe d'échange), en base64.
`check` (texte connu « OEG-CT-ECHANGE » chiffré avec la même clé) distingue un mauvais mot de passe d'un fichier altéré.
Contenu déchiffré : [longueur du corps, 4 octets gros-boutistes][corps JSON, gzip si z = 'gzip'][médias à la suite].
Vérifié AVANT toute utilisation : authentification AES-GCM, empreinte SHA-256 du corps (JSON canonique sans
l'empreinte), taille et empreinte de chaque média, longueur totale exacte.

Ancien paquet de données (format « oeg-audit-package-v1 », éventuellement dans une sauvegarde chiffrée
« oeg-audit-backup-enc-v1 ») : { entities, media (base64), sha256 = SHA-256 de JSON.stringify({ entities, media }) }.

Erreurs : EchangeErreur, code 'format' | 'version' | 'password' | 'password-backup' | 'altered' | 'integrity'.
"""
import base64
import binascii
import gzip
import hashlib
import json
import os
import struct
import zlib

from . import crypto, jsjson

MAGIC = 'OEG-CT-ECHANGE'
FORMAT = 'oeg-ct-echange'
VERSION = 1
CHECK_TEXT = b'OEG-CT-ECHANGE'
PACKAGE_FORMAT = 'oeg-audit-package-v1'
BACKUP_ENC_FORMAT = 'oeg-audit-backup-enc-v1'

MESSAGES = {
    'format': 'ce fichier n’est pas un fichier d’échange des tablettes (.oegct) ni un ancien paquet de données',
    'version': 'fichier créé par une version plus récente de l’application : mettez à jour les outils du bureau',
    'password': 'mot de passe d’échange incorrect (ou fichier chiffré avec un autre mot de passe d’échange)',
    'password-backup': 'ancien paquet chiffré : mot de passe de cette sauvegarde incorrect ou manquant',
    'altered': 'fichier altéré ou incomplet (contrôle d’intégrité du chiffrement en échec) : demandez un nouvel envoi',
    'integrity': 'empreinte d’intégrité (SHA-256) incorrecte : le fichier a été modifié ; demandez un nouvel envoi',
}


class EchangeErreur(Exception):
    def __init__(self, code, message=None):
        super().__init__(message or MESSAGES.get(code, code))
        self.code = code


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def body_hash(body):
    """Empreinte du corps : SHA-256 du JSON canonique du corps sans son champ « sha256 »."""
    rest = {k: v for k, v in body.items() if k != 'sha256'}
    return sha256_hex(jsjson.canonical(rest).encode('utf-8', 'surrogatepass'))


def _b64(s):
    try:
        return base64.b64decode(''.join(str(s or '').split()), validate=True)
    except (binascii.Error, ValueError):
        raise EchangeErreur('altered') from None


def is_exchange_text(text):
    return str(text or '').lstrip().startswith(MAGIC)


def read_header(text):
    """En-tête non secret et charge utile (texte base64)."""
    text = str(text or '').lstrip().replace('\r\n', '\n').replace('\r', '\n')
    if not text.startswith(MAGIC):
        raise EchangeErreur('format')
    nl1 = text.find('\n')
    nl2 = text.find('\n', nl1 + 1) if nl1 >= 0 else -1
    try:
        v = int(text[len(MAGIC):nl1].strip() or 0) if nl1 >= 0 else 0
    except ValueError:
        v = 0
    if v > VERSION:
        raise EchangeErreur('version')
    try:
        header = json.loads(text[nl1 + 1:nl2 if nl2 >= 0 else None]) if nl1 >= 0 else None
    except ValueError:
        header = None
    if nl1 < 0 or nl2 < 0 or not isinstance(header, dict) or header.get('format') != FORMAT:
        raise EchangeErreur('altered', 'fichier d’échange incomplet ou altéré : demandez un nouvel envoi')
    return header, text[nl2 + 1:]


def check_password(header, password):
    """Clé AES dérivée du mot de passe si `check` se déchiffre ; EchangeErreur 'password' sinon."""
    salt = _b64(header.get('salt'))
    key = crypto.pbkdf2_sha256(password or '', salt, int(header.get('iterations') or crypto.KDF_ITERATIONS))
    chk = header.get('check') or {}
    try:
        crypto.gcm_decrypt(key, _b64(chk.get('iv')), _b64(chk.get('ct')))
    except crypto.TagInvalide:
        raise EchangeErreur('password') from None
    return key


def open_plain(plain, header):
    """Corps et médias d'un contenu déchiffré, tout vérifié (EchangeErreur 'integrity' sinon)."""
    fail = EchangeErreur('integrity')
    if len(plain) < 4:
        raise fail
    n = struct.unpack('>I', plain[:4])[0]
    if 4 + n > len(plain):
        raise fail
    raw = plain[4:4 + n]
    try:
        if header.get('z') == 'gzip':
            raw = gzip.decompress(raw)
        body = jsjson.loads(raw)
    except (OSError, EOFError, ValueError, zlib.error):
        raise fail from None
    if not isinstance(body, dict) or body.get('format') != FORMAT or not body.get('sha256') or body_hash(body) != body['sha256']:
        raise fail
    media = {}
    o = 4 + n
    for m in body.get('media') or []:
        size = m.get('size') if isinstance(m, dict) else None
        if not isinstance(size, int) or size < 0:
            raise fail
        b = plain[o:o + size]
        o += len(b)
        if len(b) != size or sha256_hex(b) != m.get('sha256'):
            raise fail
        media[m.get('id')] = b
    if o != len(plain):
        raise fail
    return body, media


def decode_exchange(text, password):
    """Déchiffre et vérifie un fichier .oegct : (corps, {id média: octets}, en-tête)."""
    header, payload = read_header(text)
    key = check_password(header, password)
    try:
        plain = crypto.gcm_decrypt(key, _b64(header.get('iv')), _b64(payload))
    except crypto.TagInvalide:
        raise EchangeErreur('altered') from None
    body, media = open_plain(plain, header)
    return body, media, header


def read_legacy(text, password=None):
    """Ancien paquet de données JSON (éventuellement chiffré) converti en corps d'échange : (corps, médias)."""
    t = str(text or '').lstrip()
    if not t.startswith('{'):
        raise EchangeErreur('format')
    try:
        obj = json.loads(t)
    except ValueError:
        raise EchangeErreur('format') from None
    if isinstance(obj, dict) and obj.get('format') == BACKUP_ENC_FORMAT:
        if not password:
            raise EchangeErreur('password-backup')
        key = crypto.pbkdf2_sha256(password, _b64(obj.get('salt')), int(obj.get('iterations') or crypto.KDF_ITERATIONS))
        try:
            obj = json.loads(crypto.gcm_decrypt(key, _b64(obj.get('iv')), _b64(obj.get('data'))).decode('utf-8', 'replace'))
        except (crypto.TagInvalide, ValueError):
            raise EchangeErreur('password-backup') from None
    if not isinstance(obj, dict) or obj.get('format') != PACKAGE_FORMAT:
        raise EchangeErreur('format')
    check = sha256_hex(jsjson.stringify({'entities': obj.get('entities'), 'media': obj.get('media')}).encode('utf-8', 'surrogatepass'))
    if check != obj.get('sha256'):
        raise EchangeErreur('integrity', 'empreinte d’intégrité (SHA-256) du paquet incorrecte : le fichier a été modifié')
    media = {mid: _b64(b64) for mid, b64 in (obj.get('media') or {}).items()}
    entities = obj.get('entities') or {}
    body = {
        'format': PACKAGE_FORMAT, 'id': 'paquet:' + str(obj.get('sha256')), 'createdAt': obj.get('exportedAt'), 'scope': 'all',
        'legacy': True, 'from': {'id': None, 'name': obj.get('device') or 'appareil inconnu', 'number': None},
        'sentBy': {'id': None, 'name': obj.get('exportedBy') or ''}, 'appVersion': obj.get('appVersion'), 'entities': entities,
        'sha256': obj.get('sha256'),
    }
    return body, media


def read_any(data, password, legacy_password=None):
    """Fichier reçu (octets) : (corps, médias, 'oegct' | 'paquet'). EchangeErreur si illisible ou altéré."""
    try:
        text = bytes(data).decode('utf-8')
    except UnicodeDecodeError:
        raise EchangeErreur('format') from None
    if text.startswith('﻿'):
        text = text[1:]
    if is_exchange_text(text):
        body, media, _ = decode_exchange(text, password)
        return body, media, 'oegct'
    body, media = read_legacy(text, legacy_password or password)
    return body, media, 'paquet'


# ---------------------------------------------------------------------------------------------------------------
# Écriture (tests, outils) : identique à encodeExchange de js/app/exchange-file.js
# ---------------------------------------------------------------------------------------------------------------
def pack_plain(core, media, compress=True):
    raw = jsjson.stringify(core).encode('utf-8', 'surrogatepass')
    packed = gzip.compress(raw) if compress else raw
    return struct.pack('>I', len(packed)) + packed + b''.join(b for _, b in media)


def encode_exchange(body, media, password, iterations=crypto.KDF_ITERATIONS, compress=True):
    """Texte d'un fichier .oegct. body : corps (entités…) ; media : [(id, octets)]. Retourne (texte, corps lu)."""
    index = [{'id': mid, 'size': len(b), 'sha256': sha256_hex(b)} for mid, b in media]
    core = {k: v for k, v in body.items() if k != 'sha256'}
    core.update({'format': FORMAT, 'v': VERSION, 'media': index})
    core = json.loads(json.dumps(core))
    core['sha256'] = body_hash(core)
    plain = pack_plain(core, media, compress)
    salt, iv, civ = os.urandom(16), os.urandom(12), os.urandom(12)
    key = crypto.pbkdf2_sha256(password, salt, iterations)
    ct = crypto.gcm_encrypt(key, iv, plain)
    check = crypto.gcm_encrypt(key, civ, CHECK_TEXT)
    b = lambda x: base64.b64encode(x).decode('ascii')
    header = {'format': FORMAT, 'v': VERSION, 'kdf': 'PBKDF2-SHA256', 'iterations': iterations, 'salt': b(salt), 'iv': b(iv),
              'check': {'iv': b(civ), 'ct': b(check)}, 'z': 'gzip' if compress else None}
    payload = b(ct)
    lines = '\n'.join(payload[i:i + 76] for i in range(0, len(payload), 76))
    return '%s %d\n%s\n%s\n' % (MAGIC, VERSION, json.dumps(header, separators=(',', ':')), lines), core
