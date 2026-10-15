"""Presentation metadata gate; never equates a clean title with relevant evidence."""
from copy import deepcopy
from html import unescape
from html.parser import HTMLParser
import re


class _Title(HTMLParser):
    formatting = {'h1','h2','h3','h4','h5','h6','title','b','strong','em','i','span','p','br','code'}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)
    def handle_starttag(self, tag, attrs):
        if tag not in self.formatting:self.parts.append(self.get_starttag_text())
    def handle_endtag(self, tag):
        if tag not in self.formatting:self.parts.append('</'+tag+'>')


def resource_title(value):
    if not isinstance(value, str):
        return None
    text = unescape(value).strip()
    # Table rows, attributes and code fragments are not document titles. A page
    # heading such as <h1> is recoverable; a random body fragment is discarded.
    if re.search(r'<\s*/?\s*(?:td|tr|table|script|style|iframe)\b|(?:colspan|rowspan)\s*=|^\s*[{\[]?\s*"(?:url|title)"\s*:', text, re.I):
        return None
    parser = _Title()
    try:
        parser.feed(text)
        parser.close()
    except (ValueError, AssertionError):
        return None
    text = ' '.join(''.join(parser.parts).split())
    text = re.sub(r'^#{1,6}\s+', '', text).strip()
    if not text or re.search(r'\b(?:align|class|style)\s*=|&(?:lt|gt);', text, re.I):
        return None
    if text.casefold() in ('unknown', 'untitled', '网页搜索结果'):
        return None
    return text[:300]


def display_source(source):
    title = resource_title(source.get('title'))
    if not title:
        return None
    return dict(deepcopy(source), title=title)
