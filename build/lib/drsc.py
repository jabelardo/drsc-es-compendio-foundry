"""Index of DRSC-ES.html: its named entries ("Nombre [English Name]") and their anchors.

Two shapes carry a name:
- a heading (h4-h6) "Nombre [English]", whose body runs until the next heading of the same or a
  higher level: cyphers, artifacts, creatures, NPCs, descriptors, foci...
- a list item whose first bold text is "Nombre [English] (coste):", the body being the rest of the
  item: abilities, cantrips, mutations.

Each entry is classified (capacidad, truco, mutacion, cypher, artefacto, ficha, seccion) so that a
compendium document can be matched with the entry of the right kind when an English name repeats.
"""
import re
import unicodedata

from .arbol import Node, parse

NIVEL = {'h1': 1, 'h2': 2, 'h3': 3, 'h4': 4, 'h5': 5, 'h6': 6}
NOMBRE = re.compile(r'^\s*(.*?)\s*\[([^\]]*[A-Za-z][^\]]*)\]\s*(.*?)\s*$', re.S)


def fold(s):
    """Comparison key for names: no accents, case or punctuation."""
    s = ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')
    s = s.replace('’', "'").lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def limpio(s):
    return re.sub(r'\s+', ' ', s).strip()


def texto_encabezado(h):
    """A heading's visible title, without the level badge and the permalink."""
    def t(n):
        out = []
        for c in n.children:
            if isinstance(c, str):
                out.append(c)
            elif not ({'float-end', 'drsc-es-header-anchor'} & c.cls()) and c.tag not in ('button', 'svg'):
                out.append(t(c))
        return ''.join(out)
    return limpio(t(h))


def anclas(n):
    """Ids on a node and on its descendant spans/anchors (DRSC-ES often adds alias spans)."""
    ids = [n.attrs['id']] if n.attrs.get('id') else []
    for d in n.walk():
        if d.attrs.get('id') and d.tag in ('span', 'a'):
            ids.append(d.attrs['id'])
    return ids


def contiene_encabezado(n, nivel):
    if n.tag in NIVEL and NIVEL[n.tag] <= nivel:
        return True
    return any(d.tag in NIVEL and NIVEL[d.tag] <= nivel for d in n.walk())


class Entrada:
    """A named entry. `cuerpo` is a list of nodes and strings that make up its text (without the name)."""

    def __init__(self, tipo, es, en, extra, ancla, ids, cuerpo, capitulo, contenedor, nodo):
        self.tipo, self.es, self.en, self.extra = tipo, es, en, extra
        self.ancla, self.ids, self.cuerpo = ancla, ids, cuerpo
        self.capitulo, self.contenedor, self.nodo = capitulo, contenedor, nodo

    def __repr__(self):
        return f'<{self.tipo} {self.es} [{self.en}] #{self.ancla} in {self.capitulo}>'


def etiquetas(cuerpo, n=10):
    """Bold labels at the start of the first paragraphs of a body ("Nivel:", "Efecto:"...)."""
    out = set()
    for b in [c for c in cuerpo if isinstance(c, Node)][:n]:
        if b.tag == 'p':
            s = b.nodes()
            if s and s[0].tag == 'strong':
                out.add(limpio(s[0].text()))
    return out


class Drsc:
    def __init__(self, texto):
        self.raiz = parse(texto)
        self.entradas = []              # every named entry, in document order
        self.por_id = {}                # anchor id -> the element that carries it
        self.capitulo_de = {}           # anchor id -> chapter id
        self._indexar()
        self.por_en = {}
        for e in self.entradas:
            self.por_en.setdefault(fold(e.en), []).append(e)
        self.entrada_de_id = {}
        for e in self.entradas:
            for i in e.ids:
                self.entrada_de_id.setdefault(i, e)

    def _indexar(self):
        capitulo = ''
        for n in self.raiz.walk():
            hid = n.attrs.get('id')
            if n.tag in NIVEL and NIVEL[n.tag] <= 3 and hid:
                capitulo = hid
            if hid:
                self.por_id.setdefault(hid, n)
                self.capitulo_de.setdefault(hid, capitulo)
            if n.tag in NIVEL and NIVEL[n.tag] >= 4:
                self._encabezado(n, capitulo)
            elif n.tag == 'li':
                self._item(n, capitulo)

    def _contenedor(self, n):
        p = n.parent
        while p is not None and p.tag != 'root':
            if p.attrs.get('id', '').endswith('-list') or p.attrs.get('id') in ('trucos-list', 'mutaciones-list'):
                return p.attrs['id']
            p = p.parent
        return ''

    def _encabezado(self, h, capitulo):
        m = NOMBRE.match(texto_encabezado(h))
        if not m or not m.group(1):
            return
        nivel = NIVEL[h.tag]
        hermanos = h.parent.children
        cuerpo = []
        for c in hermanos[hermanos.index(h) + 1:]:
            if isinstance(c, Node) and contiene_encabezado(c, nivel):
                break
            cuerpo.append(c)
        et = etiquetas(cuerpo)
        insignia = any('float-end' in d.cls() for d in h.walk())
        if 'Agotamiento:' in et:
            tipo = 'artefacto'
        elif 'Efecto:' in et and 'Nivel:' in et:
            tipo = 'cypher'
        elif insignia or 'Motivación:' in et or 'Salud:' in et:
            tipo = 'ficha'
        else:
            tipo = 'seccion'
        ids = anclas(h)
        self.entradas.append(Entrada(tipo, m.group(1), m.group(2), m.group(3), ids[0] if ids else '', ids,
                                     cuerpo, capitulo, self._contenedor(h), h))

    def _item(self, li, capitulo):
        p = next((c for c in li.nodes() if c.tag == 'p'), None)
        base = p if p is not None else li
        hijos = base.children
        k = 0
        while k < len(hijos) and (isinstance(hijos[k], str) and not hijos[k].strip()
                                  or isinstance(hijos[k], Node) and hijos[k].tag == 'span' and not hijos[k].text().strip()):
            k += 1
        if k >= len(hijos) or not isinstance(hijos[k], Node) or hijos[k].tag != 'strong':
            return
        fuerte = limpio(hijos[k].text())
        if not fuerte.endswith(':'):
            return
        m = NOMBRE.match(fuerte[:-1])
        if not m or not m.group(1):
            return
        cont = self._contenedor(li)
        tipo = {'trucos-list': 'truco', 'mutaciones-list': 'mutacion'}.get(cont, 'capacidad')
        if m.group(2).strip().endswith('Cantrip'):
            tipo = 'truco'              # the cantrip list is split in several lists; only the first has an id
        resto_p = hijos[k + 1:]
        # the body: the rest of the first paragraph, as a paragraph, then the item's other blocks
        primero = Node('p')
        primero.children = list(resto_p)
        cuerpo = [primero] + (li.children[li.children.index(p) + 1:] if p is not None else [])
        ids = anclas(base) + ([li.attrs['id']] if li.attrs.get('id') else [])
        self.entradas.append(Entrada(tipo, m.group(1), m.group(2), m.group(3), ids[0] if ids else '', ids,
                                     cuerpo, capitulo, cont, li))

    def buscar(self, en, tipos, preferir=None):
        """The entry for an English name among the given kinds; `preferir(e)` breaks ties."""
        cands = [e for e in self.por_en.get(fold(en), []) if e.tipo in tipos]
        if not cands:
            return None
        if len(cands) > 1 and preferir:
            cands.sort(key=lambda e: -preferir(e))
        return cands[0]
