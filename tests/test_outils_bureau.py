"""Outils Python d'administration « au bureau » (tools/bureau, bibliothèque standard seulement) : docs/OUTILS-BUREAU.md.

  1. Chiffrement en Python pur : AES (FIPS 197), AES-GCM (vecteurs officiels de la spécification GCM / NIST, IV de 96
     bits et autre longueur, tag faux refusé), mode compteur « par octets » identique au calcul bloc par bloc,
     identique au paquet « cryptography » s'il est installé, PBKDF2-SHA256 (RFC 7914), JSON identique à
     JSON.stringify / canonicalJSON (empreintes).
  2. Archive centrale (fichiers fabriqués par l'outil au format de l'application) : versions plus récentes,
     plus anciennes, identiques, concurrentes « à examiner » puis réglées, anciennes données sans vecteur, double
     réception, fichier altéré, empreinte incorrecte, mauvais mot de passe : refusés sans rien modifier.
  3. Fichiers produits PAR L'APPLICATION dans Chromium (tournée avec photo, signature et écart, tournée mixte non
     signée) lus par l'outil en Python pur : mauvais mot de passe, fichier altéré, réception, photos sur disque
     (empreintes), journal d'audit complet et intègre, sceau de la tournée signée vérifié, note figée et note
     provisoire IDENTIQUES à celles de l'application (tournée, commun, stations, feuilles), double réception sans
     effet, même fichier passé par un e-mail (CRLF, « .oegct.txt ») ; synthèse Excel valide (XML, openpyxl et
     LibreOffice s'ils sont présents) et CSV ; menu et sous-commandes en console.
  4. Deux tablettes : modifications concurrentes « à examiner » puis réglées après l'échange entre les tablettes ;
     fichier incrémental envoyé à l'autre tablette seulement : le bureau le RATE (journal incomplet signalé), « Tout
     envoyer » le rattrape.
  5. Sauvegarde (non chiffrée et chiffrée), conservation des N dernières, restauration vérifiée, refus d'une
     sauvegarde altérée, d'un mauvais mot de passe et d'un dossier non vide.
"""
import base64
import csv
import datetime
import hashlib
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from xml.etree import ElementTree

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUREAU = ROOT / 'tools' / 'bureau'
if str(BUREAU) not in sys.path:
    sys.path.insert(0, str(BUREAU))

from oegbureau import archive as arch  # noqa: E402
from oegbureau import crypto, echange, jsjson, sauvegarde, synthese  # noqa: E402

from conftest import TILE_HOSTS  # noqa: E402
from helpers import EXCHANGE_PASSWORD, answer_required, create_tour, goto_hash, js, open_setup, setup_standalone  # noqa: E402
from test_echange_tablettes import NO_SHARE, receive, send  # noqa: E402
from test_tablette_partagee import PW, SAKOURA, add_agent  # noqa: E402

PROG = BUREAU / 'oeg_bureau.py'
FAST = 1000            # itérations PBKDF2 des fichiers fabriqués par les tests (l'application : 310 000)


def h(x):
    return bytes.fromhex(x)


# ===============================================================================================================
# 1. Chiffrement et JSON
# ===============================================================================================================
def test_aes_vecteurs_fips197():
    pt = h('00112233445566778899aabbccddeeff')
    for key, ct in ((bytes(range(16)), '69c4e0d86a7b0430d8cdb78070b4c55a'), (bytes(range(24)), 'dda97ca4864cdfe06eaf70a0ec0d7191'),
                    (bytes(range(32)), '8ea2b7ca516745bfeafc49904b496089')):
        assert crypto.aes_encrypt_block(crypto.expand_key(key), pt).hex() == ct


# Vecteurs de la spécification de GCM (McGrew & Viega, repris par le NIST, CAVP gcmEncryptExtIV) : n° 1 à 4 (AES-128),
# 13 à 16 et 18 (AES-256 ; n° 18 : IV de 60 octets).
P64 = ('d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a721c3c0c95956809532fcf0e2449a6b525'
       'b16aedf5aa0de657ba637b391aafd255')
K128, K256 = 'feffe9928665731c6d6a8f9467308308', 'feffe9928665731c6d6a8f9467308308feffe9928665731c6d6a8f9467308308'
AAD = 'feedfacedeadbeeffeedfacedeadbeefabaddad2'
GCM = [
    ('00' * 16, '00' * 12, '', '', '', '58e2fccefa7e3061367f1d57a4e7455a'),
    ('00' * 16, '00' * 12, '00' * 16, '', '0388dace60b6a392f328c2b971b2fe78', 'ab6e47d42cec13bdf53a67b21257bddf'),
    (K128, 'cafebabefacedbaddecaf888', P64, '', '42831ec2217774244b7221b784d0d49ce3aa212f2c02a4e035c17e2329aca12e21d514b25466931c7d8f6a5aac84aa051ba30b396a0aac973d58e091473f5985',
     '4d5c2af327cd64a62cf35abd2ba6fab4'),
    (K128, 'cafebabefacedbaddecaf888', P64[:120], AAD, '42831ec2217774244b7221b784d0d49ce3aa212f2c02a4e035c17e2329aca12e21d514b25466931c7d8f6a5aac84aa051ba30b396a0aac973d58e091',
     '5bc94fbc3221a5db94fae95ae7121a47'),
    ('00' * 32, '00' * 12, '', '', '', '530f8afbc74536b9a963b4f1c4cb738b'),
    ('00' * 32, '00' * 12, '00' * 16, '', 'cea7403d4d606b6e074ec5d3baf39d18', 'd0d1c8a799996bf0265b98b5d48ab919'),
    (K256, 'cafebabefacedbaddecaf888', P64, '', '522dc1f099567d07f47f37a32a84427d643a8cdcbfe5c0c97598a2bd2555d1aa8cb08e48590dbb3da7b08b1056828838c5f61e6393ba7a0abcc9f662898015ad',
     'b094dac5d93471bdec1a502270e3cc6c'),
    (K256, 'cafebabefacedbaddecaf888', P64[:120], AAD, '522dc1f099567d07f47f37a32a84427d643a8cdcbfe5c0c97598a2bd2555d1aa8cb08e48590dbb3da7b08b1056828838c5f61e6393ba7a0abcc9f662',
     '76fc6ece0f4e1768cddf8853bb2d551b'),
    (K256, '9313225df88406e555909c5aff5269aa6a7a9538534f7da1e4c303d2a318a728c3c0c95156809539fcf0e2429a6b525416aedbf5a0de6a57a637b39b', P64[:120], AAD,
     '5a8def2f0c9e53f1f75d7853659e2a20eeb2b22aafde6419a058ab4f6f746bf40fc0c3b780f244452da3ebf1c5d82cdea2418997200ef82e44ae7e3f', 'a44a8266ee1c8eb0c8b5d4cf5ae9f19a'),
]


@pytest.mark.parametrize('k, iv, p, a, c, t', GCM)
def test_aes_gcm_vecteurs_nist(k, iv, p, a, c, t):
    out = crypto.gcm_encrypt(h(k), h(iv), h(p), h(a), pur=True)
    assert out.hex() == c + t
    assert crypto.gcm_decrypt(h(k), h(iv), out, h(a), pur=True) == h(p)
    bad = bytearray(out)
    bad[-1] ^= 1
    with pytest.raises(crypto.TagInvalide):
        crypto.gcm_decrypt(h(k), h(iv), bytes(bad), h(a), pur=True)
    if p:
        bad = bytearray(out)
        bad[0] ^= 0x80                                   # contenu modifié : authentification en échec
        with pytest.raises(crypto.TagInvalide):
            crypto.gcm_decrypt(h(k), h(iv), bytes(bad), h(a), pur=True)
    with pytest.raises(crypto.TagInvalide):              # autre clé
        crypto.gcm_decrypt(bytes(x ^ 1 for x in h(k)), h(iv), out, h(a), pur=True)


