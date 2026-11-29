"""JSON identique à celui du navigateur (JSON.stringify) : empreintes SHA-256 calculées comme l'application.

Les empreintes d'intégrité des fichiers d'échange (corps du fichier), des entrées du journal d'audit (chaînage) et des
anciens paquets de données portent sur un texte JSON : celui de `JSON.stringify` (anciens paquets : ordre des clés
d'origine) ou du « JSON canonique » de js/core/util.js (canonicalJSON : clés triées). Pour retrouver exactement les
mêmes octets en Python :
  - nombres écrits comme JavaScript (Number#toString : 1e21, 1e-7, 0.000001, 100 et non 100.0, -0 → 0) ;
  - chaînes échappées comme JSON.stringify (guillemets, barre oblique inverse, caractères de contrôle, demi-codets
    isolés en \\udXXX ; tout le reste tel quel, accents compris) ;
  - clés triées dans l'ordre des unités UTF-16 (ordre de Array#sort de JavaScript), pas des points de code.
"""
import json
import math
import re
from decimal import Decimal

_ESC = {'"': '\\"', '\\': '\\\\', '\b': '\\b', '\f': '\\f', '\n': '\\n', '\r': '\\r', '\t': '\\t'}
_NEEDS = re.compile('[\x00-\x1f"\\\\\ud800-\udfff]')


def _esc_char(m):
    c = m.group(0)
    return _ESC.get(c) or '\\u%04x' % ord(c)


def js_string(s):
    """Chaîne JSON comme JSON.stringify (ES2019 : demi-codets isolés échappés)."""
    return '"' + _NEEDS.sub(_esc_char, s) + '"'


def js_number(x):
    """Nombre écrit comme JavaScript (Number#toString) ; NaN et ±Infinity : 'null' (JSON.stringify)."""
    if isinstance(x, bool):
        return 'true' if x else 'false'
    if isinstance(x, int):
        if abs(x) < 2 ** 53:
            return str(x)
        x = float(x)                                  # JSON.parse en ferait un nombre à virgule flottante
    if math.isnan(x) or math.isinf(x):
        return 'null'
    if x == 0:
        return '0'
    if x == int(x) and abs(x) < 2 ** 53:
        return str(int(x))
    sign = '-' if x < 0 else ''
    d = Decimal(repr(abs(x)))
    digits = ''.join(str(t) for t in d.as_tuple().digits).rstrip('0') or '0'
    k = len(digits)
    # valeur = 0.digits × 10^n
    n = d.adjusted() + 1
    if k <= n <= 21:
        out = digits + '0' * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + '.' + digits[n:]
    elif -6 < n <= 0:
        out = '0.' + '0' * (-n) + digits
    else:
        e = n - 1
        out = (digits[0] + ('.' + digits[1:] if k > 1 else '')) + 'e' + ('+' if e >= 0 else '-') + str(abs(e))
    return sign + out


def _utf16_key(s):
    return s.encode('utf-16-be', 'surrogatepass')


def stringify(v, sort_keys=False):
    """JSON.stringify(v) (sort_keys=False : ordre des clés conservé) ou canonicalJSON(v) (sort_keys=True)."""
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, (int, float)):
        return js_number(v)
    if isinstance(v, str):
        return js_string(v)
    if isinstance(v, (list, tuple)):
        return '[' + ','.join(stringify(x, sort_keys) for x in v) + ']'
    if isinstance(v, dict):
        keys = sorted(v.keys(), key=_utf16_key) if sort_keys else list(v.keys())
        return '{' + ','.join(js_string(str(k)) + ':' + stringify(v[k], sort_keys) for k in keys) + '}'
    raise TypeError('valeur non JSON : %r' % type(v))


def canonical(v):
    """canonicalJSON de js/core/util.js (clés triées, aucune espace)."""
    return stringify(v, sort_keys=True)


def loads(text):
    """Lecture JSON (texte ou octets UTF-8) ; doublons de clés : la dernière valeur, comme JSON.parse."""
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode('utf-8', 'replace')
    return json.loads(text)
