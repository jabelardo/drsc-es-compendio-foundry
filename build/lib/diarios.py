"""The rulebook journals, built from DRSC-ES.html's chapters.

Each part of DRSC-ES (h2) is a folder and each chapter (h3) a journal entry. Its pages are the chapter's
sections (h4), after an opening page with the text before the first section; a section longer than
`limite` characters is split again by its subsections (h5), as descriptors, foci and creatures are.

Chapters, parts and pages that have a counterpart in the English module keep its ids (named in
build/datos/diarios.json; pages are matched by the "[English Name]" of their heading), so links to the
English journals keep working; the rest get ids derived from their DRSC-ES anchors.

Every DRSC-ES anchor is placed on the page that holds it, with the Foundry anchor of the heading above
it, so DRSC-ES's internal links become @UUID links to journal pages.
"""
import hashlib
import re
import unicodedata

from .arbol import Node
from .drsc import NIVEL, NOMBRE, fold, texto_encabezado

ALFABETO = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'


def ident(semilla):
    """A Foundry id (16 alphanumerics) derived from a string, so it is the same in every build."""
    n = int.from_bytes(hashlib.sha1(('drsc-es:' + semilla).encode('utf-8')).digest(), 'big')
    out = ''
    for _ in range(16):
        n, r = divmod(n, 62)
        out += ALFABETO[r]
    return out


def ancla_foundry(texto):
    """The anchor Foundry gives a heading in a journal page (String#slugify of its text)."""
    s = unicodedata.normalize('NFD', texto)
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'\s+', '-', s.strip()).lower()


def nombre_pagina(h):
    """A heading's title without its "[English Name]"."""
    t = texto_encabezado(h)
    m = NOMBRE.match(t)
    if m and m.group(1):
        t = m.group(1) + (f' {m.group(3)}' if m.group(3) else '')
    return re.sub(r'\s+', ' ', t).strip()


def ingles(h):
    m = NOMBRE.match(texto_encabezado(h))
    return m.group(2) if m and m.group(1) else None


class Posiciones:
    """Document order of the elements: pos is the pre-order index, fin the last index in the subtree."""

    def __init__(self, raiz):
        self.pos, self.fin = {}, {}
        self.orden = []
        pila = [(raiz, False)]
        while pila:
            n, cerrar = pila.pop()
            if cerrar:
                self.fin[id(n)] = len(self.orden) - 1
                continue
            self.pos[id(n)] = len(self.orden)
            self.orden.append(n)
            pila.append((n, True))
            for c in reversed(n.children):
                if isinstance(c, Node):
                    pila.append((c, False))

    def segmento(self, a, b):
        """Copies of the nodes after element `a` and before element `b` (None: to the end), keeping the
        elements that contain them."""
        desde = self.fin[id(a)]
        hasta = self.pos[id(b)] if b is not None else float('inf')
        comun = a
        anc_b = set()
        x = b
        while x is not None:
            anc_b.add(id(x))
            x = x.parent
        if b is not None:
            while comun is not None and id(comun) not in anc_b:
                comun = comun.parent
        else:
            while comun.parent is not None:
                comun = comun.parent
        return self._copiar_hijos(comun, desde, hasta)

    def _copiar_hijos(self, n, desde, hasta):
        out = []
        ultimo = self.pos[id(n)]
        for c in n.children:
            if isinstance(c, str):
                if desde < ultimo + 0.5 < hasta:
                    out.append(c)
                continue
            p, f = self.pos[id(c)], self.fin[id(c)]
            ultimo = f
            if p > desde and f < hasta:
                out.append(c)
            elif p < hasta and f > desde:
                copia = Node(c.tag, c.attrs)
                copia.children = self._copiar_hijos(c, desde, hasta)
                if copia.children:
                    out.append(copia)
        return out