def test_mode_compteur_par_octets_et_flux():
    rk = crypto.expand_key(bytes(range(32)))
    eng = crypto._CtrEngine(rk)
    iv = bytes(range(12))
    for start, n in ((2, 1), (2, 37), (7, 70001), (0xFFFFFFF0, 40)):   # plusieurs lots, compteur qui reboucle (mod 2^32)
        ref = b''.join(crypto.aes_encrypt_block(rk, iv + ((start + i) & 0xFFFFFFFF).to_bytes(4, 'big')) for i in range(min(n, 300)))
        assert eng.keystream(iv, start, n)[:len(ref)] == ref
    ref = b''.join(crypto.aes_encrypt_block(rk, iv + (7 + i).to_bytes(4, 'big')) for i in range(70001))
    assert eng.keystream(iv, 7, 70001) == ref, 'lots de 32 768 blocs enchaînés'
    data = os.urandom(150001)
    key, nonce = os.urandom(32), os.urandom(12)
    whole = crypto.gcm_encrypt(key, nonce, data, pur=True)
    g = crypto.GcmFlux(key, nonce, True, pur=True, taille_prevue=len(data))
    parts = b''.join(g.update(data[i:i + 4099]) for i in range(0, len(data), 4099)) + g.finalize()
    assert parts == whole, 'chiffrement par morceaux = chiffrement d’un bloc'
    d = crypto.GcmFlux(key, nonce, False, pur=True)
    ct = whole[:-16]
    back = b''.join(d.update(ct[i:i + 5000]) for i in range(0, len(ct), 5000))
    d.finalize(whole[-16:])
    assert back == data


def test_gcm_identique_au_paquet_cryptography():
    aead = pytest.importorskip('cryptography.hazmat.primitives.ciphers.aead')
    for n in (0, 15, 16, 1000, 100003):
        k, iv, d, a = os.urandom(32), os.urandom(12), os.urandom(n), os.urandom(n % 23)
        out = crypto.gcm_encrypt(k, iv, d, a, pur=True)
        assert out == aead.AESGCM(k).encrypt(iv, d, a or None)
        assert crypto.gcm_decrypt(k, iv, out, a) == d, 'accélérateur facultatif'
    assert crypto.accelerateur() in ('python', 'cryptography')


def test_pbkdf2_sha256_vecteurs_rfc7914():
    assert crypto.pbkdf2_sha256('passwd', b'salt', 1, 64).hex() == (
        '55ac046e56e3089fec1691c22544b605f94185216dde0465e68b9d57c20dacbc49ca9cccf179b645991664b39d77ef317c71b845b1e30bd509112041d3a19783')
    assert crypto.pbkdf2_sha256('Password', b'NaCl', 80000, 64).hex() == (
        '4ddcd8f60b98be21830cee5ef22701f9641a4418d04c0414aeff08876b34ab56a1d425a1225833549adb841b51c9b3176a272bdebba1d078478f62b397f33c8d')
    assert crypto._pbkdf2_pur(b'Password', b'NaCl', 500, 64) == crypto.pbkdf2_sha256('Password', b'NaCl', 500, 64), 'repli en Python pur'
    assert crypto.pbkdf2_sha256('échange-équipe', b's' * 16, 10) == hashlib.pbkdf2_hmac('sha256', 'échange-équipe'.encode('utf-8'), b's' * 16, 10), 'UTF-8 comme TextEncoder'


def test_json_comme_javascript():
    cases = {0.1: '0.1', 1e21: '1e+21', 1e-7: '1e-7', 0.000001: '0.000001', 100.0: '100', -0.0: '0', 2 ** 53: '9007199254740992',
             123456789012345680000.0: '123456789012345680000', 1.5e300: '1.5e+300', 5e-324: '5e-324', 0.1 + 0.2: '0.30000000000000004'}
    for x, s in cases.items():
        assert jsjson.js_number(x) == s, x
    obj = {'b': 1, 'a': [1.5, 'é\n\t\u0001"\\ ', None, True], '😀': 2, '￿': 3, 'Z': {'y': -0.0}}
    assert jsjson.canonical(obj) == '{"Z":{"y":0},"a":[1.5,"é\\n\\t\\u0001\\"\\\\ ",null,true],"b":1,"😀":2,"￿":3}', \
        'clés triées par unités UTF-16 (😀 avant U+FFFF), comme Array#sort'
    assert jsjson.stringify({'z': 1, 'a': 2}) == '{"z":1,"a":2}'
    assert jsjson.js_string('\ud800') == '"\\ud800"', 'demi-codet isolé échappé (JSON.stringify, ES2019)'


def test_noms_de_fichiers_surs():
    assert arch.nom_sur('Crique Saül / Roura : photo*?.jpg') == 'Crique-Saul-Roura-photo-.jpg'
    assert arch.nom_sur('CON') == '_CON' and arch.nom_sur('..') == 'sans-nom' and arch.nom_sur('AUD-2026-000123') == 'AUD-2026-000123'
    assert all(c.isalnum() or c in '._-' for c in arch.nom_sur('été « ’ » \\ <>|:"*?'))


# ===============================================================================================================
# 2. Archive centrale : fichiers fabriqués au format de l'application
# ===============================================================================================================
DEV1, DEV2 = 'aaaaaaaa-0000-4000-8000-000000000001', 'bbbbbbbb-0000-4000-8000-000000000002'


def entite(i, vv, maj, **extra):
    e = {'id': i, 'number': 'AUD-2026-0%05d' % int(i.split('-')[-1]), 'status': 'en_cours', 'providerId': 'prov-TL1', 'updatedAt': maj,
         'updatedByName': 'Agent', 'responses': {}, '_vv': vv}
    e.update(extra)
    return e


def fichier(tmp, nom, entities, device=DEV1, name='Tablette 1', number=1, media=(), password=EXCHANGE_PASSWORD, scope='changes', trail=()):
    body = {'id': nom + '-' + os.urandom(4).hex(), 'createdAt': '2026-11-20T12:00:00.000Z', 'scope': scope, 'mediaScope': 'unsent',
            'from': {'id': device, 'name': name, 'number': number}, 'sentBy': {'id': 'u1', 'name': 'Alice Dupont', 'role': 'admin', 'username': 'adupont'},
            'appVersion': '1.0.9', 'entities': dict(entities, **({'trail': list(trail)} if trail else {}))}
    text, _ = echange.encode_exchange(body, list(media), password, iterations=FAST)
    p = tmp / nom
    p.write_text(text, encoding='ascii')
    return p


def snapshot(a):
    """Contenu de l'archive (sans le journal des opérations ni les refus)."""
    out = {}
    for t in ('fichiers', 'versions', 'entites', 'conflits', 'journal', 'medias'):
        cols = '*' if t != 'fichiers' else 'sha256, nom, chemin, corps_id'
        out[t] = [tuple(r) for r in a.db.execute('SELECT %s FROM %s ORDER BY 1' % (cols, t))]
    return out


