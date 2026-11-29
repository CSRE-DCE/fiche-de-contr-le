"""Synthèses du bureau : classeur Excel (.xlsx) et fichiers CSV tirés de l'archive centrale.

Feuilles :
  Tournées           une ligne par tournée : numéro, date, prestataire, réseau(x), stations, contrôleurs, statut, note
                     sur 20 et appréciation (note FIGÉE à la signature si elle existe, sinon recalculée exactement comme
                     l'application — js/domain/grading.js ; à défaut de données suffisantes, calcul approximatif signalé),
                     écarts, signalement « à examiner » (versions concurrentes reçues de deux tablettes) ;
  Notes par feuille  tournée, commun à la tournée, chaque station et chaque feuille (comme l'export « Notes ») ;
  Écarts             numéro, criticité, statut, échéance, retard, actions ;
  Moyennes           moyennes des tournées SIGNÉES notées : ensemble, par prestataire, par réseau (réseau du programme
                     des prestations, à défaut réseaux des stations : même règle que le tableau de bord), prestataire × réseau ;
  Stations contrôlées une ligne par station visitée : tournées, dernière tournée, note de la station ;
  Informations       date, période, dossier, mode de calcul des notes.
Filtre de période facultatif (date de la tournée, comme l'application : F2.1.4, sinon date de début).
"""
import csv
import datetime
import os
import re
import unicodedata

from . import notes
from .archive import heure_guyane, nom_sur
from .xlsx import Feuille, ecrire_xlsx

AUDIT_STATUS = {'en_cours': 'En cours', 'termine': 'Terminé — à signer', 'signe': 'Signé — verrouillé', 'abandonne': 'Annulée'}
DEVIATION_STATUS = {'ouvert': 'Ouvert', 'action_en_cours': 'Action en cours', 'a_verifier': 'À vérifier', 'clos': 'Clos', 'annule': 'Annulé'}
OPEN_DEVIATION = ('ouvert', 'action_en_cours', 'a_verifier')
ACTION_STATUS = {'a_faire': 'À faire', 'en_cours': 'En cours', 'realisee': 'Réalisée — à vérifier', 'efficace': 'Vérifiée efficace', 'inefficace': 'Vérifiée inefficace'}
CRITICALITY = {'OBS': 'Observation', 'MIN': 'Écart mineur', 'MAJ': 'Écart majeur', 'CRIT': 'Non-conformité critique'}
PART_LABELS = {'bio': 'Biologie', 'ce': 'Chimie', 'eso': 'Eaux souterraines'}
NETWORK_ORDER = {'BIO': 10, 'Chimie': 20, 'RCO': 30, 'EL': 40, 'ESO': 50}
TOUR_DATE_ITEM = 'it-F2-1.4'
ISO_DAY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
CALCULS = {
    'figee': 'note figée à la signature (enregistrée dans la tournée)',
    'exact': 'recalculée par l’outil (même calcul que l’application)',
}


def _key(v):
    t = unicodedata.normalize('NFD', str(v or '')).encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r"[\s_.,;:/\\|’'`´–—-]+", ' ', t).strip()


def audit_date(a):
    v = (a.get('responses') or {}).get(TOUR_DATE_ITEM, {})
    v = v.get('value') if isinstance(v, dict) else None
    if isinstance(v, str) and ISO_DAY.match(v):
        return v
    if isinstance(a.get('date'), str) and ISO_DAY.match(a['date']):
        return a['date']
    d = heure_guyane(a.get('startedAt'))
    return d.date().isoformat() if d else ''


def as_date(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10]) if s else ''
    except ValueError:
        return str(s)


