/* Tests unitaires des « Attendus des prestataires » (navigateur, sans base de données) :
 * - data/attendus-ct-2026.json : une entrée complète par critère de GRID_CT_2026 (attendu, vérification, C, P, NC
 *   pour les critères de conformité ; « information à relever » pour les critères valeur seule), aucune clé
 *   orpheline, feuille / n° / libellé / section / portée / types recopiés à l'identique de la grille, feuilles 1 à 10,
 *   échelle, liste de préparation, références normatives connues, aucun nombre « contractuel » inventé (heuristique :
 *   les valeurs chiffrées ne sont admises que dans une entrée qui porte ses sources — CCTP du réseau ou protocole, avec
 *   la page), turbidité en NTU ; SANS DOUBLON (grille 1.2) : aucun attendu recopié d'un critère à l'autre, renvois vers
 *   des critères existants, un constat coté à un seul endroit (recadrages des critères voisins), points de synthèse
 *   « hors note », liste de préparation sans élément répété ; CCTP 2026 ET PEZSML (1.3) : sources au format « CCTP
 *   <réseau> (marché OEG 2026-0x), § …, p. N » ou protocole, valeurs par réseau, points résolus sans « à préciser »,
 *   F6.14 à F6.16, F5.31, F5.32, corrections de F7.5 et F9.8, délais d'acheminement de l'eau (F2.7.3) ; RÉPONSES DE
 *   L'OEG DU 30/10/2026 : PEZSML = substrats artificiels + Surber en plus (troubleau et drague en repli), pose ET relève
 *   contrôlées, circulaire DCE 2007/22 retenue (Surber de 1/20 m², 0,5 mm ; éthanol à 70 % en concentration finale),
 *   hydro-écorégions corrigées (F6.14), « à préciser » résolus retirés ;
 * - js/app/attendus-pdf.js : attenduFor (identifiants de base et effectifs), visibilité par type de tournée calculée
 *   par les conditions de la grille, modèle d'affichage, PDF (fiche complète et liste de préparation) ;
 * - js/views/attendus.js : rendu de l'écran par type et par feuille, recherche, carte d'un critère, découpage de l'aide de
 *   la grille pour la fenêtre « Aide et attendu » (helpParts). */
import { test, assert, eq, deepEq } from './harness.js';
import { GRID_CT_2026 } from '../../js/domain/grid-ct-2026.js';
import { allItems, flatSections, sheetOf } from '../../js/domain/grids.js';
import { toWinAnsi } from '../../js/formats/pdf.js';
import {
  loadAttendus, attenduFor, attendusModel, typeVisibility, buildAttendusPdf, attendusFilename, SCALE, TOUR_TYPES
} from '../../js/app/attendus-pdf.js';

const data = await loadAttendus({ force: true });
const items = allItems(GRID_CT_2026);
const conformity = items.filter(it => it.kind === 'conformity');
const sectionOf = new Map(flatSections(GRID_CT_2026).flatMap(s => (s.items || []).map(it => [it.id, s])));
const filled = v => typeof v === 'string' && v.trim().length > 0;
const G_ITEMS = new Map(items.map(i => [i.id, i]));

/** Références normatives que le document peut citer (existence et intitulé vérifiés) — aucune autre. */
const KNOWN_REFS = ['NF EN ISO 5667-1', 'NF EN ISO 5667-3', 'NF EN ISO 5667-6', 'NF EN ISO 5667-11', 'NF EN ISO 5667-14',
  'FD T90-523-1', 'FD T90-523-3', 'NF EN ISO 10523', 'NF EN 27888', 'NF EN ISO 5814', 'NF EN ISO 7027-1', 'NF EN 13946', 'NF EN ISO/IEC 17025',
  'NF T 90-354', 'NF S 99-700'];
/** Sources admises (champ « sources » : traçabilité des valeurs chiffrées) : CCTP 2026 d'un réseau (marché OEG
 * 2026-01 à 05 : BIO, EL, Chimie, RCO, ESO), protocoles et guides nationaux fournis par l'OEG ; toujours une page. */
const CCTP_MARCHES = { BIO: '01', EL: '02', Chimie: '03', RCO: '04', ESO: '05' };
const SOURCE_RE = new RegExp(`^(?:CCTP (${Object.keys(CCTP_MARCHES).join('|')}) \\(marché OEG 2026-(0[1-5])\\), §[^]+|(?:Guide AQUAREF|Guide IDGF|Circulaire DCE|Protocole ONEMA|Recommandation Ifremer|Ifremer|Étude AQUAREF)[^]+), p\\. \\d+(?:-\\d+)?(?:, \\d+(?:-\\d+)?)*(?: \\(pages? imprimées? [^)]+\\))?$`);
const NETWORK_KEYS = [...Object.keys(CCTP_MARCHES), 'tous'];

/** Tous les textes rédigés du document (hors libellés recopiés de la grille), avec leur chemin. */
function writtenTexts() {
  const out = [['avertissement', data.avertissement], ['titre', data.titre]];
  for (const [k, v] of Object.entries(data.echelle || {})) out.push([`echelle.${k}`, v]);
  for (const [k, groups] of Object.entries(data.preparation || {})) {
    for (const g of groups) { out.push([`preparation.${k}.titre`, g.titre]); (g.elements || []).forEach((e, i) => out.push([`preparation.${k}.${g.titre}[${i}]`, e])); }
  }
  for (const [no, f] of Object.entries(data.feuilles || {})) {
    out.push([`feuilles.${no}.intro`, f.intro]);
    (f.documents || []).forEach((d, i) => out.push([`feuilles.${no}.documents[${i}]`, d]));
  }
  for (const [id, e] of Object.entries(data.criteres || {})) {
    for (const k of ['attendu', 'verification', 'C', 'P', 'NC', 'NA', 'aPreciser']) if (e[k]) out.push([`${id}.${k}`, e[k]]);
    for (const [k, v] of Object.entries(e.parReseau || {})) out.push([`${id}.parReseau.${k}`, v]);
  }
  return out.filter(([, v]) => typeof v === 'string');
}

/* ---------- Fichier JSON ---------- */
test('attendus : en-tête, échelle C / P / NC / N/A et liste de préparation', () => {
  eq(data.grid, GRID_CT_2026.id, 'grille de référence');
  assert(/^\d+\.\d+$/.test(data.version), 'version « x.y »');
  assert(/^\d{4}-\d{2}-\d{2}$/.test(data.updated), 'date de mise à jour AAAA-MM-JJ');
  assert(filled(data.avertissement), 'avertissement');
  for (const s of SCALE) assert(filled(data.echelle?.[s.code]), `définition de ${s.short}`);
  deepEq(Object.keys(data.preparation).sort(), ['bio', 'ce', 'commun', 'eso'], 'parties de la liste de préparation');
  for (const [k, groups] of Object.entries(data.preparation)) {
    assert(groups.length > 0, `préparation « ${k} » vide`);
    for (const g of groups) {
      assert(filled(g.titre), `préparation « ${k} » : groupe sans titre`);
      assert(g.elements.length > 0 && g.elements.every(filled), `préparation « ${k} › ${g.titre} » : éléments`);
    }
  }
  const commun = data.preparation.commun.map(g => g.titre).join(' | ');
  for (const w of ['Documents', 'Personnel', 'EPI', 'Sondes', 'Flaconnage', 'Glacières', 'Traçabilité']) assert(commun.includes(w), `groupe commun « ${w} » : ${commun}`);
});

