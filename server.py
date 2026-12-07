#!/usr/bin/env python3
"""Serve Life Organizer and import publicly accessible recipe JSON-LD (stdlib only)."""
import html
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin, urlsplit
try:
    import reminders
except ImportError:
    reminders = None

ROOT = os.path.dirname(os.path.abspath(__file__))
MAX_PAGE = 3_000_000
reminder_worker = None
PUBLIC_FILES = {'/', '/index.html', '/manifest.json', '/sw.js', '/icons/icon-192.png', '/icons/icon-512.png', '/icons/icon-180.png', '/icons/maskable-192.png', '/icons/maskable-512.png'}

class ImportErrorSafe(Exception):
    pass

class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, hostname, address):
        super().__init__(hostname, 443, timeout=12, context=ssl.create_default_context())
        self.address = address
    def connect(self):
        raw = socket.create_connection((self.address, 443), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)

def public_url(url):
    try:
        parts = urlsplit(url)
        if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.port not in (None, 443):
            raise ValueError()
        if len(url) > 4000 or any(ord(c) < 32 for c in url):
            raise ValueError()
        host = parts.hostname.encode('idna').decode('ascii')
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ips = [x[4][0] for x in addresses]
        if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
            raise ValueError()
        return parts, host, ips[0]
    except (ValueError, UnicodeError, OSError):
        raise ImportErrorSafe('Only publicly accessible HTTPS recipe pages can be imported.')

def fetch_recipe_page(url):
    for _ in range(5):
        parts, host, ip = public_url(url)
        conn = PinnedHTTPSConnection(host, ip)
        try:
            path = parts.path or '/'
            if parts.query: path += '?' + parts.query
            conn.request('GET', path, headers={'User-Agent':'LifeOrganizerRecipeImporter/1.0', 'Accept':'text/html,application/xhtml+xml', 'Accept-Encoding':'identity'})
            resp = conn.getresponse()
            if resp.status in (301,302,303,307,308):
                location = resp.getheader('Location')
                if not location: raise ImportErrorSafe('The recipe page redirected without a destination.')
                url = urljoin(url, location)
                continue
            if resp.status != 200: raise ImportErrorSafe('The recipe website could not be opened (HTTP %s).' % resp.status)
            content_type = resp.getheader('Content-Type', '').lower()
            if 'html' not in content_type: raise ImportErrorSafe('The link did not lead to an HTML recipe page.')
            body = resp.read(MAX_PAGE + 1)
            if len(body) > MAX_PAGE: raise ImportErrorSafe('The recipe page is too large to import.')
            return body.decode('utf-8', errors='replace'), url
        except (OSError, ssl.SSLError, http.client.HTTPException):
            raise ImportErrorSafe('Could not reach the recipe website. Check the link and try again.')
        finally:
            conn.close()
    raise ImportErrorSafe('The recipe page redirected too many times.')

class JsonLdParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.collect = False; self.current = []; self.scripts = []
    def handle_starttag(self, tag, attrs):
        if tag.lower() == 'script' and dict(attrs).get('type','').split(';')[0].strip().lower() == 'application/ld+json':
            self.collect = True; self.current = []
    def handle_data(self, data):
        if self.collect: self.current.append(data)
    def handle_endtag(self, tag):
        if tag.lower() == 'script' and self.collect:
            self.scripts.append(''.join(self.current)); self.collect = False

def find_recipes(obj):
    if isinstance(obj, list):
        for item in obj: yield from find_recipes(item)
    elif isinstance(obj, dict):
        types = obj.get('@type', [])
        if isinstance(types, str): types = [types]
        if any(isinstance(x,str) and x.rsplit('/',1)[-1].lower() == 'recipe' for x in types): yield obj
        for value in obj.values():
            if isinstance(value, (list, dict)): yield from find_recipes(value)

