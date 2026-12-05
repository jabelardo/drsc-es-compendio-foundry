#!/usr/bin/env python3
"""Build the Spanish packs from the English compendium (pinned in build/config.json) and DRSC-ES.html.

Every document keeps the English compendium's id, type and game data; its name and text come from
DRSC-ES.html (named entries, matched by their "[English Name]"), or from the translation tables in
build/datos/traducciones/ for things DRSC-ES lists without an English name (equipment, skills...).
Each table entry keeps the English text it translates, so a change in a new English version is
reported for review. Links to the English module are rewritten to this one, and tokens that are
Monte Cook Games art (licensed only to the English module) are replaced with the generic token of
the creature's kind.

Writes src/<pack>/*.json and module.json's pack list, and build/informe.md with what is still in
English or needs review. build/build.sh then compiles src/ into packs/.

Usage: python3 build/generar.py --en build/cache/en-<tag> --upstream build/cache/upstream-<tag>
       [--drsc DRSC-ES.html] [--actualizar-tablas]
--actualizar-tablas adds the English version's new documents and folders to the tables, drops the
ones it no longer has, and marks for review the entries whose English text changed.
"""
import argparse
import copy
import json
import re
import shutil
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.drsc import Drsc, fold                     # noqa: E402
from lib.html_fvtt import Render                    # noqa: E402
from lib.diarios import Diarios                     # noqa: E402
from lib.creacion import Creacion                   # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / 'build' / 'datos'
CONF = json.loads((RAIZ / 'build' / 'config.json').read_text(encoding='utf-8'))
MOD, MOD_EN = CONF['modulo'], CONF['upstream']['modulo']

# entry kinds each pack takes from DRSC-ES (packs not listed here are translated from build/datos)
TIPOS = {
    'abilities': [{'capacidad', 'truco', 'mutacion'}, {'parrafo'}],
    'cantrips': [{'truco', 'capacidad'}, {'parrafo'}],
    'mutations': [{'mutacion'}, {'capacidad', 'parrafo'}],
    'descriptor-characteristics': [{'capacidad', 'parrafo'}],
    'posthuman-packages-sci-fi': [{'capacidad', 'parrafo', 'seccion'}],
    'power-shifts': [{'capacidad', 'parrafo', 'seccion'}],
    'creatures': [{'ficha'}, {'seccion'}], 'npcs': [{'ficha'}, {'seccion'}],
    'basic-creatures-and-npcs': [{'ficha'}, {'seccion'}], 'supervillains': [{'ficha'}, {'seccion'}],
}
# DRSC-ES chapters preferred for each genre, when an English name exists in several chapters
GENEROS = [('modern-fantasy', 'seleccionar-magia-moderna'), ('fantasy', 'seleccionar-fantasia'),
           ('sci-fi', 'seleccionar-ciencia-ficcion'), ('horror', 'seleccionar-horror'),
           ('superhero', 'seleccionar-superheroes'), ('power-boost', 'seleccionar-superheroes'),
           ('supervillains', 'seleccionar-superheroes'), ('post-apocalyptic', 'seleccionar-post-apocaliptico'),
           ('fairy-tale', 'seleccionar-cuentos-de-hadas'), ('modern', 'seleccionar-moderno'),
           ('npcs', 'seleccionar-pnjs'), ('creatures', 'seleccionar-criaturas'), ('cyphers', 'seleccionar-cyphers'),
           ('abilities', 'listado-de-capacidades')]
CARPETA = re.compile(r'!folders!')
TABLAS = DATOS / 'traducciones'
DIARIOS = 'cypher-journals'             # the rulebook journals, built from DRSC-ES's chapters
SIN_TABLA = {DIARIOS}
JOURNAL = re.compile(r'^Compendium\.[^.]+\.' + DIARIOS + r'\.(?:JournalEntry\.)?(\w+)(?:\.JournalEntryPage\.(\w+))?(?:#(.*))?$')