class Contexte:
    """Données de l'archive utiles aux synthèses (référentiels, index des réseaux, seuils)."""

    def __init__(self, archive):
        self.archive = archive
        self.lookup = archive.lookup()
        self.networks = {n.get('code'): n for n in archive.toutes('network', avec_supprimees=True) if n.get('code')}
        org = archive.courante('setting', 'org') or {}
        self.org = org
        self.thresholds = notes.grade_thresholds(org) if not notes.threshold_errors(org) else dict(notes.DEFAULT_THRESHOLDS)
        self.references = {g['id']: g for g in archive.toutes('grid') if any(it.get('major') for it in notes.all_items(g))}
        self.exam = archive.a_examiner()
        self.criticality = {c.get('code'): c.get('label') for c in archive.toutes('criticality') if c.get('code')}

    def net_order(self, code):
        n = self.networks.get(code)
        o = n.get('order') if n else NETWORK_ORDER.get(code)
        return o if isinstance(o, (int, float)) else 900

    def sort_networks(self, codes):
        lst = list(dict.fromkeys(str(c).strip() for c in codes if c and str(c).strip()))
        return sorted(lst, key=lambda c: (self.net_order(c), _key((self.networks.get(c) or {}).get('label') or c), c))

    def canonical_network(self, raw):
        text = str(raw or '').strip()
        if not text:
            return ''
        forms = [text]
        m = re.match(r'^(.*?)\s*\(([^()]+)\)\s*$', text)
        if m:
            forms += [m.group(2), m.group(1)]
        for f in forms:
            k = _key(f)
            for code in list(self.networks) + list(NETWORK_ORDER):
                if k and _key(code) == k:
                    return code
        for f in forms:
            k = _key(f)
            for code, n in self.networks.items():
                if k and _key(n.get('label')) == k:
                    return code
        return text

    def site(self, sid):
        return self.lookup('site', sid)

    def provider_name(self, pid):
        p = self.lookup('provider', pid)
        if p:
            return p.get('name') or p.get('code') or pid
        return re.sub(r'^prov-', '', str(pid or '')) or ''

    def site_label(self, st):
        s = self.site(st.get('siteId'))
        return '%s (%s)' % (s.get('name'), s.get('code')) if s else str(st.get('key') or st.get('siteId') or '')

    def tour_types(self, a):
        g = a.get('gridSnapshot')
        return notes.tour_types(g, a.get('stations') or [], notes.audit_type_of(a)) if notes.grid_types(g) else []

    def type_label(self, a):
        g = a.get('gridSnapshot')
        types = self.tour_types(a)
        return ' + '.join((notes.grid_type(g, t) or {}).get('label') or t for t in types)

    def stations_label(self, a):
        mixed = len(self.tour_types(a)) > 1
        out = []
        for st in a.get('stations') or []:
            lab = self.site_label(st)
            if mixed:
                lab += ' — ' + ' + '.join(PART_LABELS.get(p, p) for p in notes.station_parts(a.get('gridSnapshot'), st, notes.audit_type_of(a)))
            out.append(lab)
        if not out and a.get('siteId'):
            s = self.site(a['siteId'])
            out.append('%s (%s)' % (s.get('name'), s.get('code')) if s else a['siteId'])
        return ' ; '.join(out)

    def site_ids(self, a):
        ids = [st.get('siteId') for st in a.get('stations') or [] if st.get('siteId')]
        return ids or ([a['siteId']] if a.get('siteId') else [])

    def stations_networks(self, a):
        return self.sort_networks([c for sid in self.site_ids(a) for c in ((self.site(sid) or {}).get('networks') or [])])

    def tour_networks(self, a):
        """Réseaux d'une tournée pour les moyennes (tourNetworks du tableau de bord)."""
        ids = []
        for st in a.get('stations') or []:
            ids += [x for x in [st.get('prestationId')] + list((st.get('partPrestations') or {}).values()) if x]
        if not a.get('stations') and a.get('prestationId'):
            ids.append(a['prestationId'])
        codes = []
        for pid in dict.fromkeys(ids):
            p = self.lookup('prestation', pid)
            if not p:
                continue
            camp = self.lookup('campaign', p.get('campaignId')) or {}
            c = str(camp.get('network') or '').strip()
            if c:
                codes.append(self.canonical_network(c))
            else:
                ext = str((p.get('source') or {}).get('externalId') or '')
                if '|' in ext:
                    codes.append(self.canonical_network(ext.split('|')[0]))
        codes = [c for c in codes if c]
        if not codes:
            al = [c for sid in self.site_ids(a) for c in ((self.site(sid) or {}).get('networks') or [])]
            types = self.tour_types(a)

            def fits(c):
                t = (self.networks.get(c) or {}).get('auditTypes')
                if t is None:
                    t = {'Chimie': ['ce'], 'RCO': ['ce'], 'EL': ['ce'], 'ESO': ['eso']}.get(c, [])
                return any(x in types for x in t) if t else 'bio' in types
            codes = [c for c in al if fits(c)] or al
        return self.sort_networks(codes)

    def controllers(self, a):
        ids = [i for i in dict.fromkeys(a.get('controllerIds') or []) if i] or ([a['auditorId']] if a.get('auditorId') else [])
        names = a.get('controllerNames') or {}
        out = []
        for i in ids:
            n = names.get(i) or (a.get('auditorName') if i == a.get('auditorId') else '')
            if not n:
                u = self.lookup('user', i)
                n = (u or {}).get('name') or ''
            if n:
                out.append(n)
        return ', '.join(out)

    def status(self, a):
        if (a.get('lock') or {}).get('lockedAt'):
            return 'Signé — verrouillé'
        return AUDIT_STATUS.get(a.get('status'), a.get('status') or '')

    def grades(self, a):
        """(notes à afficher, calcul) : calcul 'figee' | 'exact' | 'approximative : …' | 'non notée …'."""
        try:
            r = notes.tour_grades(a, self.lookup, self.thresholds, self.references)
        except Exception as e:                       # donnée inattendue : on reprend ce qui est enregistré
            fr = notes.frozen_grades(a.get('grading'))
            if fr:
                return dict(fr, sheetList=[], stationList=[], approx=[]), CALCULS['figee'] + ' (recalcul impossible : %s)' % type(e).__name__
            return _approx(a, self.thresholds), 'approximative : recalcul impossible (%s), cotes enregistrées reprises sans les conditions d’affichage' % type(e).__name__
        if r is None:
            return None, 'non notée (grille historique)'
        if r['state'] == 'figee':
            return r, CALCULS['figee']
        if r['approx']:
            return r, 'approximative : ' + ' ; '.join(r['approx'])
        return r, CALCULS['exact']