def extract_recipe(page):
    parser = JsonLdParser(); parser.feed(page)
    for script in parser.scripts:
        try: data = json.loads(script.strip())
        except (ValueError, RecursionError): continue
        for recipe in find_recipes(data):
            name = recipe.get('name'); ingredients = recipe.get('recipeIngredient')
            if isinstance(name, str) and isinstance(ingredients, list):
                lines = [html.unescape(re.sub(r'<[^>]*>', '', x)).strip()[:500] for x in ingredients if isinstance(x,str) and x.strip()]
                if lines: return {'name':html.unescape(name.strip())[:200], 'ingredients':lines[:100]}
    raise ImportErrorSafe('No structured ingredients found on that page. Try another recipe, or enter its ingredients manually.')

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs): super().__init__(*args, directory=ROOT, **kwargs)
    def send_json(self, code, result):
        data=json.dumps(result).encode('utf-8')
        self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path == '/healthz':
            try:
                if reminders is None or reminder_worker is None or not reminder_worker.is_alive(): raise RuntimeError('scheduler unavailable')
                with reminders.database() as db: db.execute('SELECT 1').fetchone()
                return self.send_json(200,{'status':'ok'})
            except Exception: return self.send_json(503,{'status':'unavailable'})
        if path == '/api/reminders/key':
            if reminders is None: return self.send_json(503, {'error':'Reminder server is not configured. Install requirements.txt and restart the server.'})
            return self.send_json(200, {'publicKey':reminders.public_key()})
        if path not in PUBLIC_FILES: return self.send_error(404)
        super().do_GET()
    def do_HEAD(self):
        if urlsplit(self.path).path not in PUBLIC_FILES: return self.send_error(404)
        super().do_HEAD()
    def do_POST(self):
        if self.path not in ('/api/import-recipe','/api/reminders/subscribe','/api/reminders/sync','/api/reminders/unsubscribe','/api/reminders/test'): return self.send_error(404)
        if self.headers.get_content_type() != 'application/json': return self.send_error(415)
        origin=self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host'): return self.send_error(403)
        if self.path.startswith('/api/reminders/') and reminders is None: return self.send_json(503,{'error':'Reminder server is not configured. Install requirements.txt and restart the server.'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            limit=8192 if self.path=='/api/import-recipe' else 1000000
            if length<1 or length>limit: raise ValueError('Invalid request size.')
            payload=json.loads(self.rfile.read(length))
            if not isinstance(payload,dict): raise ValueError('Invalid request.')
            if self.path=='/api/import-recipe':
                url=payload.get('url','')
                if not isinstance(url,str): raise ImportErrorSafe('Please provide a recipe link.')
                page,final_url=fetch_recipe_page(url.strip()); result=extract_recipe(page); result['source']=final_url
            elif self.path=='/api/reminders/subscribe':
                host=self.headers.get('Host','localhost')
                subject=os.environ.get('VAPID_SUBJECT') or ('https://' + host)
                result={'token':reminders.subscribe(payload.get('subscription'),payload.get('timezone'),payload.get('items'),subject)}
            elif self.path=='/api/reminders/sync':
                reminders.sync(payload.get('token'),payload.get('timezone'),payload.get('items')); result={'ok':True}
            elif self.path=='/api/reminders/unsubscribe':
                reminders.unsubscribe(payload.get('token')); result={'ok':True}
            else:
                reminders.test(payload.get('token')); result={'ok':True}
            self.send_json(200,result)
        except Exception as exc:
            allowed=(ValueError,TypeError,AttributeError,ImportErrorSafe)
            if reminders is not None: allowed=allowed+(reminders.ReminderError,)
            if isinstance(exc,allowed): self.send_json(400,{'error':str(exc) if isinstance(exc,(ImportErrorSafe,ValueError)) or (reminders and isinstance(exc,reminders.ReminderError)) else 'Invalid request.'})
            else:
                print('API error:',type(exc).__name__,flush=True); self.send_json(500,{'error':'Server error. Please try again.'})

if __name__ == '__main__':
    if reminders is not None:
        reminders.init()
        reminder_worker = reminders.start_scheduler()
    else: print('Reminders unavailable: install requirements.txt and restart.', flush=True)
    port = int(os.environ.get('PORT', '8000'))
    server = ThreadingHTTPServer(('0.0.0.0', port), Handler)
    print('Life Organizer running on port', port, flush=True)
    server.serve_forever()