def tipos_de(pack):
    if pack in TIPOS:
        return TIPOS[pack]
    if pack.startswith('cyphers'):
        return [{'cypher'}]
    if pack.startswith('artifacts'):
        return [{'artefacto'}, {'parrafo', 'seccion'}]
    return []


def capitulo_preferido(pack):
    for clave, cap in GENEROS:
        if clave in pack:
            return cap
    return None


def leer_json(p, defecto=None):
    p = Path(p)
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else defecto


def cargar_paquetes(raiz):
    """{pack: [doc, ...]} from unpacked JSON (build/leveldb.mjs unpack)."""
    out = {}
    for d in sorted(Path(raiz).iterdir()):
        if d.is_dir():
            out[d.name] = [json.loads(f.read_text(encoding='utf-8')) for f in sorted(d.glob('*.json'))]
    return out


def es_carpeta(doc):
    return bool(CARPETA.search(doc.get('_key', '')))


class Generador:
    def __init__(self, en, upstream, drsc):
        self.en = en                    # {pack: [docs]} English
        self.upstream = upstream        # upstream checkout (module.json, img/)
        self.drsc = drsc
        self.tablas = {p.stem: leer_json(p) for p in sorted(TABLAS.glob('*.json'))}  # {pack: {id: entry}}
        self.carpetas = leer_json(DATOS / 'carpetas.json', {})      # {English folder: Spanish folder}
        self.tokens = leer_json(DATOS / 'tokens.json', {})          # {doc id: generic token file}
        self.paquetes = leer_json(DATOS / 'paquetes.json', {})      # labels and pack folders in Spanish
        self.variantes = leer_json(DATOS / 'variantes.json', {})    # {English variant: Spanish variant}
        self.alias = leer_json(DATOS / 'alias.json', {})            # {pack: {English doc name: DRSC-ES entry}}
        self.conf_diarios = leer_json(DATOS / 'diarios.json', {})   # journals: chapters, ids kept, anchors
        self.diarios = None
        self.es = {}                    # {pack: [docs]} Spanish
        self.doc_de_entrada = {}        # id(Entrada) -> (pack, doc)
        self.uuid_de_ancla = {}         # DRSC-ES anchor id -> Foundry UUID
        self.nombre_es = {}             # (pack, id) -> Spanish name, for link labels and roll tables
        self.nombre_en = {}             # (pack, id) -> English name
        self.origen = {}                # (pack, id) -> 'drsc' | 'tabla' | 'ingles'
        self.campos = {}                # (pack, id) -> English text a table entry translates
        self.revisar = []               # (pack, English name): table entries whose English changed
        self.incompletos = []           # character-creation entries left out (abilities without a document)
        self.avisos = []                # things to review, listed in the report

    # ---------- matching ----------
    def asignar(self):
        for pack, docs in self.en.items():
            tipos = tipos_de(pack)
            cap = capitulo_preferido(pack)
            for d in docs:
                self.nombre_en[(pack, d['_id'])] = d.get('name', '')
                e, variante = (None, None) if es_carpeta(d) or not tipos else self.buscar(pack, d, tipos, cap)
                if e is None:
                    if not es_carpeta(d) and pack not in SIN_TABLA:
                        self.campos[(pack, d['_id'])] = campos_en(d)
                    continue
                if variante:
                    d['__variante'] = variante
                self.doc_de_entrada[id(e)] = (pack, d)
                uuid = f'Compendium.{MOD}.{pack}.{tipo_doc(d)}.{d["_id"]}'
                for a in e.ids:
                    self.uuid_de_ancla.setdefault(a, uuid)
                d['__entrada'] = e
        medir = Render()
        self.diarios = Diarios(self.drsc, self.conf_diarios, self.en.get(DIARIOS, []), MOD, DIARIOS)
        self.diarios.planificar(lambda nodos: len(medir.nodos(nodos)))

    def buscar(self, pack, d, tipos, cap):
        a = self.alias.get(pack, {}).get(d['name'])
        if a is None:
            return self.drsc.buscar(d['name'], tipos, lambda e: e.capitulo == cap)
        if isinstance(a, str):
            a = {'en': a}
        if a.get('tabla'):
            return None, None
        if 'ancla' in a:
            e = self.drsc.por_ancla(a['ancla'])
        elif 'etiqueta' in a:
            e = self.drsc.por_etiqueta(a['etiqueta'])
        else:
            todos = [{t for g in tipos for t in g} | {'capacidad', 'parrafo', 'seccion', 'ficha', 'cypher', 'artefacto', 'truco', 'mutacion'}]
            e, _ = self.drsc.buscar(a['en'], todos, lambda e: e.capitulo == cap)
        if e is None:
            self.avisos.append(f'{pack}: alias de "{d["name"]}" no encontrado en DRSC-ES')
        elif a.get('nombre'):
            d['__nombre'] = a['nombre']
        return e, None

    # ---------- links ----------
    def enlace(self, ancla, texto):
        """A DRSC-ES internal link: to the document made from that entry, else to the journal page."""
        uuid = self.uuid_de_ancla.get(ancla) or (self.diarios.uuid(ancla) if self.diarios else None)
        return f'@UUID[{uuid}]{{{texto}}}' if uuid and texto else None

    def ref_diario(self, ref):
        """A link to the English journals -> the same place in these journals, or None if it has none."""
        m = JOURNAL.match(ref)
        if not m:
            return ref
        entrada, pagina, ancla = m.groups()
        anclas = self.conf_diarios.get('anclas', {})
        destino = anclas.get(f'{pagina}#{ancla}') or anclas.get(ancla or '')
        if destino and self.diarios.uuid(destino):
            return self.diarios.uuid(destino)
        ids = self.diarios.ids_en
        if pagina and pagina in ids and entrada in ids:
            return f'Compendium.{MOD}.{DIARIOS}.JournalEntry.{entrada}.JournalEntryPage.{pagina}'
        if entrada in ids and not pagina:
            return f'Compendium.{MOD}.{DIARIOS}.JournalEntry.{entrada}'
        return None

    def reescribir(self, s):
        """English module references -> this module, with Spanish link labels where the target is known."""
        if not isinstance(s, str) or MOD_EN not in s and 'csrd-tokens' not in s:
            return s

        def etiqueta(m):
            ref, label = m.group(1), m.group(2)
            if ref.startswith(f'Compendium.{MOD_EN}.{DIARIOS}.'):
                nuevo = self.ref_diario(ref)
                if nuevo is None:
                    self.avisos.append(f'enlace a los diarios ingleses sin destino: {ref} ({label})')
                    return label or ''
                ref = nuevo
            ref = ref.replace(f'Compendium.{MOD_EN}.', f'Compendium.{MOD}.')
            partes = ref.split('.')
            if len(partes) >= 4 and partes[0] == 'Compendium':
                pack, ident = partes[2], partes[-1].split('#')[0]
                es = self.nombre_es.get((pack, ident))
                en = self.nombre_en.get((pack, ident))
                if es and (label is None or en is not None and fold(label) == fold(en)):
                    label = es
                    if NOMBRES_COMUNES.match(pack) and not inicio_de_frase(m.string, m.start()):
                        label = en_frase(es)
            return f'@UUID[{ref}]' + (f'{{{label}}}' if label else '')
        s = re.sub(r'@UUID\[([^\]]+)\](?:\{([^}]*)\})?', etiqueta, s)
        s = s.replace(f'Compendium.{MOD_EN}.', f'Compendium.{MOD}.')
        s = s.replace(f'@Compendium[{MOD_EN}.', f'@Compendium[{MOD}.')
        s = s.replace(f'modules/{MOD_EN}/img/tokens/', f'modules/{MOD}/img/tokens/')
        if s.startswith(f'{MOD_EN}.'):            # roll-table results: documentCollection
            s = MOD + s[len(MOD_EN):]
        return s

    def reescribir_todo(self, x):
        if isinstance(x, dict):
            return {k: self.reescribir_todo(v) for k, v in x.items()}
        if isinstance(x, list):
            return [self.reescribir_todo(v) for v in x]
        return self.reescribir(x)

    # ---------- translation ----------
    def traducir(self):
        render = Render(self.enlace)
        for pack, docs in self.en.items():
            if pack == DIARIOS:
                continue
            tabla = self.tablas.get(pack) or {}
            for d in docs:
                clave = (pack, d['_id'])
                e = d.pop('__entrada', None)
                if es_carpeta(d):
                    nuevo = self.carpetas.get(d['name'])
                    if nuevo:
                        d['name'] = nuevo
                    self.origen[clave] = 'tabla' if nuevo else 'ingles'
                elif e is not None:
                    d['name'] = d.pop('__nombre', None) or nombre_documento(e.es)
                    cuerpo = e.cuerpo
                    variante = d.pop('__variante', None)
                    if variante:
                        es_v = self.variantes.get(variante)
                        if es_v is None:
                            self.avisos.append(f'{pack}: variante sin traducir "{variante}" ({d["name"]})')
                            es_v = variante
                        opcion = opcion_de(cuerpo, es_v)
                        if opcion is not None:
                            cuerpo = opcion
                        if es_v:
                            d['name'] = f'{d["name"]} ({es_v})'
                    poner_texto(d, mayuscula_inicial(render.nodos(cuerpo)))
                    basico = d.get('system', {}).get('basic')
                    if isinstance(basico, dict) and basico.get('biography'):
                        basico['biography'] = ''        # DRSC-ES's entry already has the introduction
                    traducir_basicos(d)
                    self.origen[clave] = 'drsc'
                elif (tabla.get(d['_id']) or {}).get('nombre'):
                    t = tabla[d['_id']]
                    aplicar(d, t)
                    self.origen[clave] = 'tabla'
                    if t.get('revisar') or t.get('en') != self.campos.get(clave):
                        self.revisar.append((pack, self.nombre_en[clave]))
                else:
                    self.origen[clave] = 'ingles'
                if 'prototypeToken' in d and isinstance(d['prototypeToken'], dict):
                    d['prototypeToken']['name'] = d['name']
                self.nombre_es[clave] = d['name']
                self.token_libre(d)
            self.es[pack] = docs
        diarios = self.diarios.documentos(lambda nodos, k: render.nodos(nodos, k))
        for d in diarios:
            self.origen[(DIARIOS, d['_id'])] = 'drsc'
            self.nombre_en[(DIARIOS, d['_id'])] = d['name']
            self.nombre_es[(DIARIOS, d['_id'])] = d['name']
            for p in d.get('pages', []):
                self.nombre_es[(DIARIOS, p['_id'])] = p['name']
        self.es[DIARIOS] = diarios
        creacion = Creacion(self.drsc, self.diarios, leer_json(DATOS / 'creacion.json', {}), self.uuid_de_ancla.get,
                            MOD, render.nodos, self.nombre_en)
        for pack, docs in creacion.documentos().items():
            self.es[pack] = docs
            for d in docs:
                self.origen[(pack, d['_id'])] = 'drsc'
                self.nombre_en[(pack, d['_id'])] = self.nombre_es[(pack, d['_id'])] = d['name']
        self.avisos += sorted(set(creacion.avisos))
        self.incompletos = creacion.incompletos
        # items embedded in actors (an artifact a creature carries) take the translation of the
        # compendium document with the same English name and type
        traducidos = {}
        for pack, docs in self.es.items():
            for d in docs:
                if d.get('_key', '').startswith('!items!') and self.origen.get((pack, d['_id'])) != 'ingles':
                    traducidos.setdefault((d.get('type'), self.nombre_en.get((pack, d['_id'])), ), d)
        for docs in self.es.values():
            for d in docs:
                for it in d.get('items') or []:
                    t = traducidos.get((it.get('type'), it.get('name')))
                    if t:
                        it['name'] = t['name']
                        it.setdefault('system', {})['description'] = t.get('system', {}).get('description', '')
        # roll-table results that draw a document show its name
        for docs in self.es.values():
            for d in docs:
                for r in d.get('results') or []:
                    if r.get('type') == 'pack' and r.get('documentCollection') and r.get('documentId'):
                        es = self.nombre_es.get((r['documentCollection'].split('.', 1)[-1], r['documentId']))
                        if es:
                            r['text'] = es
        # links and paths, once every Spanish name is known
        for pack, docs in self.es.items():
            self.es[pack] = [self.reescribir_todo(d) for d in docs]

    def actualizar_tablas(self):
        """Bring the tables in line with the English version: new documents get an entry with their
        English text and no translation; entries of documents that are gone (or now come from DRSC-ES)
        are dropped; translated entries whose English changed get the new English and "revisar"."""
        TABLAS.mkdir(parents=True, exist_ok=True)
        for pack, docs in self.en.items():
            if pack in SIN_TABLA:
                continue
            viejo = self.tablas.get(pack) or {}
            nuevo = {}
            for d in sorted(docs, key=lambda d: (fold(d.get('name', '')), d['_id'])):
                c = self.campos.get((pack, d['_id']))
                if c is None:
                    continue
                e = dict(viejo.get(d['_id']) or {})
                if e.get('en') != c:
                    if e.get('nombre') and e.get('en') is not None:
                        e['revisar'] = True
                    e['en'] = c
                nuevo[d['_id']] = {'en': e.pop('en'), **e}
            ruta = TABLAS / f'{pack}.json'
            if nuevo:
                ruta.write_text(json.dumps(nuevo, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                self.tablas[pack] = nuevo
            elif ruta.exists():
                ruta.unlink()
                self.tablas.pop(pack, None)
        nombres = {d['name'] for docs in self.en.values() for d in docs if es_carpeta(d)}
        self.carpetas = {n: self.carpetas.get(n, '') for n in sorted(nombres, key=fold)}
        (DATOS / 'carpetas.json').write_text(json.dumps(self.carpetas, ensure_ascii=False, indent=2) + '\n',
                                             encoding='utf-8')

    def token_libre(self, d):
        """Monte Cook Games token art is licensed only to the English module: use the generic token of the kind."""
        def libre(src):
            if not isinstance(src, str) or 'csrd-tokens' not in src:
                return src
            if 'fairy-tales_public-domain/' in src:
                return f'modules/{MOD}/img/dominio-publico/' + src.rsplit('/', 1)[1]
            return f'modules/{MOD}/img/tokens/' + self.tokens.get(d['_id'], 'humanoid_mundane.webp')
        d['img'] = libre(d.get('img'))
        tok = d.get('prototypeToken')
        if isinstance(tok, dict) and isinstance(tok.get('texture'), dict):
            tok['texture']['src'] = libre(tok['texture'].get('src'))

    # ---------- output ----------
    def escribir(self):
        src = RAIZ / 'src'
        if src.exists():
            shutil.rmtree(src)
        for pack, docs in self.es.items():
            carpeta = src / pack
            carpeta.mkdir(parents=True)
            for d in docs:
                nombre = re.sub(r'[^A-Za-z0-9]+', '_', fold(d.get('name', '')))[:40].strip('_') or 'doc'
                (carpeta / f'{nombre}_{d["_id"]}.json').write_text(
                    json.dumps(d, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def modulo(self):
        """module.json: the English module's packs and pack folders (in its order), with Spanish labels,
        plus this module's own packs; its compatibility follows the English module's."""
        up = json.loads((self.upstream / 'module.json').read_text(encoding='utf-8'))
        ruta = RAIZ / 'module.json'
        m = json.loads(ruta.read_text(encoding='utf-8'))
        etiquetas, carpetas = self.paquetes.get('etiquetas', {}), self.paquetes.get('carpetas', {})
        packs = []
        for p in up['packs']:
            p = copy.deepcopy(p)
            if p['name'] not in etiquetas:
                self.avisos.append(f'module.json: paquete sin etiqueta en español "{p["name"]}"')
            p['label'] = etiquetas.get(p['name'], p['label'])
            packs.append(p)
        plantilla = {k: v for k, v in up['packs'][0].items() if k in ('system', 'ownership')}
        propios = []
        for p in self.paquetes.get('propios', []):
            if (RAIZ / 'packs' / p['name']).exists():
                packs.append({'name': p['name'], 'label': p['label'], 'path': f'packs/{p["name"]}',
                              'type': p['type'], **plantilla})
                propios.append(p['name'])

        def carpeta(f):
            f = copy.deepcopy(f)
            if f['name'] == self.paquetes.get('propios_carpeta'):
                f['packs'] = propios + f.get('packs', [])
            if f['name'] not in carpetas:
                self.avisos.append(f'module.json: carpeta sin nombre en español "{f["name"]}"')
            f['name'] = carpetas.get(f['name'], f['name'])
            f['folders'] = [carpeta(x) for x in f.get('folders') or []]
            return f
        m['packs'] = packs
        m['packFolders'] = [carpeta(f) for f in up.get('packFolders') or []]
        m.setdefault('compatibility', {})['minimum'] = up['compatibility']['minimum']
        sis_up = {s['id']: s for s in up.get('relationships', {}).get('systems', [])}
        for s in m.get('relationships', {}).get('systems', []):
            if s['id'] in sis_up:
                s.setdefault('compatibility', {})['minimum'] = sis_up[s['id']]['compatibility']['minimum']
        ruta.write_text(json.dumps(m, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def comprobar(self):
        """Links to documents that do not exist, references left to the English module and image paths
        missing from this module go to the report."""
        existe = set()
        for pack, docs in self.es.items():
            for d in docs:
                existe.add((pack, d['_id']))
                for p in d.get('pages') or []:
                    existe.add((pack, p['_id']))
        rotos, ingles, imagenes = [], 0, set()

        def mirar(x, donde):
            nonlocal ingles
            if isinstance(x, dict):
                for k, v in x.items():
                    if k not in ('flags', '_stats'):        # provenance metadata, not links
                        mirar(v, donde)
            elif isinstance(x, list):
                for v in x:
                    mirar(v, donde)
            elif isinstance(x, str):
                ingles += x.count(MOD_EN + '.') + x.count(f'modules/{MOD_EN}/')
                for m in re.finditer(r'Compendium\.' + re.escape(MOD) + r'\.([\w-]+)\.(?:\w+\.)?(\w{16})(?:\.JournalEntryPage\.(\w{16}))?', x):
                    for ident in filter(None, (m.group(2), m.group(3))):
                        if (m.group(1), ident) not in existe:
                            rotos.append(f'{donde}: {m.group(0)}')
                for m in re.finditer(r'@Compendium\[' + re.escape(MOD) + r'\.([\w-]+)\.(\w{16})\]', x):
                    if (m.group(1), m.group(2)) not in existe:
                        rotos.append(f'{donde}: {m.group(0)}')
                if x.startswith(f'modules/{MOD}/') and not (RAIZ / x[len(f'modules/{MOD}/'):]).exists():
                    imagenes.add(x)
        for pack, docs in self.es.items():
            for d in docs:
                mirar(d, f'{pack}/{d.get("name")}')
        self.avisos += [f'enlace roto: {r}' for r in sorted(set(rotos))]
        if ingles:
            self.avisos.append(f'{ingles} referencias al módulo inglés sin reescribir')
        self.avisos += [f'imagen que no está en el módulo: {i}' for i in sorted(imagenes)]

    def informe(self):
        lineas = ['# Informe de la generación', '',
                  f'Origen inglés: `{CONF["upstream"]["repo"]}` {CONF["upstream"]["tag"]}.', '',
                  '| Paquete | DRSC-ES | Tabla | En inglés |', '|---|---:|---:|---:|']
        pendientes = []
        for pack in sorted(self.es):
            c = {'drsc': 0, 'tabla': 0, 'ingles': 0}
            for d in self.es[pack]:
                o = self.origen[(pack, d['_id'])]
                c[o] += 1
                if o == 'ingles':
                    pendientes.append((pack, self.nombre_en[(pack, d['_id'])], 'carpeta' if es_carpeta(d) else d.get('type', '')))
            lineas.append(f'| {pack} | {c["drsc"]} | {c["tabla"]} | {c["ingles"]} |')
        if self.avisos:
            lineas += ['', '## Avisos', ''] + [f'- {a}' for a in self.avisos]
        if self.revisar:
            lineas += ['', '## Traducciones para revisar', '',
                       'El texto inglés cambió desde que se tradujeron (marcadas con "revisar" en build/datos/traducciones/).', '']
            lineas += [f'- {pack}: {nombre}' for pack, nombre in self.revisar]
        if self.incompletos:
            lineas += ['', '## Entradas de creación de personajes omitidas', '',
                       'Sus capacidades no están en el compendio inglés (libros que no cubre), así que no hay documento al que enlazar.', '']
            lineas += [f'- {pack}: {nombre} (faltan: {", ".join(f)})' for pack, nombre, f in self.incompletos]
        lineas += ['', '## Documentos en inglés', '']
        actual = None
        for pack, nombre, tipo in pendientes:
            if pack != actual:
                lineas += ['', f'### {pack}', '']
                actual = pack
            lineas.append(f'- {nombre} ({tipo})')
        (RAIZ / 'build' / 'informe.md').write_text('\n'.join(lineas) + '\n', encoding='utf-8')
        total = sum(1 for o in self.origen.values() if o == 'ingles')
        print(f'{sum(len(v) for v in self.es.values())} documents, {total} still in English (build/informe.md)')


def opcion_de(cuerpo, etiqueta):
    """The option of an entry whose bold label starts with `etiqueta` (e.g. one domain of Blessing of the
    Gods), as a body without the label; None if there is no such option."""
    from lib.arbol import Node
    from lib.drsc import limpio
    clave = fold(etiqueta)
    for n in cuerpo:
        if not isinstance(n, Node):
            continue
        for li in ([n] if n.tag == 'li' else []) + [x for x in n.walk() if x.tag == 'li']:
            fuerte = next((x for x in li.walk() if x.tag == 'strong'), None)
            if fuerte is None or not fold(limpio(fuerte.text())).startswith(clave):
                continue
            p = next((c for c in li.nodes() if c.tag == 'p'), li)
            resto = Node('p')
            hijos = p.children
            k = next(i for i, c in enumerate(hijos) if isinstance(c, Node) and (c is fuerte or fuerte in list(c.walk())))
            resto.children = hijos[k + 1:]
            return [resto] + ([c for c in li.children if c is not p] if p is not li else [])
    return None


def poner_texto(d, texto):
    """A document's main text: notes for actors, description for items and roll tables."""
    if d.get('_key', '').startswith('!tables!'):
        d['description'] = texto
    elif d.get('_key', '').startswith('!actors!'):
        d.setdefault('system', {})['notes'] = texto
    else:
        d.setdefault('system', {})['description'] = texto


NOMBRES_COMUNES = re.compile(r'^(equipment|weapons|armor|ammo|vehicles|starships)')
BLOQUE_ABIERTO = re.compile(r'<(p|li|td|th|h\d|blockquote|div|br)\b[^>]*>\s*$')


def inicio_de_frase(texto, pos):
    """Whether position `pos` of an HTML text starts a sentence (or a paragraph, list item, cell)."""
    antes = texto[max(0, pos - 300):pos]
    if not antes.strip() or BLOQUE_ABIERTO.search(antes):
        return True
    visible = re.sub(r'<[^>]+>', '', antes).rstrip()
    return not visible or visible[-1] in '.:!?¡¿'


def en_frase(nombre):
    """An equipment name as it reads inside a sentence: "Nano tab, general" -> "nano tab general"."""
    if nombre.count(',') == 1:
        nombre = nombre.replace(', ', ' ')
    palabra = nombre.split(' ', 1)[0]
    if palabra[:1].isupper() and palabra[1:2].islower():
        nombre = nombre[0].lower() + nombre[1:]
    return nombre


def mayuscula_inicial(html):
    """A text that starts lowercase (the rest of a paragraph after its bold label) gets a capital."""
    return re.sub(r'^((?:<[^>]+>)*)([a-záéíóúñ])', lambda m: m.group(1) + m.group(2).upper(), html, count=1)


def campos_en(d):
    """The English text of a document that a translation table covers: name, main text, the notes
    field of armor and weapons, and the text results of a roll table."""
    c = {'nombre': d.get('name', '')}
    s = d.get('system') or {}
    if d.get('_key', '').startswith('!tables!'):
        texto = d.get('description')
    elif d.get('_key', '').startswith('!actors!'):
        texto = s.get('notes')
    else:
        texto = s.get('description')
    if texto:
        c['texto'] = texto
    b = s.get('basic')
    if isinstance(b, dict) and isinstance(b.get('notes'), str) and b['notes'].strip():
        c['notas'] = b['notes']
    res = {r['_id']: r['text'] for r in d.get('results') or [] if r.get('type') == 'text' and r.get('text')}
    if res:
        c['resultados'] = res
    return c


def aplicar(d, t):
    """Put a table entry's translation into the document (fields left empty stay in English)."""
    d['name'] = t['nombre']
    if t.get('texto'):
        poner_texto(d, t['texto'])
    if t.get('notas'):
        d['system']['basic']['notes'] = t['notas']
    for r in d.get('results') or []:
        if r.get('_id') in (t.get('resultados') or {}) and t['resultados'][r['_id']]:
            r['text'] = t['resultados'][r['_id']]


def tipo_doc(d):
    k = d.get('_key', '')
    return {'items': 'Item', 'actors': 'Actor', 'journal': 'JournalEntry', 'tables': 'RollTable'}.get(
        k.split('!')[1] if k.count('!') >= 2 else '', 'Item')


def nombre_documento(es):
    return re.sub(r'\s+', ' ', es).strip()


DEPLECION = [(re.compile(r'\bin\b'), 'en'), (re.compile(r'\bor\b'), 'o'), (re.compile(r'(?i)\bautomatic\b'), 'automático')]


def traducir_basicos(d):
    """Short game fields shown on the sheet (artifact depletion)."""
    b = d.get('system', {}).get('basic')
    if isinstance(b, dict) and isinstance(b.get('depletion'), str):
        s = b['depletion']
        for rx, es in DEPLECION:
            s = rx.sub(es, s)
        b['depletion'] = s


def leer_drsc(ruta):
    p = Path(ruta) if ruta else (RAIZ / CONF['drsc']['ruta'])
    if p.exists():
        return p.read_text(encoding='utf-8')
    print(f'{p} not found; downloading {CONF["drsc"]["url"]}')
    return urllib.request.urlopen(CONF['drsc']['url'], timeout=120).read().decode('utf-8')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--en', required=True, help='unpacked English packs')
    ap.add_argument('--upstream', required=True, help='English module checkout')
    ap.add_argument('--drsc', help='DRSC-ES.html (default: build/config.json)')
    ap.add_argument('--actualizar-tablas', action='store_true',
                    help='sync build/datos/traducciones/ and carpetas.json with the English version')
    a = ap.parse_args()
    g = Generador(cargar_paquetes(a.en), Path(a.upstream), Drsc(leer_drsc(a.drsc)))
    g.asignar()
    if a.actualizar_tablas:
        g.actualizar_tablas()
    g.traducir()
    g.comprobar()
    g.escribir()
    g.modulo()
    g.informe()


if __name__ == '__main__':
    main()
