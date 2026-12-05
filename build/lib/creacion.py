"""Character-creation journals (types, flavors, descriptors, foci), built from DRSC-ES.html.

These are this module's own packs. Each entry is a journal entry in the format the Cypher System
sheet reads when the entry is dropped on a character: a tag for its kind (@type, @additional for
flavors, @descriptor, @focus), stat lines (@might 10, @intellect +2...), skill lines (@skill
@Compendium[...]) and one "@ability @Compendium[...] @tier N" line per ability. The abilities are the
ones DRSC-ES lists for the entry (its ul.drsc-es-abilities-array lists), linked to this module's
documents, and each entry links to its page in the rulebook journals.
"""
import re

from .arbol import Node
from .diarios import ident
from .drsc import NIVEL, NOMBRE, fold, texto_encabezado

ORDINAL = {'primer': 1, 'primero': 1, 'segundo': 2, 'tercer': 3, 'tercero': 3, 'cuarto': 4, 'quinto': 5, 'sexto': 6}
ATRIBUTO = {'Vigor': 'might', 'Velocidad': 'speed', 'Intelecto': 'intellect'}


def nombre_es(h):
    t = texto_encabezado(h)
    m = NOMBRE.match(t)
    return re.sub(r'\s+', ' ', m.group(1) if m and m.group(1) else t).strip()


def ingles(h):
    m = NOMBRE.match(texto_encabezado(h))
    return m.group(2) if m and m.group(1) else None


def en_lateral(n):
    p = n.parent
    while p is not None:
        if 'drsc-es-sidebar' in p.cls():
            return True
        p = p.parent
    return False