DEVIATION_CONSTAT = ['id', 'number', 'date', 'time', 'itemId', 'itemCode', 'stationKey', 'requirement', 'docRefs', 'description', 'auditorObservation',
                     'criticalityCode', 'typeCode', 'immediateAction', 'correctiveActionRequested', 'location', 'source', 'alertCode']
AUDIT_HORS_SCEAU = {'signatures', 'lock', 'amendments', 'reports', 'status', 'endedAt', 'updatedAt', 'updatedBy', 'updatedByName', '_rev', '_lv', '_vv',
                    '_conflict', 'dismissedAlerts'}


def _naturel(s):
    return [(0, int(x), '') if x.isdigit() else (1, 0, x.lower()) for x in re.split(r'(\d+)', str(s or '')) if x]


def contenu_scelle(audit, deviations, medias):
    """auditContent de js/app/audits.js : contenu couvert par l'empreinte de signature (sceau) d'une tournée."""
    locked = (audit.get('lock') or {}).get('lockedAt')
    avant = lambda e: not locked or str(e.get('createdAt') or '') <= locked
    devs = sorted((d for d in deviations if d.get('auditId') == audit.get('id') and avant(d)), key=lambda d: _naturel(d.get('number')))
    med = []
    for m in medias:
        if m.get('auditId') != audit.get('id') or (m.get('link') or {}).get('type') == 'signature' or not avant(m):
            continue
        x = {'id': m.get('id'), 'sha256': m.get('sha256')}
        for k in ('link', 'takenAt'):
            if k in m:
                x[k] = m[k]
        x['derivedFrom'] = m.get('derivedFrom') or None
        med.append(x)
    med.sort(key=lambda x: str(x['id']))
    content = {k: v for k, v in audit.items() if k not in AUDIT_HORS_SCEAU}
    return {'audit': content, 'deviations': [{k: d.get(k) for k in DEVIATION_CONSTAT} for d in devs], 'media': med}


