"""Note sur 20 des tournées, calculée au bureau EXACTEMENT comme l'application (portage Python fidèle de
js/domain/grading.js, de la partie « grille effective et visibilité » de js/domain/grids.js et des portées de
js/domain/summary.js ; règles validées par l'OEG le 23/10/2026).

  - Barème : C = 1 point, P = 0,5, NC = 0 ; N/A, NO, NV et non renseignés non comptés ; points majeurs × 2 ; points
    de synthèse (noScore) hors note ; note = points pondérés obtenus ÷ évalués × 20, au dixième, en ENTIERS
    (demi-points : n10 = ⌊(400·got2 + max2) / (2·max2)⌋) ; appréciation d'après la note affichée et les seuils.
  - Grille effective (expandGrid) : sections des feuilles « station » dupliquées pour chaque station ; visibilité des
    sections et critères selon leurs conditions (type de tournée, compartiments, matrice et réseaux de la station,
    réponses), tournée mixte comprise (parties de chaque station) ; un point commun à la tournée compté une fois.
  - Note FIGÉE à la signature (audit.grading) : retenue telle quelle (resolveGrades : figée, recalculée après une
    modification tracée, calculée pour une tournée signée avant la notation, provisoire si non signée).

Les valeurs JavaScript « undefined » et « null » sont distinguées (UNDEF / None) : les conditions des grilles en
dépendent. Toute différence avec l'application est un défaut : les tests comparent les deux calculs.
"""
import math
import re

from .jsjson import js_number

GRADE_SCALE = {'C': 1, 'P': 0.5, 'NC': 0}
HALF = {'C': 2, 'P': 1, 'NC': 0}
MAJOR_WEIGHT = 2
DEFAULT_THRESHOLDS = {'good': 16, 'fair': 12}
GRADE_LABELS = {'good': 'Satisfaisant', 'fair': 'À améliorer', 'poor': 'Insuffisant'}
NOT_GRADED = 'non noté'
GRADING_RECORD_VERSION = 1
GRADE_STATES = {
    'figee': 'figée à la signature', 'recalculee': 'recalculée après modification tracée',
    'calculee': 'calculée (tournée signée avant la notation)', 'provisoire': 'provisoire (tournée non signée)',
}


class _Undef:
    __slots__ = ()

    def __repr__(self):
        return 'undefined'

    def __bool__(self):
        return False


UNDEF = _Undef()


# ---------------------------------------------------------------------------------------------------------------
# Sémantique JavaScript utile aux conditions
# ---------------------------------------------------------------------------------------------------------------
def get(o, k):
    """o?.[k] : UNDEF si o n'est pas un objet ou si la clé manque."""
    if isinstance(o, dict):
        return o.get(k, UNDEF)
    return UNDEF


def truthy(v):
    if v is UNDEF or v is None or v is False:
        return False
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return not (v == 0 or v != v)
    if isinstance(v, str):
        return v != ''
    return True                                       # objets et tableaux, même vides


def js_str(v):
    if v is UNDEF:
        return 'undefined'
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, float) and v != v:
        return 'NaN'
    if isinstance(v, float) and math.isinf(v):
        return 'Infinity' if v > 0 else '-Infinity'
    if isinstance(v, (int, float)):
        return js_number(v)
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return ','.join('' if x is None or x is UNDEF else js_str(x) for x in v)
    return '[object Object]'


def strict_eq(a, b):
    """a === b (valeurs JSON ; objets : identité)."""
    if a is UNDEF or b is UNDEF:
        return a is b
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return a is b


def same_value_zero(a, b):
    if isinstance(a, float) and isinstance(b, float) and a != a and b != b:
        return True
    return strict_eq(a, b)


_JS_WS = ' \t\n\v\f\r                 　﻿'


def to_number(s):
    """Number(chaîne) de JavaScript."""
    t = s.strip(_JS_WS)
    if t == '':
        return 0.0
    if t in ('Infinity', '+Infinity'):
        return float('inf')
    if t == '-Infinity':
        return float('-inf')
    m = re.fullmatch(r'0[xX]([0-9a-fA-F]+)|0[bB]([01]+)|0[oO]([0-7]+)', t)
    if m:
        return float(int(m.group(1) or m.group(2) or m.group(3), 16 if m.group(1) else 2 if m.group(2) else 8))
    if re.fullmatch(r'[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?', t):
        return float(t)
    return float('nan')


def _num(v):
    if v == '' or v is None or v is UNDEF:
        return float('nan')
    if isinstance(v, bool):
        return to_number(js_str(v).replace(',', '.', 1))
    if isinstance(v, (int, float)):
        return float(v)
    return to_number(js_str(v).replace(',', '.', 1))


def compare(op, actual, expected):
    if op == 'eq':
        return strict_eq(actual, expected) or js_str(actual) == js_str(expected)
    if op == 'neq':
        return not (strict_eq(actual, expected) or js_str(actual) == js_str(expected))
    if op == 'in':
        exp = expected if isinstance(expected, list) else [expected]
        if isinstance(actual, list):
            vals = [js_str(x) for x in actual]
            return any(js_str(e) in vals for e in exp)
        return any(js_str(actual) == js_str(e) for e in exp)
    if op == 'nin':
        return not compare('in', actual, expected)
    if op in ('gt', 'gte', 'lt', 'lte'):
        a, b = _num(actual), _num(expected)
        return {'gt': a > b, 'gte': a >= b, 'lt': a < b, 'lte': a <= b}[op]
    if op == 'answered':
        return actual is not UNDEF and actual is not None and actual != '' and not (isinstance(actual, list) and not actual)
    if op == 'empty':
        return not compare('answered', actual, expected)
    if op == 'truthy':
        return actual is True or (isinstance(actual, str) and actual in ('Oui', 'oui', 'C'))
    if op == 'falsy':
        return actual is False or (isinstance(actual, str) and actual in ('Non', 'non'))
    return False