def test_versions_comme_l_application(tmp_path):
    a = arch.Archive(tmp_path / 'bureau')
    X = 'audit-00001'
    v1 = entite(X, {DEV1: 1}, '2026-11-20T10:00:00.000Z')
    f1 = fichier(tmp_path, 'f1.oegct', {'audit': [v1]})
    b = a.recevoir_fichier(str(f1), EXCHANGE_PASSWORD)
    assert b['statut'] == 'integre' and b['tournees']['nouvelles'] == ['AUD-2026-000001']
    # Plus récente : remplace
    v2 = dict(v1, _vv={DEV1: 2}, status='termine', updatedAt='2026-11-20T11:00:00.000Z')
    a.recevoir_fichier(str(fichier(tmp_path, 'f2.oegct', {'audit': [v2]})), EXCHANGE_PASSWORD)
    assert a.courante('audit', X)['status'] == 'termine'
    # Plus ancienne (fichier ancien reçu en retard) : ignorée, jamais d'écrasement
    old = dict(v1, responses={'it-x': {'status': 'C'}})
    b = a.recevoir_fichier(str(fichier(tmp_path, 'f0.oegct', {'audit': [old]})), EXCHANGE_PASSWORD)
    assert b['ignorees'] == 1 and a.courante('audit', X)['status'] == 'termine'
    # Concurrente (modifiée sur la tablette 2 à partir de v1, sans échange) : les deux gardées, « à examiner »
    v3 = dict(v1, _vv={DEV1: 1, DEV2: 1}, responses={'it-y': {'status': 'NC'}}, updatedAt='2026-11-20T10:30:00.000Z')
    b = a.recevoir_fichier(str(fichier(tmp_path, 'f3.oegct', {'audit': [v3]}, device=DEV2, name='Tablette 2', number=2)), EXCHANGE_PASSWORD)
    assert [c['libelle'] for c in b['concurrentes']] == ['AUD-2026-000001'], b
    assert ('audit', X) in a.a_examiner()
    e = a.etat()
    assert len(e['conflits']) == 1 and {v['tablette'] for v in e['conflits'][0]['versions']} == {'Tablette 1', 'Tablette 2'}
    assert a.courante('audit', X)['status'] == 'termine', 'version affichée : la plus récente'
    t = synthese.construire(a)
    col = t['Tournées'][0].index('À examiner (versions concurrentes)')
    assert t['Tournées'][1][col] == 'Oui'
    # Même contenu que la version concurrente, vecteur plus grand : versions réunies, toujours à examiner
    v3b = dict(v3, _vv={DEV1: 1, DEV2: 2})
    b = a.recevoir_fichier(str(fichier(tmp_path, 'f3b.oegct', {'audit': [v3b]}, device=DEV2)), EXCHANGE_PASSWORD)
    assert b['identiques'] == 1 and ('audit', X) in a.a_examiner()
    # Version fusionnée (après échange entre les tablettes) qui contient les deux : réglé
    v4 = dict(v2, _vv={DEV1: 2, DEV2: 3}, responses={'it-y': {'status': 'NC'}}, updatedAt='2026-11-20T12:00:00.000Z')
    b = a.recevoir_fichier(str(fichier(tmp_path, 'f4.oegct', {'audit': [v4]}, device=DEV2)), EXCHANGE_PASSWORD)
    assert [r['libelle'] for r in b['resolus']] == ['AUD-2026-000001'] and not a.a_examiner()
    cur = a.courante('audit', X)
    assert cur['status'] == 'termine' and cur['responses'] == {'it-y': {'status': 'NC'}}
    assert a.db.execute('SELECT resolu_le IS NOT NULL FROM conflits').fetchone()[0] == 1
    assert a.db.execute("SELECT COUNT(*) FROM versions WHERE eid = ?", (X,)).fetchone()[0] == 4, 'historique : toutes les versions retenues un jour'
    # Tournée signée sur une tablette, modifiée sans signature sur l'autre : la signée est affichée
    s1 = entite('audit-00002', {DEV1: 3}, '2026-11-21T10:00:00.000Z', lock={'lockedAt': '2026-11-21T10:00:00.000Z', 'contentHash': 'x'}, status='signe')
    s2 = entite('audit-00002', {DEV1: 2, DEV2: 1}, '2026-11-21T11:00:00.000Z')
    a.recevoir_fichier(str(fichier(tmp_path, 'f5.oegct', {'audit': [s1]})), EXCHANGE_PASSWORD)
    a.recevoir_fichier(str(fichier(tmp_path, 'f6.oegct', {'audit': [s2]}, device=DEV2)), EXCHANGE_PASSWORD)
    assert a.courante('audit', 'audit-00002')['status'] == 'signe' and ('audit', 'audit-00002') in a.a_examiner()
    # Anciennes données sans vecteur de versions (ancien paquet) : la plus récente par date ; une version numérotée l'emporte
    l1 = {'id': 'site-1', 'code': '1', 'name': 'Station A', 'updatedAt': '2026-01-01T00:00:00.000Z'}
    l2 = dict(l1, name='Station A bis', updatedAt='2026-02-01T00:00:00.000Z')
    a.recevoir_fichier(str(fichier(tmp_path, 'l2.oegct', {'site': [l2]})), EXCHANGE_PASSWORD)
    a.recevoir_fichier(str(fichier(tmp_path, 'l1.oegct', {'site': [l1]})), EXCHANGE_PASSWORD)
    assert a.courante('site', 'site-1')['name'] == 'Station A bis'
    a.recevoir_fichier(str(fichier(tmp_path, 'l3.oegct', {'site': [dict(l1, name='Station A ter', _vv={DEV1: 1})]})), EXCHANGE_PASSWORD)
    assert a.courante('site', 'site-1')['name'] == 'Station A ter'
    # Pierre tombale : donnée supprimée sur la tablette
    a.recevoir_fichier(str(fichier(tmp_path, 'del.oegct', {'site': [dict(l1, name='Station A ter', _vv={DEV1: 2}, _deleted=True)]})), EXCHANGE_PASSWORD)
    assert a.courante('site', 'site-1') is None and a.courante('site', 'site-1', avec_supprimees=True)['_deleted'] is True
    a.close()