def verifier_sceau(audit, deviations, medias):
    """'' (tournée non verrouillée), 'Oui' (contenu identique à l'empreinte scellée, ou à la dernière modification
    tracée) ou un avertissement (données manquantes au bureau, ou modification non tracée)."""
    lock = audit.get('lock') or {}
    if not lock.get('lockedAt'):
        return ''
    import hashlib
    from .jsjson import canonical
    cur = hashlib.sha256(canonical(contenu_scelle(audit, deviations, medias)).encode('utf-8', 'surrogatepass')).hexdigest()
    am = audit.get('amendments') or []
    attendu = am[-1].get('hashAfter') if am and isinstance(am[-1], dict) else lock.get('contentHash')
    if cur == attendu:
        return 'Oui' + (' (%d modification(s) tracée(s))' % len(am) if am else '')
    return 'NON vérifié : contenu différent de l’empreinte (écart ou photo manquant au bureau ? sinon modification non tracée)'


def _approx(a, thresholds):
    """Repli : cotes enregistrées comptées avec le barème de l'instantané, sans tenir compte de la visibilité."""
    snap = a.get('gridSnapshot') or {}
    scoring = notes.scoring_of(snap)
    items = {it.get('id'): it for it in notes.all_items(snap)}
    t = notes.empty_tally()
    for rid, r in (a.get('responses') or {}).items():
        base = notes.parse_item_id(rid)[0]
        it = items.get(base)
        if it and it.get('kind') == 'conformity':
            notes.tally_item(t, dict(it, id=rid, baseId=base), r, scoring)
    g = notes.grade_of(t, thresholds)
    signed = bool((a.get('lock') or {}).get('lockedAt'))
    return {'state': 'calculee' if signed else 'provisoire', 'thresholds': thresholds, 'tour': g, 'tournee': None, 'stations': {}, 'sheets': {},
            'sheetList': [], 'stationList': [], 'approx': ['calcul simplifié']}


def _fr_local(s):
    try:
        return datetime.datetime.fromisoformat(s).strftime('%d/%m/%Y %H:%M') if s else ''
    except ValueError:
        return s


def _in_period(day, du, au):
    if not du and not au:
        return True
    if not day:
        return False
    return (not du or day >= du) and (not au or day <= au)


