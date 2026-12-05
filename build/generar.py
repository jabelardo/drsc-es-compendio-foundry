#!/usr/bin/env python3
"""Build the Spanish packs from the English compendium (pinned in build/config.json) and DRSC-ES.html.

Every document keeps the English compendium's id, type and game data; its name and text come from
DRSC-ES.html (named entries, matched by their "[English Name]"), or from the tables in build/datos/
for things DRSC-ES lists without an English name (equipment, skills, folders...). Links to the
English module are rewritten to this one, and tokens that are Monte Cook Games art (licensed only to
the English module) are replaced with the generic token of the creature's kind.

Writes src/<pack>/*.json and module.json's pack list, and build/informe.md with what is still in
English. build/build.sh then compiles src/ into packs/.

Usage: python3 build/generar.py --en build/cache/en-<tag> --upstream build/cache/upstream-<tag> [--drsc DRSC-ES.html]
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

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / 'build' / 'datos'
CONF = json.loads((RAIZ / 'build' / 'config.json').read_text(encoding='utf-8'))
MOD, MOD_EN = CONF['modulo'], CONF['upstream']['modulo']

# entry kinds each pack takes from DRSC-ES (packs not listed here are translated from build/datos)
TIPOS = {
    'abilities': {'capacidad', 'truco', 'mutacion'},
    'cantrips': {'truco', 'capacidad'},
    'mutations': {'mutacion', 'capacidad'},
    'descriptor-characteristics': {'capacidad'},
    'posthuman-packages-sci-fi': {'capacidad', 'seccion'},
    'creatures': {'ficha'}, 'npcs': {'ficha'}, 'basic-creatures-and-npcs': {'ficha'}, 'supervillains': {'ficha'},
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


def tipos_de(pack):
    if pack in TIPOS:
        return TIPOS[pack]
    if pack.startswith('cyphers'):
        return {'cypher'}
    if pack.startswith('artifacts'):
        return {'artefacto'}
    return set()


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
        self.nombres = leer_json(DATOS / 'nombres.json', {})        # {pack: {English name: Spanish name}}
        self.carpetas = leer_json(DATOS / 'carpetas.json', {})      # {English folder: Spanish folder}
        self.tokens = leer_json(DATOS / 'tokens.json', {})          # {doc id: generic token file}
        self.paquetes = leer_json(DATOS / 'paquetes.json', {})      # labels and pack folders in Spanish
        self.es = {}                    # {pack: [docs]} Spanish
        self.doc_de_entrada = {}        # id(Entrada) -> (pack, doc)
        self.uuid_de_ancla = {}         # DRSC-ES anchor id -> Foundry UUID
        self.nombre_es = {}             # (pack, id) -> Spanish name, for link labels and roll tables
        self.nombre_en = {}             # (pack, id) -> English name
        self.origen = {}                # (pack, id) -> 'drsc' | 'tabla' | 'ingles'

    # ---------- matching ----------
    def asignar(self):
        for pack, docs in self.en.items():
            tipos = tipos_de(pack)
            cap = capitulo_preferido(pack)
            for d in docs:
                self.nombre_en[(pack, d['_id'])] = d.get('name', '')
                if es_carpeta(d) or not tipos:
                    continue
                e = self.drsc.buscar(d['name'], tipos, lambda e: e.capitulo == cap)
                if e is None:
                    continue
                self.doc_de_entrada[id(e)] = (pack, d)
                uuid = f'Compendium.{MOD}.{pack}.{tipo_doc(d)}.{d["_id"]}'
                for a in e.ids:
                    self.uuid_de_ancla.setdefault(a, uuid)
                d['__entrada'] = e

    # ---------- links ----------
    def enlace(self, ancla, texto):
        uuid = self.uuid_de_ancla.get(ancla)
        return f'@UUID[{uuid}]{{{texto}}}' if uuid and texto else None

    def reescribir(self, s):
        """English module references -> this module, with Spanish link labels where the target is known."""
        if not isinstance(s, str) or MOD_EN not in s and 'csrd-tokens' not in s:
            return s

        def etiqueta(m):
            ref, label = m.group(1), m.group(2)
            partes = ref.split('.')
            if len(partes) >= 4 and partes[0] == 'Compendium':
                pack, ident = partes[2], partes[-1].split('#')[0]
                es = self.nombre_es.get((pack, ident))
                en = self.nombre_en.get((pack, ident))
                if es and (label is None or en is None or fold(label) == fold(en)):
                    label = es
            return f'@UUID[{ref}]' + (f'{{{label}}}' if label else '')
        s = s.replace(f'Compendium.{MOD_EN}.', f'Compendium.{MOD}.')
        s = s.replace(f'@Compendium[{MOD_EN}.', f'@Compendium[{MOD}.')
        s = s.replace(f'modules/{MOD_EN}/img/tokens/', f'modules/{MOD}/img/tokens/')
        if s.startswith(f'{MOD_EN}.'):            # roll-table results: documentCollection
            s = MOD + s[len(MOD_EN):]
        s = re.sub(r'@UUID\[([^\]]+)\](?:\{([^}]*)\})?', etiqueta, s)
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
            tabla = self.nombres.get(pack, {})
            for d in docs:
                clave = (pack, d['_id'])
                e = d.pop('__entrada', None)
                if es_carpeta(d):
                    nuevo = self.carpetas.get(d['name'])
                    if nuevo:
                        d['name'] = nuevo
                    self.origen[clave] = 'tabla' if nuevo else 'ingles'
                elif e is not None:
                    d['name'] = nombre_documento(e.es)
                    texto = render.nodos(e.cuerpo)
                    sistema = d.setdefault('system', {})
                    if d.get('type') == 'npc':
                        sistema['notes'] = texto
                    else:
                        sistema['description'] = texto
                    traducir_basicos(d)
                    self.origen[clave] = 'drsc'
                elif d.get('name') in tabla:
                    d['name'] = tabla[d['name']]
                    self.origen[clave] = 'tabla'
                else:
                    self.origen[clave] = 'ingles'
                if 'prototypeToken' in d and isinstance(d['prototypeToken'], dict):
                    d['prototypeToken']['name'] = d['name']
                self.nombre_es[clave] = d['name']
                self.token_libre(d)
            self.es[pack] = docs
        # links and paths, once every Spanish name is known
        for pack, docs in self.es.items():
            self.es[pack] = [self.reescribir_todo(d) for d in docs]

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
    a = ap.parse_args()
    g = Generador(cargar_paquetes(a.en), Path(a.upstream), Drsc(leer_drsc(a.drsc)))
    g.asignar()
    g.traducir()
    g.escribir()
    g.informe()


if __name__ == '__main__':
    main()
