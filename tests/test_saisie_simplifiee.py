"""Saisie simplifiée sur le terrain (tournées CT-2026, par l'interface).

  S1  « Coter C les points restants » d'une section : fenêtre listant les points sans cote, tous cochés ; un point
      décoché reste vide, les autres passent à C (attribués à l'agent, inscrits au journal) ; jamais un point majeur
      ni un point déjà coté ; réglage Administration › Saisie sur le terrain : bouton retiré et cotation refusée.
  S2  « À renseigner » (pied d’écran, nombre de points restants) : premier point sans réponse de la feuille, puis le suivant à chaque appui,
      d'une feuille à l'autre ; tout renseigné ⇒ « Tout est renseigné » vers les signatures.
  S3  Clôture en un parcours : « Terminer et signer » sur une tournée en cours (heure de fin enregistrée à la
      signature), puis signature du représentant ⇒ « Valider et verrouiller » proposé aussitôt.
"""
import re

import pytest

from helpers import create_tour, goto_hash, js, setup_standalone, answer_required

pytestmark = pytest.mark.lent

SAKOURA = 'site-09281718'


def attr(value):
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def sign_on_pad(page):
    """Signature tracée à la souris dans le pavé, puis « Valider la signature »."""
    pad = page.locator('#__sig')
    pad.wait_for()
    page.wait_for_timeout(100)
    box = pad.bounding_box()
    x, y, w, h = box['x'], box['y'], box['width'], box['height']
    page.mouse.move(x + 0.1 * w, y + 0.7 * h)
    page.mouse.down()
    for i in range(1, 16):
        page.mouse.move(x + (0.1 + 0.05 * i) * w, y + (0.7 - 0.4 * (i % 2)) * h)
    page.mouse.up()
    page.click('.modal [data-act=ok]')


def sheet_items(page, audit_id, instance_key):
    """Points d'une instance de feuille : [{id, no, kind, major, status}]."""
    return js(page, """const { isMajorItem } = await import('./js/domain/grading.js');
        const a = store.get('audit', arg.id); const st = A.auditState(a);
        const sh = st.sheets.find(s => s.instanceKey === arg.key);
        return sh.items.map(i => ({ id: i.id, no: i.no, kind: i.kind, major: i.kind === 'conformity' && isMajorItem(i, st.scoring), status: a.responses?.[i.id]?.status || null }));""",
              {'id': audit_id, 'key': instance_key})


def test_coter_c_les_points_restants(page, app_url):
    setup_standalone(page, app_url)
    tour = create_tour(page, 'ce', [SAKOURA], 'prov-TL1')
    aid, key = tour['id'], tour['stations'][0]
    inst = f'4@{key}'
    items = sheet_items(page, aid, inst)
    majors = [i['id'] for i in items if i['major']]
    assert majors, 'la feuille F4 compte des points majeurs'
    # Un point déjà coté P ne doit jamais changer
    conf = [i for i in items if i['kind'] == 'conformity' and not i['major']]
    already = conf[0]['id']
    js(page, "await A.setResponse(store.get('audit', arg.id), arg.item, { status: 'P', comment: 'Constat' });", {'id': aid, 'item': already})

    goto_hash(page, f'#/audit/{aid}/feuille-{inst}')
    buttons = page.locator('.as-bulk-btn')
    assert buttons.count() >= 1
    offered = [x for b in buttons.all() for x in b.get_attribute('data-items').split(',')]
    assert not set(offered) & set(majors), 'jamais de point majeur en groupe'
    assert already not in offered, 'un point déjà coté n’est pas proposé'
    first = buttons.first
    ids = first.get_attribute('data-items').split(',')
    assert len(ids) >= 2 and re.search(rf'Coter C les {len(ids)} points restants', first.inner_text())
    first.click()
    page.wait_for_selector('.modal .as-bulk-list')
    boxes = page.locator('.modal [data-bulk-item]')
    assert boxes.count() == len(ids) and all(b.is_checked() for b in boxes.all())
    skipped = ids[0]
    page.locator(f'.modal [data-bulk-item][value={attr(skipped)}]').uncheck()
    page.click('#bulkOk')
    page.wait_for_selector('.toast:has-text("coté")')
    res = js(page, """const a = store.get('audit', arg.id);
        await new Promise(r => setTimeout(r, 300)); const journal = store.all('trail').filter(j => /Cotation groupée/.test(j.reason || ''));
        return { r: Object.fromEntries(arg.ids.map(id => [id, a.responses?.[id] || null])), already: a.responses[arg.already], me: session.user.id, journal: journal.length };""",
             {'id': aid, 'ids': ids, 'already': already})
    assert res['r'][skipped] is None or not res['r'][skipped].get('status'), 'point décoché : toujours vide'
    for i in ids[1:]:
        assert res['r'][i]['status'] == 'C' and res['r'][i]['by'] == res['me'], (i, res['r'][i])
    assert res['already']['status'] == 'P' and res['already']['comment'] == 'Constat'
    assert res['journal'] >= 1, 'cotation groupée inscrite au journal'

    # Réglage désactivé : bouton retiré, cotation refusée
    js(page, "const s = await import('./js/app/settings.js'); await s.saveOrgSettings({ bulkConform: false }, 'test');")
    goto_hash(page, f'#/audit/{aid}/feuille-{inst}')
    assert page.locator('.as-bulk-btn').count() == 0
    err = js(page, "try { await A.bulkConform(store.get('audit', arg.id), [arg.item]); return null; } catch (e) { return e.message; }", {'id': aid, 'item': skipped})
    assert err and 'désactivée' in err, err
    goto_hash(page, '#/administration')
    assert not page.locator('#bulkConform').is_checked()
    page.locator('#bulkConform').check()
    page.wait_for_function("() => window.AuditApp.store.get('setting', 'org')?.bulkConform === true")


