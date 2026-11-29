"""Chiffrement des outils du bureau : AES-256-GCM et PBKDF2-SHA256, bibliothèque standard seulement.

Les tablettes chiffrent leurs fichiers d'échange (.oegct) avec AES-GCM 256 bits et une clé dérivée du mot de passe
d'échange de l'équipe par PBKDF2-SHA256 (js/core/crypto.js, WebCrypto). Pour que les outils fonctionnent partout
sans rien installer (PC Windows, Mac, Linux, tablette Android avec Pydroid 3 ou Termux), AES-GCM est écrit ici en
Python pur, d'après la norme (FIPS 197 pour AES, NIST SP 800-38D pour GCM), et vérifié par les tests sur les vecteurs
officiels et sur des fichiers produits par l'application elle-même (tests/test_outils_bureau.py).

  - AES : tables classiques pour un bloc isolé (clé H de GHASH, bloc J0, petits contenus) ; pour le mode compteur
    (CTR), calcul « par octets » de milliers de blocs à la fois : l'état de N blocs est gardé en 16 chaînes d'octets
    (une par position d'octet), SubBytes et AddRoundKey se font par bytes.translate (fusionnés en une table par tour
    et par position), ShiftRows par simple permutation de la liste, MixColumns par XOR d'entiers ; tout le travail
    lourd est fait par le code C de Python (plusieurs Mo/s au lieu de quelques centaines de Ko/s).
  - GHASH : multiplication dans GF(2^128) par tables de 16 bits (méthode de Shoup), 8 consultations par bloc.
  - PBKDF2 : hashlib.pbkdf2_hmac (C, OpenSSL) ; repli en Python pur (hmac) si une installation ne l'offre pas.
  - Accélérateur facultatif : si le paquet « cryptography » est déjà installé, il est utilisé (beaucoup plus rapide
    pour les gros fichiers) ; variable d'environnement OEG_BUREAU_PUR=1 : toujours le code Python pur (tests).

Erreur d'authentification (mauvaise clé, contenu modifié) : exception TagInvalide ; rien n'est renvoyé.
"""
import hashlib
import hmac
import os
import struct
import sys
from array import array

__all__ = ['TagInvalide', 'pbkdf2_sha256', 'aes_encrypt_block', 'expand_key', 'gcm_encrypt', 'gcm_decrypt',
           'GcmFlux', 'accelerateur', 'KDF_ITERATIONS']

KDF_ITERATIONS = 310000


class TagInvalide(Exception):
    """Authentification AES-GCM en échec : mauvaise clé ou contenu modifié."""


# ---------------------------------------------------------------------------------------------------------------
# AES (FIPS 197)
# ---------------------------------------------------------------------------------------------------------------
def _xtime(b):
    b <<= 1
    return (b ^ 0x11B) if b & 0x100 else b


def _gmul(a, b):
    out = 0
    while b:
        if b & 1:
            out ^= a
        a = _xtime(a)
        b >>= 1
    return out


def _make_sbox():
    # Inverse dans GF(2^8) (0 → 0) puis transformation affine.
    inv = [0] * 256
    for a in range(1, 256):
        for b in range(1, 256):
            if _gmul(a, b) == 1:
                inv[a] = b
                break
    sbox = []
    for x in range(256):
        b = inv[x]
        s = b
        for k in range(1, 5):
            s ^= ((b << k) | (b >> (8 - k))) & 0xFF
        sbox.append(s ^ 0x63)
    return sbox


SBOX = _make_sbox()
_MUL2 = [_xtime(x) for x in range(256)]
_MUL3 = [_MUL2[x] ^ x for x in range(256)]
# Tables T (un tour complet sur un mot de 32 bits, colonne par colonne).
_T0 = [(_MUL2[s] << 24) | (s << 16) | (s << 8) | _MUL3[s] for s in SBOX]
_T1 = [((t >> 8) | (t << 24)) & 0xFFFFFFFF for t in _T0]
_T2 = [((t >> 16) | (t << 16)) & 0xFFFFFFFF for t in _T0]
_T3 = [((t >> 24) | (t << 8)) & 0xFFFFFFFF for t in _T0]
_XTIME_BYTES = bytes(_MUL2)