def js_round(x):
    """Math.round de JavaScript (demi vers +∞)."""
    return math.floor(x + 0.5)


# ---------------------------------------------------------------------------------------------------------------
# Grilles (js/domain/grids.js, model.js)
# ---------------------------------------------------------------------------------------------------------------
def is_sheet_grid(grid):
    return isinstance(grid, dict) and grid.get('layout') == 'sheets' and isinstance(grid.get('sheets'), list) and len(grid['sheets']) > 0


def is_answerable(item):
    return get(item, 'kind') != 'info'


def item_domain(it, s):
    return get(it, 'domain') if truthy(get(it, 'domain')) else get(s, 'domain') if truthy(get(s, 'domain')) else 'prelevement'


def flat_sections(grid):
    out = []

    def walk(secs, parent=None, depth=0):
        for s in secs or []:
            sec = dict(s)
            sec['parentId'] = parent.get('id') if parent else None
            sec['depth'] = depth
            if 'sheet' not in s and parent is not None and 'sheet' in parent:
                sec['sheet'] = parent['sheet']
            if not truthy(get(sec, 'station')) and parent is not None and truthy(get(parent, 'station')):
                sec['station'] = parent['station']
            out.append(sec)
            walk(s.get('subsections'), sec, depth + 1)
    walk(get(grid, 'sections') if isinstance(get(grid, 'sections'), list) else [])
    return out


def all_items(grid):
    out, seen = [], set()
    for s in flat_sections(grid):
        for it in s.get('items') or []:
            if truthy(get(it, 'shared')):
                if it.get('id') in seen:
                    continue
                seen.add(it.get('id'))
            x = dict(it)
            x['sectionId'] = s.get('id')
            x['sectionTitle'] = s.get('title')
            x['domain'] = item_domain(it, s)
            if 'sheet' in s:
                x['sheet'] = s['sheet']
            out.append(x)
    return out


def item_index(grid):
    m = {}
    for it in all_items(grid):
        m[it.get('id')] = it
        code = get(it, 'code')
        if truthy(code) and code not in m:
            m[code] = it
    return m


def item_input(item):
    if not item:
        return None
    if truthy(get(item, 'input')):
        return item['input']
    kind = get(item, 'kind')
    if kind in ('conformity', 'info', 'photo'):
        return None
    if kind == 'fields':
        return {'type': 'fields', 'fields': item.get('fields') or [], 'gps': bool(item.get('gps'))}
    return {'type': kind}


def field_shown(field, obj):
    show = get(field, 'showIf')
    if not truthy(show):
        return True
    o = obj or {}

    def one(c):
        if not truthy(c):
            return True
        v = get(c, 'value')
        actual = get(o, get(c, 'key')) if isinstance(get(c, 'key'), str) else UNDEF
        if isinstance(v, list):
            return any(same_value_zero(x, actual) for x in v)
        return strict_eq(actual, v)
    return any(one(c) for c in show) if isinstance(show, list) else one(show)


def response_value(item, r):
    if not truthy(r):
        return UNDEF
    if get(item, 'kind') == 'conformity':
        return get(r, 'status')
    if get(r, 'status') == 'NA':
        return 'NA'
    return get(r, 'value')


def field_value(item, r, field):
    if not truthy(r) or get(r, 'status') == 'NA' or not isinstance(get(r, 'value'), dict):
        return UNDEF
    spec = next((f for f in ((item_input(item) or {}).get('fields') or []) if get(f, 'key') == field), None)
    if spec is not None and not field_shown(spec, r['value']):
        return UNDEF
    return get(r['value'], field)


def eval_condition(cond, responses, index, ctx):
    if not truthy(cond):
        return True
    if isinstance(cond, list):
        return all(eval_condition(c, responses, index, ctx) for c in cond)
    if not isinstance(cond, dict):
        return True
    if truthy(get(cond, 'all')):
        return all(eval_condition(c, responses, index, ctx) for c in _iter(cond['all']))
    if truthy(get(cond, 'any')):
        return any(eval_condition(c, responses, index, ctx) for c in _iter(cond['any']))
    if truthy(get(cond, 'not')):
        return not eval_condition(cond['not'], responses, index, ctx)
    op = get(cond, 'op') if truthy(get(cond, 'op')) else 'eq'
    if truthy(get(cond, 'ctx')):
        return compare(op, get(ctx, js_str(cond['ctx'])), get(cond, 'value'))
    if truthy(get(cond, 'item')):
        item = index.get(cond['item']) if isinstance(cond['item'], str) else None
        if item is None:
            return False
        r = get(responses, item.get('id'))
        actual = field_value(item, r, cond['field']) if truthy(get(cond, 'field')) else response_value(item, r)
        return compare(op, actual, get(cond, 'value'))
    return True