def test_point_suivant_a_renseigner(page, app_url):
    setup_standalone(page, app_url)
    tour = create_tour(page, 'ce', [SAKOURA], 'prov-TL1')
    aid = tour['id']
    goto_hash(page, f'#/audit/{aid}/feuille-2')
    todo = page.locator('#nextTodo')
    assert re.search(r'À renseigner\s+\d+ restants · ', todo.inner_text()), todo.inner_text()
    f2 = [i for i in sheet_items(page, aid, '2') if i['kind'] == 'conformity' and not i['status']]
    href = todo.get_attribute('href')
    assert href.endswith('/feuille-2?item=' + f2[0]['id'].replace('@', '%40')) or href.endswith('/feuille-2?item=' + f2[0]['id']), href
    todo.click()
    page.wait_for_function("(id) => decodeURIComponent(location.hash).endsWith('?item=' + id)", arg=f2[0]['id'])
    page.wait_for_selector(f'[id={attr("row-" + f2[0]["id"])}]')
    # Appui suivant : le point d'après (le précédent n'est pas renseigné, on avance quand même)
    nxt = page.locator('#nextTodo').get_attribute('href')
    assert ('item=' + f2[1]['id']) in nxt.replace('%40', '@'), nxt
    # Réponse au point ciblé : il sort du décompte
    before = int(re.search(r'(\d+) restant', page.inner_text('#nextTodo')).group(1))
    page.click(f'[id={attr("row-" + f2[0]["id"])}] [data-act=resp][data-value="C"]')
    page.wait_for_function("(n) => { const m = /(\\d+) restant/.exec(document.querySelector('#nextTodo')?.textContent || ''); return m && Number(m[1]) === n - 1; }", arg=before)

    # Tout renseigné : « Tout est renseigné » vers les signatures
    answer_required(page, aid)
    js(page, """const a = store.get('audit', arg); const st = A.auditState(a);
        const { allowedResponses } = await import('./js/domain/grids.js');
        await A.updateAudit(a, x => { for (const sh of st.sheets) for (const i of sh.items) if (i.kind === 'conformity' && !x.responses[i.id]?.status) x.responses[i.id] = { ...(x.responses[i.id] || {}), status: allowedResponses(i).includes('C') ? 'C' : allowedResponses(i)[0], at: new Date().toISOString(), by: session.user.id, byName: session.user.name }; }, { reason: 'tests' });""", aid)
    goto_hash(page, f'#/audit/{aid}/feuille-2')
    done = page.locator('.as-next-todo')
    assert 'Tout est renseigné' in done.inner_text() and done.get_attribute('href').endswith('/signatures')


def test_cloture_en_un_parcours(page, app_url):
    setup_standalone(page, app_url, name='Alice Dupont', username='adupont')
    tour = create_tour(page, 'ce', [SAKOURA], 'prov-TL1')
    aid = tour['id']
    answer_required(page, aid)
    goto_hash(page, f'#/audit/{aid}/signatures')
    sign = page.locator('[data-act=sign-auditor]')
    assert 'Terminer et signer en tant que contrôleur (Alice Dupont)' in sign.inner_text()
    assert page.locator('[data-act=finish]').count() == 1, '« Terminer » seul reste possible'
    sign.click()
    sign_on_pad(page)
    page.wait_for_function("(id) => !!window.AuditApp.store.get('audit', id)?.signatures?.auditor", arg=aid)
    a = js(page, "const a = store.get('audit', arg); return { status: a.status, ended: a.endedAt, at: a.signatures.auditor.at };", aid)
    assert a['status'] == 'termine' and a['ended'] and a['ended'] <= a['at'], a
    # Représentant : signature puis verrouillage proposé aussitôt
    page.wait_for_selector('#repName')
    page.fill('#repName', 'Jean Préleveur')
    page.click('[data-act=sign-provider]')
    sign_on_pad(page)
    page.wait_for_selector('.modal:has-text("Valider et verrouiller l’audit")')
    page.click('.modal [data-act=yes]')
    page.wait_for_function("(id) => !!window.AuditApp.store.get('audit', id)?.lock?.lockedAt", arg=aid)
    s = js(page, "const a = store.get('audit', arg); const v = await A.verifyAuditSeal(a); return { status: a.status, ok: v.ok };", aid)
    assert s == {'status': 'signe', 'ok': True}, s