def test_refus_sans_rien_modifier(tmp_path):
    a = arch.Archive(tmp_path / 'bureau')
    a.recevoir_fichier(str(fichier(tmp_path, 'base.oegct', {'audit': [entite('audit-00009', {DEV1: 1}, '2026-11-20T10:00:00.000Z')]})), EXCHANGE_PASSWORD)
    before = snapshot(a)
    imp = pathlib.Path(a.chemin('a_importer'))
    # Mauvais mot de passe : refusé, le fichier reste dans « a_importer » (nouvel essai possible)
    p = fichier(imp, 'OEG-echange_Tablette-1_2026-11-20_12h00.oegct', {'audit': [entite('audit-00010', {DEV1: 1}, 'x')]})
    b = a.recevoir_fichier(str(p), 'pas-le-bon-mot-de-passe')
    assert b['statut'] == 'refuse' and b['code'] == 'password' and p.exists() and snapshot(a) == before
    # Contenu chiffré altéré (un caractère base64 changé) : authentification AES-GCM en échec
    text = p.read_text()
    i = text.index('\n', text.index('\n') + 1) + 30                                    # dans le contenu chiffré
    alt = imp / 'altere.oegct'
    alt.write_text(text[:i] + ('B' if text[i] != 'B' else 'C') + text[i + 1:])
    b = a.recevoir_fichier(str(alt), EXCHANGE_PASSWORD)
    assert b['code'] == 'altered' and not alt.exists() and (pathlib.Path(a.dossier) / b['deplace_vers']).exists() and snapshot(a) == before
    # Corps ré-chiffré avec une empreinte SHA-256 fausse : 'integrity'
    body, media, header = echange.decode_exchange(text, EXCHANGE_PASSWORD)
    body['entities']['audit'][0]['status'] = 'signe'                                   # modifié après coup
    plain = echange.pack_plain(body, list(media.items()))
    salt, iv, civ = os.urandom(16), os.urandom(12), os.urandom(12)
    key = crypto.pbkdf2_sha256(EXCHANGE_PASSWORD, salt, FAST)
    b64 = lambda x: base64.b64encode(x).decode()
    hdr = {'format': echange.FORMAT, 'v': 1, 'kdf': 'PBKDF2-SHA256', 'iterations': FAST, 'salt': b64(salt), 'iv': b64(iv),
           'check': {'iv': b64(civ), 'ct': b64(crypto.gcm_encrypt(key, civ, echange.CHECK_TEXT))}, 'z': 'gzip'}
    forged = imp / 'empreinte.oegct'
    forged.write_text('OEG-CT-ECHANGE 1\n%s\n%s\n' % (json.dumps(hdr), b64(crypto.gcm_encrypt(key, iv, plain))))
    b = a.recevoir_fichier(str(forged), EXCHANGE_PASSWORD)
    assert b['code'] == 'integrity' and snapshot(a) == before
    # Fichier tronqué, fichier quelconque, version plus récente du format
    for nom, contenu, code in (('tronque.oegct', text[:-41], 'altered'), ('photo.txt', 'bonjour', 'format'),
                               ('futur.oegct', text.replace('OEG-CT-ECHANGE 1', 'OEG-CT-ECHANGE 2', 1), 'version')):
        (imp / nom).write_text(contenu)
        assert a.recevoir_fichier(str(imp / nom), EXCHANGE_PASSWORD)['code'] == code, nom
    assert snapshot(a) == before
    e = a.etat()
    assert {r['code'] for r in e['refus']} == {'password', 'altered', 'integrity', 'format', 'version'}
    assert e['en_attente'] == ['OEG-echange_Tablette-1_2026-11-20_12h00.oegct'], 'seul le fichier au mauvais mot de passe attend'
    # Bon mot de passe : reçu
    assert a.recevoir_fichier(str(p), EXCHANGE_PASSWORD)['statut'] == 'integre' and not p.exists()
    a.close()


def test_ancien_paquet_json(tmp_path):
    a = arch.Archive(tmp_path / 'bureau')
    entities = {'audit': [entite('audit-00020', {}, '2026-05-01T08:00:00.000Z')]}
    photo = b'\xff\xd8\xff photo'
    media = {'m1': base64.b64encode(photo).decode()}
    pkg = {'format': 'oeg-audit-package-v1', 'exportedAt': '2026-05-01T09:00:00.000Z', 'exportedBy': 'Alice', 'device': 'Tablette 1',
           'appVersion': '1.0.5', 'entities': dict(entities, media=[{'id': 'm1', 'mime': 'image/jpeg', 'kind': 'photo', 'name': 'p.jpg', 'auditId': 'audit-00020', 'sha256': hashlib.sha256(photo).hexdigest()}]),
           'media': media}
    pkg['sha256'] = hashlib.sha256(jsjson.stringify({'entities': pkg['entities'], 'media': media}).encode()).hexdigest()
    p = tmp_path / 'paquet.json'
    p.write_text(json.dumps(pkg, ensure_ascii=False), encoding='utf-8')
    b = a.recevoir_fichier(str(p), None)
    assert b['statut'] == 'integre' and b['format'] == 'paquet' and b['medias'] == 1
    assert (pathlib.Path(a.dossier) / a.db.execute('SELECT chemin FROM medias').fetchone()[0]).read_bytes() == photo
    assert 'AUD-2026-000020' in a.db.execute('SELECT chemin FROM medias').fetchone()[0]
    pkg['entities']['audit'][0]['status'] = 'signe'
    p.write_text(json.dumps(pkg), encoding='utf-8')
    assert a.recevoir_fichier(str(p), None)['code'] == 'integrity'
    a.close()


# ===============================================================================================================
# 3. Fichiers produits par l'application (Chromium)
# ===============================================================================================================
RANDOM_STATUSES = """
const { allItems, allowedResponses } = await import('./js/domain/grids.js');
const a = store.get('audit', arg.id);
let seed = arg.seed; const rnd = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
await A.updateAudit(a, x => {
  for (const it of allItems(A.effectiveGrid(a))) {
    if (it.kind === 'conformity' && rnd() < 0.85) {
      const allowed = allowedResponses(it);
      x.responses[it.id] = { ...(x.responses[it.id] || {}), status: allowed[Math.floor(rnd() * allowed.length)], at: new Date().toISOString(), by: session.user.id, byName: session.user.name };
    } else if (it.input && it.input.type === 'select' && (it.input.options || []).length && rnd() < 0.7) {
      const o = it.input.options[Math.floor(rnd() * it.input.options.length)];
      x.responses[it.id] = { ...(x.responses[it.id] || {}), value: o && typeof o === 'object' ? o.value : o, at: new Date().toISOString() };
    }
  }
}, { reason: 'Saisie de test' });"""
GRADES_JS = """const keys = ['n10', 'points', 'max', 'evaluated', 'C', 'P', 'NC', 'NA', 'unanswered', 'majors', 'excluded'];
const c = x => x ? Object.fromEntries(keys.map(k => [k, x[k] ?? null])) : null;
const g = A.tourGrades(store.get('audit', arg));
return { state: g.state, tour: c(g.tour), tournee: c(g.tournee), label: g.tour.label,
  stations: Object.fromEntries(Object.entries(g.stations).map(([k, v]) => [k, c(v)])), sheets: Object.fromEntries(Object.entries(g.sheets).map(([k, v]) => [k, c(v)])) };"""
KEYS = ['n10', 'points', 'max', 'evaluated', 'C', 'P', 'NC', 'NA', 'unanswered', 'majors', 'excluded']


def py_grades(r):
    c = lambda x: {k: x.get(k) for k in KEYS} if x else None
    return {'state': r['state'], 'tour': c(r['tour']), 'tournee': c(r['tournee']), 'label': r['tour']['label'],
            'stations': {k: c(v) for k, v in r['stations'].items()}, 'sheets': {k: c(v) for k, v in r['sheets'].items()}}


def send_as(page, folder, prefix, **kw):
    """send() puis nom unique (plusieurs envois dans la même minute portent le même nom)."""
    p = send(page, folder, **kw)
    dest = p.with_name(prefix + '_' + p.name)
    p.rename(dest)
    return dest


def new_tablet(browser, label):
    ctx = browser.new_context(viewport={'width': 1280, 'height': 900}, locale='fr-FR', timezone_id='America/Cayenne', accept_downloads=True)
    ctx.route(TILE_HOSTS, lambda route: route.abort())
    ctx.set_default_timeout(30000)
    ctx.add_init_script(NO_SHARE)
    page = ctx.new_page()
    page.label = label
    page.errors = []
    page.on('pageerror', lambda e: page.errors.append(str(e)))
    return ctx, page