def _iter(v):
    return v if isinstance(v, list) else []


def grid_types(grid):
    t = get(grid, 'types')
    return t if isinstance(t, list) else []


def grid_type(grid, key):
    return next((t for t in grid_types(grid) if get(t, 'key') == key), None)


def default_audit_type(grid):
    t = grid_types(grid)
    return (get(t[0], 'key') or '') if t else ''


def _compartments(grid):
    c = get(grid, 'compartments')
    return c if isinstance(c, list) else []


def normalize_compartments(grid, lst):
    al = _compartments(grid)
    if not al:
        return list(lst) if isinstance(lst, list) else []
    wanted = set(lst) if isinstance(lst, list) and lst else {get(c, 'key') for c in al}
    return [c.get('key') for c in al if truthy(get(c, 'always')) or c.get('key') in wanted]


def type_compartments(grid, audit_type):
    t = grid_type(grid, audit_type)
    if t:
        comps = t.get('compartments') or []
        return normalize_compartments(grid, comps if comps else ['organisation'])
    return normalize_compartments(grid, None)


def type_from_compartments(grid, lst):
    al = _compartments(grid)
    wanted = [k for k in (lst or []) if not truthy(get(next((c for c in al if get(c, 'key') == k), None), 'always'))]
    if not wanted:
        return default_audit_type(grid)
    t = next((t for t in grid_types(grid) if all(k in (t.get('compartments') or []) for k in wanted)), None) or grid_types(grid)[0]
    return t.get('key')


def with_compartments(grid, ctx):
    if not _compartments(grid):
        return dict(ctx or {})
    c = dict(ctx or {})
    comps = c.get('compartments', UNDEF)
    given = comps if isinstance(comps, list) and comps else None
    if grid_types(grid):
        if not truthy(c.get('auditType', UNDEF)) or not grid_type(grid, c.get('auditType')):
            c['auditType'] = type_from_compartments(grid, given) if given else default_audit_type(grid)
        c['compartments'] = normalize_compartments(grid, given) if given else type_compartments(grid, c['auditType'])
    else:
        c['compartments'] = normalize_compartments(grid, given)
    return c


def normalize_parts(grid, parts):
    if not isinstance(parts, list) or not parts:
        return None
    lst = [get(t, 'key') for t in grid_types(grid) if get(t, 'key') in parts]
    return lst or None


def station_parts(grid, station, audit_type=''):
    p = normalize_parts(grid, get(station, 'parts'))
    if p:
        return p
    k = audit_type if truthy(audit_type) else default_audit_type(grid)
    return [k] if truthy(k) else []


def tour_types(grid, stations, audit_type=''):
    al = set()
    for st in stations or []:
        al.update(station_parts(grid, st, audit_type))
    lst = [get(t, 'key') for t in grid_types(grid) if get(t, 'key') in al]
    if lst:
        return lst
    k = audit_type if truthy(audit_type) else default_audit_type(grid)
    return [k] if truthy(k) else []


def part_compartments(grid, compartments, typ):
    t = grid_type(grid, typ)
    if not t:
        return normalize_compartments(grid, compartments)
    tc = t.get('compartments') or []
    chosen = set(compartments if isinstance(compartments, list) and compartments else tc)
    return [c.get('key') for c in _compartments(grid) if truthy(get(c, 'always')) or (c.get('key') in tc and c.get('key') in chosen)]


def ordered_parts(grid, station, audit_type=''):
    parts = station_parts(grid, station, audit_type)
    return [audit_type] + [p for p in parts if p != audit_type] if audit_type in parts else parts


def _part_contexts(grid, ctx):
    stations = (get(grid, 'stations') or []) if truthy(get(grid, 'expanded')) else []
    if not grid_types(grid) or not any(normalize_parts(grid, get(st, 'parts')) for st in stations):
        return None

    def of(lst):
        out = []
        for t in lst:
            c = dict(ctx)
            c['auditType'] = t
            c['compartments'] = part_compartments(grid, ctx.get('compartments'), t)
            out.append(c)
        return out
    tour = of(tour_types(grid, stations, ctx.get('auditType', '')))
    cache = {}

    def station(st):
        k = get(st, 'key')
        if k not in cache:
            cache[k] = of(station_parts(grid, st, ctx.get('auditType', '')))
        return cache[k]
    return tour, station


def visible_structure(grid, responses, ctx):
    index = item_index(grid)
    ctx = with_compartments(grid, ctx)
    parts = _part_contexts(grid, ctx)
    out = []

    def walk(secs, parent_visible=True, depth=0, parent_sheet=UNDEF, parent_station=None):
        for s in secs or []:
            sheet = s['sheet'] if 'sheet' in s else parent_sheet
            station = s.get('station') if truthy(get(s, 'station')) else parent_station
            if parts:
                base = parts[1](station) if station else parts[0]
            else:
                base = [ctx]
            own = None
            if station:
                own = {}
                if truthy(get(station, 'matrixCode')):
                    own['matrixCode'] = station['matrixCode']
                if truthy(get(station, 'networks')):
                    own['networks'] = station['networks']
                    own['network'] = ','.join(js_str(x) if x is not None else '' for x in station['networks'])
            ctxs = [dict(c, **own) for c in base] if own else base

            def test(cond):
                return any(eval_condition(cond, responses, index, c) for c in ctxs)
            visible = parent_visible and test(get(s, 'condition'))
            items = []
            for it in s.get('items') or []:
                x = dict(it)
                x['sectionId'] = s.get('id')
                x['domain'] = item_domain(it, s)
                x['visible'] = visible and test(get(it, 'condition'))
                if sheet is not UNDEF:
                    x['sheet'] = sheet
                items.append(x)
            sec = dict(s)
            sec.update(depth=depth, visible=visible, items=items, visibleItems=[i for i in items if i['visible']])
            if sheet is not UNDEF:
                sec['sheet'] = sheet
            if station:
                sec['station'] = station
            out.append(sec)
            walk(s.get('subsections'), visible, depth + 1, sheet, station)
    walk(get(grid, 'sections') if isinstance(get(grid, 'sections'), list) else [])
    return out


