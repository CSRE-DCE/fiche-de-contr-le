"""Classeur Excel (.xlsx) écrit avec la bibliothèque standard (zipfile + XML), ouvrable dans Excel et LibreOffice.

Même principe que js/formats/xlsx.js : une archive ZIP de fichiers XML (SpreadsheetML). Chaque feuille : ligne
d'en-tête en gras (fond bleu OEG), figée, filtre automatique, largeurs de colonnes ajustées ; nombres écrits comme
nombres (format « 0,0 » possible), dates comme vraies dates Excel (format JJ/MM/AAAA), le reste en texte.
"""
import datetime
import os
import re
import zipfile
from xml.sax.saxutils import escape

_ILLEGAL = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f￾￿\ud800-\udfff]')
_EPOCH = datetime.date(1899, 12, 30)
MAX_CELL = 32767


def col_name(i):
    s = ''
    i += 1
    while i > 0:
        m = (i - 1) % 26
        s = chr(65 + m) + s
        i = (i - 1) // 26
    return s


def _text(v):
    return escape(_ILLEGAL.sub('', str(v))[:MAX_CELL], {'"': '&quot;'})


def _sheet_name(n, i, used):
    base = re.sub(r'[\\/?*\[\]:]', ' ', str(n or 'Feuille%d' % (i + 1))).strip()[:31] or 'Feuille%d' % (i + 1)
    name, k = base, 2
    while name.lower() in used:
        suffix = ' (%d)' % k
        name = base[:31 - len(suffix)] + suffix
        k += 1
    used.add(name.lower())
    return name


class Feuille:
    """Feuille : nom, lignes (la première = en-têtes), largeurs facultatives, colonnes au format « 0,0 »."""

    def __init__(self, nom, lignes, largeurs=None, decimales=()):
        self.nom, self.lignes, self.largeurs, self.decimales = nom, lignes, largeurs, set(decimales)


def _width(v):
    if isinstance(v, datetime.date):
        return 11
    return min(60, max((len(x) for x in str(v).split('\n')), default=0) + 2)


def _sheet_xml(f):
    rows = f.lignes or [[]]
    ncols = max(1, max(len(r) for r in rows))
    widths = f.largeurs or [max(8, min(60, max((_width(r[c]) for r in rows[:300] if c < len(r) and r[c] not in (None, '')), default=8))) for c in range(ncols)]
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
           'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
           '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
           '<sheetFormatPr defaultRowHeight="15"/><cols>']
    out += ['<col min="%d" max="%d" width="%s" customWidth="1"/>' % (i + 1, i + 1, w) for i, w in enumerate(widths)]
    out.append('</cols><sheetData>')
    for ri, r in enumerate(rows):
        out.append('<row r="%d">' % (ri + 1))
        for ci, v in enumerate(r):
            if v is None or v == '':
                continue
            ref = '%s%d' % (col_name(ci), ri + 1)
            if ri == 0:
                out.append('<c r="%s" t="inlineStr" s="1"><is><t xml:space="preserve">%s</t></is></c>' % (ref, _text(v)))
            elif isinstance(v, bool):
                out.append('<c r="%s" t="b"><v>%d</v></c>' % (ref, 1 if v else 0))
            elif isinstance(v, (int, float)):
                if v != v or v in (float('inf'), float('-inf')):
                    continue
                style = ' s="4"' if ci in f.decimales else ''
                out.append('<c r="%s"%s><v>%s</v></c>' % (ref, style, repr(v) if isinstance(v, float) else str(v)))
            elif isinstance(v, (datetime.datetime, datetime.date)):
                d = v.date() if isinstance(v, datetime.datetime) else v
                out.append('<c r="%s" s="3"><v>%d</v></c>' % (ref, (d - _EPOCH).days))
            else:
                out.append('<c r="%s" t="inlineStr" s="2"><is><t xml:space="preserve">%s</t></is></c>' % (ref, _text(v)))
        out.append('</row>')
    out.append('</sheetData>')
    if len(rows) > 1:
        out.append('<autoFilter ref="A1:%s%d"/>' % (col_name(ncols - 1), len(rows)))
    out.append('<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/>'
               '<pageSetup orientation="landscape" paperSize="9"/></worksheet>')
    return ''.join(out)


STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
          '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          '<numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="0.0"/></numFmts>'
          '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
          '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FF003D7A"/><bgColor indexed="64"/></patternFill></fill></fills>'
          '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
          '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
          '<cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
          '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment wrapText="1" vertical="center"/></xf>'
          '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top"/></xf>'
          '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
          '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
          '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def ecrire_xlsx(chemin, feuilles, titre='', auteur=''):
    """Écrit le classeur `chemin` (feuilles : [Feuille])."""
    used = set()
    noms = [_sheet_name(f.nom, i, used) for i, f in enumerate(feuilles)]
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    parts = {
        '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        + ''.join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1) for i in range(len(feuilles)))
        + '</Types>',
        '_rels/.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
        '</Relationships>',
        'docProps/core.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        '<dc:title>%s</dc:title><dc:creator>%s</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created></cp:coreProperties>' % (_text(titre), _text(auteur), now),
        'docProps/app.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>OEG outils du bureau</Application></Properties>',
        'xl/workbook.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<bookViews><workbookView/></bookViews><sheets>'
        + ''.join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (_text(n), i + 1, i + 1) for i, n in enumerate(noms))
        + '</sheets><definedNames>'
        + ''.join('<definedName name="_xlnm._FilterDatabase" localSheetId="%d" hidden="1">\'%s\'!$A$1:$%s$%d</definedName>'
                  % (i, _text(n).replace("'", "''"), col_name(max(1, max(len(r) for r in (f.lignes or [[]]))) - 1), max(1, len(f.lignes or [])))
                  for i, (n, f) in enumerate(zip(noms, feuilles)) if len(f.lignes or []) > 1)
        + '</definedNames></workbook>',
        'xl/_rels/workbook.xml.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + ''.join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1) for i in range(len(feuilles)))
        + '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' % (len(feuilles) + 1),
        'xl/styles.xml': STYLES,
    }
    for i, f in enumerate(feuilles):
        parts['xl/worksheets/sheet%d.xml' % (i + 1)] = _sheet_xml(f)
    if '<definedNames></definedNames>' in parts['xl/workbook.xml']:
        parts['xl/workbook.xml'] = parts['xl/workbook.xml'].replace('<definedNames></definedNames>', '')
    tmp = chemin + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
        for name in ['[Content_Types].xml', '_rels/.rels', 'docProps/core.xml', 'docProps/app.xml', 'xl/workbook.xml', 'xl/_rels/workbook.xml.rels', 'xl/styles.xml'] \
                + ['xl/worksheets/sheet%d.xml' % (i + 1) for i in range(len(feuilles))]:
            z.writestr(name, parts[name].encode('utf-8'))
    os.replace(tmp, chemin)
    return chemin