@pytest.fixture(scope='module')
def fichiers_app(browser, app_url, tmp_path_factory):
    """Fichiers d'échange produits par l'application et valeurs calculées par l'application elle-même."""
    out = tmp_path_factory.mktemp('fichiers-app')
    ctx, t1 = new_tablet(browser, 'tablette 1')
    try:
        setup_standalone(t1, app_url, device='Tablette 1', device_no=1, name='Alice Dupont', username='adupont')
        sign = create_tour(t1, 'ce', [SAKOURA], 'prov-TL1')
        answer_required(t1, sign['id'])
        js(t1, RANDOM_STATUSES, {'id': sign['id'], 'seed': 7})
        photo = (ROOT / 'tests' / 'fixtures' / 'photo.jpg').read_bytes()
        media = js(t1, """const { saveMedia } = await import('./js/core/media.js');
            const m = await saveMedia(new Uint8Array(arg.bytes), { mime: 'image/jpeg', kind: 'photo', name: 'Flacons étiquetés.jpg', auditId: arg.id, link: { type: 'audit', id: arg.id, itemId: 'it-F2-2.2' } });
            const d = await A.createDeviation(store.get('audit', arg.id), { itemId: 'it-F4-2@09281718', itemCode: 'F4.2', requirement: 'Calibration des sondes',
              description: 'Calibration du pH non faite le jour même', criticalityCode: 'MAJ', dueDate: '2026-01-15', correctiveActionRequested: 'Calibrer chaque matin' });
            return { id: m.id, sha256: m.sha256, dev: d.number };""", {'id': sign['id'], 'bytes': list(photo)})
        mixed = js(t1, """const a = await A.createAudit({ auditType: 'bio', providerId: 'prov-HYDRECO', stations: [{ siteId: 'site-09160201', prestationId: 'pres-BIO-2026-09160201', parts: ['bio', 'ce'] }, { siteId: 'site-09271503', parts: ['ce'] }] });
            return { id: a.id, number: a.number };""")
        answer_required(t1, mixed['id'])
        js(t1, RANDOM_STATUSES, {'id': mixed['id'], 'seed': 11})
        f1 = send_as(t1, out, '1')
        sealed = js(t1, """await A.finishAudit(store.get('audit', arg));
            await A.signAudit(store.get('audit', arg), 'auditor', { bytes: new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 1, 2]), mime: 'image/png', name: session.user.name, fn: 'Contrôleur OEG' });
            await A.signAudit(store.get('audit', arg), 'provider', { name: 'Représentant TL1', refused: true, comment: 'Absent au moment de la signature' });
            const a = await A.lockAudit(store.get('audit', arg));
            return { hash: a.lock.contentHash, ok: (await A.verifyAuditSeal(a)).ok, grading: a.grading.tour, signature: a.signatures.auditor.mediaId };""", sign['id'])
        assert sealed['ok']
        f2 = send_as(t1, out, '2')
        expected = {
            'signed': js(t1, GRADES_JS, sign['id']), 'mixed': js(t1, GRADES_JS, mixed['id']),
            'trail': js(t1, "return store.all('trail').length;"), 'numbers': js(t1, "return store.all('audit').map(a => a.number).sort();"),
            'audits': js(t1, "return Object.fromEntries(store.all('audit').map(a => [a.id, a]));"),
        }
        assert not t1.errors, t1.errors
    finally:
        ctx.close()
    return {'f1': f1, 'f2': f2, 'sign': sign, 'mixed': mixed, 'media': media, 'photo': photo, 'sealed': sealed, 'expected': expected}


@pytest.mark.lent
def test_reception_des_fichiers_de_l_application(fichiers_app, tmp_path, monkeypatch):
    monkeypatch.setenv('OEG_BUREAU_PUR', '1')                  # PC sans rien d'installé : AES-GCM en Python pur
    F = fichiers_app
    a = arch.Archive(tmp_path / 'donnees-bureau')
    imp = pathlib.Path(a.chemin('a_importer'))
    for f in (F['f1'], F['f2']):
        shutil.copy(f, imp / f.name)
    empty = snapshot(a)
    # Mauvais mot de passe : rien n'est modifié, les fichiers attendent
    for p in a.fichiers_en_attente():
        assert a.recevoir_fichier(p, 'mauvais-mot-de-passe')['code'] == 'password'
    assert snapshot(a) == empty and len(a.fichiers_en_attente()) == 2
    # Fichier altéré : refusé sans rien modifier
    text = F['f1'].read_text(encoding='ascii')
    i = len(text) // 2
    alt = imp / 'OEG-echange_altere.oegct'
    alt.write_text(text[:i] + ('A' if text[i] != 'A' else 'B') + text[i + 1:], encoding='ascii')
    assert a.recevoir_fichier(str(alt), EXCHANGE_PASSWORD)['code'] in ('altered', 'integrity') and snapshot(a) == empty
    # Bon mot de passe : les deux fichiers
    bilans = [a.recevoir_fichier(p, EXCHANGE_PASSWORD) for p in a.fichiers_en_attente()]
    assert [b['statut'] for b in bilans] == ['integre', 'integre'] and not a.fichiers_en_attente()
    assert sorted(b['tablette'] for b in bilans) == ['Tablette 1', 'Tablette 1']
    for b in bilans:
        rec = pathlib.Path(a.dossier) / b['chemin']
        assert hashlib.sha256(rec.read_bytes()).hexdigest() == b['sha256'], 'copie exacte du fichier reçu'
        assert not os.access(rec, os.W_OK) or os.name == 'nt' or os.geteuid() == 0, 'archive en lecture seule'
    # Données : tournées, écart, agents, référentiels
    assert sorted(x['number'] for x in a.toutes('audit')) == F['expected']['numbers']
    signed = a.courante('audit', F['sign']['id'])
    assert signed['lock']['contentHash'] == F['sealed']['hash'] and signed == {k: v for k, v in F['expected']['audits'][F['sign']['id']].items() if k not in ('_rev', '_lv')}
    assert [d['number'] for d in a.toutes('deviation')] == [F['media']['dev']]
    assert len(a.toutes('site')) == 108 and a.courante('provider', 'prov-TL1')
    # Photos et signature sur disque, dans le dossier de la tournée, empreintes conformes
    rows = {r['id']: dict(r) for r in a.db.execute('SELECT * FROM medias')}
    assert set(rows) == {F['media']['id'], F['sealed']['signature']}
    photo = pathlib.Path(a.dossier) / rows[F['media']['id']]['chemin']
    assert photo.read_bytes() == F['photo'] and hashlib.sha256(photo.read_bytes()).hexdigest() == F['media']['sha256']
    assert photo.parent.name == F['sign']['number'] and photo.name.endswith('_photo_Flacons-etiquetes_' + F['media']['id'][:8] + '.jpg'), photo
    assert (pathlib.Path(a.dossier) / rows[F['sealed']['signature']]['chemin']).suffix == '.png'
    # Journal d'audit : complet (sauf l'entrée « envoi » du dernier fichier, écrite après sa création), empreintes et
    # chaînage vérifiés
    j = a.journal_par_tablette()
    assert len(j) == 1 and j[0]['nom'] == 'Tablette 1' and j[0]['entrees'] == F['expected']['trail'] - 1 and j[0]['premier'] == 1
    assert not j[0]['manquants'] and not j[0]['invalides'] and not j[0]['ruptures']
    # Notes : identiques à l'application (figée pour la tournée signée, provisoire recalculée pour la tournée mixte)
    ctx = synthese.Contexte(a)
    rs, calc_s = ctx.grades(signed)
    rm, calc_m = ctx.grades(a.courante('audit', F['mixed']['id']))
    assert py_grades(rs) == F['expected']['signed'] and rs['state'] == 'figee' and calc_s == synthese.CALCULS['figee']
    assert py_grades(rm) == F['expected']['mixed'] and rm['state'] == 'provisoire' and calc_m == synthese.CALCULS['exact']
    assert rs['tour']['note'] == F['sealed']['grading']['note']
    assert len(rm['sheets']) > 5 and len(rm['stations']) == 2
    # Sceau de la tournée signée vérifié au bureau
    assert synthese.verifier_sceau(signed, a.toutes('deviation'), a.toutes('media')) == 'Oui'
    tampered = dict(signed, responses=dict(signed['responses'], **{'it-F2-1.4': {'value': '2026-01-01'}}))
    assert synthese.verifier_sceau(tampered, a.toutes('deviation'), a.toutes('media')).startswith('NON')
    # Double réception : rien ne change
    before = snapshot(a)
    shutil.copy(F['f1'], imp / F['f1'].name)
    b = a.recevoir_fichier(str(imp / F['f1'].name), EXCHANGE_PASSWORD)
    assert b['statut'] == 'deja_recu' and snapshot(a) == before and not a.fichiers_en_attente()
    # Le même fichier passé par un e-mail (CRLF, renommé « .oegct.txt ») : lu, aucune donnée modifiée
    crlf = imp / (F['f2'].name + '.txt')
    crlf.write_bytes(F['f2'].read_bytes().replace(b'\n', b'\r\n'))
    b = a.recevoir_fichier(str(crlf), EXCHANGE_PASSWORD)
    after = snapshot(a)
    assert b['statut'] == 'integre' and b['ignorees'] > 0 and not b['ajouts'] and not b['remplacements'] and b['medias'] == 0
    assert after['versions'] == before['versions'] and after['entites'] == before['entites'] and after['medias'] == before['medias']
    assert 'aucun changement' in arch.resume(b) or 'déjà connue' in arch.resume(b)
    # Aucune écriture vers les tablettes : aucun fichier d'échange produit par l'outil
    assert not [p for p in pathlib.Path(a.dossier).rglob('*.oegct') if not {'recus', 'refuses'} & set(p.parts)]
    a.close()