def construire(archive, du=None, au=None, aujourd_hui=None):
    """Tableaux de la synthèse : {nom de feuille: lignes}."""
    ctx = Contexte(archive)
    today = aujourd_hui or datetime.date.today().isoformat()
    audits = [a for a in archive.toutes('audit') if _in_period(audit_date(a), du, au)]
    audits.sort(key=lambda a: (audit_date(a), a.get('number') or ''))
    devs_all = archive.toutes('deviation')
    devs_by_audit = {}
    for d in devs_all:
        devs_by_audit.setdefault(d.get('auditId'), []).append(d)
    devs_raw = devs_by_audit
    medias_all = archive.toutes('media')
    origin = {}
    for r in archive.db.execute("""SELECT v.eid, f.tablette_nom, MAX(f.recu_le) AS recu FROM versions v JOIN fichiers f ON f.id = v.fichier_id
                                   WHERE v.type = 'audit' GROUP BY v.eid, f.tablette_nom"""):
        o = origin.setdefault(r['eid'], {'tablettes': set(), 'recu': ''})
        if r['tablette_nom']:
            o['tablettes'].add(r['tablette_nom'])
        o['recu'] = max(o['recu'], r['recu'] or '')

    tours = [['Numéro', 'Date', 'Type de tournée', 'Prestataire', 'Réseau(x)', 'Stations', 'Nombre de stations', 'Contrôleurs OEG', 'Statut',
              'Note /20', 'Appréciation', 'État de la note', 'Calcul de la note', 'Points obtenus (pondérés)', 'Points évalués (pondérés)',
              'Points évalués', 'dont majeurs (×2)', 'Seuils de l’appréciation', 'Écarts', 'Écarts ouverts', 'À examiner (versions concurrentes)',
              'Signée le', 'Empreinte scellée', 'Sceau vérifié au bureau', 'Modifications après signature', 'Tablette(s) d’origine', 'Dernière réception au bureau']]
    grades_rows = [['Tournée', 'Date', 'Prestataire', 'Type de tournée', 'Portée', 'Station', 'Feuille', 'C', 'P', 'NC', 'N/A', 'Points évalués',
                    'dont majeurs (×2)', 'Points obtenus (pondérés)', 'Points évalués (pondérés)', 'Note /20', 'Appréciation', 'État de la note', 'Calcul de la note']]
    averages_in = []
    station_rows = {}
    for a in audits:
        r, calcul = ctx.grades(a)
        g = (r or {}).get('tour')
        graded = g and g.get('n10') is not None
        devs = [d for d in devs_by_audit.get(a.get('id'), []) if not d.get('_deleted')]
        lock = a.get('lock') or {}
        o = origin.get(a.get('id'), {'tablettes': set(), 'recu': ''})
        cancelled = a.get('status') == 'abandonne'
        state = notes.GRADE_STATES.get((r or {}).get('state'), '') if r else ''
        tours.append([
            a.get('number') or a.get('id'), as_date(audit_date(a)), ctx.type_label(a), ctx.provider_name(a.get('providerId')), ' ; '.join(ctx.stations_networks(a)),
            ctx.stations_label(a), len(a.get('stations') or []) or (1 if a.get('siteId') else 0), ctx.controllers(a), ctx.status(a),
            g['note'] if graded and not cancelled else '', ('' if cancelled else g['label'] if graded else 'non noté') if r else '',
            '' if cancelled else state, '' if cancelled else calcul,
            g['points'] if graded and not cancelled else '', g['max'] if graded and not cancelled else '',
            g.get('evaluated') if r and not cancelled else '', g.get('majors') if r and not cancelled else '',
            notes.thresholds_text(r['thresholds']) if r and not cancelled else '',
            len(devs), sum(1 for d in devs if d.get('status') in OPEN_DEVIATION), 'Oui' if ('audit', a.get('id')) in ctx.exam else '',
            as_date((heure_guyane(lock.get('lockedAt')) or datetime.datetime.min).date().isoformat()) if lock.get('lockedAt') else '',
            lock.get('contentHash') or '', verifier_sceau(a, devs_raw.get(a.get('id'), []), medias_all), len(a.get('amendments') or []),
            ', '.join(sorted(o['tablettes'])), _fr_local(o['recu']),
        ])
        if r and not cancelled:
            head = [a.get('number'), as_date(audit_date(a)), ctx.provider_name(a.get('providerId')), ctx.type_label(a)]
            cells = lambda x: [x.get('C'), x.get('P'), x.get('NC'), x.get('NA'), x.get('evaluated'), x.get('majors'),
                               x['points'] if x.get('n10') is not None else '', x['max'] if x.get('n10') is not None else '',
                               x['note'] if x.get('n10') is not None else '', x['label'] if x.get('n10') is not None else 'non noté'] if x else [''] * 10
            grades_rows.append(head + ['Tournée', '', ''] + cells(g) + [state, calcul])
            t = r.get('tournee')
            if t and (t.get('total') or t.get('evaluated') or t.get('C') or t.get('NA')) and r.get('stationList'):
                grades_rows.append(head + ['Commun à la tournée', '', ''] + cells(t) + [state, calcul])
            for st in r.get('stationList') or []:
                grades_rows.append(head + ['Station', '%s (%s)' % (st.get('name'), st.get('code')), ''] + cells(r['stations'].get(st['key'])) + [state, calcul])
            multi = len(a.get('stations') or []) > 1
            for sh in r.get('sheetList') or []:
                where = '%s (%s)' % (sh['station'].get('name'), sh['station'].get('code')) if sh.get('station') else ('Commun à la tournée' if multi else ctx.stations_label(a))
                grades_rows.append(head + ['Feuille', where, '%s – %s' % (sh.get('no'), sh.get('tab') or sh.get('title') or '')]
                                   + cells(r['sheets'].get(sh['instanceKey'])) + [state, calcul])
        if graded and lock.get('lockedAt') and not cancelled:
            averages_in.append({'providerId': a.get('providerId'), 'networks': ctx.tour_networks(a), 'n10': g['n10']})
        if not cancelled:
            for st in a.get('stations') or ([{'siteId': a.get('siteId'), 'key': notes.station_key_of(a.get('siteId'))}] if a.get('siteId') else []):
                s = ctx.site(st.get('siteId')) or {}
                row = station_rows.setdefault(st.get('siteId'), {'code': s.get('code') or st.get('key'), 'name': s.get('name') or '', 'networks': ctx.sort_networks(s.get('networks') or []),
                                                                 'tours': 0, 'signed': 0, 'last': None, 'last_signed': None, 'providers': set()})
                row['tours'] += 1
                row['providers'].add(ctx.provider_name(a.get('providerId')))
                row['last'] = a
                if lock.get('lockedAt'):
                    row['signed'] += 1
                    sg = ((r or {}).get('stations') or {}).get(st.get('key')) if r else None
                    if not (sg and sg.get('n10') is not None):
                        sg = g if graded else None
                    row['last_signed'] = (a, sg)

    devs = [d for d in devs_all if not d.get('_deleted') and _in_period(d.get('date') or audit_date(ctx.lookup('audit', d.get('auditId')) or {}), du, au)]
    devs.sort(key=lambda d: (d.get('date') or '', d.get('number') or ''))
    ecarts = [['Numéro', 'Tournée', 'Date', 'Prestataire', 'Station(s)', 'Réseau(x)', 'Critère', 'Exigence concernée', 'Description factuelle', 'Criticité',
               'Statut', 'Échéance', 'En retard', 'Action immédiate', 'Action corrective demandée', 'Responsable', 'Actions correctives', 'Date de clôture',
               'À examiner (versions concurrentes)']]
    for d in devs:
        sids = [d['siteId']] if d.get('siteId') else d.get('siteIds') or []
        names = ' ; '.join(((ctx.site(s) or {}).get('name') or s) for s in sids)
        overdue = d.get('status') in OPEN_DEVIATION and d.get('dueDate') and str(d['dueDate'])[:10] < today
        acts = ' | '.join('%s [%s]' % (x.get('description') or '', ACTION_STATUS.get(x.get('status'), x.get('status') or '')) for x in d.get('correctiveActions') or [] if isinstance(x, dict))
        ecarts.append([d.get('number') or d.get('id'), d.get('auditNumber') or '', as_date(d.get('date')), ctx.provider_name(d.get('providerId')), names,
                       ' ; '.join(ctx.sort_networks([c for s in sids for c in ((ctx.site(s) or {}).get('networks') or [])])), d.get('itemCode') or '',
                       d.get('requirement') or '', d.get('description') or '', ctx.criticality.get(d.get('criticalityCode')) or CRITICALITY.get(d.get('criticalityCode')) or d.get('criticalityCode') or '',
                       DEVIATION_STATUS.get(d.get('status'), d.get('status') or ''), as_date(d.get('dueDate')), 'Oui' if overdue else 'Non',
                       d.get('immediateAction') or '', d.get('correctiveActionRequested') or '', d.get('responsible') or '', acts,
                       as_date(d.get('closedAt')) if d.get('closedAt') else '', 'Oui' if ('deviation', d.get('id')) in ctx.exam else ''])

    m = notes.average_grades(averages_in, ctx.thresholds)
    moy = [['Regroupement', 'Prestataire', 'Réseau', 'Tournées signées notées', 'Moyenne /20', 'Appréciation', 'Note la plus basse', 'Note la plus haute']]
    av = lambda x: [x['count'], x['note'] if x['n10'] is not None else '', x['label'] if x['n10'] is not None else 'non noté', x['min'] if x['min'] is not None else '', x['max'] if x['max'] is not None else '']
    moy.append(['Ensemble des tournées signées', '', ''] + av(m['all']))
    for p in m['byProvider']:
        moy.append(['Par prestataire', ctx.provider_name(p['providerId']), ''] + av(p))
    for n in sorted(m['byNetwork'], key=lambda n: (ctx.net_order(n['code']), n['code'])):
        moy.append(['Par réseau', '', n['code']] + av(n))
    for p in m['byProvider']:
        for n in sorted(p['networks'], key=lambda n: (ctx.net_order(n['code']), n['code'])):
            moy.append(['Prestataire × réseau', ctx.provider_name(p['providerId']), n['code']] + av(n))

    stations = [['Code', 'Station', 'Réseau(x)', 'Tournées', 'Tournées signées', 'Dernière tournée', 'Date de la dernière tournée', 'Prestataire(s)',
                 'Dernière tournée signée', 'Note de la station (dernière tournée signée)', 'Appréciation']]
    for sid, row in sorted(station_rows.items(), key=lambda kv: (kv[1]['name'] or '', kv[1]['code'] or '')):
        last, ls = row['last'], row['last_signed']
        sg = ls[1] if ls else None
        stations.append([row['code'], row['name'], ' ; '.join(row['networks']), row['tours'], row['signed'], last.get('number') if last else '',
                         as_date(audit_date(last)) if last else '', ', '.join(sorted(x for x in row['providers'] if x)),
                         ls[0].get('number') if ls else '', sg['note'] if sg and sg.get('n10') is not None else '',
                         sg['label'] if sg and sg.get('n10') is not None else ('non noté' if ls else '')])

    periode = 'du %s au %s' % (du or '…', au or '…') if du or au else 'toutes les tournées'
    info = [['Information', 'Valeur'],
            ['Synthèse produite le', datetime.datetime.now().strftime('%d/%m/%Y %H:%M')],
            ['Période', periode],
            ['Dossier de l’archive', archive.dossier],
            ['Tournées', len(audits)],
            ['Tournées signées notées (moyennes)', len(averages_in)],
            ['Écarts', len(devs)],
            ['Seuils actuels de l’appréciation', notes.thresholds_text(ctx.thresholds)],
            ['Note des tournées signées', 'note figée à la signature (enregistrée dans la tournée, avec les seuils de ce jour-là)'],
            ['Note des tournées non signées', 'provisoire, recalculée par l’outil exactement comme l’application (règles validées par l’OEG le 23/10/2026)'],
            ['« À examiner »', 'la tournée (ou l’écart) a été modifiée sur deux tablettes sans échange entre elles : les deux versions sont gardées dans l’archive ; la version signée (sinon la plus récente) est affichée. Après un échange entre les tablettes, le prochain fichier reçu règle le cas.'],
            ['Données manquantes', 'voir « État » dans le menu de l’outil (fichiers jamais transmis au bureau, à demander par « Tout envoyer »)']]
    return {'Tournées': tours, 'Notes par feuille': grades_rows, 'Écarts': ecarts, 'Moyennes': moy, 'Stations contrôlées': stations, 'Informations': info}


