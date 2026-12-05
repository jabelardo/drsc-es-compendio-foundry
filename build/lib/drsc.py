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
            elif n.tag == 'p' and (n.parent is None or n.parent.tag != 'li'):
                self._item(n, capitulo, parrafo=True)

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

    def _item(self, n, capitulo, parrafo=False):
        """List items (every paragraph of the item that starts with a bold name) and bold-name paragraphs."""
        if parrafo:
            self._parrafo(n, n, [], capitulo, 'parrafo')
            return
        ps = [c for c in n.nodes() if c.tag == 'p']
        base = ps or [n]
        marcados = [p for p in base if self._nombre_en(p)]
        for p in marcados:
            if p is n:
                resto = []
            else:
                hijos = n.children
                k = hijos.index(p) + 1
                resto = []
                for c in hijos[k:]:
                    if isinstance(c, Node) and c in marcados:
                        break
                    resto.append(c)
            self._parrafo(p, n, resto, capitulo, None)

    def _nombre_en(self, p):
        """(index of the bold element, its name match, text after it) if `p` starts with "Nombre [English]:"."""
        hijos = p.children
        k = 0
        while k < len(hijos) and (isinstance(hijos[k], str) and not hijos[k].strip()
                                  or isinstance(hijos[k], Node) and hijos[k].tag == 'span' and not hijos[k].text().strip()):
            k += 1
        if k >= len(hijos) or not isinstance(hijos[k], Node) or hijos[k].tag != 'strong':
            return None
        fuerte = limpio(hijos[k].text())
        despues = hijos[k + 1] if k + 1 < len(hijos) else ''
        if fuerte.endswith(':'):
            fuerte = fuerte[:-1]
        elif not (isinstance(despues, str) and despues.lstrip().startswith(':')):
            return None
        m = NOMBRE.match(fuerte)
        return (k, m) if m and m.group(1) else None

    def _parrafo(self, p, item, resto, capitulo, tipo):
        r = self._nombre_en(p)
        if not r:
            return
        k, m = r
        cont = self._contenedor(item)
        if tipo is None:
            tipo = {'trucos-list': 'truco', 'mutaciones-list': 'mutacion'}.get(cont, 'capacidad')
            if m.group(2).strip().endswith('Cantrip'):
                tipo = 'truco'          # the cantrip list is split in several lists; only the first has an id
        primero = Node('p')
        sigue = list(p.children[k + 1:])
        if sigue and isinstance(sigue[0], str):
            sigue[0] = re.sub(r'^\s*:', '', sigue[0])
        primero.children = sigue
        ids = anclas(p) + ([item.attrs['id']] if item is not p and item.attrs.get('id') else [])
        self.entradas.append(Entrada(tipo, m.group(1), m.group(2), m.group(3), ids[0] if ids else '', ids,
                                     [primero] + list(resto), capitulo, cont, item))

    def buscar(self, en, tipos, preferir=None):
        """The entry for an English name. `tipos` is a list of kind sets, tried in order; `preferir(e)`
        breaks ties. Name variants are tried after the exact name: without a trailing "(...)", the part
        before a comma ("Famine, Horseman of the Apocalypse"), and "Elemental, earth" as "earth Elemental"."""
        nombres = [en]
        base = re.sub(r'\s*\([^()]*\)\s*$', '', en)
        if base != en:
            nombres.append(base)
        for n in list(nombres):
            if ',' in n:
                a, b = [x.strip() for x in n.split(',', 1)]
                nombres += [f'{b} {a}', a]
        for grupo in tipos:
            for n in nombres:
                cands = [e for e in self.por_en.get(fold(n), []) if e.tipo in grupo]
                if cands:
                    if len(cands) > 1 and preferir:
                        cands.sort(key=lambda e: -preferir(e))
                    variante = en[len(base):].strip()[1:-1] if n == base and base != en else None
                    return cands[0], variante
        return None, None

    def por_ancla(self, ancla):
        """The entry at an anchor; a heading without "[English]" (proper names) becomes an entry too."""
        if ancla in self.entrada_de_id:
            return self.entrada_de_id[ancla]
        h = self.por_id.get(ancla)
        if h is None or h.tag not in NIVEL:
            return None
        nivel = NIVEL[h.tag]
        hermanos = h.parent.children
        cuerpo = []
        for c in hermanos[hermanos.index(h) + 1:]:
            if isinstance(c, Node) and contiene_encabezado(c, nivel):
                break
            cuerpo.append(c)
        nombre = texto_encabezado(h)
        return Entrada('ficha', nombre, nombre, '', ancla, anclas(h), cuerpo, self.capitulo_de.get(ancla, ''), '', h)

    def por_etiqueta(self, etiqueta):
        """A paragraph that starts with the bold label `etiqueta` (no English name), as an entry."""
        for p in self.raiz.walk():
            if p.tag != 'p':
                continue
            f = next((c for c in p.children if isinstance(c, Node) or c.strip()), None)
            if isinstance(f, Node) and f.tag == 'strong' and limpio(f.text()).rstrip(':').strip() == etiqueta:
                resto = Node('p')
                resto.children = p.children[p.children.index(f) + 1:]
                if resto.children and isinstance(resto.children[0], str):
                    resto.children[0] = re.sub(r'^\s*:', '', resto.children[0])
                return Entrada('parrafo', etiqueta, etiqueta, '', '', anclas(p), [resto], '', '', p)
        return None