def _xlsx_valide(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        names = z.namelist()
        for n in ('[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml', 'xl/_rels/workbook.xml.rels', 'xl/styles.xml'):
            assert n in names
        for n in names:
            if n.endswith(('.xml', '.rels')):
                ElementTree.fromstring(z.read(n))            # XML bien formé
        wb = ElementTree.fromstring(z.read('xl/workbook.xml'))
        ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        return [s.get('name') for s in wb.find('m:sheets', ns)]


@pytest.mark.lent
def test_synthese_excel_et_csv(fichiers_app, tmp_path):
    F = fichiers_app
    a = arch.Archive(tmp_path / 'donnees-bureau')
    for f in (F['f1'], F['f2']):
        assert a.recevoir_fichier(str(f), EXCHANGE_PASSWORD, supprimer_source=False)['statut'] == 'integre'
    r = synthese.ecrire(a, horodatage='2026-11-29_18h00')
    assert os.path.basename(r['xlsx']) == 'synthese_2026-11-29_18h00.xlsx'
    sheets = _xlsx_valide(r['xlsx'])
    assert sheets == ['Tournées', 'Notes par feuille', 'Écarts', 'Moyennes', 'Stations contrôlées', 'Informations']
    t = r['tables']
    head = t['Tournées'][0]
    rows = {row[0]: dict(zip(head, row)) for row in t['Tournées'][1:]}
    s, m = rows[F['sign']['number']], rows[F['mixed']['number']]
    exp_s, exp_m = F['expected']['signed'], F['expected']['mixed']
    assert s['Note /20'] == exp_s['tour']['n10'] / 10 and s['Appréciation'] == exp_s['label'] and s['État de la note'] == 'figée à la signature'
    assert s['Statut'] == 'Signé — verrouillé' and s['Sceau vérifié au bureau'] == 'Oui' and s['Écarts'] == 1 and s['Écarts ouverts'] == 1
    assert s['Prestataire'] and s['Réseau(x)'] == 'RCO' and 'Crique Sakoura (09281718)' == s['Stations'] and s['Contrôleurs OEG'] == 'Alice Dupont'
    assert m['Note /20'] == exp_m['tour']['n10'] / 10 and m['État de la note'] == 'provisoire (tournée non signée)' and 'Biologie + Chimie' in m['Stations']
    assert m['Calcul de la note'] == 'recalculée par l’outil (même calcul que l’application)' and m['Nombre de stations'] == 2
    notes_rows = [dict(zip(t['Notes par feuille'][0], x)) for x in t['Notes par feuille'][1:]]
    feuilles_m = [x for x in notes_rows if x['Tournée'] == F['mixed']['number'] and x['Portée'] == 'Feuille']
    assert len(feuilles_m) == len(exp_m['sheets']) and len([x for x in notes_rows if x['Tournée'] == F['mixed']['number'] and x['Portée'] == 'Station']) == 2
    graded = [x for x in feuilles_m if x['Note /20'] != '']
    assert sorted(round(x['Note /20'] * 10) for x in graded) == sorted(v['n10'] for v in exp_m['sheets'].values() if v['n10'] is not None)
    ecart = dict(zip(t['Écarts'][0], t['Écarts'][1]))
    assert ecart['Numéro'] == F['media']['dev'] and ecart['Criticité'] == 'Écart majeur' and ecart['Statut'] == 'Ouvert'
    assert ecart['Échéance'] == datetime.date(2026, 1, 15) and ecart['En retard'] == 'Oui' and ecart['Action corrective demandée'] == 'Calibrer chaque matin'
    moy = [dict(zip(t['Moyennes'][0], x)) for x in t['Moyennes'][1:]]
    assert moy[0]['Regroupement'] == 'Ensemble des tournées signées' and moy[0]['Tournées signées notées'] == 1 and moy[0]['Moyenne /20'] == exp_s['tour']['n10'] / 10
    assert {(x['Regroupement'], x['Réseau']) for x in moy} >= {('Par réseau', 'RCO'), ('Prestataire × réseau', 'RCO')}
    st = [dict(zip(t['Stations contrôlées'][0], x)) for x in t['Stations contrôlées'][1:]]
    assert {x['Code'] for x in st} == {'09281718', '09160201', '09271503'}
    # Période : aucune tournée en 2025
    vide = synthese.construire(a, du='2025-01-01', au='2025-12-31')
    assert len(vide['Tournées']) == 1 and len(vide['Écarts']) == 1
    # CSV (UTF-8 avec BOM, « ; ») : mêmes lignes
    with open([p for p in r['csv'] if p.endswith('tournees.csv')][0], encoding='utf-8-sig', newline='') as f:
        lignes = list(csv.reader(f, delimiter=';'))
    assert lignes[0] == head and len(lignes) == len(t['Tournées'])
    # Lecture par openpyxl et LibreOffice (s'ils sont présents)
    try:
        import openpyxl
    except ImportError:
        openpyxl = None
    if openpyxl:
        wb = openpyxl.load_workbook(r['xlsx'])
        assert wb.sheetnames == sheets and wb['Tournées'].max_row == len(t['Tournées'])
        assert isinstance(wb['Écarts']['L2'].value, datetime.datetime) and wb['Écarts']['L2'].value.date() == datetime.date(2026, 1, 15)
    soffice = shutil.which('soffice') or shutil.which('libreoffice')
    if soffice:
        out = tmp_path / 'lo'
        subprocess.run([soffice, '--headless', '--norestore', '-env:UserInstallation=file://' + str(tmp_path / 'lo-profil'), '--convert-to', 'csv',
                        '--outdir', str(out), r['xlsx']], capture_output=True, timeout=180)
        conv = list(out.glob('*.csv'))
        assert conv and F['sign']['number'] in conv[0].read_text(encoding='utf-8', errors='replace'), 'classeur ouvert par LibreOffice'
    a.close()


def run_cli(args, stdin='', dossier=None, timeout=300):
    env = dict(os.environ, OEG_BUREAU_PUR='1', PYTHONIOENCODING='utf-8')
    cmd = [sys.executable, str(PROG)] + (['--dossier', str(dossier)] if dossier else []) + args
    p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, encoding='utf-8', env=env, timeout=timeout, start_new_session=True)
    return p.returncode, p.stdout + p.stderr