def visible_items(grid, responses, ctx, structure=None):
    out, seen = [], set()
    for s in structure if structure is not None else visible_structure(grid, responses, ctx):
        if not s['visible']:
            continue
        for it in s['visibleItems']:
            if it.get('id') in seen:
                continue
            seen.add(it.get('id'))
            out.append((it, s))
    return out


def station_key_of(site_id):
    s = js_str(site_id if site_id is not None else '')
    return s[5:] if s.startswith('site-') else s


def parse_item_id(i):
    s = '' if i is None or i is UNDEF else js_str(i)
    k = s.rfind('@')
    return (s, None) if k < 0 else (s[:k], s[k + 1:])


def expand_grid(grid, stations, sites=None):
    """Grille effective d'une tournée (libellés des modèles non utiles à la note : laissés tels quels)."""
    if not is_sheet_grid(grid) or not isinstance(stations, list) or not stations:
        return grid
    sites = sites or {}
    lst = []
    for index, s in enumerate(stations):
        site = sites.get(get(s, 'siteId')) if isinstance(get(s, 'siteId'), str) else None
        key = s.get('key') if truthy(get(s, 'key')) else station_key_of(get(s, 'siteId'))
        parts = normalize_parts(grid, get(s, 'parts'))
        nets = get(site, 'networks')
        networks = [js_str(x) for x in nets] if isinstance(nets, list) else None
        mx = get(site, 'matrixId')
        mx = js_str(mx) if truthy(mx) else ''
        st = {'key': key, 'index': index, 'siteId': get(s, 'siteId'),
              'name': (get(site, 'name') if truthy(get(site, 'name')) else get(s, 'name') if truthy(get(s, 'name')) else key),
              'code': get(site, 'code') if truthy(get(site, 'code')) else key,
              'matrixCode': mx[4:] if mx.startswith('mat-') else mx}
        if parts:
            st['parts'] = parts
        if networks is not None:
            st['networks'] = networks
        lst.append(st)
    scope_of = {js_str(get(sh, 'no')): (get(sh, 'scope') if truthy(get(sh, 'scope')) else 'station') for sh in grid['sheets']}

    def is_station_sec(s):
        return scope_of.get(js_str(get(s, 'sheet'))) == 'station'
    own_ids, own_codes = set(), set()

    def walk_own(secs):
        for s in secs or []:
            for it in s.get('items') or []:
                if get(it, 'scope') != 'tournee':
                    own_ids.add(it.get('id'))
                    if truthy(get(it, 'code')):
                        own_codes.add(it['code'])
            walk_own(s.get('subsections'))
    walk_own([s for s in grid.get('sections') or [] if is_station_sec(s)])

    def rewrite(cond, st):
        if not truthy(cond):
            return cond
        if isinstance(cond, list):
            return [rewrite(c, st) for c in cond]
        if not isinstance(cond, dict):
            return cond
        if truthy(get(cond, 'all')):
            return dict(cond, all=[rewrite(c, st) for c in _iter(cond['all'])])
        if truthy(get(cond, 'any')):
            return dict(cond, any=[rewrite(c, st) for c in _iter(cond['any'])])
        if truthy(get(cond, 'not')):
            return dict(cond, **{'not': rewrite(cond['not'], st)})
        item = get(cond, 'item')
        if truthy(item) and isinstance(item, str) and item in own_ids:
            return dict(cond, item='%s@%s' % (item, st['key']))
        if truthy(item) and isinstance(item, str) and item in own_codes:
            return dict(cond, item='%s·S%d' % (item, st['index'] + 1))
        return cond

    def ref(st):
        return dict(st)

    def copy(sec, st):
        out = dict(sec)
        out['id'] = '%s@%s' % (js_str(get(sec, 'id')), st['key'])
        out['baseId'] = get(sec, 'id')
        out['station'] = ref(st)
        out['condition'] = rewrite(get(sec, 'condition'), st) if 'condition' in sec else UNDEF
        if 'condition' not in sec:
            del out['condition']
        items = []
        for it in sec.get('items') or []:
            if get(it, 'scope') == 'tournee':
                x = dict(it)
                x['shared'] = True
            else:
                x = dict(it)
                x['id'] = '%s@%s' % (js_str(get(it, 'id')), st['key'])
                x['code'] = ('%s·S%d' % (it['code'], st['index'] + 1)) if truthy(get(it, 'code')) else get(it, 'code')
                if x['code'] is UNDEF:
                    del x['code']
                x['baseId'] = get(it, 'id')
                x['baseCode'] = it.get('code')
                x['station'] = ref(st)
                if 'condition' in it:
                    x['condition'] = rewrite(it['condition'], st)
            items.append(x)
        out['items'] = items
        if truthy(get(sec, 'subsections')):
            out['subsections'] = [copy(x, st) for x in sec['subsections']]
        return out
    by_sheet = {}
    for sec in grid.get('sections') or []:
        by_sheet.setdefault(js_str(get(sec, 'sheet')), []).append(sec)
    sections, done = [], set()
    for st in lst:
        for sh in grid['sheets']:
            k = js_str(get(sh, 'no'))
            secs = by_sheet.get(k, [])
            if (get(sh, 'scope') if truthy(get(sh, 'scope')) else 'station') == 'tournee':
                if k not in done:
                    done.add(k)
                    sections.extend(secs)
            else:
                sections.extend(copy(s, st) for s in secs)
    for k, secs in by_sheet.items():
        if k not in scope_of:
            sections.extend(secs)
    out = dict(grid)
    out.update(sections=sections, stations=[ref(st) for st in lst], expanded=True)
    return out