test('attendus : une entrée par critère de la grille, aucune clé orpheline', () => {
  eq(items.length, 217, 'nombre de critères de GRID_CT_2026 (1.2 : F8.A3 réuni à F8.A2 ; 1.3 : F5.31, F5.32, F6.14 à F6.16)');
  const ids = new Set(items.map(i => i.id));
  const missing = items.filter(i => !data.criteres[i.id]).map(i => i.id);
  const orphans = Object.keys(data.criteres).filter(k => !ids.has(k));
  deepEq(missing, [], 'critères sans attendu');
  deepEq(orphans, [], 'clés absentes de la grille');
});

test('attendus : critères de conformité complets (attendu, vérification, C, P, NC), valeurs seules renseignées', () => {
  const bad = [];
  for (const it of conformity) {
    const e = data.criteres[it.id];
    for (const k of ['attendu', 'verification', 'C', 'P', 'NC']) if (!filled(e[k])) bad.push(`${it.id}.${k}`);
    if ('NA' in e && !filled(e.NA)) bad.push(`${it.id}.NA vide`);
    if (!Array.isArray(e.refs)) bad.push(`${it.id}.refs`);
    if (e.valeur) bad.push(`${it.id} marqué valeur seule`);
  }
  for (const it of items.filter(i => i.kind !== 'conformity')) {
    const e = data.criteres[it.id];
    if (!e.valeur) bad.push(`${it.id} : valeur seule non marquée`);
    if (!/^Information à relever\s*:\s*\S/.test(e.attendu || '')) bad.push(`${it.id} : « Information à relever : … » attendu`);
  }
  deepEq(bad, [], 'entrées incomplètes');
  eq(conformity.length, 191, 'critères cotés');
});

test('attendus : feuille, n°, libellé, section, portée et types identiques à la grille', () => {
  const vis = typeVisibility(GRID_CT_2026);
  const diffs = [];
  for (const it of items) {
    const e = data.criteres[it.id], sheet = sheetOf(GRID_CT_2026, it.sheet);
    const expect = {
      feuille: it.sheet, no: String(it.no), libelle: it.label, section: sectionOf.get(it.id)?.title,
      tournee: sheet.scope === 'tournee' || it.scope === 'tournee', types: vis.typesOf.get(it.id) || []
    };
    const got = { feuille: e.feuille, no: String(e.no), libelle: e.libelle, section: e.section, tournee: !!e.tournee, types: e.types };
    if (JSON.stringify(got) !== JSON.stringify(expect)) diffs.push(`${it.id} : ${JSON.stringify(got)} ≠ ${JSON.stringify(expect)}`);
  }
  deepEq(diffs.slice(0, 5), [], `${diffs.length} différence(s) avec la grille`);
});

test('attendus : points majeurs recopiés de la grille, note sur 20 expliquée, fusion F8.A2 et dépôt F2.7.3 (OEG, 23/10/2026)', () => {
  const diffs = items.filter(it => !!data.criteres[it.id].majeur !== !!it.major).map(it => it.code);
  deepEq(diffs, [], '« majeur » identique à l’attribut major de la grille');
  eq(Object.values(data.criteres).filter(e => e.majeur).length, 28, '28 points majeurs (1.3 : F6.15 et F6.16)');
  assert(Object.values(data.criteres).every(e => e.majeur === undefined || e.majeur === true), '« majeur » : true ou absent');
  assert(filled(data.notation) && /note sur 20/.test(data.notation) && /majeurs/.test(data.notation) && /synthèse/.test(data.notation), 'règle de la note sur 20');
  assert(!data.criteres['it-F8-A3'], 'F8.A3 retiré');
  const a2 = data.criteres['it-F8-A2'];
  assert(/batterie/i.test(a2.attendu) && /mailles/.test(a2.attendu) && /mailles/.test(a2.NC) && /mailles/.test(a2.aPreciser), 'F8.A2 : batterie et mailles');
  const f = data.criteres['it-F2-7.3'];
  assert(/jour même est recommandé/.test(f.attendu) && /contexte guyanais/.test(f.attendu) && /n’est pas une non-conformité pour ce seul motif/.test(f.attendu), 'F2.7.3 : le jour même recommandé, pas toujours réalisable');
  assert(/jour même/.test(f.C) && /plus tardif/.test(f.P) && /dépassé/.test(f.NC) && /conservation non maîtrisée/.test(f.NC), 'F2.7.3 : C / P / NC');
  assert(!f.majeur && !data.criteres['it-F2-4.3'].majeur, 'F2.7.3 et F2.4.3 ne sont pas majeurs');
});

test('attendus : feuilles 1 à 10 (titre, onglet, thème, portée, types, introduction, documents)', () => {
  const vis = typeVisibility(GRID_CT_2026);
  deepEq(Object.keys(data.feuilles).map(Number).sort((a, b) => a - b), GRID_CT_2026.sheets.map(s => s.no).sort((a, b) => a - b), 'feuilles');
  for (const s of GRID_CT_2026.sheets) {
    const f = data.feuilles[s.no];
    eq(f.titre, s.title, `F${s.no} titre`);
    eq(f.onglet, s.tab, `F${s.no} onglet`);
    eq(f.theme, s.theme, `F${s.no} thème`);
    eq(f.portee, s.scope, `F${s.no} portée`);
    deepEq(f.types, TOUR_TYPES.filter(t => vis.types[t].sheets.some(x => x.no === s.no)), `F${s.no} types`);
    for (const [t, title] of Object.entries(f.titres || {})) eq(title, s.variants?.[t]?.title, `F${s.no} titre ${t}`);
    assert(filled(f.intro), `F${s.no} introduction`);
    assert(Array.isArray(f.documents) && f.documents.length > 0 && f.documents.every(filled), `F${s.no} documents`);
  }
});

test('attendus : critères communs à la tournée signalés comme jugés une seule fois', () => {
  const bad = conformity.filter(it => it.scope === 'tournee' && sheetOf(GRID_CT_2026, it.sheet).scope !== 'tournee')
    .filter(it => !/Commun à la tournée/.test(`${data.criteres[it.id].attendu} ${data.criteres[it.id].verification}`)).map(i => i.id);
  deepEq(bad, [], 'critères partagés sans la mention « Commun à la tournée »');
});

