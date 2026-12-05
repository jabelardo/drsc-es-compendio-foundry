"""DRSC-ES nodes -> the plain HTML Foundry documents use.

Only structural tags are kept (paragraphs, emphasis, lists, tables, headings, blockquotes). DRSC-ES's
editor's notes and sidebars become blockquotes, as in the English compendium. Internal links
(href="#id") go through a callback that returns a Foundry @UUID link, or None for plain text.
"""
import html
import re

from .arbol import Node

CONSERVAR = {'p', 'strong', 'em', 'b', 'i', 'u', 's', 'sup', 'sub', 'ul', 'ol', 'li', 'table', 'thead', 'tbody',
             'tfoot', 'tr', 'th', 'td', 'caption', 'blockquote', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'dl', 'dt', 'dd',
             'hr', 'br'}
OMITIR = {'script', 'style', 'svg', 'button', 'input', 'select', 'label', 'form', 'nav', 'textarea', 'option', 'img',
          'iframe', 'video', 'audio'}
CLASES_OMITIDAS = {'drsc-es-header-anchor', 'float-end', 'drsc-es-gen-out', 'd-print-none'}
CLASES_LATERAL = {'drsc-es-sidebar', 'og-sidebar', 'drsc-es-callout'}
NIVELES = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
BLOQUES = {'p', 'ul', 'ol', 'li', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'blockquote', 'h1', 'h2', 'h3',
           'h4', 'h5', 'h6', 'dl', 'dt', 'dd', 'hr', 'caption'}


class Render:
    def __init__(self, enlace=None):
        """enlace(id, texto) -> '@UUID[...]{texto}' or None."""
        self.enlace = enlace or (lambda i, t: None)
        self.desplazar = 0

    def nodos(self, nodos, desplazar=0):
        """HTML of a list of nodes; headings move up `desplazar` levels (h5 -> h2 with 3)."""
        self.desplazar = desplazar
        out = ''.join(self.nodo(n) for n in nodos)
        self.desplazar = 0
        return arreglar(out)

    def nodo(self, n):
        if isinstance(n, str):
            return html.escape(re.sub(r'\s+', ' ', n), quote=False)
        if n.tag in OMITIR or CLASES_OMITIDAS & n.cls():
            return ''
        dentro = ''.join(self.nodo(c) for c in n.children)
        if CLASES_LATERAL & n.cls():
            return f'<blockquote>{envolver(dentro)}</blockquote>'
        if n.tag == 'a':
            href = n.attrs.get('href') or ''
            if href.startswith('#'):
                r = self.enlace(href[1:], limpio_texto(n.text()))
                return r if r else dentro
            if href.startswith(('http://', 'https://', 'mailto:')):
                return f'<a href="{html.escape(href)}">{dentro}</a>'
            return dentro
        if n.tag in ('hr', 'br'):
            return f'<{n.tag}>'
        if n.tag in CONSERVAR:
            if n.tag in NIVELES and self.desplazar:
                t = f'h{min(6, max(2, int(n.tag[1]) - self.desplazar))}'
                return f'<{t}>{dentro}</{t}>'
            attrs = ''
            if n.tag in ('td', 'th'):
                for k in ('colspan', 'rowspan'):
                    if n.attrs.get(k):
                        attrs += f' {k}="{html.escape(n.attrs[k])}"'
            return f'<{n.tag}{attrs}>{dentro}</{n.tag}>'
        return dentro           # div, span, section...: keep only the content


def limpio_texto(s):
    return re.sub(r'\s+', ' ', s).strip()


def envolver(s):
    """Inline text inside a blockquote gets a paragraph, as Foundry's editor expects."""
    s = s.strip()
    if s and not re.match(r'<(p|ul|ol|table|h\d|blockquote|dl)\b', s):
        s = f'<p>{s}</p>'
    return s


def arreglar(s):
    """Tidy whitespace around block tags and drop empty paragraphs."""
    bl = '|'.join(BLOQUES)
    s = re.sub(rf'\s*(</?(?:{bl})\b[^>]*>)\s*', r'\1', s)
    s = re.sub(r'<p>\s*</p>', '', s)
    s = re.sub(r'<(strong|em|b|i)>\s*</\1>', '', s)
    # spaces just inside inline tags move outside them ("<em> <strong>x</strong> </em>")
    for _ in range(3):
        s = re.sub(r'(<(?:strong|em|b|i|u)>)\s+', r' \1', s)
        s = re.sub(r'\s+(</(?:strong|em|b|i|u)>)', r'\1 ', s)
    s = re.sub(rf'\s*(</?(?:{bl})\b[^>]*>)\s*', r'\1', s)
    s = re.sub(r' {2,}', ' ', s)
    s = re.sub(r' ([,.;:)»])', r'\1', s)
    # a space lost between an inline tag and the following text
    s = re.sub(r'(</(?:strong|em|b|i)>)(?=[A-Za-zÁÉÍÓÚÑáéíóúñ0-9¿¡(«])', r'\1 ', s)
    return s.strip()
