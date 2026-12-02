"""Resolve public hostnames on networks which synthesize benchmark-range DNS answers."""
import http.client
import ipaddress
import json
import socket
import threading
import time
import urllib.parse

BENCHMARK = ipaddress.ip_network('198.18.0.0/15')
TRANSLATED = ipaddress.ip_network('::ffff:0:0:0/96')
NAT64 = ipaddress.ip_network('64:ff9b::/96')
_cache = {}
_lock = threading.Lock()


def embedded_ipv4(ip):
    if ip.version == 4:
        return ip
    if ip in TRANSLATED or ip in NAT64:
        return ipaddress.IPv4Address(int(ip) & 0xffffffff)
    return ip.ipv4_mapped or ip.sixtofour


def synthetic(value):
    ipv4 = embedded_ipv4(ipaddress.ip_address(value))
    return ipv4 is not None and ipv4 in BENCHMARK


def is_public(value):
    ip = ipaddress.ip_address(value)
    ipv4 = embedded_ipv4(ip)
    return (ip.is_global and not ip.is_multicast
            and (ipv4 is None or (ipv4.is_global and not ipv4.is_multicast and ipv4 not in BENCHMARK)))


def query(host, query_type, timeout, resolver, address):
    # TLS verifies the resolver hostname. The first hop uses the public numeric address.
    conn=http.client.HTTPSConnection(resolver,timeout=timeout)
    conn._create_connection=lambda *args,**kwargs: socket.create_connection((address,443),timeout)
    path='/dns-query' if resolver=='cloudflare-dns.com' else '/resolve'
    try:
        conn.request('GET',path+'?'+urllib.parse.urlencode({'name':host,'type':query_type}),
                     headers={'Accept':'application/dns-json'})
        response=conn.getresponse()
        if response.status!=200:raise OSError('DNS resolver unavailable')
        raw=response.read(65537)
        if len(raw)>65536:raise OSError('DNS response too large')
        doc=json.loads(raw)
        if doc.get('Status')!=0:raise OSError('DNS answer unavailable')
        answers=[a for a in doc.get('Answer',[]) if a.get('type') in (1,28)]
        ips=[ipaddress.ip_address(a['data']) for a in answers]
        if any(not is_public(ip) for ip in ips):
            raise ValueError('外部服务地址解析到了内网或保留地址')
        return ips,min([60]+[int(a.get('TTL',0)) for a in answers])
    finally:
        conn.close()


def public_answers(host, port, timeout):
    host=host.rstrip('.').lower()
    if '.' not in host or host.endswith(('.internal','.local','.localhost','.home.arpa')):
        raise ValueError('模型或媒体服务须使用公开域名')
    with _lock:
        cached=_cache.get(host)
    if cached and cached[0]>time.monotonic():
        ips=cached[1]
    else:
        deadline=time.monotonic()+timeout
        for resolver,address in [('cloudflare-dns.com','1.1.1.1'),('dns.google','8.8.8.8')]:
            try:
                for kind in ('A','AAAA'):
                    remaining=deadline-time.monotonic()
                    if remaining<=0:raise TimeoutError()
                    ips,ttl=query(host,kind,min(4,remaining),resolver,address)
                    if ips:break
                if ips:break
            except (OSError,http.client.HTTPException,json.JSONDecodeError):
                continue
        else:
            raise ValueError('未能解析公开服务地址，请检查网络 DNS')
        with _lock:
            if len(_cache)>=256:_cache.pop(next(iter(_cache)))
            _cache[host]=(time.monotonic()+max(0,ttl),ips)
    return [(socket.AF_INET if ip.version==4 else socket.AF_INET6,socket.SOCK_STREAM,socket.IPPROTO_TCP,'',
             (str(ip),port) if ip.version==4 else (str(ip),port,0,0)) for ip in ips]