test('attendus : références normatives connues uniquement, autres références = documents du marché', () => {
  const refs = Object.keys(data.references || {});
  deepEq(refs.filter(r => !KNOWN_REFS.includes(r)), [], 'références hors de la liste vérifiée');
  const bad = [];
  for (const [id, e] of Object.entries(data.criteres)) {
    for (const r of e.refs || []) {
      if (/^(NF|FD|XP|ISO|EN)\b/.test(r)) { if (!refs.includes(r)) bad.push(`${id} : ${r} absente de « references »`); }
      else if (!/CCTP|[Pp]rotocole|[Cc]onsignes|[Ll]ettre de mission/.test(r)) bad.push(`${id} : ${r}`);
    }
  }
  deepEq(bad, [], 'références inattendues');
  // Les articles et paragraphes des CCTP sont désormais admis : ils figurent dans les sources (CCTP du réseau, §, page).
});

/** Valeurs chiffrées déjà présentes dans la grille, AVEC leur unité (un nombre seul n'est jamais admis) : seuils de
 * GRID_CT_2026.settings (GPS « 300 m », calibration « 30 jours », transport « 24 h »), bornes des alertes de
 * température (« 2–8 °C ») et consigne de conservation de leurs messages (« 5 ± 3 °C »), année du contrôle. */
function gridValuePatterns(grid) {
  const S = grid.settings || {};
  const p = [/\b2026\b/g];
  if (S.gpsThresholdM) p.push(new RegExp(`\\b${S.gpsThresholdM}\\s*m\\b`, 'g'));
  if (S.calibrationMaxDays) p.push(new RegExp(`\\b${S.calibrationMaxDays}\\s*jours\\b`, 'g'));
  if (S.transportMaxHours) p.push(new RegExp(`\\b${S.transportMaxHours}\\s*(?:h|heures)\\b`, 'g'));
  for (const it of allItems(grid)) {
    for (const a of it.alerts || []) {
      if (a.op === 'outside' && Array.isArray(a.value)) p.push(new RegExp(`\\b${a.value[0]}\\s*(?:–|-|et|à)\\s*${a.value[1]}\\s*°C`, 'g'));
      for (const m of `${a.message || ''} ${a.requirement || ''}`.matchAll(/(\d+)\s*±\s*(\d+)\s*°C/g)) p.push(new RegExp(`\\b${m[1]}\\s*±\\s*${m[2]}\\s*°C`, 'g'));
    }
  }
  return p;
}

test('attendus : aucun nombre « contractuel » inventé (heuristique)', () => {
  // Retirés avant l'analyse : références normatives (NF EN ISO 5667-3…), codes de critères (F4.12, F2.2.1 à F2.2.7),
  // « feuille 4 », « 4x4 », « (valeur 0) » (saisie d'un décompte nul) et les valeurs de la grille avec leur unité.
  // Une entrée qui porte ses SOURCES (CCTP 2026 du réseau ou protocole, avec la page : champ « sources ») peut citer
  // leurs valeurs chiffrées (validation de l'OEG du 24/10/2026). Tout autre chiffre (nombre de prélèvements, délai,
  // volume, fréquence…) est signalé : il doit être remplacé par « conformément au protocole / CCTP du marché » et une
  // mention « aPreciser », ou rattaché à sa source.
  const patterns = gridValuePatterns(GRID_CT_2026);
  const refs = [...Object.keys(data.references || {})].sort((a, b) => b.length - a.length);
  const sourced = new Set(Object.entries(data.criteres).filter(([, e]) => (e.sources || []).length).map(([id]) => id));
  const stray = [];
  for (const [path, text] of writtenTexts()) {
    if ([...sourced].some(id => path.startsWith(id + '.'))) continue;
    let t = text;
    for (const r of refs) t = t.split(r).join(' ');
    for (const re of patterns) t = t.replace(re, ' ');
    t = t.replace(/\bF\d+(?:\.[0-9A-Z]+)*/g, ' ').replace(/\bfeuilles?\s+\d+/gi, ' ').replace(/\b4x4\b/gi, ' ').replace(/\(valeur 0\)/g, ' ');
    for (const n of t.match(/\d+(?:[.,]\d+)?/g) || []) stray.push(`${path} : « ${n} » dans « ${text.slice(0, 90)}… »`);
  }
  // Contrôle du contrôle : l'heuristique détecte bien une valeur inventée.
  const probe = 'Au moins 8 prélèvements Surber, transport en 48 h, 3 réplicats ; conservation à 5 ± 3 °C ; écart de 300 m.';
  let pt = probe;
  for (const re of patterns) pt = pt.replace(re, ' ');
  deepEq(pt.match(/\d+/g), ['8', '48', '3'], 'heuristique : valeurs inventées détectées, valeurs de la grille admises');
  deepEq(stray, [], 'nombres à confirmer (renseigner « aPreciser », ou citer la source CCTP / protocole)');
  // Une valeur chiffrée sans source reste signalée, même dans une entrée voisine d'une entrée sourcée.
  assert(!sourced.has('it-F4-26') && sourced.has('it-F6-5'), 'entrées avec et sans sources');
  // Exigences chiffrées : résolues par les CCTP et protocoles (sources, plus de « à préciser »), ou renvoyées à l'OEG.
  for (const id of ['it-F6-5', 'it-F6-6', 'it-F6-9', 'it-F7-6', 'it-F7-7', 'it-F7-10', 'it-F8-A5', 'it-F8-B1', 'it-F8-B3', 'it-F9-9', 'it-F10-5', 'it-F10-6', 'it-F4-31', 'it-F5-5', 'it-F5-15', 'it-F5-26', 'it-F2-2.2', 'it-F4-21']) {
    assert(!data.criteres[id].aPreciser, `${id} : résolu par les CCTP / protocoles, plus de « à préciser »`);
    assert(sourced.has(id), `${id} : sources citées`);
  }
  for (const id of ['it-F4-2', 'it-F4-9', 'it-F2-2.4', 'it-F6-13', 'it-F9-1']) assert(filled(data.criteres[id].aPreciser), `${id} : « à préciser » attendu`);
});

