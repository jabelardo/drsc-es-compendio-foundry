"""HTML tree with the implied end tags browsers apply (<p> closed by blocks, sibling <li>, <tr>, <td>...).

DRSC-ES.html relies on those rules, so a plain event parser would nest its paragraphs and list items
wrongly. Same builder as drsc-es/book/html2typ.py.
"""
from html.parser import HTMLParser

VOID = {'br', 'img', 'hr', 'input', 'meta', 'link', 'source', 'wbr', 'col', 'path', 'polygon', 'rect', 'circle'}


class Node:
    __slots__ = ('tag', 'attrs', 'children', 'parent')

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.children, self.parent = tag, dict(attrs or {}), [], parent

    def cls(self):
        return set((self.attrs.get('class') or '').split())

    def text(self):
        return ''.join(c if isinstance(c, str) else c.text() for c in self.children)

    def nodes(self):
        """Element children only."""
        return [c for c in self.children if isinstance(c, Node)]

    def walk(self):
        """Every descendant element, in document order."""
        for c in self.children:
            if isinstance(c, Node):
                yield c
                yield from c.walk()


class Tree(HTMLParser):
    CLOSES_P = {'address', 'article', 'aside', 'blockquote', 'div', 'dl', 'fieldset', 'footer', 'form', 'h1', 'h2', 'h3',
                'h4', 'h5', 'h6', 'header', 'hr', 'nav', 'ol', 'p', 'pre', 'section', 'table', 'ul'}
    SCOPE = {'root', 'html', 'body', 'table', 'td', 'th', 'button'}
    SIBLINGS = {'li': ({'li'}, {'ul', 'ol'}), 'dt': ({'dt', 'dd'}, {'dl'}), 'dd': ({'dt', 'dd'}, {'dl'}),
                'tr': ({'tr'}, {'table', 'thead', 'tbody', 'tfoot'}), 'td': ({'td', 'th'}, {'tr', 'table'}),
                'th': ({'td', 'th'}, {'tr', 'table'}), 'thead': ({'tbody', 'thead'}, {'table'}),
                'tbody': ({'tbody', 'thead'}, {'table'})}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node('root')
        self.cur = self.root

    def close_open(self, names, stop):
        n = self.cur
        while n is not self.root and n.tag not in stop:
            if n.tag in names:
                self.cur = n.parent
                return
            n = n.parent

    def handle_starttag(self, tag, attrs):
        if tag in self.CLOSES_P:
            self.close_open({'p'}, self.SCOPE)
        if tag in self.SIBLINGS:
            names, stop = self.SIBLINGS[tag]
            self.close_open(names, stop | self.SCOPE - {'table', 'td', 'th'} if tag in ('li', 'dt', 'dd') else stop)
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse(text):
    t = Tree()
    t.feed(text)
    t.close()
    return t.root
