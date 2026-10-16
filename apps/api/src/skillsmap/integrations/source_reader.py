"""Bounded public-page reading; known sources only, no redirects or private DNS."""
import hashlib
import http.client
import ipaddress
import socket
import re
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin, unquote
from skillsmap.core.errors import timestamp
from skillsmap.integrations.source_urls import normalize_source_url


def user_sources(message):
    """Only literal current-message links enter the catalogue; no network I/O."""
    result=[];seen=set()
    for match in re.finditer(r'https?://[^\s<>"，。；！？、]+',message):
        raw=match.group().rstrip('`\'.,;!?]')
        while raw.endswith(')') and raw.count(')')>raw.count('('):raw=raw[:-1]
        url=normalize_source_url(raw)
        if not url or url in seen:continue
        seen.add(url)
        parts=urlsplit(url);label=unquote(parts.path.rstrip('/').rsplit('/',1)[-1]) or parts.hostname
        result.append(dict(source_id='user-link-'+hashlib.sha256(url.encode()).hexdigest()[:24],url=url,
            title=('用户提供 · '+label)[:300],verification_status='unverified',checked_at=None))
        if len(result)==2:break
    return result


class TextParser(HTMLParser):
    blocked={'script','style','noscript','svg','nav','aside','footer','header','form'}
    def __init__(self):
        super().__init__(convert_charrefs=True);self.depth=0;self.parts=[];self.links=[];self.anchor=None
    def handle_starttag(self,tag,attrs):
        if tag in self.blocked:self.depth+=1
        elif not self.depth and tag in ('p','div','br','li','h1','h2','h3','pre'):self.parts.append('\n')
        if not self.depth and tag=='a':self.anchor={'href':dict(attrs).get('href',''),'parts':[]}
    def handle_endtag(self,tag):
        if tag=='a' and self.anchor is not None:
            self.links.append((self.anchor['href'],''.join(self.anchor['parts'])));self.anchor=None
        if tag in self.blocked:self.depth=max(0,self.depth-1)
        elif not self.depth and tag in ('p','div','li','pre'):self.parts.append('\n')
    def handle_data(self,data):
        if not self.depth:
            self.parts.append(data)
            if self.anchor is not None:self.anchor['parts'].append(data)


def extract(raw,mime,charset='utf-8'):
    try:text=raw.decode(charset,errors='replace')
    except LookupError:text=raw.decode('utf-8',errors='replace')
    if mime in ('text/html','application/xhtml+xml'):
        parser=TextParser();parser.feed(text);text=''.join(parser.parts)
    text='\n'.join(' '.join(line.split()) for line in text.splitlines() if line.strip())
    return text[:16000],len(text)>16000


def discover_links(raw,mime,base,charset='utf-8'):
    """Observed anchors only. Discovery never fetches, ranks, or verifies a page."""
    if mime not in ('text/html','application/xhtml+xml'):return []
    try:text=raw.decode(charset,errors='replace')
    except LookupError:text=raw.decode('utf-8',errors='replace')
    parser=TextParser();parser.feed(text);result=[];seen=set()
    for href,label in parser.links:
        title=' '.join(label.split())[:300]
        if not isinstance(href,str) or not href or href.startswith('#') or not title:continue
        try:url=normalize_source_url(urljoin(base,href))
        except ValueError:continue
        if not url or url==base or url in seen:continue
        seen.add(url)
        result.append(dict(source_id='page-link-'+hashlib.sha256(url.encode()).hexdigest()[:24],
                           url=url,title=title,verification_status='unverified',checked_at=None))
        if len(result)==20:break
    return result


def read_public(source):
    url=normalize_source_url(source['url'])
    if not url:raise ValueError('invalid_source')
    parts=urlsplit(url);port=parts.port or (443 if parts.scheme=='https' else 80)
    if port!=(443 if parts.scheme=='https' else 80):raise ValueError('unsupported_port')
    addresses=socket.getaddrinfo(parts.hostname,port,type=socket.SOCK_STREAM)
    ips=list(dict.fromkeys(a[4][0] for a in addresses))
    if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):raise ValueError('private_source')
    cls=http.client.HTTPSConnection if parts.scheme=='https' else http.client.HTTPConnection
    conn=cls(parts.hostname,port,timeout=8)
    # TLS still verifies the original hostname; the socket uses the checked IP.
    conn._create_connection=lambda address,timeout,source_address=None:socket.create_connection((ips[0],port),timeout,source_address)
    started=time.monotonic()
    try:
        path=(parts.path or '/')+('?' + parts.query if parts.query else '')
        conn.request('GET',path,headers={'User-Agent':'Zhituvia/0.12.11 source-reader','Accept':'text/html,text/plain,text/markdown','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status!=200:raise ValueError('unavailable_source')
        mime=response.headers.get_content_type()
        if mime not in ('text/html','application/xhtml+xml','text/plain','text/markdown'):raise ValueError('unsupported_content')
        if response.getheader('Content-Encoding','identity').lower()!='identity':raise ValueError('encoded_content')
        raw=bytearray()
        while True:
            remaining=8-(time.monotonic()-started)
            if remaining<=0:raise TimeoutError()
            if conn.sock:conn.sock.settimeout(remaining)
            piece=response.read(min(8192,262145-len(raw)))
            raw.extend(piece)
            if len(raw)>262144:raise ValueError('source_too_large')
            if not piece:break
        text,truncated=extract(bytes(raw),mime,response.headers.get_content_charset() or 'utf-8')
        if not text:raise ValueError('empty_source')
        return dict(source_id=source['source_id'],url=url,text=text,truncated=truncated,
                    retrieved_at=timestamp(),sha256=hashlib.sha256(raw).hexdigest(),basis='page_excerpt',
                    links=discover_links(bytes(raw),mime,url,response.headers.get_content_charset() or 'utf-8'))
    finally:conn.close()
