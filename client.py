"""Local-only HTTP client with full-request JSONL cache and restart backoff."""
import errno
import http.client
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

MODELS = {'strong': ('http://127.0.0.1:8082/v1', None), 'cheap': ('http://127.0.0.1:8081/v1', None)}

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('HTTP redirects are disabled: localhost only')

class Client:
    def __init__(self, cache, model='strong'):
        self.base, self.model = MODELS[model]
        self.cache = Path(cache) if cache is not None else None
        if self.cache: self.cache.parent.mkdir(parents=True, exist_ok=True)
        self.entries = {}
        self.retries = 0
        self.cache_hits = 0
        if self.cache and self.cache.exists():
            for line in self.cache.read_text().splitlines():
                try:
                    row = json.loads(line)
                    self.entries[row['key']] = row['response']
                except (ValueError, KeyError): pass

    def post(self, url, body):
        if not (url.startswith('http://127.0.0.1:8082/') or url.startswith('http://127.0.0.1:8081/')):
            raise ValueError('Only local experiment servers are permitted')
        request = {'url':url, 'body':body}
        key = hashlib.sha256(canonical(request).encode()).hexdigest()
        if key in self.entries:
            self.cache_hits += 1
            return self.entries[key]
        for attempt in range(6):
            try:
                req = urllib.request.Request(url, canonical(body).encode(), {'Content-Type':'application/json'})
                # Explicitly bypass proxy environment variables.
                with urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open(req, timeout=120) as response:
                    result = json.load(response)
                if self.cache is None: return result
                self.entries[key] = result
                with self.cache.open('a') as f:
                    f.write('\n' + canonical({'key':key,'request':request,'response':result}) + '\n')
                    f.flush()
                return result
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError, http.client.HTTPException) as exc:
                reason = getattr(exc, 'reason', exc)
                if isinstance(reason, OSError) and reason.errno in (errno.EPERM, errno.EACCES): raise
                if isinstance(exc, urllib.error.HTTPError) and exc.code not in (429, 500, 502, 503, 504): raise
                if attempt == 5: raise
                self.retries += 1
                time.sleep(min(2 ** attempt, 16))

    def resolve_model(self):
        if self.model is None:
            url = self.base + '/models'
            with urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open(url, timeout=30) as response:
                models = json.load(response)['data']
            if len(models) != 1: raise ValueError('Local server must expose exactly one model')
            self.model = models[0]['id']

    def chat(self, messages, definitions=None):
        self.resolve_model()
        body = {'model':self.model,'messages':messages,'temperature':0,'max_tokens':768}
        if definitions is not None: body['tools'] = definitions
        return self.post(self.base + '/chat/completions', body)

    def tokenize(self, text):
        return len(self.post(self.base.removesuffix('/v1') + '/tokenize', {'content':text,'add_special':False})['tokens'])
