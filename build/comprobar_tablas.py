#!/usr/bin/env python3
"""Check the translation tables in build/datos/traducciones/.

For each entry: every English field has its Spanish field, the Foundry references (@UUID[...],
[[/r ...]] rolls) are the same as in the English text, the HTML tags are balanced, and no English
or vosotros forms are left (both are heuristics, reported as warnings).

Usage: python3 build/comprobar_tablas.py [pack ...]     (exit status 1 if there are errors)
"""
import json
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

TABLAS = Path(__file__).resolve().parent / 'datos' / 'traducciones'
REFS = re.compile(r'@(?:UUID|Compendium|Embed)\[[^\]]+\]|\[\[[^\]]*\]\]')
VACIAS = {'br', 'hr', 'img', 'input', 'meta', 'link', 'col', 'wbr'}
INGLES = re.compile(r"\b(the|and|with|your|you|is|are|this|that|which|of|to|when|can|an)\b")
VOSOTROS = re.compile(r'\b(vosotr[oa]s|vuestr[oa]s?|os\b|tenéis|podéis|sois|estáis|haced|id)\b', re.I)


class Etiquetas(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.c = Counter()

    def handle_starttag(self, tag, attrs):
        if tag not in VACIAS:
            self.c[tag] += 1

    def handle_endtag(self, tag):
        if tag not in VACIAS:
            self.c[tag] -= 1


def desequilibrio(html):
    p = Etiquetas()
    p.feed(html)
    p.close()
    return {t: n for t, n in p.c.items() if n}


def visible(html):
    s = re.sub(r'@(?:UUID|Compendium|Embed)\[[^\]]+\](\{[^}]*\})?', ' ', html)
    s = re.sub(r'\[\[[^\]]*\]\]', ' ', s)
    return re.sub(r'<[^>]+>', ' ', s)


def comprobar(pack, tabla):
    errores, avisos, hechos = [], [], 0
    for ident, e in tabla.items():
        en = e.get('en') or {}
        nombre = en.get('nombre', ident)
        if not e.get('nombre'):
            errores.append(f'{nombre}: sin nombre')
            continue
        hechos += 1
        pares = [('texto', en.get('texto'), e.get('texto')), ('notas', en.get('notas'), e.get('notas'))]
        for rid, txt in (en.get('resultados') or {}).items():
            pares.append((f'resultado {rid}', txt, (e.get('resultados') or {}).get(rid)))
        for campo, ingles, espanol in pares:
            if not ingles:
                continue
            if not espanol:
                errores.append(f'{nombre}: falta {campo}')
                continue
            if Counter(REFS.findall(ingles)) != Counter(REFS.findall(espanol)):
                faltan = Counter(REFS.findall(ingles)) - Counter(REFS.findall(espanol))
                sobran = Counter(REFS.findall(espanol)) - Counter(REFS.findall(ingles))
                errores.append(f'{nombre}: {campo}: referencias distintas (faltan {list(faltan)}, sobran {list(sobran)})')
            d = desequilibrio(espanol)
            if d and d != desequilibrio(ingles):
                errores.append(f'{nombre}: {campo}: etiquetas sin cerrar {d}')
            ingl = INGLES.findall(visible(espanol))
            if len(ingl) >= 2:
                avisos.append(f'{nombre}: {campo}: ¿inglés? ({", ".join(sorted(set(ingl)))})')
            if VOSOTROS.search(visible(espanol)):
                avisos.append(f'{nombre}: {campo}: ¿vosotros? ({VOSOTROS.search(visible(espanol)).group(0)})')
    return hechos, errores, avisos


def main():
    packs = sys.argv[1:] or sorted(p.stem for p in TABLAS.glob('*.json'))
    total_err = 0
    for pack in packs:
        ruta = TABLAS / f'{pack}.json'
        if not ruta.exists():
            print(f'{pack}: no hay tabla')
            total_err += 1
            continue
        tabla = json.loads(ruta.read_text(encoding='utf-8'))
        hechos, errores, avisos = comprobar(pack, tabla)
        print(f'{pack}: {hechos}/{len(tabla)} traducidas, {len(errores)} errores, {len(avisos)} avisos')
        for x in errores:
            print(f'  ERROR {x}')
        for x in avisos:
            print(f'  aviso {x}')
        total_err += len(errores)
    sys.exit(1 if total_err else 0)


if __name__ == '__main__':
    main()
