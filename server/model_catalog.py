"""Read public provider model catalogs and select models compatible with Daolook adapters."""
import datetime
import decimal
import json
import re
import time
import urllib.error
import urllib.parse

from . import adapters

ROLES = {'analyze':'text', 'create':'text', 'remake_vision':'vision', 'cover':'image',
         'remake_image':'wardrobe', 'remake_video':'video', 'transcribe':'speech'}
ROOTS = {'api.openai.com':'/v1', 'api.deepseek.com':'/v1', 'openrouter.ai':'/api/v1',
         'api.siliconflow.cn':'/v1', 'api.siliconflow.com':'/v1', 'api.moonshot.cn':'/v1',
         'api.anthropic.com':'/v1', 'dashscope.aliyuncs.com':'/compatible-mode/v1',
         'dashscope-intl.aliyuncs.com':'/compatible-mode/v1', 'open.bigmodel.cn':'/api/paas/v4',
         'generativelanguage.googleapis.com':'/v1beta/openai'}


def endpoint(raw):
    if not isinstance(raw,str) or not 1 <= len(raw.strip()) <= 2048:
        raise ValueError('请填写平台的 HTTPS Base URL')
    value = raw.strip().rstrip('/')
    if '://' not in value:
        value = 'https://'+value
    adapters.public_https_url(value)
    parts = urllib.parse.urlsplit(value)
    if parts.query:
        raise ValueError('Base URL 请使用接口根地址，不带查询参数')
    path = parts.path.rstrip('/')
    for suffix in ('/chat/completions','/models'):
        if path.endswith(suffix):
            path=path[:-len(suffix)]
    if not path:
        path = '/api/v3' if parts.hostname.startswith('ark.') and parts.hostname.endswith(('.volces.com','.bytepluses.com')) else ROOTS.get(parts.hostname,'')
    if parts.hostname=='generativelanguage.googleapis.com' and path in ('/v1','/v1beta'):
        path='/v1beta/openai'
    return urllib.parse.urlunsplit(('https',parts.netloc,path,'',''))


def capabilities(item, name):
    spec = item.get('architecture') or {}
    if not isinstance(spec,dict):
        spec = {}
    def values(value):
        return {x.lower() for x in value if isinstance(x,str)} if isinstance(value,list) else set()
    modalities=item.get('modalities')
    modalities=modalities if isinstance(modalities,dict) else {}
    inputs = values(spec.get('input_modalities')) or values(modalities.get('input_modalities')) or values(item.get('input_modalities'))
    outputs = values(spec.get('output_modalities')) or values(modalities.get('output_modalities')) or values(item.get('output_modalities'))
    domain=str(item.get('domain','')).lower()
    if domain in ('embedding','3dgeneration'):
        return []
    roles = set()
    if domain in ('llm','vlm'):
        roles.add('text')
    if domain=='vlm' and (not inputs or 'image' in inputs):
        roles.add('vision')
    if 'text' in outputs and not {'audio','image','video'} & outputs and ('text' in inputs or not inputs):
        roles.add('text')
    if 'image' in inputs and 'text' in outputs:
        roles.add('vision')
    # A model that outputs images in a chat response does not necessarily expose /images/generations.
    if domain=='imagegeneration' or re.search(r'seedream|dall-e|gpt-image|cogview|flux[.-]|wanx',name):
        roles.add('image')
    if re.search(r'seedream[-_. ]*(?:[4-9]|v[4-9])',name):
        roles.add('wardrobe')
    if re.search(r'seedance[-_. ]*(?:[2-9]|v[2-9])',name):
        roles.add('video')
    if re.search(r'whisper|(?:gpt-.*transcribe)',name) and 'diarize' not in name:
        roles.add('speech')
    restricted = domain in ('imagegeneration','videogeneration','audio') or re.search(r'embedd|rerank|(?:^|[-/])tts|moderation|realtime|audio|imagen|image|seedance|seedream|whisper|transcrib|sora|veo[-.]|babbage|davinci',name)
    if not roles and not outputs and not restricted and re.search(r'gpt|chat|qwen|deepseek|doubao|claude|gemini|glm|llama|mistral|kimi|moonshot|(?:^|/)o[1-9]', name):
        roles.add('text')
    if not roles and not outputs and not restricted and re.search(r'chat|language|text-generation',str(item.get('type',''))+' '+str(item.get('task',''))):
        roles.add('text')
    if not roles and not outputs and not restricted and not re.search(r'[-/](?:asr|ocr|stt)|video|music|vision|diffusion|stable-diffusion|seed-|bge-|safety',name):
        # OpenAI-compatible gateways often return opaque deployment IDs for chat.
        roles.add('text')
    if 'text' in roles and not inputs and re.search(r'gpt-(?:4o|4\.[1-9]|[5-9])|claude-(?:[3-9]|sonnet|opus|haiku)|gemini|qwen.*(?:vl|omni)|doubao.*(?:vision|seed[-.]?[12])|glm.*v(?:-|$)|kimi.*vision',name):
        roles.add('vision')
    features=item.get('features')
    if isinstance(features,dict) and isinstance(features.get('structured_outputs'),dict) and features['structured_outputs'].get('json_object') is False:
        roles.difference_update(('text','vision'))
    return sorted(roles)