test('attendus : sources (CCTP du réseau et marché, §, page ; protocoles) et valeurs par réseau', () => {
  const bad = [];
  for (const [id, e] of Object.entries(data.criteres)) {
    if (e.sources !== undefined && (!Array.isArray(e.sources) || !e.sources.length)) bad.push(`${id}.sources vide`);
    for (const s of e.sources || []) {
      const m = SOURCE_RE.exec(s);
      if (!m) bad.push(`${id} : source « ${s} »`);
      else if (m[1] && CCTP_MARCHES[m[1]] !== m[2]) bad.push(`${id} : marché de ${m[1]} (${m[2]})`);
      if (/\.pdf\b/i.test(s)) bad.push(`${id} : nom de fichier cité (${s})`);
    }
    if (new Set(e.sources || []).size !== (e.sources || []).length) bad.push(`${id} : source en double`);
    const keys = Object.keys(e.parReseau || {});
    if (keys.length && !(e.sources || []).length) bad.push(`${id} : valeurs par réseau sans source`);
    for (const k of keys) if (!NETWORK_KEYS.includes(k) || !filled(e.parReseau[k])) bad.push(`${id}.parReseau.${k}`);
    if (keys.filter(k => k !== 'tous').length >= 2 && !keys.includes('tous')) {
      const core = v => v.replace(/\s*\((?:p\.|Tableau|§)[^)]*\)/g, '').replace(/[ .]+$/, '');
      const vals = keys.map(k => core(e.parReseau[k]));
      if (vals.every(v => v === vals[0] || /^Idem/.test(v))) bad.push(`${id} : valeurs par réseau identiques (à ne pas répéter)`);
    }
  }
  deepEq(bad, [], 'sources et valeurs par réseau');
  const n = Object.values(data.criteres).filter(e => (e.sources || []).length).length;
  assert(n >= 75, `critères avec sources : ${n}`);
  // Les cinq CCTP et les protocoles sont cités ; aucun long extrait (paraphrases et références seulement).
  const all = Object.values(data.criteres).flatMap(e => e.sources || []).join('\n');
  for (const r of Object.keys(CCTP_MARCHES)) assert(all.includes(`CCTP ${r} (marché OEG 2026-${CCTP_MARCHES[r]})`), `CCTP ${r} cité`);
  for (const g of ['Guide IDGF 2023', 'Guide AQUAREF 2022', 'Guide AQUAREF 2017, module DROM', 'Circulaire DCE 2007/22', 'Protocole ONEMA 2010']) assert(all.includes(g), `${g} cité`);
  const quotes = writtenTexts().flatMap(([k, v]) => [...v.matchAll(/«([^»]*)»/g)].map(m => [k, m[1].trim()])).filter(([, q]) => q.split(/\s+/).length > 12);
  deepEq(quotes, [], 'citation entre guillemets de plus de 12 mots');
});

test('attendus : CCTP 2026 et PEZSML (OEG, 24/10/2026) — F6.14 à F6.16, F5.31, F5.32, F7.5, F9.8, délais de l’eau (F2.7.3)', () => {
  const c = data.criteres;
  // Feuille 6 commune aux deux protocoles
  eq(data.feuilles['6'].titre, 'Invertébrés aquatiques – PEZADA / PEZSML');
  for (let n = 1; n <= 13; n++) for (const r of c[`it-F6-${n}`].refs || []) assert(!/PEZADA en vigueur/.test(r), `F6.${n} : référence neutre (${r})`);
  for (const id of ['it-F6-2', 'it-F6-5', 'it-F6-6', 'it-F6-7', 'it-F6-9', 'it-F6-11']) deepEq(c[id].refs, ['Protocole invertébrés de la station (PEZADA ou PEZSML)'], id);
  for (const id of ['it-F3-5', 'it-F3-10', 'it-F3-11', 'it-F3-17']) assert(c[id].refs.includes('CCTP du marché') && !c[id].refs.some(r => /PEZADA/.test(r)), id);
  assert(/PEZADA/.test(c['it-F6-5'].attendu) && /PEZSML/.test(c['it-F6-5'].attendu) && /F6\.14/.test(c['it-F6-5'].attendu), 'F6.5 : nombre de Surber de chaque protocole');
  assert(c['it-F6-14'].valeur && /hydro-écorégion 52/.test(c['it-F6-14'].attendu) && /hydro-écorégion 51/.test(c['it-F6-14'].attendu) && /choisit/.test(c['it-F6-14'].attendu), 'F6.14 : proposé d’après l’HER, choix manuel');
  for (const id of ['it-F6-15', 'it-F6-16']) {
    assert(c[id].majeur && /PEZSML/.test(c[id].libelle) && filled(c[id].NA), `${id} : point majeur PEZSML`);
    assert(c[id].refs.includes('Protocole PEZSML (Guillemet et Clavier, 2006)'), `${id} : protocole PEZSML`);
  }
  assert(/trois semaines/.test(c['it-F6-16'].attendu), 'F6.16 : relève après trois semaines');
  // F5.31 et F5.32 : non majeurs, renvoyés à l'OEG pour les points ouverts (délai, édition AQUAREF)
  for (const id of ['it-F5-31', 'it-F5-32']) assert(!c[id].majeur && filled(c[id].aPreciser) && filled(c[id].NA), id);
  deepEq([c['it-F5-31'].types, c['it-F5-32'].types], [['bio', 'ce'], ['bio', 'ce']]);
  // F7.5 : brosse renouvelée ou nettoyée à chaque prélèvement (guide IDGF) ; F9.8 : flacon transparent (CCTP BIO)
  assert(/à chaque prélèvement/.test(c['it-F7-5'].attendu) && /guide IDGF/.test(c['it-F7-5'].attendu) && !/entre les stations/.test(c['it-F7-5'].attendu) && /éthanol/.test(c['it-F7-5'].attendu), 'F7.5 corrigé');
  assert(/transparent/.test(c['it-F9-8'].attendu) && !/teinté ou opaque/.test(c['it-F9-8'].attendu) && c['it-F9-8'].sources.some(s => s.startsWith('CCTP BIO')), 'F9.8 corrigé');
  // F2.7.3 : libellé et attendu validés inchangés ; délai du CCTP qui fait foi, 72 h recommandées par AQUAREF (DROM)
  const f = c['it-F2-7.3'];
  eq(f.libelle, 'Dépôt / expédition des échantillons le jour même');
  assert(/délai du CCTP du réseau fait foi/.test(f.aPreciser) && /fait foi/.test(f.parReseau.tous) && /72 h/.test(f.parReseau.tous) && /AQUAREF \(module DROM\)/.test(f.parReseau.tous), 'F2.7.3 : délai du CCTP, 72 h AQUAREF');
  for (const k of ['BIO', 'EL', 'Chimie', 'RCO', 'ESO']) assert(filled(f.parReseau[k]), `F2.7.3 : délai du CCTP ${k}`);
  assert(f.sources.some(s => s.startsWith('Guide AQUAREF 2017, module DROM')), 'F2.7.3 : source AQUAREF module DROM');
  // Turbidité : NTU, méthode et turbidimètre toujours à préciser au CCTP
  assert(/NTU/.test(c['it-F4-9'].attendu) && /turbidimètre/.test(c['it-F4-9'].aPreciser));
  // Glossaire : normes ajoutées
  for (const r of ['NF T 90-354', 'NF S 99-700']) assert(filled(data.references[r]), r);
});