def expand_key(key):
    """Clés de tour d'AES-128 / 192 / 256 : liste de (Nr + 1) clés de 16 octets."""
    key = bytes(key)
    nk = len(key) // 4
    if len(key) not in (16, 24, 32):
        raise ValueError('Clé AES de 16, 24 ou 32 octets attendue.')
    nr = nk + 6
    w = [int.from_bytes(key[4 * i:4 * i + 4], 'big') for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (nr + 1)):
        t = w[i - 1]
        if i % nk == 0:
            t = ((t << 8) | (t >> 24)) & 0xFFFFFFFF
            t = (SBOX[t >> 24] << 24) | (SBOX[(t >> 16) & 0xFF] << 16) | (SBOX[(t >> 8) & 0xFF] << 8) | SBOX[t & 0xFF]
            t ^= rcon << 24
            rcon = _xtime(rcon)
        elif nk > 6 and i % nk == 4:
            t = (SBOX[t >> 24] << 24) | (SBOX[(t >> 16) & 0xFF] << 16) | (SBOX[(t >> 8) & 0xFF] << 8) | SBOX[t & 0xFF]
        w.append(w[i - nk] ^ t)
    return [b''.join(x.to_bytes(4, 'big') for x in w[4 * r:4 * r + 4]) for r in range(nr + 1)]


def aes_encrypt_block(round_keys, block):
    """Chiffre un bloc de 16 octets (tables T). round_keys : expand_key(clé)."""
    rk = [[int.from_bytes(k[4 * i:4 * i + 4], 'big') for i in range(4)] for k in round_keys]
    s0, s1, s2, s3 = (int.from_bytes(block[4 * i:4 * i + 4], 'big') ^ rk[0][i] for i in range(4))
    nr = len(rk) - 1
    for r in range(1, nr):
        k = rk[r]
        t0 = _T0[s0 >> 24] ^ _T1[(s1 >> 16) & 0xFF] ^ _T2[(s2 >> 8) & 0xFF] ^ _T3[s3 & 0xFF] ^ k[0]
        t1 = _T0[s1 >> 24] ^ _T1[(s2 >> 16) & 0xFF] ^ _T2[(s3 >> 8) & 0xFF] ^ _T3[s0 & 0xFF] ^ k[1]
        t2 = _T0[s2 >> 24] ^ _T1[(s3 >> 16) & 0xFF] ^ _T2[(s0 >> 8) & 0xFF] ^ _T3[s1 & 0xFF] ^ k[2]
        t3 = _T0[s3 >> 24] ^ _T1[(s0 >> 16) & 0xFF] ^ _T2[(s1 >> 8) & 0xFF] ^ _T3[s2 & 0xFF] ^ k[3]
        s0, s1, s2, s3 = t0, t1, t2, t3
    k = rk[nr]
    out = []
    for a, b, c, d, kk in ((s0, s1, s2, s3, k[0]), (s1, s2, s3, s0, k[1]), (s2, s3, s0, s1, k[2]), (s3, s0, s1, s2, k[3])):
        v = (SBOX[a >> 24] << 24) | (SBOX[(b >> 16) & 0xFF] << 16) | (SBOX[(c >> 8) & 0xFF] << 8) | SBOX[d & 0xFF]
        out.append((v ^ kk).to_bytes(4, 'big'))
    return b''.join(out)