def clean(item):
    if isinstance(item,str):
        item={'id':item}
    if not isinstance(item,dict):
        return None
    ident=item.get('id') or item.get('name')
    if not isinstance(ident,str) or not re.fullmatch(r'[\w.][\w./:@+-]{0,199}',ident):
        return None
    created=item.get('created') or item.get('created_at') or 0
    if isinstance(created,str):
        try:
            created=datetime.datetime.fromisoformat(created.replace('Z','+00:00')).timestamp()
        except (ValueError,OverflowError):
            created=0
    family=' '.join(value.lower() for value in (ident,item.get('name'),item.get('display_name')) if isinstance(value,str))
    roles=capabilities(item,family)
    if str(item.get('status',item.get('lifecycle',''))).lower() in ('retired','disabled','offline'):
        roles=[]
    result={'id':ident,'roles':roles,
            'created':int(created) if type(created) in (int,float) and 0 <= created < 10**11 else 0}
    prices=item.get('pricing')
    if isinstance(prices,dict):
        rates={}
        for key, dest, factor in [('prompt','input_per_million',10**12),('completion','output_per_million',10**12),
                                  ('image','per_image',10**6),('request','per_call',10**6)]:
            try:
                value=decimal.Decimal(str(prices[key]))*factor
                if value.is_finite() and 0 < value <= 10**12:
                    rates[dest]=int(value.to_integral_value(rounding=decimal.ROUND_CEILING))
            except (KeyError,ValueError,decimal.DecimalException):
                pass
        result['rates']=rates
    return result


def best(models, role):
    def rank(m):
        name=m['id'].lower()
        stable=not re.search(r'preview|experimental|:free|alpha|deprecated',name)
        version=tuple(int(v) for v in re.findall(r'\d{1,8}',name))
        return (stable,m['created'],version,name)
    return sorted((m for m in models if role in m['roles']),key=rank,reverse=True)


def discover(base, key):
    # Try a same-origin /v1 root for custom gateways which accept a bare hostname.
    roots=[base]
    if not urllib.parse.urlsplit(base).path:
        roots.extend([base+'/v1'])
    started=time.monotonic()
    for root in roots:
        host=urllib.parse.urlsplit(root).hostname
        url=root+'/models'
        listed,seen={},set()
        try:
            while url:
                if url in seen or len(seen)>=40 or time.monotonic()-started>40:
                    raise ValueError('模型分页未完整返回，请稍后重新同步')
                seen.add(url)
                page=adapters.request_json(url,key,timeout=15)
                if not isinstance(page,dict):
                    if root!=roots[-1] and len(seen)==1:
                        break
                    raise ValueError('平台没有返回兼容的模型目录')
                entries=page.get('data',page.get('models'))
                if not isinstance(entries,list):
                    if root!=roots[-1] and len(seen)==1:
                        break
                    raise ValueError('平台没有返回兼容的模型目录')
                for item in entries:
                    model=clean(item)
                    if model:
                        if host=='openrouter.ai':
                            model['roles']=[r for r in model['roles'] if r not in ('image','wardrobe','video','speech')]
                        listed[model['id']]=model
                if len(listed)>5000:
                    raise ValueError('模型目录超出单个平台的容量')
                token=page.get('nextPageToken') or page.get('next_page_token')
                cursor=page.get('last_id') if page.get('has_more') else None
                links=page.get('links')
                link=page.get('next') or (links.get('next') if isinstance(links,dict) else None)
                if token or cursor:
                    parameter='after_id' if host=='api.anthropic.com' else 'after'
                    url=root+'/models?'+urllib.parse.urlencode({'pageToken':token} if token else {parameter:cursor})
                elif isinstance(link,str) and link:
                    url=urllib.parse.urljoin(url,link)
                    parsed,origin=urllib.parse.urlsplit(url),urllib.parse.urlsplit(root+'/models')
                    if (parsed.scheme,parsed.netloc,parsed.path)!=(origin.scheme,origin.netloc,origin.path):
                        raise ValueError('平台返回了不同地址的模型分页')
                elif page.get('has_more'):
                    raise ValueError('平台省略了下一页的模型游标')
                else:
                    url=None
            if url:
                continue
            if key and host=='openrouter.ai':
                details=adapters.request_json(root+'/key',key,timeout=15)
                if not isinstance(details,dict) or not isinstance(details.get('data'),dict):
                    raise ValueError('未能确认 OpenRouter 的 API Key')
            return root,list(listed.values())
        except urllib.error.HTTPError as exc:
            if exc.code in (404,405) and root!=roots[-1]:
                continue
            if exc.code in (401,403):
                raise ValueError('平台拒绝了 API Key，请核对凭据与模型列表权限') from None
            raise ValueError(f'模型目录返回 HTTP {exc.code}，请检查 Base URL 和接口权限') from None
        except json.JSONDecodeError as exc:
            if root!=roots[-1] and len(seen)==1:continue
            raise ValueError('平台没有返回 JSON 格式的模型目录') from exc
        except (OSError,TimeoutError) as exc:
            raise ValueError('未能连接模型平台，请检查地址或稍后重试') from exc