def sheet_compartments(sheet):
    c = get(sheet, 'compartments')
    if isinstance(c, list) and c:
        return c
    one = get(sheet, 'compartment')
    return [one] if truthy(one) else []


def resolve_sheet(sheet, audit_type=''):
    types = [t for t in (audit_type if isinstance(audit_type, list) else [audit_type]) if truthy(t)]
    out = dict(sheet or {})
    variants = get(sheet, 'variants')
    v = get(variants, types[0] if types else '')
    if isinstance(v, dict):
        out.update(v)
    return out


def sheets_of(grid, responses, ctx):
    if not is_sheet_grid(grid):
        return []
    c = with_compartments(grid, ctx)
    active = set(c.get('compartments') or [])
    structure = visible_structure(grid, responses, c)
    raw = [sh for sh in grid['sheets'] if not sheet_compartments(sh) or not _compartments(grid) or any(k in active for k in sheet_compartments(sh))]
    defs = [resolve_sheet(sh, c.get('auditType') or '') for sh in raw]
    stations = grid.get('stations') if truthy(get(grid, 'expanded')) and grid.get('stations') else None
    mixed = bool(stations) and any(normalize_parts(grid, get(st, 'parts')) for st in stations)
    tour_parts = None
    if mixed:
        at = c.get('auditType') or ''
        tour_parts = [t for t in [at] + [t for t in tour_types(grid, stations, at) if t != at] if truthy(t)]

    def make(def0, st):
        if mixed:
            src = next((sh for sh in raw if strict_eq(get(sh, 'no'), get(def0, 'no'))), None)
            d = resolve_sheet(src, ordered_parts(grid, st, c.get('auditType') or '') if st else tour_parts)
        else:
            d = def0
        no = js_str(get(d, 'no'))
        own = [s for s in structure if js_str(get(s, 'sheet')) == no and (get(get(s, 'station'), 'key') == st['key'] if st else not truthy(get(s, 'station')))]
        sections = [dict(s, items=s['visibleItems']) for s in own if s['visible']]
        if own and not sections:
            return None
        items = [i for s in sections for i in s['items']]
        out = dict(d)
        out.update(instanceKey=('%s@%s' % (no, st['key'])) if st else no, station=st, stationKey=st['key'] if st else None,
                   sections=sections, items=items, shared=sum(1 for i in items if truthy(get(i, 'shared'))))
        return out
    out, emitted = [], set()
    for st in stations or [None]:
        for d in defs:
            if stations and get(d, 'scope') == 'tournee':
                k = js_str(get(d, 'no'))
                if k in emitted:
                    continue
                emitted.add(k)
                x = make(d, None)
            else:
                x = make(d, st if stations else None)
            if x:
                out.append(x)
    shown = [d.get('no') for d in defs if any(strict_eq(x.get('no'), d.get('no')) for x in out)]
    for x in out:
        x['index'] = next((i for i, n in enumerate(shown) if strict_eq(n, x.get('no'))), -1) + 1
        x['total'] = len(shown)
    return out


# ---------------------------------------------------------------------------------------------------------------
# Barème et note (js/domain/grading.js)
# ---------------------------------------------------------------------------------------------------------------
def _to_num(v):
    if v is None or v is UNDEF or (isinstance(v, str) and not v.strip()):
        return float('nan')
    if isinstance(v, bool):
        return float('nan')
    n = float(v) if isinstance(v, (int, float)) else to_number(str(v).replace(',', '.', 1))
    return n if math.isfinite(n) else float('nan')


def threshold_errors(t):
    t = t or {}
    good = _to_num(t['good'] if t.get('good') is not None else t.get('gradeGood'))
    fair = _to_num(t['fair'] if t.get('fair') is not None else t.get('gradeFair'))
    errs = []
    if not (0 <= good <= 20):
        errs.append('good')
    if not (0 <= fair <= 20):
        errs.append('fair')
    if not errs and fair > good:
        errs.append('order')
    return errs


def grade_thresholds(t=None):
    if not t or threshold_errors(t):
        return dict(DEFAULT_THRESHOLDS)

    def r(v):
        x = js_round(_to_num(v) * 10) / 10
        return int(x) if x == int(x) else x
    return {'good': r(t['good'] if t.get('good') is not None else t.get('gradeGood')),
            'fair': r(t['fair'] if t.get('fair') is not None else t.get('gradeFair'))}