class Diarios:
    def __init__(self, drsc, conf, en_docs, modulo, pack):
        """conf: build/datos/diarios.json; en_docs: the English module's journal pack."""
        self.drsc, self.conf, self.modulo, self.pack = drsc, conf, modulo, pack
        self.limite = conf.get('limite', 60000)
        self.carpetas_en = {d['name']: d for d in en_docs if d.get('_key', '').startswith('!folders!')}
        self.entradas_en = {d['name']: d for d in en_docs if d.get('_key', '').startswith('!journal!')}
        self.carpetas, self.entradas = [], []     # plans: dicts with ids, names, ranges
        self.ubicacion = {}                         # DRSC-ES anchor -> (entry id, page id, Foundry anchor or None)
        self.pos = Posiciones(drsc.raiz)
        self.ids_en = set()                         # English ids kept (entries and pages)

    # ---------- plan ----------
    def planificar(self, medir):
        """medir(nodes) -> rendered length, to decide where a section is split."""
        partes, capitulos = [], []
        for n in self.drsc.raiz.walk():
            if n.tag == 'h2' and n.attrs.get('id') and n.attrs['id'] != 'table-of-contents':
                partes.append(n)
            elif n.tag == 'h3' and n.attrs.get('id') and partes:
                capitulos.append((partes[-1], n))
        cortes = sorted([h for h in partes] + [h for _, h in capitulos], key=lambda h: self.pos.pos[id(h)])
        siguiente = {id(h): (cortes[i + 1] if i + 1 < len(cortes) else None) for i, h in enumerate(cortes)}
        mapa_partes = self.conf.get('partes', {})
        mapa_caps = self.conf.get('capitulos', {})
        orden_parte = {}
        for i, p in enumerate(partes):
            pid = p.attrs['id']
            en = self.carpetas_en.get(mapa_partes.get(pid, ''))
            prefijo, titulo = titulo_parte(p)
            nombre = f'{prefijo}: {titulo}' if prefijo.startswith('Parte') else titulo
            c = {'id': en['_id'] if en else ident('parte:' + pid), 'nombre': nombre, 'sort': (i + 1) * 100000,
                 'nodo': p}
            self.carpetas.append(c)
            orden_parte[id(p)] = c
        omitir = set(self.conf.get('omitir', []))
        for k, (parte, h) in enumerate(capitulos):
            cid = h.attrs['id']
            if cid in omitir:
                continue
            fin = siguiente[id(h)]
            en = self.entradas_en.get(mapa_caps.get(cid, ''))
            if en:
                self.ids_en.add(en['_id'])
            e = {'id': en['_id'] if en else ident('capitulo:' + cid), 'nombre': self.titulo_capitulo(h),
                 'carpeta': orden_parte[id(parte)]['id'], 'sort': (k + 1) * 100000, 'paginas': [], 'en': en}
            secciones = [x for x in self._encabezados(h, fin, 4)]
            primero = secciones[0] if secciones else fin
            self._pagina(e, e['nombre'], h, primero, 3, intro=True)
            for i, s in enumerate(secciones):
                hasta = secciones[i + 1] if i + 1 < len(secciones) else fin
                sub = list(self._encabezados(s, hasta, 5))
                if sub and medir(self.pos.segmento(s, hasta)) > self.limite:
                    self._pagina(e, nombre_pagina(s), s, sub[0], 4)
                    for j, t in enumerate(sub):
                        self._pagina(e, nombre_pagina(t), t, sub[j + 1] if j + 1 < len(sub) else hasta, 5)
                else:
                    self._pagina(e, nombre_pagina(s), s, hasta, 4)
            self.entradas.append(e)
        usadas = {e['carpeta'] for e in self.entradas}
        self.carpetas = [c for c in self.carpetas if c['id'] in usadas]
        self._ubicar()

    def titulo_capitulo(self, h):
        """The chapter's title without its number ("Capítulo 5") and its English name."""
        return nombre_pagina_texto(titulo_parte(h)[1])

    def _encabezados(self, h, fin, nivel):
        """Headings of `nivel` after `h` and before `fin`."""
        desde = self.pos.pos[id(h)]
        hasta = self.pos.pos[id(fin)] if fin is not None else len(self.pos.orden)
        for n in self.pos.orden[desde + 1:hasta]:
            if n.tag in NIVEL and NIVEL[n.tag] == nivel:
                yield n

    def _pagina(self, e, nombre, h, fin, nivel, intro=False):
        nodos = self.pos.segmento(h, fin)
        if intro and not any(isinstance(x, Node) and x.text().strip() or isinstance(x, str) and x.strip()
                             for x in nodos):
            return
        pid = None
        en = e['en']
        if en:
            paginas_en = sorted(en.get('pages', []), key=lambda p: p.get('sort', 0))
            if intro and paginas_en:
                pid = paginas_en[0]['_id']
            elif ingles(h):
                pid = next((p['_id'] for p in paginas_en if fold(p['name']) == fold(ingles(h))), None)
        if pid:
            self.ids_en.add(pid)
        semilla = h.attrs.get('id') or f'{e["id"]}:{nombre}'
        e['paginas'].append({'id': pid or ident('pagina:' + semilla), 'nombre': nombre, 'inicio': h, 'fin': fin,
                             'nivel': nivel, 'intro': intro, 'sort': (len(e['paginas']) + 1) * 100000})

    def _ubicar(self):
        """Each anchor -> its page and the Foundry anchor of the closest heading above it in that page."""
        for e in self.entradas:
            for p in e['paginas']:
                desde = self.fin_de(p['inicio']) if not p['intro'] else self.pos.pos[id(p['inicio'])]
                hasta = self.pos.pos[id(p['fin'])] if p['fin'] is not None else len(self.pos.orden)
                inicio = p['inicio']
                for a in [inicio.attrs.get('id')] + [d.attrs.get('id') for d in inicio.walk()]:
                    if a:
                        self.ubicacion.setdefault(a, (e['id'], p['id'], None))
                actual = None
                for n in self.pos.orden[desde + 1:hasta]:
                    if n.tag in NIVEL:
                        actual = ancla_foundry(texto_encabezado(n))
                    if n.attrs.get('id'):
                        self.ubicacion.setdefault(n.attrs['id'], (e['id'], p['id'], actual))

    def fin_de(self, h):
        return self.pos.fin[id(h)]

    def uuid(self, ancla):
        u = self.ubicacion.get(ancla)
        if not u:
            return None
        e, p, a = u
        return f'Compendium.{self.modulo}.{self.pack}.JournalEntry.{e}.JournalEntryPage.{p}' + (f'#{a}' if a else '')

    # ---------- documents ----------
    def documentos(self, render):
        """render(nodes, shift) -> HTML. Folders and journal entries as pack documents."""
        out = []
        for c in self.carpetas:
            out.append({'name': c['nombre'], 'sorting': 'm', 'folder': None, 'type': 'JournalEntry', '_id': c['id'],
                        'sort': c['sort'], 'color': None, 'flags': {}, '_key': f'!folders!{c["id"]}'})
        for e in self.entradas:
            paginas = []
            for p in e['paginas']:
                html = render(self.pos.segmento(p['inicio'], p['fin']), p['nivel'] - 1)
                paginas.append({'sort': p['sort'], 'name': p['nombre'], 'type': 'text', '_id': p['id'],
                                'title': {'show': True, 'level': 1}, 'image': {},
                                'text': {'format': 1, 'content': html, 'markdown': ''},
                                'video': {'controls': True, 'volume': 0.5}, 'src': None, 'system': {},
                                'ownership': {'default': -1}, 'flags': {},
                                '_key': f'!journal.pages!{e["id"]}.{p["id"]}'})
            out.append({'folder': e['carpeta'], 'name': e['nombre'], '_id': e['id'], 'sort': e['sort'],
                        'ownership': {'default': 0}, 'flags': {}, 'pages': paginas, 'categories': [],
                        '_key': f'!journal!{e["id"]}'})
        return out


def titulo_parte(h):
    """(the span.drsc-es-chapter label, the rest of the heading) of a part or chapter heading."""
    prefijo = next((d for d in h.walk() if 'drsc-es-chapter' in d.cls()), None)
    resto = Node(h.tag)
    resto.children = [c for c in h.children if c is not prefijo]
    return (re.sub(r'\s+', ' ', prefijo.text()).strip() if prefijo else ''), texto_encabezado(resto)


def nombre_pagina_texto(t):
    m = NOMBRE.match(t)
    if m and m.group(1):
        t = m.group(1) + (f' {m.group(3)}' if m.group(3) else '')
    return re.sub(r'\s+', ' ', t).strip()
