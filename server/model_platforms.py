"""Account-scoped API credentials, synchronized catalogs and automatic model routing."""
import datetime
import hashlib
import json
import re
import urllib.parse

from . import audit, model_catalog as catalog, resource_limits, secret_store
from .db import db, dumps, now, uid

MASK = '••••••••'
# These are reservation estimates for verified catalogs, denominated in micro-USD.
# Admin pricing and environment overrides take precedence over these estimates.
RESERVATIONS = {'model':{'input_per_million':5000000,'output_per_million':20000000,'per_image':10000},
                'image':{'per_call':80000},'video':{'per_call':300000},'transcribe':{'per_call':30000}}


def record(c, owner, ident):
    if owner is None and ident=='default':
        value=json.loads(c.execute("SELECT value FROM settings WHERE key='provider'").fetchone()[0])
        return {**value,'id':'default','name':'默认平台'}
    if owner is None:
        row=c.execute('SELECT * FROM model_providers WHERE id=?',(ident,)).fetchone()
    else:
        row=c.execute('SELECT * FROM personal_model_platforms WHERE user_id=? AND id=?',(owner,ident)).fetchone()
    return dict(row) if row else None


def signature(row):
    return hashlib.sha256(dumps([row.get('base_url',''),row.get('api_key','')]).encode()).hexdigest() if row else ''


def rows(c, owner):
    if owner is None:
        return [record(c,None,'default')]+[dict(r) for r in c.execute('SELECT * FROM model_providers ORDER BY rowid')]
    return [dict(r) for r in c.execute('SELECT * FROM personal_model_platforms WHERE user_id=? ORDER BY rowid',(owner,))]


def preferred(c, owner):
    found=c.execute('SELECT provider_id FROM preferred_model_platforms WHERE owner=?',(owner or '',)).fetchone()
    return found[0] if found else None


def saved_catalog(c, row):
    entry=c.execute('SELECT models,synced_at FROM platform_catalogs WHERE provider_id=? AND signature=?',
                    (row['id'],signature(row))).fetchone()
    return (json.loads(entry[0]),entry[1]) if entry else ([],None)


def listing(owner):
    with db() as c:
        output=[]
        priority=preferred(c,owner)
        for row in rows(c,owner):
            models,synced=saved_catalog(c,row)
            roles={}
            for role in set(catalog.ROLES.values()):
                choices=catalog.best(models,role)
                if choices:
                    roles[role]=choices[0]['id']
            output.append({'id':row['id'],'name':row['name'],'base_url':row.get('base_url',''),'has_key':bool(row.get('api_key')),
                           'enabled':bool(row['enabled']),'preferred':priority==row['id'],'synced_at':synced,'suggested':roles,
                           'models':[{'id':m['id'],'roles':m['roles']} for m in models]})
    return output