class Creacion:
    def __init__(self, drsc, diarios, conf, uuid_doc, modulo, render, en):
        """uuid_doc(anchor) -> UUID of the document made from that DRSC-ES entry (or None);
        render(nodes) -> HTML; en: {(pack, id): English name} (for skill ids)."""
        self.drsc, self.diarios, self.conf, self.modulo = drsc, diarios, conf, modulo
        self.uuid_doc, self.render = uuid_doc, render
        self.pos = diarios.pos
        self.en = en
        self.avisos = []
        self.faltan = []                # anchors of abilities with no document, while building one entry
        self.incompletos = []           # (pack, name, [missing abilities]): entries left out

    # ---------- DRSC-ES sections ----------
    def fin(self, h):
        """The first heading after `h` of its level or higher (None at the end)."""
        nivel = NIVEL[h.tag]
        for n in self.pos.orden[self.pos.fin[id(h)] + 1:]:
            if n.tag in NIVEL and NIVEL[n.tag] <= nivel:
                return n
        return None

    def entre(self, h, fin):
        hasta = self.pos.pos[id(fin)] if fin is not None else len(self.pos.orden)
        return self.pos.orden[self.pos.fin[id(h)] + 1:hasta]

    def listas(self, h, fin):
        return [n for n in self.entre(h, fin) if n.tag == 'ul' and 'drsc-es-abilities-array' in n.cls()
                and not en_lateral(n)]

    def capitulo(self, cid):
        h = self.drsc.por_id.get(cid)
        return h, self.fin(h)

    def ref(self, ancla):
        """'@Compendium[module.pack.id]' for a DRSC-ES anchor whose entry became a document."""
        u = self.uuid_doc(ancla)
        if not u:
            return None
        partes = u.split('.')
        return f'@Compendium[{partes[1]}.{partes[2]}.{partes[-1]}]'

    def enlace_diario(self, h, nombre):
        u = self.diarios.uuid(h.attrs.get('id') or '')
        return f'<p>@UUID[{u}]{{{nombre}}}</p>' if u else ''

    def intro(self, h, fin, hasta_lista=False):
        """The text of a section before its first subheading (or its first list of abilities)."""
        def corte(n):
            return n.tag in NIVEL or hasta_lista and 'drsc-es-abilities-array' in n.cls()

        def cortar(nodos):
            """(nodes before the first cut, whether a cut was found)."""
            out = []
            for n in nodos:
                if isinstance(n, Node):
                    if corte(n):
                        return out, True
                    if any(corte(d) for d in n.walk()):
                        copia = Node(n.tag, n.attrs)
                        copia.children, _ = cortar(n.children)
                        out.append(copia)
                        return out, True
                out.append(n)
            return out, False
        nodos, _ = cortar(self.pos.segmento(h, fin))
        return self.render(nodos)

    def lineas_habilidad(self, ul, tier=None):
        """One "@ability ... @tier N" line per linked ability of a list; a choice ("X o Y") is introduced
        with "Elige uno de:"."""
        out = []
        for li in [c for c in ul.nodes() if c.tag == 'li']:
            t = tier
            fuerte = next((d for d in li.walk() if d.tag == 'strong'), None)
            if fuerte is not None:
                m = re.search(r'Rango\s+(\d)', fuerte.text())
                if m:
                    t = int(m.group(1))
            refs = []
            for a in [d for d in li.walk() if d.tag == 'a' and (d.attrs.get('href') or '').startswith('#')]:
                ancla, texto = a.attrs['href'][1:], re.sub(r'\s+', ' ', a.text()).strip()
                r = self.ref(ancla)
                if r:
                    refs.append(f'@ability {r} @tier {{t}}')
                elif self.diarios.uuid(ancla):
                    refs.append(f'@UUID[{self.diarios.uuid(ancla)}]{{{texto}}}')    # a rules section (e.g. Cantrips)
                else:
                    self.faltan.append(texto)
            if t is None or not refs:
                continue
            if len(refs) > 1:
                out.append('<p>Elige uno de:</p>')
            out += [f'<p>{r.format(t=t)}</p>' if r.startswith('@ability') else f'<p>{r}</p>' for r in refs]
        return out

    # ---------- documents ----------
    def documentos(self):
        """{pack: [docs]}. An entry with abilities that have no document in this module (abilities of
        books the English compendium does not cover) is left out and listed in self.incompletos."""
        return {'types': self.tipos(), 'flavors': self.aspectos(), 'descriptors': self.descriptores(),
                'foci': self.rasgos()}

    def doc(self, pack, nombre, html):
        if self.faltan:
            self.incompletos.append((pack, nombre, self.faltan))
            self.faltan = []
            return None
        viejo = self.conf.get('ids', {}).get(pack, {})
        previo = next((v for k, v in viejo.items() if fold(k) == fold(nombre)), None)
        eid = previo[0] if previo else ident(f'{pack}:{nombre}')
        pid = previo[1] if previo and previo[1] else ident(f'{pack}:pagina:{nombre}')
        return {'name': nombre, '_id': eid, 'folder': None, 'sort': 0, 'ownership': {'default': 0}, 'flags': {},
                'categories': [], '_key': f'!journal!{eid}',
                'pages': [{'name': nombre, 'type': 'text', '_id': pid, 'sort': 0, 'title': {'show': True, 'level': 1},
                           'image': {}, 'text': {'format': 1, 'content': html, 'markdown': ''},
                           'video': {'controls': True, 'volume': 0.5}, 'src': None, 'system': {},
                           'ownership': {'default': -1}, 'flags': {}, '_key': f'!journal.pages!{eid}.{pid}'}]}

    def id_en(self, pack, nombre):
        """Id of a document by its English name (self.en: {(pack, id): English name})."""
        return next((i for (p, i), n in self.en.items() if p == pack and n == nombre), None)

    def tipos(self):
        cap, fin_cap = self.capitulo('seleccionar-tipo')
        out = []
        for h in [n for n in self.entre(cap, fin_cap) if n.tag == 'h4' and ingles(n) in self.conf.get('tipos', {})]:
            datos = self.conf['tipos'][ingles(h)]
            fin = self.fin(h)
            nombre = nombre_es(h)
            partes = ['<p>@type</p>', self.enlace_diario(h, nombre), self.intro(h, fin)]
            partes += [f'<p>@{k} {datos[k]}</p>' for k in ('might', 'speed', 'intellect', 'effort')]
            for pack in ('basic-skills', 'inabilities'):
                for s in datos.get(pack, []):
                    i = self.id_en(pack, s)
                    if i:
                        partes.append(f'<p>@skill @Compendium[{self.modulo}.{pack}.{i}]</p>')
                    else:
                        self.avisos.append(f'tipos: "{s}" no está en {pack}')
            for t in [n for n in self.entre(h, fin) if n.tag == 'h5']:
                m = re.search(r'de (\w+) rango', texto_encabezado(t))
                if not m or m.group(1) not in ORDINAL:
                    continue
                lineas = [x for ul in self.listas(t, self.fin(t)) for x in self.lineas_habilidad(ul, ORDINAL[m.group(1)])]
                if lineas:
                    partes += [f'<h2>{texto_encabezado(t)}</h2>'] + lineas
            out.append(self.doc('types', nombre, ''.join(partes)))
        return [d for d in out if d]

    def aspectos(self):
        cap, fin_cap = self.capitulo('seleccionar-aspecto')
        out = []
        for h in [n for n in self.entre(cap, fin_cap) if n.tag == 'h4']:
            titulo = texto_encabezado(h)
            if titulo.startswith(('Referencia rápida', 'Regla opcional')):
                continue
            fin = self.fin(h)
            nombre = f'Aspecto de {titulo}'
            partes = ['<p>@additional</p>', self.enlace_diario(h, nombre), self.intro(h, fin)]
            for t in [n for n in self.entre(h, fin) if n.tag == 'h5']:
                m = re.search(r'de (\w+) rango', texto_encabezado(t))
                if not m or m.group(1) not in ORDINAL:
                    continue
                lineas = [x for ul in self.listas(t, self.fin(t)) for x in self.lineas_habilidad(ul, ORDINAL[m.group(1)])]
                if lineas:
                    partes += [f'<h2>{texto_encabezado(t)}</h2>'] + lineas
            out.append(self.doc('flavors', nombre, ''.join(partes)))
        return [d for d in out if d]

    def descriptores(self):
        """Headings with an English name under the sections about descriptors (core list, species and
        genre descriptors)."""
        out, vistos = [], set()
        grupos = [n for n in self.pos.orden if n.tag == 'h4' and 'escriptor' in texto_encabezado(n)
                  and not texto_encabezado(n).startswith(('Referencia rápida', 'Personalizar'))]
        for g in grupos:
            for h in [n for n in self.entre(g, self.fin(g)) if n.tag in ('h5', 'h6') and ingles(n)]:
                nombre = nombre_es(h)
                if fold(nombre) in vistos:
                    continue
                fin = self.fin(h)
                texto = ' '.join(n.text() for n in self.entre(h, fin) if n.tag in ('p', 'li'))
                stats = {}
                for m in re.finditer(r'([+-]\s?\d+) a (?:tu|la) Reserva de (Vigor|Velocidad|Intelecto)', texto):
                    stats.setdefault(ATRIBUTO[m.group(2)], m.group(1).replace(' ', ''))
                if not stats and 'Reserva' not in texto:
                    continue            # not a descriptor (a sample or a sidebar heading)
                vistos.add(fold(nombre))
                partes = ['<p>@descriptor</p>', self.enlace_diario(h, nombre), self.intro(h, fin)]
                partes += [f'<p>@{k} {v}</p>' for k, v in stats.items()]
                out.append(self.doc('descriptors', nombre, ''.join(partes)))
        return [d for d in out if d]

    def rasgos(self):
        """Headings with an English name whose abilities are listed as "Rango N: ..." (outside the types)."""
        tipos = self.capitulo('seleccionar-tipo')
        desde, hasta = self.pos.pos[id(tipos[0])], self.pos.pos[id(tipos[1])]
        out, vistos = [], set()
        for h in self.pos.orden:
            if h.tag not in ('h5', 'h6') or not ingles(h) or desde <= self.pos.pos[id(h)] < hasta:
                continue
            fin = self.fin(h)
            listas = [ul for ul in self.listas(h, fin)
                      if any(re.search(r'Rango\s+\d', d.text()) for d in ul.walk() if d.tag == 'strong')]
            nombre = nombre_es(h)
            if not listas or fold(nombre) in vistos:
                continue
            vistos.add(fold(nombre))
            partes = ['<p>@focus</p>', self.enlace_diario(h, nombre), self.intro(h, fin, hasta_lista=True)]
            for ul in listas:
                partes += self.lineas_habilidad(ul)
            out.append(self.doc('foci', nombre, ''.join(partes)))
        return [d for d in out if d]
