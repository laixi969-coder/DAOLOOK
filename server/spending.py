"""Conservative daily cost reservations, in integer micro-USD (1 USD = 1,000,000).

Explicit operator rates take precedence over catalog prices and built-in estimates.
Every attempted paid request consumes its full reservation even after an error.
Provider usage is kept separately; this is not a provider invoice reconciliation.
"""
import contextvars
import datetime
import json
import os
import re
from contextlib import contextmanager
from .db import db, uid, now

IDENTITY = contextvars.ContextVar('daolook_billing_identity', default=None)
MODEL_RETRY = contextvars.ContextVar('daolook_model_retry', default=False)


@contextmanager
def model_attempt(retry):
    token = MODEL_RETRY.set(retry)
    try:
        yield
    finally:
        MODEL_RETRY.reset(token)


class BudgetExceeded(ValueError):
    pass


def studio_prices(value):
    if not isinstance(value, dict) or len(value) > 200:
        raise ValueError('复刻模型费率配置无效')
    allowed = {'per_call', 'per_image', 'input_per_million', 'output_per_million'}
    for operation, price in value.items():
        if not re.fullmatch(r'(?:tikhub|transcribe:[^\s]{1,200}|(?:model|image|video):[^/\s]+/[^\s]{1,200})', operation):
            raise ValueError('费用配置中包含无效的服务或模型名称')
        if not isinstance(price, dict) or not set(price) <= allowed or any(
                type(v) is not int or not 0 <= v < 2**53 for v in price.values()):
            raise ValueError('费用上限必须使用非负整数微美元')
        required = ('input_per_million','output_per_million','per_image') if operation.startswith('model:') else ('per_call',)
        if not all(price.get(key) for key in required):
            raise ValueError('请填写该模型的所有必需费率，或清空整行以停用后台费率')
    return value


@contextmanager
def scope(user=None, task=None, paid=None):
    token = IDENTITY.set({'user':user, 'task':task, 'paid':paid})
    try:
        yield
    finally:
        IDENTITY.reset(token)


def identify(user):
    old = IDENTITY.get() or {}
    IDENTITY.set({**old, 'user':user})


def reserve(operation, payload):
    from . import access, resource_limits
    identity = IDENTITY.get()
    paid = identity.get('paid') if identity else None
    if not operation:
        return None
    if paid is False:
        raise BudgetExceeded('演示任务不能调用真实付费服务')
    if not identity or not identity.get('user'):
        raise BudgetExceeded('付费调用缺少账号归属，已阻止')
    try:
        prices = json.loads(os.environ.get('DAOLOOK_EXTERNAL_PRICES', '{}'))
        if not isinstance(prices, dict):
            raise ValueError()
        if operation not in prices:
            from .db import setting
            prices = setting('studio_prices')
        price = prices.get(operation)
        if price is None:
            from . import model_platforms
            price = model_platforms.reservation(operation,identity['user'])
        if not isinstance(price, dict):
            raise ValueError()
        numbers = [price.get(k,0) for k in ('per_call','input_per_million','output_per_million','per_image')]
        if any(type(n) is not int or n < 0 for n in numbers):
            raise ValueError()
        inputs = 0
        images = 0
        if isinstance(payload,dict) and 'messages' in payload:
            if not isinstance(payload['messages'], list):
                raise ValueError()
            clean=[]
            for message in payload['messages']:
                if not isinstance(message, dict):
                    raise ValueError()
                message=dict(message)
                if isinstance(message.get('content'),list):
                    parts=[]
                    for part in message['content']:
                        if not isinstance(part, dict):
                            raise ValueError()
                        if part.get('type')=='image_url':images+=1
                        else:parts.append(part)
                    message['content']=parts
                clean.append(message)
            # UTF-8 bytes plus framing is a deliberately conservative text token bound.
            inputs=len(json.dumps(clean,ensure_ascii=False).encode())+64*len(clean)
            if inputs > 140000 or images > 6:
                raise BudgetExceeded('模型输入超出上限，请减少资料或图片')
            if not price.get('input_per_million') or not price.get('output_per_million') or (images and not price.get('per_image')):
                raise ValueError()
        elif not price.get('per_call'):
            raise ValueError()
        output = payload.get('max_completion_tokens',payload.get('max_tokens',0)) if isinstance(payload,dict) else 0
        if type(output) is not int or not 0 <= output <= resource_limits.MAX_OUTPUT_TOKENS or (inputs and not output):
            raise ValueError()
        # Integer rounding keeps large operator supplied prices conservative.
        ceiling = price.get('per_call',0) + (inputs*price.get('input_per_million',0)+999999)//1000000 + (output*price.get('output_per_million',0)+999999)//1000000 + images*price.get('per_image',0)
        if not 0 < ceiling <= 2**63-1:
            raise ValueError()
    except BudgetExceeded:
        raise
    except (KeyError,ValueError,TypeError):
        raise BudgetExceeded('管理员尚未配置此服务的费用上限，付费调用已暂停：'+operation)
    try:
        global_limit=int(os.environ.get('DAOLOOK_DAILY_BUDGET_MICROUSD','20000000'))
        personal_limit=int(os.environ.get('DAOLOOK_USER_DAILY_BUDGET_MICROUSD','2000000'))
        if min(global_limit,personal_limit) < 0 or max(global_limit,personal_limit) > 2**63-1:
            raise ValueError()
    except ValueError:
        raise BudgetExceeded('外部服务费用额度配置无效，付费调用已暂停')
    day=datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        try:
            access.require_live(c, identity['user'])
        except ValueError as error:
            raise BudgetExceeded(str(error)) from error
        total,personal=c.execute('SELECT COALESCE(SUM(reserved),0),COALESCE(SUM(CASE WHEN user_id=? THEN reserved ELSE 0 END),0) FROM external_calls WHERE day=?',
                                 (identity['user'],day)).fetchone()
        if total+ceiling>global_limit or personal+ceiling>personal_limit:
            raise BudgetExceeded('今日外部服务费用额度已用完，请明天重试或联系管理员')
        ident=uid()
        c.execute('INSERT INTO external_calls VALUES (?,?,?,?,?,?,?,?,?,?)',
                  (ident,identity['user'],identity.get('task'),operation,day,ceiling,'started',None,None,now()))
        if operation.startswith('model:'):
            c.execute("INSERT INTO model_call_rates VALUES (?,?,?,?)",
                      (ident, price.get('input_per_million', 0), price.get('output_per_million', 0),
                       price.get('per_call', 0) + images * price.get('per_image', 0)))
        if identity.get('task') and operation.startswith('model:'):
            c.execute(
                "UPDATE task_model_metrics SET calls=calls+1,retries=retries+?,reserved=reserved+? "
                "WHERE task_id=? AND mode='live' AND metered=1",
                (int(MODEL_RETRY.get()), ceiling, identity['task']),
            )
    return ident