def operate(owner, actor, action, data):
    ident=data.get('id')
    if ident is not None and (not isinstance(ident,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',ident)):
        raise ValueError('平台编号无效')
    with db() as c:
        previous=record(c,owner,ident) if ident else None
    if ident and not previous:
        raise ValueError('所选平台不存在')
    if action in ('sync','remove','toggle','prefer') and not previous:
        raise ValueError('请先保存平台')
    if action in ('remove','toggle','prefer'):
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            if signature(record(c,owner,ident))!=signature(previous):
                raise ValueError('平台配置已更新，请刷新')
            if action=='prefer':
                c.execute('INSERT OR REPLACE INTO preferred_model_platforms VALUES (?,?)',(owner or '',ident))
            elif ident=='default':
                if action=='remove':
                    raise ValueError('默认平台可停用')
                value=json.loads(c.execute("SELECT value FROM settings WHERE key='provider'").fetchone()[0])
                value['enabled']=not bool(previous['enabled'])
                c.execute("UPDATE settings SET value=? WHERE key='provider'",(dumps(value),))
            else:
                table='model_providers' if owner is None else 'personal_model_platforms'
                if action=='remove':
                    c.execute('DELETE FROM '+table+' WHERE id=?',(ident,))
                    c.execute('DELETE FROM platform_catalogs WHERE provider_id=?',(ident,))
                    c.execute('DELETE FROM platform_sync_attempts WHERE provider_id=?',(ident,))
                    c.execute('DELETE FROM preferred_model_platforms WHERE provider_id=?',(ident,))
                    if owner is None:
                        for r in c.execute('SELECT * FROM model_routes').fetchall():
                            route=json.loads(r['config'])
                            for pos in route.values():
                                if pos['provider']==ident:pos.update(provider='default',model='')
                            c.execute('UPDATE model_routes SET config=? WHERE kind=?',(dumps(route),r['kind']))
                else:
                    c.execute('UPDATE '+table+' SET enabled=1-enabled WHERE id=?',(ident,))
            audit.record(c,actor,'platform.'+action,ident)
        if owner and action=='remove':
            secret_store.forget_personal(previous['api_key'])
        return {'ok':True}
    if action not in ('save','sync','test'):
        raise ValueError('无效的平台操作')
    saved=previous or {}
    base=catalog.endpoint(data.get('base_url',saved.get('base_url','')))
    request_key=data.get('api_key','')
    if not isinstance(request_key,str):
        raise ValueError('API Key 格式无效')
    request_key=request_key.strip()
    reuse_secret=request_key in ('',MASK)
    if reuse_secret:
        if not saved.get('api_key') or base!=catalog.endpoint(saved['base_url']):
            raise ValueError('请为此 Base URL 填写 API Key')
        key=secret_store.read(saved['api_key'])
    else:
        if len(request_key)>4096 or request_key.startswith(secret_store.PREFIX) or any(ord(ch)<33 or ord(ch)>126 for ch in request_key):
            raise ValueError('API Key 格式无效')
        key=request_key
    base,models=catalog.discover(base,key)
    if action=='test':
        return {'ok':True,'count':len(models),'models':[m['id'] for m in models]}
    ident=ident or ('personal-' if owner else 'platform-')+uid()
    serialized = dumps(models)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        current=record(c,owner,ident)
        if signature(current)!=signature(previous):
            raise ValueError('同步期间平台配置已变化，请重新同步')
        if not previous:
            for other in rows(c,owner):
                if not other.get('api_key') or other.get('base_url')!=base:continue
                try:
                    same=secret_store.read(other['api_key'])==key
                except ValueError:
                    continue
                if same:
                    ident,saved,current,reuse_secret=other['id'],other,other,True
                    break
            if not current and len(rows(c,owner))>=50:
                raise ValueError('平台数量已达上限')
        old_size = c.execute('SELECT length(CAST(models AS BLOB)) FROM platform_catalogs WHERE provider_id=?',
                             (ident,)).fetchone()
        resource_limits.check_storage(c, owner, len(serialized.encode()) - (old_size[0] if old_size else 0))
        secret=saved['api_key'] if reuse_secret else secret_store.write(key)
        name=str(data.get('name') or saved.get('name') or urllib.parse.urlsplit(base).hostname)[:120]
        enabled=(current or {}).get('enabled',1)
        if ident=='default':
            value=json.loads(c.execute("SELECT value FROM settings WHERE key='provider'").fetchone()[0])
            value.update(base_url=base,api_key=secret,enabled=bool(enabled))
            c.execute("UPDATE settings SET value=? WHERE key='provider'",(dumps(value),))
        elif owner is None:
            c.execute('INSERT INTO model_providers VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
                      'name=excluded.name,base_url=excluded.base_url,api_key=excluded.api_key',(ident,name,base,secret,enabled))
        else:
            c.execute('INSERT INTO personal_model_platforms VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
                      'name=excluded.name,base_url=excluded.base_url,api_key=excluded.api_key',(ident,owner,name,base,secret,enabled))
        timestamp=now()
        c.execute('INSERT OR REPLACE INTO platform_catalogs VALUES (?,?,?,?)',
                  (ident,signature({'base_url':base,'api_key':secret}),serialized,timestamp))
        audit.record(c,actor,'platform.'+action,ident,{'count':len(models)})
    if owner and previous and previous['api_key']!=secret:
        secret_store.forget_personal(previous['api_key'])
    return {'ok':True,'id':ident,'count':len(models),'synced_at':timestamp}


def runtime(ident):
    from . import spending
    user=(spending.IDENTITY.get() or {}).get('user')
    with db() as c:
        if ident.startswith('personal-') and not user:
            return {}
        row=record(c,user if ident.startswith('personal-') else None,ident)
    return secret_store.unpack('provider',row) if row else {}


def automatic(c, owner, kind, provider=None):
    role=catalog.ROLES.get(kind,'text')
    options=[]
    priority=preferred(c,owner)
    alternates=[]
    for row in sorted(rows(c,owner), key=lambda item:item['id']!=priority):
        if not row.get('enabled') or not row.get('api_key') or provider and row['id']!=provider:
            continue
        models,_=saved_catalog(c,row)
        matches=catalog.best(models,role)[:2]
        if matches:
            cfg=secret_store.unpack('provider',row)
            options.append((row['id'],cfg,matches[0]['id']))
            if len(matches)>1:alternates.append((row['id'],cfg,matches[1]['id']))
    return (options+alternates)[:2]


def reservation(operation, user):
    if operation=='tikhub':
        with db() as c:
            cfg=json.loads(c.execute("SELECT value FROM settings WHERE key='tikhub'").fetchone()[0])
        if cfg.get('api_key') and urllib.parse.urlsplit(cfg.get('base_url','')).hostname=='api.tikhub.io':
            return {'per_call':20000}
        return None
    kind, sep, target=operation.partition(':')
    if not sep or kind not in RESERVATIONS:
        return None
    pid,slash,model=target.partition('/')
    if not slash and kind=='transcribe':
        pid,model='default',target
    with db() as c:
        row=record(c,user if pid.startswith('personal-') else None,pid)
        if not row or not row['enabled']:
            return None
        models,_=saved_catalog(c,row)
    for m in models:
        if m['id']==model:
            price=RESERVATIONS[kind].copy()
            if kind=='model':
                price.update(m.get('rates',{}))
            return price
    return None


def refresh_due():
    cutoff=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(days=1)).isoformat()
    with db() as c:
        pending=c.execute("""
            WITH configured(id,owner) AS (
                SELECT id,NULL FROM model_providers WHERE enabled AND api_key<>''
                UNION ALL SELECT id,user_id FROM personal_model_platforms WHERE enabled AND api_key<>''
                UNION ALL SELECT 'default',NULL FROM settings WHERE key='provider'
                    AND json_extract(value,'$.enabled') AND json_extract(value,'$.api_key')<>''
            )
            SELECT p.id,p.owner FROM configured p
            LEFT JOIN platform_catalogs s ON s.provider_id=p.id
            LEFT JOIN platform_sync_attempts a ON a.provider_id=p.id
            WHERE (s.synced_at IS NULL OR s.synced_at<?) AND (a.at IS NULL OR a.at<?)
            ORDER BY s.synced_at LIMIT 12
        """,(cutoff,cutoff)).fetchall()
    for ident,owner in pending:
        with db() as c:
            row=record(c,owner,ident)
            if not row or not row['enabled']:continue
            c.execute('INSERT OR REPLACE INTO platform_sync_attempts VALUES (?,?)',(ident,now()))
        try:
            operate(owner,'system','sync',{'id':ident})
        except (ValueError,OSError):
            continue