@pytest.mark.lent
def test_console_menu_et_sous_commandes(fichiers_app, tmp_path):
    F = fichiers_app
    d = tmp_path / 'donnees-bureau'
    code, out = run_cli(['etat'], dossier=d)
    assert code == 0 and 'Tournées : 0' in out and (d / 'a_importer').is_dir() and (d / 'archive.sqlite').exists()
    shutil.copy(F['f1'], d / 'a_importer' / F['f1'].name)
    # Mauvais mot de passe : refus clair, le fichier attend
    code, out = run_cli(['--mot-de-passe-stdin', 'recevoir'], 'pas-le-bon\n', dossier=d)
    assert code == 1 and 'mot de passe d’échange incorrect' in out and (d / 'a_importer' / F['f1'].name).exists()
    code, out = run_cli(['--mot-de-passe-stdin', 'recevoir'], EXCHANGE_PASSWORD + '\n', dossier=d)
    assert code == 0 and '1 fichier intégré' in out and 'nouvelles tournées' in out, out
    # Menu interactif (console de Pydroid 3 ou de Windows) : réception, état, synthèse, quitter
    shutil.copy(F['f2'], d / 'a_importer' / F['f2'].name)
    code, out = run_cli(['--mot-de-passe-stdin'], '1\n%s\n\n4\n\n2\n\n\n\n0\n' % EXCHANGE_PASSWORD, dossier=d)
    assert code == 0, out
    assert '1. Recevoir les fichiers déposés dans « a_importer »' in out and 'tournée mise à jour' in out
    assert 'DERNIÈRES RÉCEPTIONS PAR TABLETTE' in out and 'Tablette 1 (n° 1) : 2 fichiers reçus' in out and 'complet' in out
    assert 'Synthèse produite : 2 tournées, 1 écart.' in out and list((d / 'syntheses').glob('synthese_*.xlsx'))
    code, out = run_cli(['synthese', '--du', '01/01/2025', '--au', '31/12/2025'], dossier=d)
    assert code == 0 and '0 tournée' in out and list((d / 'syntheses').glob('*_du_2025-01-01_au_2025-12-31.xlsx'))
    code, out = run_cli(['synthese', '--du', '2025-13-45'], dossier=d)
    assert code == 2 and 'date non reconnue' in out
    code, out = run_cli(['sauvegarde', '--garder', '3'], dossier=d)
    assert code == 0 and 'Sauvegarde non chiffrée' in out and len(list((d / 'sauvegardes').glob('sauvegarde-oeg-bureau_*.zip'))) == 1
    zips = list((d / 'sauvegardes').glob('sauvegarde-oeg-bureau_*.zip'))
    code, out = run_cli(['restaurer', str(zips[0]), '--vers', str(tmp_path / 'restauree')])
    assert code == 0 and 'restaurée' in out and (tmp_path / 'restauree' / 'archive.sqlite').exists()
    code, out = run_cli(['etat', '--dossier', str(tmp_path / 'restauree')])             # option aussi après la commande
    assert code == 0 and 'Tournées : 2' in out and str(tmp_path / 'restauree') in out
    code, out = run_cli(['sauvegarde', '--instructions'], dossier=d)
    assert code == 0 and 'schtasks /Create /SC DAILY' in out and 'Termux' in out
    code, out = run_cli(['aide'])
    assert code == 0 and 'a_importer' in out and 'Tout envoyer' in out
    assert EXCHANGE_PASSWORD not in ''.join(p.read_text(errors='replace') for p in d.rglob('*') if p.is_file() and p.suffix in ('.txt', '.csv', '.json')), 'mot de passe jamais enregistré'
    con = sqlite3.connect(d / 'archive.sqlite')
    dump = '\n'.join(con.iterdump())
    con.close()
    assert EXCHANGE_PASSWORD not in dump


# ===============================================================================================================
# 4. Deux tablettes : concurrence et fichier manquant au bureau
# ===============================================================================================================
def send_all(page, tmp_path):
    """« Tout envoyer » (écran Échanges entre tablettes) puis « Enregistrer le fichier »."""
    goto_hash(page, '#/synchronisation')
    page.click('#xchSend')
    page.wait_for_selector('.modal [data-act=all]')
    page.click('.modal [data-act=all]')
    page.wait_for_function("() => (document.querySelector('.modal-body') || {}).innerText.includes('tout (« Tout envoyer »)')")
    with page.expect_download() as d:
        page.click('#xchSave')
    path = tmp_path / ('tout_' + d.value.suggested_filename)
    d.value.save_as(path)
    page.wait_for_selector('#xchSave', state='detached')
    return path


def set_status(page, audit_id, item, status):
    js(page, "await A.setResponse(store.get('audit', arg.id), arg.item, { status: arg.status });", {'id': audit_id, 'item': item, 'status': status})