def estimated_microusd(inputs, outputs, input_rate, output_rate, fixed_fee):
    if inputs is None or outputs is None or fixed_fee is None:
        return None
    amount = (fixed_fee + (inputs * input_rate + 999999) // 1000000
              + (outputs * output_rate + 999999) // 1000000)
    return amount if amount <= 2**63 - 1 else None


def finish(ident, result=None, failed=False, request_ref=None):
    if not ident:return
    usage=(result or {}).get('usage',{}) if isinstance(result,dict) else {}
    if not isinstance(usage,dict):usage={}
    def count(key):
        n=usage.get(key)
        return n if type(n) is int and 0<=n<=2**63-1 else None
    with db() as c:
        inputs, outputs = count('prompt_tokens'), count('completion_tokens')
        if inputs is None:
            inputs = count('input_tokens')
        if outputs is None:
            outputs = count('output_tokens')
        updated = c.execute("UPDATE external_calls SET state=?,input_tokens=?,output_tokens=? WHERE id=? AND state='started'",
                            ('failed' if failed else 'responded', inputs, outputs, ident))
        if not updated.rowcount:
            return
        for ref in (request_ref, result.get('id') if isinstance(result,dict) else None):
            if isinstance(ref,str) and re.fullmatch(r'[A-Za-z0-9_.:/-]{1,180}',ref):
                c.execute('INSERT OR IGNORE INTO provider_call_refs(call_id,ref) VALUES (?,?)',(ident,ref))
        if failed:
            return
        rate = c.execute("SELECT e.task_id,r.input_rate,r.output_rate,r.fixed_fee FROM model_call_rates r "
                         "JOIN external_calls e ON e.id=r.call_id WHERE r.call_id=?", (ident,)).fetchone()
        if rate:
            amount = estimated_microusd(inputs, outputs, rate['input_rate'], rate['output_rate'], rate['fixed_fee'])
            c.execute("UPDATE task_model_metrics SET usage_calls=usage_calls+?,estimated=estimated+?,"
                      "input_tokens=input_tokens+?,output_tokens=output_tokens+? WHERE task_id=? AND mode='live' AND metered=1",
                      (int(amount is not None), amount or 0, inputs or 0, outputs or 0, rate['task_id']))
