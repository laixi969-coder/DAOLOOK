"""Container/host probe with a matching public Host header, never an environment proxy."""
import os
import ssl
import urllib.parse
import urllib.request

origin=os.environ.get('DAOLOOK_PUBLIC_ORIGIN','')
host=urllib.parse.urlsplit(origin).netloc or '127.0.0.1'
handlers = [urllib.request.ProxyHandler({})]
endpoint = 'http://127.0.0.1'
if os.environ.get('DAOLOOK_TLS_CERT'):
    context = ssl.create_default_context(cafile=os.environ.get('DAOLOOK_TLS_CA') or None)
    handlers.append(urllib.request.HTTPSHandler(context=context))
    endpoint = 'https://localhost' if urllib.parse.urlsplit(origin).hostname == 'localhost' else 'https://127.0.0.1'
url=endpoint+':'+os.environ.get('PORT','8000')+'/api/health'
request=urllib.request.Request(url,headers={'Host':host})
with urllib.request.build_opener(*handlers).open(request,timeout=5) as response:
    if response.status!=200:raise SystemExit(1)