@pytest.mark.lent
def test_deux_tablettes_concurrence_et_fichier_manquant(make_page, app_url, tmp_path):
    a = arch.Archive(tmp_path / 'bureau')
    rx = lambda f: a.recevoir_fichier(str(f), EXCHANGE_PASSWORD, supprimer_source=False)
    t1 = make_page(label='tablette 1')
    t1.context.add_init_script(NO_SHARE)
    setup_standalone(t1, app_url, device='Tablette 1', device_no=1, name='Alice Dupont', username='adupont')
    bruno = add_agent(t1, 'Martin', 'Bruno', 'bmartin')
    tour = create_tour(t1, 'ce', [SAKOURA], 'prov-TL1', controllerIds=[bruno])
    f1 = send_as(t1, tmp_path, 'f1')
    assert rx(f1)['statut'] == 'integre'
    # Tablette 2 mise en service par Bruno à partir du même fichier
    t2 = make_page(label='tablette 2')
    t2.context.add_init_script(NO_SHARE)
    open_setup(t2, app_url)
    t2.click('#setupExtra')
    t2.set_input_files('#extraFile', str(f1))
    t2.fill('#extraOpenForm [name=exchangePassword]', EXCHANGE_PASSWORD)
    t2.click('#extraOpen')
    t2.wait_for_selector('#extraForm')
    t2.click('#extraForm [data-act=extra-pick][data-u=bmartin]')
    t2.fill('#extraForm [name=password]', PW['bmartin'])
    t2.fill('#extraForm [name=password2]', PW['bmartin'])
    t2.click('#extraBtn')
    t2.wait_for_function('() => window.AuditApp && window.AuditApp.session.unlocked')
    key = tour['stations'][0]
    # Modifications sur les deux tablettes sans échange entre elles, chacune envoyée au bureau
    set_status(t1, tour['id'], 'it-F2-2.2', 'NC')
    f2 = send_as(t1, tmp_path, 'f2')
    set_status(t2, tour['id'], 'it-F3-19@' + key, 'P')
    f3 = send_as(t2, tmp_path, 'f3')
    assert rx(f2)['statut'] == 'integre'
    b = rx(f3)
    assert [c['libelle'] for c in b['concurrentes']] == [tour['number']], arch.resume(b)
    e = a.etat()
    assert [c['libelle'] for c in e['conflits']] == [tour['number']] and {v['tablette'] for v in e['conflits'][0]['versions']} == {'Tablette 1', 'Tablette 2'}
    t = synthese.construire(a)
    assert dict(zip(t['Tournées'][0], t['Tournées'][1]))['À examiner (versions concurrentes)'] == 'Oui'
    # Échange entre les tablettes : la tablette 2 fusionne et renvoie ; le bureau a la version qui contient tout
    receive(t2, f2)
    f4 = send_as(t2, tmp_path, 'f4')
    b = rx(f4)
    assert [r['libelle'] for r in b['resolus']] == [tour['number']] and not a.etat()['conflits']
    cur = a.courante('audit', tour['id'])
    assert cur['responses']['it-F2-2.2']['status'] == 'NC' and cur['responses']['it-F3-19@' + key]['status'] == 'P', 'saisies des deux tablettes'
    receive(t1, f4)
    # Fichier incrémental envoyé à l'autre tablette SEULEMENT : le bureau le rate
    dev = js(t1, "const d = await A.createDeviation(store.get('audit', arg), { description: 'Glacière sans pain de glace', requirement: 'Chaîne du froid' }); return d.number;", tour['id'])
    f5 = send_as(t1, tmp_path, 'f5')
    receive(t2, f5)
    set_status(t1, tour['id'], 'it-F2-2.3', 'C')
    f6 = send_as(t1, tmp_path, 'f6')
    assert rx(f6)['statut'] == 'integre'
    assert a.courante('audit', tour['id'])['responses']['it-F2-2.3']['status'] == 'C', 'la tournée elle-même est à jour (dernière version)'
    assert [d['number'] for d in a.toutes('deviation')] == [], 'écart créé dans le fichier non transmis : absent au bureau'
    j = {x['nom']: x for x in a.journal_par_tablette()}
    assert j['Tablette 1']['manquants'], 'journal incomplet : un fichier de la tablette 1 manque au bureau'
    code, out = run_cli(['etat'], dossier=a.dossier)
    assert 'journal de « Tablette 1 » incomplet' in out and 'Tout envoyer' in out
    # « Tout envoyer » au bureau : tout est rattrapé, sans rien compter deux fois
    f7 = send_all(t1, tmp_path)
    b = rx(f7)
    assert b['statut'] == 'integre' and b['ignorees'] > 100, 'données déjà connues ignorées'
    assert [d['number'] for d in a.toutes('deviation')] == [dev]
    j = {x['nom']: x for x in a.journal_par_tablette()}
    assert not j['Tablette 1']['manquants'] and not j['Tablette 1']['invalides'] and not j['Tablette 2']['manquants']
    assert not a.etat()['conflits'] and len(a.toutes('audit')) == 1
    a.close()


# ===============================================================================================================
# 5. Sauvegarde et restauration
# ===============================================================================================================
def test_sauvegarde_et_restauration(tmp_path):
    a = arch.Archive(tmp_path / 'bureau')
    photo = os.urandom(3000)
    m = {'id': 'm-1', 'mime': 'image/jpeg', 'kind': 'photo', 'name': 'p.jpg', 'auditId': 'audit-00030', 'sha256': hashlib.sha256(photo).hexdigest(),
         'takenAt': '2026-11-20T15:00:00.000Z', '_vv': {DEV1: 1}}
    f = fichier(tmp_path, 'f.oegct', {'audit': [entite('audit-00030', {DEV1: 1}, '2026-11-20T10:00:00.000Z')], 'media': [m]}, media=[('m-1', photo)])
    assert a.recevoir_fichier(str(f), EXCHANGE_PASSWORD)['statut'] == 'integre'
    before = snapshot(a)
    # Non chiffrée, conservation des 2 dernières
    paths = [sauvegarde.sauvegarder(a, garder=2, horodatage='2026-11-2%d_18h00' % i)['chemin'] for i in range(1, 4)]
    left = sauvegarde.sauvegardes(a.chemin('sauvegardes'))
    assert [os.path.basename(p) for p in left] == [os.path.basename(p) for p in paths[1:]] and not os.path.exists(paths[0])
    with zipfile.ZipFile(paths[-1]) as z:
        assert {'archive.sqlite', 'MANIFESTE.json'} <= set(z.namelist()) and any(n.startswith('medias/AUD-2026-000030/') for n in z.namelist())
        assert any(n.startswith('recus/') for n in z.namelist())
    r = sauvegarde.restaurer(paths[-1], tmp_path / 'restauree')
    b = arch.Archive(r['dossier'])
    assert snapshot(b) == before and b.courante('audit', 'audit-00030')['number'] == 'AUD-2026-000030'
    assert (pathlib.Path(b.dossier) / b.db.execute('SELECT chemin FROM medias').fetchone()[0]).read_bytes() == photo
    b.close()
    # Jamais par-dessus une archive
    with pytest.raises(sauvegarde.SauvegardeErreur, match='vide'):
        sauvegarde.restaurer(paths[-1], tmp_path / 'restauree')
    # Chiffrée avec le mot de passe d'échange
    enc = sauvegarde.sauvegarder(a, chiffrer=True, mot_de_passe=EXCHANGE_PASSWORD, horodatage='2026-11-29_18h30')
    assert enc['chemin'].endswith('.zip.oegsauv') and sauvegarde.est_chiffree(enc['chemin'])
    raw = pathlib.Path(enc['chemin']).read_bytes()
    assert b'AUD-2026-000030' not in raw and b'archive.sqlite' not in raw, 'rien en clair'
    with pytest.raises(sauvegarde.SauvegardeErreur, match='mot de passe incorrect'):
        sauvegarde.restaurer(enc['chemin'], tmp_path / 'r2', 'mauvais')
    bad = tmp_path / 'altere.zip.oegsauv'
    data = bytearray(raw)
    data[-40] ^= 1
    bad.write_bytes(bytes(data))
    with pytest.raises(sauvegarde.SauvegardeErreur, match='altérée'):
        sauvegarde.restaurer(str(bad), tmp_path / 'r3', EXCHANGE_PASSWORD)
    assert not (tmp_path / 'r3').exists() or not os.listdir(tmp_path / 'r3')
    r = sauvegarde.restaurer(enc['chemin'], tmp_path / 'r4', EXCHANGE_PASSWORD)
    c = arch.Archive(r['dossier'])
    assert snapshot(c) == before
    c.close()
    # Zip altéré (empreinte du manifeste)
    z2 = tmp_path / 'modifie.zip'
    with zipfile.ZipFile(paths[-1]) as zin, zipfile.ZipFile(z2, 'w') as zout:
        for n in zin.namelist():
            zout.writestr(n, zin.read(n) + (b'x' if n.startswith('medias/') else b''))
    with pytest.raises(sauvegarde.SauvegardeErreur, match='empreinte'):
        sauvegarde.restaurer(str(z2), tmp_path / 'r5')
    a.close()