def fr_number(n):
    return js_number(n).replace('.', ',')


def thresholds_text(t=None):
    th = grade_thresholds(t)
    g, f = fr_number(th['good']), fr_number(th['fair'])
    return '≥ %s %s · %s à < %s %s · < %s %s' % (g, GRADE_LABELS['good'], f, g, GRADE_LABELS['fair'], f, GRADE_LABELS['poor'])


def _base_of(it):
    b = get(it, 'baseId')
    return b if truthy(b) else parse_item_id(get(it, 'id'))[0]


def scoring_of(grid, references=None):
    """Barème d'une grille : {'source', 'majors', 'noScore'} (identifiants d'origine des critères)."""
    if not isinstance(grid, dict):
        return {'source': 'aucun', 'majors': set(), 'noScore': set()}
    items = [it for it in all_items(grid) if get(it, 'kind') == 'conformity' and is_answerable(it)]
    own = any(truthy(get(it, 'major')) for it in items)
    ref = None if own else (references or {}).get(grid.get('id'))
    ref_items = {it.get('id'): it for it in all_items(ref)} if ref else None
    out = {'source': 'grille' if own else 'reference' if ref else 'aucun', 'majors': set(), 'noScore': set()}
    for it in items:
        b = _base_of(it)
        src = ref_items.get(b) if ref_items is not None else it
        if truthy(get(src, 'major')):
            out['majors'].add(b)
        if truthy(get(src, 'noScore')) or truthy(get(it, 'noScore')):
            out['noScore'].add(b)
    return out


def scoring_from_record(rec):
    return {'source': rec.get('source') or 'grille', 'majors': set(rec.get('majors') or []), 'noScore': set(rec.get('noScore') or [])}


def weight_of(item, scoring=None):
    if scoring is None:
        return 0 if truthy(get(item, 'noScore')) else MAJOR_WEIGHT if truthy(get(item, 'major')) else 1
    b = _base_of(item)
    return 0 if b in scoring['noScore'] else MAJOR_WEIGHT if b in scoring['majors'] else 1


def empty_tally():
    return {'C': 0, 'P': 0, 'NC': 0, 'NA': 0, 'unanswered': 0, 'total': 0, 'evaluated': 0, 'majors': 0, 'excluded': 0, 'got2': 0, 'max2': 0}


def tally_item(t, item, r, scoring=None):
    if not item or get(item, 'kind') != 'conformity' or not is_answerable(item):
        return t
    t['total'] += 1
    s = get(r, 'status') if truthy(r) else UNDEF
    if isinstance(s, str) and s in ('C', 'P', 'NC', 'NA'):
        t[s] += 1
    elif not truthy(s):
        t['unanswered'] += 1
    if not (isinstance(s, str) and s in HALF):
        return t
    w = weight_of(item, scoring)
    if not w:
        t['excluded'] += 1
        return t
    t['evaluated'] += 1
    if w > 1:
        t['majors'] += 1
    t['got2'] += w * HALF[s]
    t['max2'] += w * HALF['C']
    return t