# ---------------------------------------------------------------------------------------------------------------
# Mode compteur « par octets » : N blocs à la fois
# ---------------------------------------------------------------------------------------------------------------
_U32 = next((t for t in ('I', 'L') if array(t).itemsize == 4), None)
_SR = [4 * ((i // 4 + i % 4) % 4) + i % 4 for i in range(16)]       # ShiftRows : nouvel octet i ← ancien _SR[i]
_CHUNK = 32768                                                        # blocs par lot (512 Ko de flux de clé)


class _CtrEngine:
    """Flux de clé AES-CTR (compteur 32 bits gros-boutiste en fin de bloc, comme GCM) calculé par lots de blocs."""

    def __init__(self, round_keys):
        self.nr = len(round_keys) - 1
        # Table fusionnée AddRoundKey(K_r) + SubBytes du tour suivant, pour chaque tour r < Nr et chaque position.
        self.sub = [[bytes(SBOX[x ^ k[b]] for x in range(256)) for b in range(16)] for k in round_keys[:-1]]
        self.last = round_keys[-1]

    def keystream(self, prefix12, counter, nblocks):
        """Flux de clé de `nblocks` blocs : E(K, prefix12 || BE32(counter + i)), i = 0..nblocks-1 (mod 2^32)."""
        out = bytearray(16 * nblocks)
        done = 0
        while done < nblocks:
            n = min(_CHUNK, nblocks - done, (1 << 32) - ((counter + done) & 0xFFFFFFFF))
            out[16 * done:16 * (done + n)] = self._lot(prefix12, (counter + done) & 0xFFFFFFFF, n)
            done += n
        return bytes(out)

    def _lot(self, prefix12, c0, n):
        if _U32:
            ctr = array(_U32, range(c0, c0 + n))
            if sys.byteorder == 'little':
                ctr.byteswap()
            raw = ctr.tobytes()
        else:                                                         # plateforme exotique : repli lent
            raw = b''.join(struct.pack('>I', c0 + i) for i in range(n))
        cols = [bytes([prefix12[b]]) * n for b in range(12)] + [raw[t::4] for t in range(4)]
        sub = self.sub
        s = [cols[b].translate(sub[0][b]) for b in range(16)]
        frm, xt = int.from_bytes, _XTIME_BYTES
        for r in range(1, self.nr):
            s = [s[_SR[i]] for i in range(16)]
            new = [None] * 16
            for c in range(0, 16, 4):
                a = [frm(s[c + i], 'big') for i in range(4)]
                tot = a[0] ^ a[1] ^ a[2] ^ a[3]
                for i in range(4):
                    u = (a[i] ^ a[(i + 1) & 3]).to_bytes(n, 'big').translate(xt)
                    new[c + i] = (a[i] ^ tot ^ frm(u, 'big')).to_bytes(n, 'big')
            table = sub[r]
            s = [new[b].translate(table[b]) for b in range(16)]
        s = [s[_SR[i]] for i in range(16)]
        out = bytearray(16 * n)
        for b in range(16):
            out[b::16] = s[b]
        # Dernière clé de tour : XOR d'un motif de 16 octets répété.
        last = int.from_bytes(self.last * n, 'big')
        return (int.from_bytes(out, 'big') ^ last).to_bytes(16 * n, 'big')


# ---------------------------------------------------------------------------------------------------------------
# GHASH (NIST SP 800-38D) : multiplication par H dans GF(2^128), tables de Shoup
# ---------------------------------------------------------------------------------------------------------------
_R = 0xE1 << 120


def _gf_mul_ref(x, y):
    """Multiplication de référence, bit par bit (algorithme 1 de SP 800-38D)."""
    z, v = 0, y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= v
        v = (v >> 1) ^ _R if v & 1 else v >> 1
    return z


def _mulx8_table():
    tab = []
    for t in range(256):
        z = t
        for _ in range(8):
            z = (z >> 1) ^ _R if z & 1 else z >> 1
        tab.append(z)
    return tab


_R8 = _mulx8_table()
_R16 = None


def _r16():
    global _R16
    if _R16 is None:
        r8 = _R8
        tab = [0] * 65536
        for t in range(65536):
            z = (t >> 8) ^ r8[t & 0xFF]
            tab[t] = (z >> 8) ^ r8[z & 0xFF]
        _R16 = tab
    return _R16


class _Ghash:
    def __init__(self, h, large=False):
        m8 = [0] * 256
        base = [_gf_mul_ref(1 << (127 - i), h) for i in range(8)]     # x^i · H
        for v in range(256):
            acc = 0
            for i in range(8):
                if v & (0x80 >> i):
                    acc ^= base[i]
            m8[v] = acc
        self.m8 = m8
        self.y = 0
        self.large = large
        if large:
            r8 = _R8
            m16 = [0] * 65536
            for w in range(65536):
                z = m8[w & 0xFF]
                m16[w] = m8[w >> 8] ^ (z >> 8) ^ r8[z & 0xFF]
            self.m16, self.r16 = m16, _r16()
        self.rest = b''

    def update(self, data):
        if self.rest:
            data = self.rest + data
        full = len(data) - len(data) % 16
        self.rest = data[full:]
        y = self.y
        frm = int.from_bytes
        if self.large:
            m16, r16 = self.m16, self.r16
            for i in range(0, full, 16):                # Horner sur 8 mots de 16 bits (boucle déroulée)
                v = y ^ frm(data[i:i + 16], 'big')
                z = m16[v & 0xFFFF]
                z = (z >> 16) ^ r16[z & 0xFFFF] ^ m16[(v >> 16) & 0xFFFF]
                z = (z >> 16) ^ r16[z & 0xFFFF] ^ m16[(v >> 32) & 0xFFFF]
                z = (z >> 16) ^ r16[z & 0xFFFF] ^ m16[(v >> 48) & 0xFFFF]
                z = (z >> 16) ^ r16[z & 0xFFFF] ^ m16[(v >> 64) & 0xFFFF]
                z = (z >> 16) ^ r16[z & 0xFFFF] ^ m16[(v >> 80) & 0xFFFF]
                z = (z >> 16) ^ r16[z & 0xFFFF] ^ m16[(v >> 96) & 0xFFFF]
                y = (z >> 16) ^ r16[z & 0xFFFF] ^ m16[v >> 112]
        else:
            m8, r8 = self.m8, _R8
            for i in range(0, full, 16):
                v = y ^ frm(data[i:i + 16], 'big')
                z = m8[v & 0xFF]
                v >>= 8
                for _ in range(15):
                    z = (z >> 8) ^ r8[z & 0xFF] ^ m8[v & 0xFF]
                    v >>= 8
                y = z
        self.y = y

    def pad(self):
        if self.rest:
            r, self.rest = self.rest, b''
            self.update(r + bytes(16 - len(r)))


# ---------------------------------------------------------------------------------------------------------------
# AES-GCM
# ---------------------------------------------------------------------------------------------------------------
_ACCEL = None


def _accel():
    """Paquet « cryptography » utilisable (vérifié sur un vecteur officiel), sinon None. Une installation abîmée
    (bibliothèque manquante, erreur au chargement) est ignorée : le code Python pur prend le relais."""
    global _ACCEL
    if os.environ.get('OEG_BUREAU_PUR') == '1':
        return None
    if _ACCEL is None:
        _ACCEL = _sans_stderr(_charger_accelerateur)
    return _ACCEL or None


def _sans_stderr(fn):
    """Appelle fn() sans laisser la partie compilée d'un paquet abîmé écrire sur la console (sortie d'erreur)."""
    try:
        fd = sys.stderr.fileno()
        saved, null = os.dup(fd), os.open(os.devnull, os.O_WRONLY)
    except Exception:
        return fn()
    try:
        sys.stderr.flush()
        os.dup2(null, fd)
        return fn()
    finally:
        os.dup2(saved, fd)
        os.close(saved)
        os.close(null)


def _charger_accelerateur():
    try:
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        if AESGCM(bytes(32)).encrypt(bytes(12), b'', None).hex() != '530f8afbc74536b9a963b4f1c4cb738b':
            raise ValueError('vecteur GCM n° 13 incorrect')
        return {'AESGCM': AESGCM, 'Cipher': Cipher, 'algorithms': algorithms, 'modes': modes, 'InvalidTag': InvalidTag}
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException:                          # y compris les paniques de la partie compilée du paquet
        return False


def accelerateur():
    """'cryptography' si le paquet facultatif est utilisé, sinon 'python' (implémentation pure)."""
    return 'cryptography' if _accel() else 'python'


class GcmFlux:
    """AES-GCM par morceaux (gros fichiers : sauvegardes) ; IV de 12 octets recommandé, AAD facultatif.

    enc = GcmFlux(clé, iv, chiffrer=True) ; enc.update(octets) … ; tag = enc.finalize()
    dec = GcmFlux(clé, iv, chiffrer=False) ; dec.update(octets) … ; dec.finalize(tag) (TagInvalide si échec).
    Au déchiffrement, rien du clair ne doit être utilisé avant finalize().
    pur=True : implémentation Python pure même si « cryptography » est installé.
    """

    def __init__(self, key, iv, chiffrer=True, aad=b'', taille_prevue=0, pur=False):
        iv, aad = bytes(iv), bytes(aad or b'')
        self.chiffrer = chiffrer
        self._ctx = None
        acc = None if pur else _accel()
        if acc and len(iv) == 12:
            self._invalid = acc['InvalidTag']
            c = acc['Cipher'](acc['algorithms'].AES(bytes(key)), acc['modes'].GCM(iv))
            self._ctx = c.encryptor() if chiffrer else c.decryptor()
            if aad:
                self._ctx.authenticate_additional_data(aad)
            return
        rk = expand_key(key)
        self.engine = _CtrEngine(rk)
        h = int.from_bytes(aes_encrypt_block(rk, bytes(16)), 'big')
        self.gh = _Ghash(h, large=taille_prevue > 64 * 1024)
        if len(iv) == 12:
            self.prefix, self.ctr = iv, 2
            j0 = iv + b'\x00\x00\x00\x01'
        else:
            g = _Ghash(h)
            g.update(iv)
            g.pad()
            g.update(bytes(8) + (8 * len(iv)).to_bytes(8, 'big'))
            j0 = g.y.to_bytes(16, 'big')
            self.prefix, self.ctr = j0[:12], (int.from_bytes(j0[12:], 'big') + 1) & 0xFFFFFFFF
        self.ekj0 = aes_encrypt_block(rk, j0)
        self.aad_len = len(aad)
        if aad:
            self.gh.update(aad)
            self.gh.pad()
        self.n = 0
        self.ks_rest = b''

    def _xor(self, data):
        n = len(data)
        if not n:
            return b''
        rest = self.ks_rest
        need = n - len(rest)
        if need > 0:
            nb = (need + 15) // 16
            ks = rest + self.engine.keystream(self.prefix, self.ctr, nb)
            self.ctr = (self.ctr + nb) & 0xFFFFFFFF
        else:
            ks = rest
        self.ks_rest = ks[n:]
        return (int.from_bytes(data, 'big') ^ int.from_bytes(ks[:n], 'big')).to_bytes(n, 'big')

    def update(self, data):
        data = bytes(data)
        if self._ctx is not None:
            return self._ctx.update(data)
        if self.chiffrer:
            out = self._xor(data)
            self.gh.update(out)
        else:
            self.gh.update(data)
            out = self._xor(data)
        self.n += len(data)
        return out

    def finalize(self, tag=None):
        """Chiffrement : tag (16 octets). Déchiffrement : vérifie `tag` (TagInvalide si incorrect)."""
        if self._ctx is not None:
            if self.chiffrer:
                self._ctx.finalize()
                return self._ctx.tag
            try:
                self._ctx.finalize_with_tag(bytes(tag or b''))
            except (self._invalid, ValueError):
                raise TagInvalide('authentification AES-GCM en échec') from None
            return bytes(tag)
        self.gh.pad()
        self.gh.update((8 * self.aad_len).to_bytes(8, 'big') + (8 * self.n).to_bytes(8, 'big'))
        calc = (self.gh.y ^ int.from_bytes(self.ekj0, 'big')).to_bytes(16, 'big')
        if self.chiffrer:
            return calc
        if tag is None or not hmac.compare_digest(calc, bytes(tag)):
            raise TagInvalide('authentification AES-GCM en échec')
        return calc


def gcm_encrypt(key, iv, plaintext, aad=b'', pur=False):
    """Chiffré || tag (16 octets), comme WebCrypto (AES-GCM, tag de 128 bits)."""
    accel = None if pur else _accel()
    if accel and len(iv) == 12:
        return accel['AESGCM'](bytes(key)).encrypt(bytes(iv), bytes(plaintext), bytes(aad) or None)
    g = GcmFlux(key, iv, True, aad, taille_prevue=len(plaintext), pur=True)
    return g.update(plaintext) + g.finalize()


def gcm_decrypt(key, iv, data, aad=b'', pur=False):
    """Clair d'un « chiffré || tag » ; TagInvalide si la clé est fausse ou le contenu modifié."""
    data = bytes(data)
    if len(data) < 16:
        raise TagInvalide('contenu chiffré trop court')
    accel = None if pur else _accel()
    if accel and len(iv) == 12:
        try:
            return accel['AESGCM'](bytes(key)).decrypt(bytes(iv), data, bytes(aad) or None)
        except accel['InvalidTag']:
            raise TagInvalide('authentification AES-GCM en échec') from None
    ct, tag = data[:-16], data[-16:]
    g = GcmFlux(key, iv, False, aad, taille_prevue=len(ct), pur=True)
    out = g.update(ct)
    g.finalize(tag)
    return out


# ---------------------------------------------------------------------------------------------------------------
# PBKDF2-SHA256
# ---------------------------------------------------------------------------------------------------------------
def _pbkdf2_pur(password, salt, iterations, length):
    out = b''
    block = 1
    mac = hmac.new(password, digestmod=hashlib.sha256)
    while len(out) < length:
        m = mac.copy()
        m.update(salt + block.to_bytes(4, 'big'))
        u = m.digest()
        acc = int.from_bytes(u, 'big')
        for _ in range(iterations - 1):
            m = mac.copy()
            m.update(u)
            u = m.digest()
            acc ^= int.from_bytes(u, 'big')
        out += acc.to_bytes(32, 'big')
        block += 1
    return out[:length]


def pbkdf2_sha256(password, salt, iterations=KDF_ITERATIONS, length=32):
    """Clé dérivée d'un mot de passe (texte UTF-8, comme TextEncoder du navigateur) : PBKDF2-HMAC-SHA256."""
    pw = password.encode('utf-8', 'surrogatepass') if isinstance(password, str) else bytes(password)
    try:
        return hashlib.pbkdf2_hmac('sha256', pw, bytes(salt), int(iterations), length)
    except (AttributeError, ValueError):
        return _pbkdf2_pur(pw, bytes(salt), int(iterations), length)