test('attendus : réponses de l’OEG du 30/10/2026 — PEZSML (Surber en plus des substrats, pose et relève contrôlées), circulaire DCE 2007/22, hydro-écorégions', () => {
  const c = data.criteres;
  const CIRC_P4 = 'Circulaire DCE 2007/22 (invertébrés), § III.1 Appareils de prélèvements, p. 4';
  const CIRC_P9 = 'Circulaire DCE 2007/22 (invertébrés), § III.3.6 Traitement et fixation des échantillons sur le terrain, p. 9';
  // Circulaire retenue : Surber de 1/20 m² et de 0,5 mm de vide de maille (§ III.1, p. 4) ; éthanol à 70 % en concentration finale (§ III.3.6, p. 9)
  const f7 = c['it-F6-7'], f9 = c['it-F6-9'];
  assert(/filet Surber de 1\/20 de m² \(0,05 m²\) et de 0,5 mm de vide de maille/.test(f7.attendu) && /circulaire DCE 2007\/22 retenue par l’OEG/.test(f7.attendu), 'F6.7 : Surber de la circulaire');
  assert(f7.sources.includes(CIRC_P4) && !f7.sources.includes(CIRC_P9) && /vide de maille/.test(f7.NC) && /vide de maille/.test(f7.verification), 'F6.7 : source (p. 4), vérification et NC');
  assert(/éthanol à 70 % en concentration finale/.test(f9.attendu) && /circulaire DCE 2007\/22 retenue par l’OEG/.test(f9.attendu) && f9.sources.includes(CIRC_P9), 'F6.9 : éthanol à 70 % (p. 9)');
  assert(/70 % en concentration finale/.test(f9.C) && /inférieure à 70 %/.test(f9.NC) && /Autre produit que l’éthanol/.test(f9.NC), 'F6.9 : C et NC');
  // « À préciser » résolus (surface et maille du Surber, éthanol, protocole des stations BIO, lecture du PEZSML) ;
  // restent : volume de la drague, lot 2 du RCO (hydro-écorégions, calendrier de la pose et de la relève)
  assert(!f9.aPreciser, 'F6.9 : résolu');
  assert(/drague/.test(f7.aPreciser) && !/Surber|maille|circulaire/.test(f7.aPreciser), 'F6.7 : seul le volume de la drague reste à confirmer');
  assert(/lot 2 du RCO/.test(c['it-F6-14'].aPreciser) && !/Saut Alexis|Fourmi|Parare|hydro-écorégion 51/.test(c['it-F6-14'].aPreciser), 'F6.14 : seul le lot 2 du RCO reste à préciser');
  assert(/lot 2 du RCO/.test(c['it-F6-15'].aPreciser) && !/lecture retenue|à confirmer|drague|substrats font partie/.test(c['it-F6-15'].aPreciser), 'F6.15 : seul le calendrier du lot 2 du RCO reste à préciser');
  // Hydro-écorégions corrigées par l'OEG : quatre stations en HER 52, donc en PEZADA ; F6.5 y renvoie
  for (const n of ['Crique Grillon', 'Fourmi', 'Parare', 'Saut Alexis']) assert(c['it-F6-14'].attendu.includes(n), `F6.14 : ${n}`);
  assert(/hydro-écorégion 52, donc en PEZADA/.test(c['it-F6-14'].attendu) && /F6\.14/.test(c['it-F6-5'].parReseau.BIO), 'F6.14 : correction de l’OEG ; F6.5 y renvoie');
  // PEZSML : Surber EN PLUS des substrats artificiels ; troubleau et drague seulement en repli
  assert(/en plus des substrats artificiels, qui ne les remplacent pas/.test(c['it-F6-5'].attendu) && /sans prélèvement au Surber/.test(c['it-F6-5'].NC), 'F6.5 : Surber en plus des substrats');
  assert(/ne servent qu’en cas de difficulté au Surber/.test(f7.attendu) && /En cas de difficulté au Surber, le prélèvement de sédiment à la drague/.test(c['it-F6-6'].attendu), 'F6.6, F6.7 : drague et troubleau en repli');
  assert(/s’ajoutent aux prélèvements au Surber \(F6\.5\) et ne les remplacent pas/.test(c['it-F6-15'].attendu), 'F6.15 : substrats en plus du Surber');
  // Le contrôle porte sur la pose ET sur la relève (même tournée ou second passage)
  assert(/porte sur la pose et sur la relève/.test(c['it-F6-15'].verification) && /assiste à la pose/.test(c['it-F6-15'].verification), 'F6.15 : pose contrôlée');
  assert(/assiste à la relève/.test(c['it-F6-16'].verification) && /contrôlées toutes deux/.test(c['it-F6-16'].verification), 'F6.16 : relève contrôlée');
  for (const id of ['it-F6-15', 'it-F6-16']) assert(/autre passage/.test(c[id].NA) && /par exception/.test(c[id].NA), `${id} : N/A si l’opération est contrôlée lors d’un autre passage, ou par exception`);
  // Chronologie : la tournée de la relève renvoie à celle de la pose (déjà connue) ; à la pose, la relève est seulement prévue
  assert(/numéro de la tournée de la pose/.test(c['it-F6-15'].NA) && /date prévue de la relève/.test(c['it-F6-16'].NA) && !/numéro de la tournée de la relève/.test(c['it-F6-16'].NA), 'N/A de F6.15 et F6.16 : chronologie de la pose et de la relève');
  const intro = data.feuilles['6'].intro;
  assert(/la pose \(F6\.15\) et sur la relève \(F6\.16\)/.test(intro) && /assiste aux deux opérations/.test(intro) && /ne servent qu’en cas de difficulté au Surber/.test(intro), 'introduction de la feuille 6');
  const prep = data.preparation.bio.find(g => g.titre === 'Invertébrés – PEZADA / PEZSML').elements.join(' | ');
  assert(/en plus du Surber/.test(prep) && /drague en cas de difficulté au Surber/.test(prep) && !/PEZSML : drague/.test(prep), `liste de préparation : drague en repli (${prep})`);
});

/** Unité de turbidité écartée (seule NTU est admise), écrite en deux morceaux pour ne pas figurer en clair. */
const OTHER_UNIT = 'F' + 'NU';
test('attendus : turbidité exprimée en NTU uniquement', () => {
  const re = new RegExp(`\\b${OTHER_UNIT}\\b`, 'i');
  const other = writtenTexts().filter(([, v]) => re.test(v)).map(([k]) => k);
  deepEq(other, [], 'autre unité que NTU');
  assert(JSON.stringify(data).includes('NTU'), 'unité NTU citée pour la turbidité');
  assert(!new RegExp(OTHER_UNIT, 'i').test(JSON.stringify(data)), 'aucune autre unité de turbidité dans le fichier');
});