def note_text(n10):
    return '%d,%d' % (n10 // 10, n10 % 10) if isinstance(n10, int) and n10 >= 0 else NOT_GRADED


def level_of(n10, thresholds=None):
    th = grade_thresholds(thresholds)
    return 'good' if n10 >= js_round(th['good'] * 10) else 'fair' if n10 >= js_round(th['fair'] * 10) else 'poor'


def _half(n):
    return int(n) if n == int(n) else n


def grade_of(t, thresholds=None):
    got2, max2 = max(0, js_round(t.get('got2') or 0)), max(0, js_round(t.get('max2') or 0))
    g = {'C': t.get('C') or 0, 'P': t.get('P') or 0, 'NC': t.get('NC') or 0, 'NA': t.get('NA') or 0,
         'unanswered': t.get('unanswered') or 0, 'total': t.get('total') or 0, 'evaluated': t.get('evaluated') or 0,
         'majors': t.get('majors') or 0, 'excluded': t.get('excluded') or 0, 'points': _half(got2 / 2), 'max': _half(max2 / 2),
         'n10': None, 'note': None, 'text': NOT_GRADED, 'level': None, 'label': 'Non noté'}
    if not max2:
        return g
    n10 = (400 * got2 + max2) // (2 * max2)
    level = level_of(n10, thresholds)
    g.update(n10=n10, note=_half(n10 / 10), text=note_text(n10), level=level, label=GRADE_LABELS[level])
    return g


COMPACT = ['note', 'level', 'evaluated', 'majors', 'excluded', 'points', 'max', 'C', 'P', 'NC', 'NA', 'unanswered']


def _compact(g):
    out = {}
    for k in COMPACT:
        v = (g or {}).get(k)
        out[k] = v if v is not None else (None if k in ('note', 'level') else 0)
    return out


def grade_from_compact(c, thresholds=None):
    note = (c or {}).get('note')
    n10 = js_round(note * 10) if isinstance(note, (int, float)) and not isinstance(note, bool) and math.isfinite(note) else None
    lvl = (c or {}).get('level')
    level = None if n10 is None else lvl if lvl in GRADE_LABELS else level_of(n10, thresholds)
    g = _compact(c)
    g.update(n10=n10, note=None if n10 is None else _half(n10 / 10), level=level, text=note_text(n10),
             label=GRADE_LABELS[level] if level else 'Non noté')
    return g


def is_grading_record(rec):
    return isinstance(rec, dict) and rec.get('version') == GRADING_RECORD_VERSION and isinstance(rec.get('tour'), dict) \
        and not threshold_errors(rec.get('thresholds') or {})


def relabel(g, thresholds=None):
    if not g or g.get('n10') is None:
        return g
    level = level_of(g['n10'], thresholds)
    return dict(g, level=level, label=GRADE_LABELS[level])


def _sig(g):
    g = g or {}
    return '%s|%s|%s|%s' % ('' if g.get('n10') is None else g['n10'], g.get('evaluated') or 0, js_number(g.get('points') or 0), js_number(g.get('max') or 0))


def resolve_grades(live, record=None, thresholds=None, signed=False, amended=False, locked=True):
    if not live:
        return None
    if record and is_grading_record(record):
        th = grade_thresholds(record.get('thresholds'))

        def of(o, base):
            return {k: (grade_from_compact(o[k], th) if (o or {}).get(k) else g) for k, g in (base or {}).items()}
        frozen = {'tour': grade_from_compact(record['tour'], th),
                  'tournee': grade_from_compact(record['tournee'], th) if record.get('tournee') else live['tournee'],
                  'stations': of(record.get('stations'), live['stations']), 'sheets': of(record.get('sheets'), live['sheets'])}

        def al(x):
            return ';'.join([_sig(x['tour']), _sig(x['tournee'])] + [_sig(x['stations'].get(k)) for k in live['stations']]
                            + [_sig(x['sheets'].get(k)) for k in live['sheets']])
        if al(frozen) == al(live):
            return dict(frozen, state='figee', thresholds=th, record=record)
        if not locked:
            cur = grade_thresholds(thresholds)
            return {'state': 'provisoire', 'thresholds': cur, 'record': None, 'tour': relabel(live['tour'], cur),
                    'tournee': relabel(live['tournee'], cur), 'stations': {k: relabel(g, cur) for k, g in live['stations'].items()},
                    'sheets': {k: relabel(g, cur) for k, g in live['sheets'].items()}}
        if not amended:
            return dict(frozen, state='figee', thresholds=th, record=record)
        return dict(live, state='recalculee', thresholds=th, record=record, signedTour=frozen['tour'])
    return dict(live, state='calculee' if signed else 'provisoire', thresholds=grade_thresholds(thresholds), record=None)


def frozen_grades(record):
    if not is_grading_record(record):
        return None
    th = grade_thresholds(record.get('thresholds'))
    m = lambda o: {k: grade_from_compact(c, th) for k, c in (o or {}).items()}
    return {'state': 'figee', 'thresholds': th, 'record': record, 'tour': grade_from_compact(record['tour'], th),
            'tournee': grade_from_compact(record['tournee'], th) if record.get('tournee') else None,
            'stations': m(record.get('stations')), 'sheets': m(record.get('sheets'))}


def average_grades(rows, thresholds=None):
    """Moyennes (tableau de bord) : rows [{providerId, networks, n10}] → {all, byProvider, byNetwork}."""
    ok = [r for r in rows if isinstance(r.get('n10'), int)]

    def avg(lst):
        if not lst:
            return {'count': 0, 'n10': None, 'note': None, 'text': NOT_GRADED, 'level': None, 'label': 'Non noté', 'min': None, 'max': None}
        n10 = (2 * sum(lst) + len(lst)) // (2 * len(lst))
        level = level_of(n10, thresholds)
        return {'count': len(lst), 'n10': n10, 'note': _half(n10 / 10), 'text': note_text(n10), 'level': level,
                'label': GRADE_LABELS[level], 'min': _half(min(lst) / 10), 'max': _half(max(lst) / 10)}
    by_prov, by_net = {}, {}
    for r in ok:
        by_prov.setdefault(r.get('providerId') or '', []).append(r)
        for c in dict.fromkeys(r.get('networks') or []):
            by_net.setdefault(c, []).append(r['n10'])
    by_provider = []
    for pid, lst in by_prov.items():
        nets = {}
        for r in lst:
            for c in dict.fromkeys(r.get('networks') or []):
                nets.setdefault(c, []).append(r['n10'])
        by_provider.append(dict(avg([r['n10'] for r in lst]), providerId=pid, networks=[dict(avg(v), code=k) for k, v in nets.items()]))
    by_provider.sort(key=lambda x: -x['count'])
    return {'all': avg([r['n10'] for r in ok]), 'byProvider': by_provider, 'byNetwork': [dict(avg(v), code=k) for k, v in by_net.items()]}


# ---------------------------------------------------------------------------------------------------------------
# Tournée : contexte, synthèse et notes (js/app/audits.js : auditContext, gradingContext, tourGrades)
# ---------------------------------------------------------------------------------------------------------------
def audit_type_of(audit):
    g = audit.get('gridSnapshot')
    at = audit.get('auditType')
    return at if truthy(at) and grid_type(g, at) else default_audit_type(g)


def audit_context(audit, lookup):
    """Contexte des conditions. lookup(type, id) → entité courante de l'archive (ou None)."""
    pres = lookup('prestation', audit.get('prestationId')) if truthy(audit.get('prestationId')) else None
    site = lookup('site', audit.get('siteId'))
    mid = audit.get('matrixId') or get(pres, 'matrixId') or get(site, 'matrixId')
    matrix = lookup('matrix', mid) if truthy(mid) else None
    sid = audit.get('samplingTypeId') or get(pres, 'samplingTypeId')
    stype = lookup('samplingType', sid) if truthy(sid) else None
    prov = lookup('provider', audit.get('providerId'))
    nets = get(site, 'networks') if isinstance(get(site, 'networks'), list) else []
    ctx = {'matrixCode': get(matrix, 'code') or '', 'samplingTypeCode': get(stype, 'code') or '', 'providerKind': get(prov, 'kind') or '',
           'providerId': get(prov, 'id') or '', 'auditKind': audit.get('kind') or '',
           'network': ','.join('' if x is None else js_str(x) for x in nets), 'networks': list(nets),
           'controlLevel': get(pres, 'controlLevel') or '',
           'compartments': normalize_compartments(audit.get('gridSnapshot'), audit.get('compartments'))}
    for k in ('matrixCode', 'samplingTypeCode', 'providerKind', 'providerId', 'controlLevel'):
        if ctx[k] is UNDEF:
            ctx[k] = ''
    t = audit_type_of(audit)
    if truthy(t):
        ctx['auditType'] = t
    return ctx


def summary_grades(audit, grid, ctx, thresholds, scoring):
    """Notes vivantes (collectGrades) : {tour, tournee, stations: {clé: note}, sheets: {instanceKey: note}} + feuilles."""
    responses = audit.get('responses') or {}
    c = dict(ctx)
    if not isinstance(c.get('compartments'), list) or not c.get('compartments'):
        c['compartments'] = audit.get('compartments', UNDEF)
    if not truthy(c.get('auditType', UNDEF)) and truthy(audit.get('auditType')):
        c['auditType'] = audit['auditType']
    if _compartments(grid):
        c = with_compartments(grid, c)
    # Portées tournée / commun / stations (stationSummary).
    stations = [{'key': s['key'], 'index': s['index'], 'siteId': s.get('siteId'), 'name': s.get('name'), 'code': s.get('code')} for s in (get(grid, 'stations') or [])]
    by_key = {s['key']: s for s in stations}
    t_global, t_tour = empty_tally(), empty_tally()
    t_st = {s['key']: empty_tally() for s in stations}
    for item, _sec in visible_items(grid, responses, c):
        r = get(responses, item.get('id'))
        st = get(item, 'station')
        own = t_st[st['key']] if not truthy(get(item, 'shared')) and truthy(st) and st.get('key') in by_key else t_tour
        tally_item(t_global, item, r, scoring)
        tally_item(own, item, r, scoring)
    sheets = []
    for sh in sheets_of(grid, responses, c):
        t = empty_tally()
        for it in sh['items']:
            tally_item(t, it, get(responses, it.get('id')), scoring)
        sheets.append({'instanceKey': sh['instanceKey'], 'no': sh.get('no'), 'title': sh.get('title'), 'tab': sh.get('tab'),
                       'station': sh['station'], 'index': sh.get('index'), 'total': sh.get('total'), 'grade': grade_of(t, thresholds)})
    live = {'tour': grade_of(t_global, thresholds), 'tournee': grade_of(t_tour, thresholds),
            'stations': {k: grade_of(v, thresholds) for k, v in t_st.items()},
            'sheets': {s['instanceKey']: s['grade'] for s in sheets}}
    return live, sheets, stations


def tour_grades(audit, lookup, org_thresholds=None, references=None):
    """Notes à afficher d'une tournée, comme tourGrades de l'application :
    {state, thresholds, tour, tournee, stations, sheets, sheetList, stationList, approx: [motifs]} ; None hors grille
    « en feuilles » (grille historique, non notée). lookup(type, id) : entité courante de l'archive."""
    snap = audit.get('gridSnapshot')
    if not is_sheet_grid(snap):
        return None
    approx = []
    record = audit.get('grading') if is_grading_record(audit.get('grading')) else None
    if record:
        thresholds, scoring = grade_thresholds(record.get('thresholds')), scoring_from_record(record)
    else:
        thresholds, scoring = grade_thresholds(org_thresholds), scoring_of(snap, references)
        if scoring['source'] == 'aucun' and snap.get('id') in ('grid-ct-2026-v1',):
            approx.append('barème de référence de la grille absent de l’archive')
    stations = audit.get('stations') or []
    sites = {}
    for st in stations:
        s = lookup('site', st.get('siteId'))
        if s is None:
            approx.append('station %s absente de l’archive' % st.get('key'))
        else:
            sites[st.get('siteId')] = s
    grid = expand_grid(snap, stations, sites) if stations else snap
    live, sheet_list, station_list = summary_grades(audit, grid, audit_context(audit, lookup), thresholds, scoring)
    lock = audit.get('lock') or {}
    sigs = audit.get('signatures') or {}
    r = resolve_grades(live, record, grade_thresholds(org_thresholds) if record else thresholds,
                       signed=bool(lock.get('lockedAt') or sigs.get('auditor')), amended=bool(audit.get('amendments') or []),
                       locked=bool(lock.get('lockedAt')))
    r['sheetList'] = sheet_list
    r['stationList'] = station_list
    r['approx'] = approx
    return r