DECIMALES = {'Tournées': (9, 13, 14), 'Notes par feuille': (13, 14, 15), 'Moyennes': (4, 6, 7), 'Stations contrôlées': (9,)}


def _csv_value(v):
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.strftime('%d/%m/%Y')
    if isinstance(v, float):
        return ('%s' % (int(v) if v == int(v) else v)).replace('.', ',')
    return '' if v is None else v


def ecrire(archive, du=None, au=None, dossier=None, horodatage=None):
    """Écrit le classeur et les CSV ; retourne {'xlsx': chemin, 'csv': [chemins], 'tables': tables}."""
    tables = construire(archive, du, au)
    stamp = horodatage or datetime.datetime.now().strftime('%Y-%m-%d_%Hh%M')
    suffix = ('_du_%s' % du if du else '') + ('_au_%s' % au if au else '')
    dossier = dossier or archive.chemin('syntheses')
    os.makedirs(dossier, exist_ok=True)
    base = 'synthese_%s%s' % (stamp, suffix)
    xlsx = os.path.join(dossier, base + '.xlsx')
    ecrire_xlsx(xlsx, [Feuille(nom, lignes, decimales=DECIMALES.get(nom, ())) for nom, lignes in tables.items()],
                titre='Synthèse des contrôles terrain — OEG', auteur='Outils du bureau')
    csv_dir = os.path.join(dossier, base + '_csv')
    os.makedirs(csv_dir, exist_ok=True)
    csvs = []
    for nom, lignes in tables.items():
        p = os.path.join(csv_dir, nom_sur(nom.lower()) + '.csv')
        with open(p, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f, delimiter=';')
            for r in lignes:
                w.writerow([_csv_value(v) for v in r])
        csvs.append(p)
    archive.log('synthese', {'xlsx': os.path.relpath(xlsx, archive.dossier), 'periode': [du, au], 'tournees': len(tables['Tournées']) - 1})
    archive.db.commit()
    return {'xlsx': xlsx, 'csv': csvs, 'tables': tables}