/* ---------- Sans doublon ni redondance (grille CT-2026 1.2) ---------- */
const foldT = t => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[’']/g, "'").replace(/\s+/g, ' ').trim();
const entryOf = code => { const it = items.find(i => i.code === code); return data.criteres[it.id]; };

test('attendus : aucun attendu recopié d’un critère à l’autre, aucune entrée identique, « à préciser » propres', () => {
  const dup = (key) => {
    const seen = new Map(), out = [];
    for (const it of items) {
      const k = key(data.criteres[it.id]);
      if (!k) continue;
      if (seen.has(k)) out.push(`${seen.get(k)} = ${it.code}`); else seen.set(k, it.code);
    }
    return out;
  };
  deepEq(dup(e => foldT(e.attendu)), [], 'attendus identiques (personnaliser par protocole ou par portée)');
  deepEq(dup(e => e.valeur ? '' : ['attendu', 'verification', 'C', 'P', 'NC'].map(k => foldT(e[k])).join('|')), [], 'entrées identiques');
  deepEq(dup(e => foldT(e.aPreciser)), [], 'questions « à préciser » identiques');
  // Gabarits voulus (formulation commune d'une même règle) : vérification et C / P / NC des informations de F3.1–F3.18,
  // des paramètres F4.4–F4.8 et des coordonnées ; la mention « Commun à la tournée » (exigée plus haut).
  eq(entryOf('F3.1').verification, entryOf('F3.18').verification, 'gabarit F3 (expliqué dans l’introduction de la feuille 3)');
});

test('attendus : renvois vers des critères existants (attendus, introductions et documents des feuilles)', () => {
  const codes = new Set(items.map(i => i.code));
  const bad = [];
  for (const [path, text] of writtenTexts()) for (const m of text.matchAll(/\bF\d+\.[0-9A-Z]+(?:\.\d+)?/g)) if (!codes.has(m[0])) bad.push(`${path} : ${m[0]}`);
  deepEq(bad, [], 'renvoi vers un critère inexistant');
  // Les renvois de la feuille 3 (« voir aussi 27–28 ») sont dans les attendus, plus dans l'aide de la grille
  for (const c of ['F3.7', 'F3.8']) assert(/F3\.27/.test(entryOf(c).verification) && /F3\.28/.test(entryOf(c).verification), `${c} : renvoi vers F3.27 et F3.28`);
});

test('attendus : un constat coté à un seul endroit (critères voisins recadrés, renvois croisés)', () => {
  const all = e => ['attendu', 'verification', 'C', 'P', 'NC', 'NA'].map(k => e[k] || '').join(' ');
  // R1, R4 : points de synthèse hors note
  for (const c of ['F2.2.8', 'F4.27']) assert(/synthèse/i.test(entryOf(c).attendu) && /hors note/.test(entryOf(c).attendu), `${c} : synthèse hors note`);
  // R2 : effectif (F2.2.2) / gestion du sous-effectif (F2.2.7)
  assert(/F2\.2\.7/.test(entryOf('F2.2.2').attendu) && /F2\.2\.2/.test(entryOf('F2.2.7').attendu), 'R2');
  // R3 : EPI de sécurité (F2.4.4) / gants d'hygiène (F5.2) / sécurité de l'opération (F5.22)
  assert(!/EPI adaptés au site/.test(entryOf('F5.2').attendu) && !/EPI portés/.test(entryOf('F5.22').attendu), 'R3 : EPI jugés en F2.4.4 seulement');
  assert(/F5\.2\b/.test(entryOf('F2.4.4').attendu) && /F5\.22/.test(entryOf('F2.4.4').attendu) && /F2\.4\.4/.test(entryOf('F5.2').attendu), 'R3 : renvois');
  // R4 : stabilisation (F4.3), complétude (F4.28), regard critique (F4.26) jamais recomptés par paramètre
  for (const c of ['F4.4', 'F4.5', 'F4.6', 'F4.7', 'F4.8', 'F4.9', 'F4.29']) {
    const e = entryOf(c);
    assert(!/stabilisation/i.test(e.NC) && !/non réalisée/i.test(e.NC), `${c} : NC sans stabilisation ni mesure manquante`);
    assert(/F4\.28/.test(e.NA || ''), `${c} : mesure manquante jugée en F4.28`);
  }
  assert(/F4\.4 à F4\.9/.test(entryOf('F4.28').attendu), 'R4 : F4.28 seul juge une mesure manquante');
  // R5 : flacons avec réactif jugés en F4.13 seulement
  assert(/rincé/.test(entryOf('F4.13').NC), 'F4.13 : flacon avec réactif rincé');
  for (const c of ['F4.17', 'F5.25']) assert(!/contient un réactif|avec réactif/.test(entryOf(c).NC) && !/rinçage ou non/.test(entryOf(c).attendu), `${c} : pas de recomptage du réactif`);
  assert(/F4\.13/.test(entryOf('F4.17').attendu) && /F4\.13/.test(entryOf('F5.25').attendu), 'R5 : renvois vers F4.13');
  // R6 : véhicule (F2.3.5) / flacons vides (F4.16, commun à la tournée)
  assert(!/carburant/.test(entryOf('F4.16').NC) && /F2\.3\.5/.test(entryOf('F4.16').attendu) && /F4\.16/.test(entryOf('F2.3.5').attendu), 'R6');
  for (const c of ['F4.14', 'F4.16']) assert(entryOf(c).tournee, `${c} : commun à la tournée`);
  // R7 : planning (F2.5.5) / départ de la tournée (F2.5.2) / rendez-vous d'un point d'eau (F3.31)
  assert(/F2\.5\.2/.test(entryOf('F2.5.5').attendu) && /F3\.31/.test(entryOf('F2.5.2').attendu) && /F2\.5\.2/.test(entryOf('F3.31').attendu), 'R7');
  // R8 : accompagnants du contrôleur (F2.1.2) / du préleveur (F3.29)
  assert(/F3\.29/.test(entryOf('F2.1.2').attendu) && /F2\.1\.2/.test(entryOf('F3.29').attendu), 'R8');
  // R9 : lien avec la fiche (F6.10) / étiquette (F6.12)
  assert(/F6\.12/.test(entryOf('F6.10').attendu) && /F6\.10/.test(entryOf('F6.12').attendu), 'R9');
  // R10 : glacières de la tournée (F5.11) ; stockage (F9.11) / acheminement (F9.13) ; conservation (F8.B5) / glacière (F8.B6)
  assert(/F5\.11/.test(entryOf('F9.11').attendu) && /F5\.11/.test(entryOf('F8.B6').attendu) && !/lumière/.test(all(entryOf('F9.13'))), 'R10');
  assert(!/chaud/.test(entryOf('F8.B5').NC), 'R10 : le froid est jugé en F8.B6');
  // R11 : contexte hydrologique jugé en F3.24 seulement
  assert(!/hydrolog/.test(entryOf('F3.23').attendu.split('F3.24')[0].replace('contexte du jour (hydrologie', '')) && !/hydrolog/.test(entryOf('F3.25').attendu), 'R11');
  // Information relevée deux fois : journée (F2) / station (F1)
  assert(/F1\.R5/.test(entryOf('F2.1.9').attendu) && /F1\.R6/.test(entryOf('F2.1.8').attendu), 'météo et niveau d’eau : journée / station');
  assert(/F2\.5\.2/.test(entryOf('F2.1.5').attendu) && /F2\.1\.5/.test(entryOf('F2.5.2').verification), 'heures : contrôle OEG / tournée du prestataire');
});

test('attendus : liste de préparation sans élément répété (liste commune et listes par type)', () => {
  const seen = new Map(), dup = [];
  for (const [k, groups] of Object.entries(data.preparation)) for (const g of groups) for (const e of g.elements) {
    const key = foldT(e);
    if (seen.has(key)) dup.push(`${seen.get(key)} = ${k} › ${g.titre} : ${e}`); else seen.set(key, `${k} › ${g.titre}`);
  }
  deepEq(dup, [], 'élément répété');
  const where = e => Object.entries(data.preparation).flatMap(([k, gs]) => gs.filter(g => g.elements.includes(e)).map(g => `${k} › ${g.titre}`));
  deepEq(where('Appareil de positionnement et appareil photo'), ['commun › Matériel et EPI']);
  assert(!data.preparation.eso.some(g => g.elements.some(e => /gants nitrile/i.test(e))), 'gants nitrile : liste commune seulement');
  assert(!data.preparation.ce.some(g => g.titre === 'Sécurité sur site'), 'gilets et signalisation : liste commune seulement');
});

/* ---------- Module js/app/attendus-pdf.js ---------- */
test('attenduFor : identifiant de base ou effectif de tournée', () => {
  eq(attenduFor('it-F4-12', data).id, 'it-F4-12');
  eq(attenduFor('it-F4-12@09271503', data).libelle, 'Flaconnage conforme');
  eq(attenduFor('it-F4-12@09271503', data).attendu, data.criteres['it-F4-12'].attendu);
  eq(attenduFor('it-F99-1', data), null, 'critère inconnu');
  eq(attenduFor('', data), null, 'identifiant vide');
  eq(attenduFor('it-F4-12', null), null, 'attendus non chargés');
});

test('visibilité par type de tournée (conditions de la grille, station fictive)', () => {
  const vis = typeVisibility(GRID_CT_2026);
  deepEq(vis.types.bio.sheets.map(s => s.no), [1, 2, 3, 4, 5, 6, 7, 8, 9], 'feuilles biologie');
  deepEq(vis.types.ce.sheets.map(s => s.no), [1, 2, 3, 4, 5], 'feuilles cours d’eau');
  deepEq(vis.types.eso.sheets.map(s => s.no), [1, 2, 3, 10, 4, 5], 'feuilles eaux souterraines');
  eq(vis.typesOf.size, items.length, 'chaque critère est visible pour au moins un type');
  assert(!vis.types.eso.items.has('it-F1-R6'), 'niveau d’eau masqué en eaux souterraines');
  assert(vis.types.ce.items.has('it-F1-R6'), 'niveau d’eau des cours d’eau');
  assert([...vis.types.eso.items].some(id => id.startsWith('it-F10-')) && ![...vis.types.ce.items].some(id => id.startsWith('it-F10-')), 'F10 réservée aux eaux souterraines');
});

test('attendusModel : feuilles, sections, critères et décomptes par type', () => {
  const all = attendusModel(data);
  eq(all.type, null);
  eq(all.sheets.reduce((n, s) => n + s.items.length, 0), items.length, 'tous types : tous les critères');
  eq(all.count, conformity.length, 'tous types : points cotés');
  deepEq(all.preparation.map(p => p.key), ['commun', 'bio', 'ce', 'eso']);
  const vis = typeVisibility(GRID_CT_2026);
  for (const t of TOUR_TYPES) {
    const m = attendusModel(data, { auditType: t });
    eq(m.type, t);
    deepEq(m.preparation.map(p => p.key), ['commun', t], `${t} : préparation`);
    const ids = m.sheets.flatMap(s => s.items.map(i => i.id));
    eq(ids.length, vis.types[t].items.size, `${t} : critères affichés`);
    assert(ids.every(id => data.criteres[id]), `${t} : chaque critère a son attendu`);
    assert(m.sheets.every(s => s.items.every(i => i.entry === data.criteres[i.id])), `${t} : entrées rattachées`);
  }
  const f4 = attendusModel(data, { auditType: 'eso' }).sheets.find(s => s.no === 4);
  eq(f4.title, GRID_CT_2026.sheets.find(s => s.no === 4).variants.eso.title, 'titre propre au type');
  assert(f4.items.find(i => i.id === 'it-F4-2').shared, 'F4.2 commun à la tournée');
  eq(attendusModel(data, { auditType: 'inconnu' }).type, null, 'type inconnu : tous les types');
});

/* ---------- PDF ---------- */
const latin1 = bytes => new TextDecoder('windows-1252').decode(bytes);
const hexOf = s => toWinAnsi(s).map(b => b.toString(16).padStart(2, '0')).join('');

test('PDF : fiche des attendus (eaux souterraines) et liste de préparation', async () => {
  const r = await buildAttendusPdf(data, { auditType: 'eso', compress: false });
  const t = latin1(r.bytes);
  assert(t.startsWith('%PDF'), 'en-tête %PDF');
  assert(t.trimEnd().endsWith('%%EOF'), 'fin %%EOF');
  assert(r.pages > 5, `pages : ${r.pages}`);
  eq(r.filename, 'Attendus_prestataires_eaux-souterraines.pdf');
  eq((t.match(/\/Type \/Page\b/g) || []).length, r.pages, 'objets page');
  for (const s of ['Attendus des prestataires', 'Flaconnage conforme', 'Eaux souterraines', `Page 1 / ${r.pages}`, `Page ${r.pages} / ${r.pages}`]) assert(t.includes(hexOf(s)), `texte : ${s}`);
  assert(!t.includes(hexOf('Nombre de prélèvements Surber')), 'pas de critère de biologie dans la fiche eaux souterraines');
  assert(!t.includes(hexOf(OTHER_UNIT)), 'turbidité en NTU uniquement');

  assert(t.includes(hexOf('Point majeur (×2)')) && t.includes(hexOf('Note sur 20')), 'PDF : points majeurs et note sur 20');
  const p = await buildAttendusPdf(data, { auditType: 'bio', preparationOnly: true });
  assert(latin1(p.bytes.subarray(0, 5)) === '%PDF-', 'liste de préparation : %PDF');
  assert(p.pages >= 1 && p.pages < r.pages, `liste de préparation : ${p.pages} page(s)`);
  eq(p.filename, 'Preparation_tournee_biologie.pdf');
  eq(attendusFilename({}), 'Attendus_prestataires_tous.pdf');
  eq(attendusFilename({ auditType: 'ce', preparationOnly: true }), 'Preparation_tournee_cours-eau.pdf');
});

/* ---------- Écran js/views/attendus.js ---------- */
test('écran : rendu par type et par feuille, recherche, carte d’un critère', async () => {
  const mod = await import('../../js/views/attendus.js');
  const view = mod.default;
  eq(view.nav, 'attendus');
  const box = document.createElement('div');
  box.style.display = 'none';
  document.body.appendChild(box);
  try {
    const vis = typeVisibility(GRID_CT_2026);
    box.innerHTML = String(await view.render({}, { type: 'eso' }));
    const shown = [...box.querySelectorAll('[data-id]')].map(el => el.dataset.id);
    eq(shown.length, vis.types.eso.items.size, 'eaux souterraines : critères affichés');
    eq(box.querySelectorAll('.att-crit').length, [...vis.types.eso.items].filter(id => !data.criteres[id].valeur).length, 'points cotés');
    assert(box.querySelector('#att-F10') && !box.querySelector('#att-F6'), 'F10 affichée, F6 absente');
    assert(box.querySelector('[data-act=att-pdf][data-type=eso]') && box.querySelector('[data-act=att-prep-pdf]'), 'boutons PDF');
    assert(box.querySelector('#att-it-F4-2 .shared-badge'), 'badge « Commun à la tournée »');
    assert(box.querySelector('[data-id="it-F4-27"] .att-noscore') && !box.querySelector('[data-id="it-F4-26"] .att-noscore'), 'badge « Point de synthèse, hors note »');
    assert(box.querySelector('[data-id="it-F4-12"] .major-badge') && box.querySelector('[data-id="it-F10-5"] .major-badge') && !box.querySelector('[data-id="it-F4-26"] .major-badge'), 'badge « Point majeur (×2) »');
    eq(box.querySelectorAll('.att-crit .major-badge').length, [...vis.types.eso.items].filter(id => G_ITEMS.get(id)?.major).length, 'un badge par point majeur affiché');
    assert(box.querySelector('#attNotation') && /note sur 20/.test(box.querySelector('#attNotation').textContent), 'règle de la note sur 20');
    assert(box.querySelector('#att-it-F6-5') === null, 'critère de biologie absent');

    let r = mod.applyFilter(box, 'glacière');
    assert(r.crit > 0, 'recherche « glacière » : résultats');
    const visible = [...box.querySelectorAll('.att-crit:not(.hide)')];
    assert(visible.every(el => el.dataset.q.includes('glaciere')), 'résultats contenant le mot (sans accent)');
    assert(box.querySelector('#attEmpty').classList.contains('hide'), 'pas de message « aucun résultat »');
    r = mod.applyFilter(box, 'zzzz introuvable');
    eq(r.crit + r.values, 0, 'aucun résultat');
    assert(!box.querySelector('#attEmpty').classList.contains('hide'), 'message « aucun résultat »');
    r = mod.applyFilter(box, 'F4.12');
    eq(r.crit, 1, 'recherche par code de critère');
    r = mod.applyFilter(box, '');
    eq(r.crit, box.querySelectorAll('.att-crit').length, 'recherche effacée');

    box.innerHTML = String(await view.render({}, { type: 'bio', feuille: '6' }));
    deepEq([...box.querySelectorAll('.att-sheet')].map(s => s.dataset.sheet), ['6'], 'filtre par feuille');
    box.innerHTML = String(await view.render({}, { type: 'bio', feuille: '10' }));
    eq(box.querySelectorAll('.att-sheet').length, 9, 'feuille non affichée pour le type : filtre ignoré');
    box.innerHTML = String(await view.render({}, {}));
    eq(box.querySelectorAll('[data-id]').length, items.length, 'tous types : 217 critères');
    // Valeurs par réseau (badge et valeur du CCTP) et sources repliées ; F6.14 : sources et « à préciser »
    box.innerHTML = String(await view.render({}, { type: 'bio', feuille: '2' }));
    const f273 = box.querySelector('#att-it-F2-7\\.3') || box.querySelector('[data-id="it-F2-7.3"]');
    assert(f273.querySelector('.att-c-net') && f273.querySelectorAll('.att-c-net dl > div').length === 6 && /72 h/.test(f273.querySelector('.att-c-net').textContent), 'F2.7.3 : délais par réseau');
    assert(f273.querySelector('.att-c-net .net-badge') && f273.querySelector('details.att-c-src li'), 'badges des réseaux, sources');
    box.innerHTML = String(await view.render({}, { type: 'bio', feuille: '6' }));
    const v14 = box.querySelector('[data-id="it-F6-14"]');
    assert(v14.classList.contains('att-val') && v14.querySelector('.att-c-prec') && v14.querySelector('details.att-c-src'), 'F6.14 : information relevée, sources et « à préciser »');
    assert(box.querySelector('[data-id="it-F6-15"] .major-badge') && box.querySelector('[data-id="it-F6-15"] .att-cond'), 'F6.15 : majeur, affiché selon une réponse');
    box.innerHTML = String(await view.render({}, { type: 'ce', feuille: '5' }));
    assert(/Selon le réseau de la station/.test(box.querySelector('[data-id="it-F5-32"]').textContent) && !/Selon le réseau de la station/.test(box.querySelector('[data-id="it-F5-31"]').textContent), 'F5.32 : selon le réseau');
    assert(mod.matches(mod.searchText({ code: 'F5.19', label: 'Technique', entry: data.criteres['it-F5-19'] }), 'niskin'), 'recherche dans les valeurs par réseau');

    eq(mod.attenduFor('it-F5-13@09271503').id, 'it-F5-13', 'attenduFor de l’écran (id effectif)');
    const card = String(mod.attenduCard('it-F4-12@09271503'));
    assert(card.includes('att-crit') && card.includes('Flaconnage conforme') && card.includes('th-peach'), 'carte aux couleurs de la feuille 4');
    assert(String(mod.attenduCard('it-F1-R1')).includes('att-val'), 'carte d’une information relevée');
    eq(String(mod.attenduCard('it-F99-9')), '', 'critère inconnu');
    assert(mod.matches(mod.searchText({ code: 'F5.13', label: 'Température', entry: { attendu: 'Échantillons conservés' } }), 'echantillons temperature'), 'recherche sans accents');
    // Fenêtre « Aide et attendu » : aide de la grille découpée (points inclus, origine à part)
    deepEq(mod.helpParts(GRID_CT_2026.sections.flatMap(x => x.items).find(i => i.id === 'it-F4-17').help),
      { inclut: true, text: 'rinçage des flacons sans réactif (trois fois) et des bouchons.', origins: ['fiches cours d’eau et eaux souterraines'] });
    deepEq(mod.helpParts('Volume = π × r². Sans objet ⇒ N/A.'), { inclut: false, text: 'Volume = π × r². Sans objet ⇒ N/A.', origins: [] });
    deepEq(mod.helpParts(''), { inclut: false, text: '', origins: [] });
  } finally {
    box.remove();
  }
});
