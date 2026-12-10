"""Admin cash receipts, refunds and supplier statement lines. Money is integer millionths."""
import csv
import io
import json
import re
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from . import admin_overview, audit

HEADERS = ('类型', '来源', '单号', '日期', '客户', '套餐', '币种', '金额', '美元汇率', '原收款单号', '项目ID', '调用ID')
KINDS = {'收款': 'receipt', '退款': 'refund', '模型账单': 'model_bill', '其他账单': 'service_bill'}
BILLS = ('model_bill', 'service_bill')
PAGE_SIZE = 20
MILLION = 1_000_000


def initialize(c):
    c.executescript("""
        CREATE TABLE IF NOT EXISTS finance_entries (
            kind TEXT NOT NULL, source TEXT NOT NULL, ref TEXT NOT NULL, day TEXT NOT NULL,
            customer TEXT NOT NULL, plan TEXT NOT NULL, currency TEXT NOT NULL, amount INTEGER NOT NULL,
            fx TEXT NOT NULL, usd INTEGER NOT NULL, original TEXT NOT NULL, project TEXT NOT NULL,
            call_id TEXT NOT NULL, PRIMARY KEY(kind,source,ref)
        );
        CREATE INDEX IF NOT EXISTS finance_day ON finance_entries(day, customer);
        CREATE INDEX IF NOT EXISTS finance_customer_day ON finance_entries(customer, day);
        CREATE INDEX IF NOT EXISTS finance_refunds ON finance_entries(source, original) WHERE kind='refund';
        CREATE UNIQUE INDEX IF NOT EXISTS finance_bill_ref ON finance_entries(source,ref)
            WHERE kind IN ('model_bill','service_bill');
        CREATE TABLE IF NOT EXISTS provider_call_refs (
            call_id TEXT NOT NULL REFERENCES external_calls(id) ON DELETE CASCADE,
            ref TEXT NOT NULL, PRIMARY KEY(call_id,ref)
        );
        CREATE INDEX IF NOT EXISTS provider_request_ref ON provider_call_refs(ref);
        CREATE TABLE IF NOT EXISTS finance_billed_calls (
            id TEXT PRIMARY KEY, customer TEXT NOT NULL, project TEXT NOT NULL, day TEXT NOT NULL,
            operation TEXT NOT NULL, estimated INTEGER, refs TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS finance_billed_customer ON finance_billed_calls(customer,day);
        CREATE INDEX IF NOT EXISTS finance_billed_day ON finance_billed_calls(day);
    """)


def parse_csv(content):
    if not isinstance(content, str) or len(content) > 450000:
        raise ValueError('每次导入的 CSV 请控制在 450000 字符以内')
    reader = csv.DictReader(io.StringIO(content.lstrip('\ufeff')), strict=True)
    try:
        if set(reader.fieldnames or []) != set(HEADERS) or len(reader.fieldnames) != len(HEADERS):
            raise ValueError('表头不匹配，请下载模板并保留全部列')
        rows = []
        for line in reader:
            if None in line or any(v is None for v in line.values()):
                raise ValueError(f'第 {reader.line_num} 行列数不符')
            row = {k:v.strip() for k,v in line.items()}
            if not any(row.values()):
                continue
            if any(len(v) > 180 or any(ord(ch) < 32 for ch in v) for v in row.values()):
                raise ValueError(f'第 {reader.line_num} 行含超长字段或控制字符')
            rows.append((reader.line_num, row))
            if len(rows) > 1000:
                raise ValueError('每批最多导入 1000 行')
    except csv.Error as exc:
        raise ValueError('CSV 引号或分隔符无效') from exc
    if not rows:
        raise ValueError('请添加至少一条账单记录')
    return sorted(rows, key=lambda pair: pair[1]['类型'] == '退款')


def identified(current, authoritative, label):
    if current and authoritative and current != authoritative:
        raise ValueError(label + '归属冲突')
    return authoritative or current


def match_call(c, kind, day, call, customer, project, old):
    if old and old['call_id']:
        previous = c.execute('SELECT refs FROM finance_billed_calls WHERE id=?',(old['call_id'],)).fetchone()
        if previous and call in json.loads(previous[0]):
            call = old['call_id']
    if not c.execute("""SELECT 1 FROM external_calls WHERE id=?
            UNION ALL SELECT 1 FROM finance_billed_calls WHERE id=? LIMIT 1""", (call,call)).fetchone():
        matches = c.execute("""
            SELECT e.id FROM provider_call_refs r JOIN external_calls e ON e.id=r.call_id
            WHERE r.ref=? AND e.day=?
            UNION
            SELECT b.id FROM finance_billed_calls b JOIN json_each(b.refs) r
            WHERE r.value=? AND b.day=?
            LIMIT 2""", (call,day,call,day)).fetchall()
        if len(matches) > 1:
            raise ValueError('此供应商请求号不能唯一匹配，请使用本地调用 ID')
        if matches:
            call = matches[0][0]
    live = c.execute("""SELECT e.user_id AS customer,e.day,e.operation,t.project_id AS project,
        e.state,e.input_tokens,e.output_tokens,e.reserved,r.input_rate,r.output_rate,r.fixed_fee
        FROM external_calls e LEFT JOIN tasks t ON t.id=e.task_id
        LEFT JOIN model_call_rates r ON r.call_id=e.id WHERE e.id=?""", (call,)).fetchone()
    archived = c.execute('SELECT * FROM finance_billed_calls WHERE id=?', (call,)).fetchone()
    record = live or archived
    if not record:
        if old and old['call_id'] == call:
            return call, identified(customer,old['customer'],'客户'), identified(project,old['project'],'项目')
        raise ValueError('未找到调用 ID，可用项目 ID 归属汇总账单')
    is_model = record['operation'].startswith(('model:','image:','video:','transcribe:'))
    if is_model != (kind == 'model_bill') or record['day'] != day:
        raise ValueError('账单类型或服务日期与调用记录不符')
    customer = identified(customer,record['customer'],'客户')
    project = identified(project,record['project'],'项目')
    if old:
        project = identified(project,old['project'],'项目')
    if archived:
        project = identified(project,archived['project'],'项目')
    if is_model:
        # Preserve the estimate behind a booked charge when operational logs expire.
        estimate = admin_overview.usage_for_call(live)['estimated'] if live else archived['estimated']
        refs = json.dumps([r[0] for r in c.execute('SELECT ref FROM provider_call_refs WHERE call_id=? ORDER BY ref',(call,))]) if live else archived['refs']
        c.execute("""INSERT INTO finance_billed_calls VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
            estimated=coalesce(excluded.estimated,finance_billed_calls.estimated), project=excluded.project,
            refs=excluded.refs""", (call,customer,project or '',day,record['operation'],estimate,refs))
    return call, customer, project or ''


def write_entry(c, row):
    kind = KINDS.get(row['类型'])
    source, ref, day = row['来源'], row['单号'], row['日期']
    if not kind or not source or not ref:
        raise ValueError('请填写有效的类型、来源和单号')
    if not re.fullmatch(r'\d{4}-\d\d-\d\d', day) or date.fromisoformat(day) > datetime.now(timezone.utc).date():
        raise ValueError('请使用有效且不晚于今天的 YYYY-MM-DD 日期')
    currency = row['币种'].upper()
    fx = row['美元汇率'] or ('1' if currency == 'USD' else '')
    if not re.fullmatch(r'[A-Z]{3}', currency) or not re.fullmatch(r'\d{1,6}(?:\.\d{1,12})?', fx):
        raise ValueError('请填写三位币种和每一原币单位折合的美元汇率')
    rate = Decimal(fx)
    if rate <= 0 or (currency == 'USD' and rate != 1):
        raise ValueError('汇率须大于零，美元汇率为 1')
    if not re.fullmatch(r'-?\d{1,10}(?:\.\d{1,6})?', row['金额']):
        raise ValueError('金额须为十进制数字，最多六位小数')
    amount = int(Decimal(row['金额']) * MILLION)
    usd = int((amount * rate).to_integral_value(rounding=ROUND_HALF_UP))
    if (kind not in BILLS and amount <= 0) or max(abs(usd),abs(amount)) > 2**53-1:
        raise ValueError('收款和退款须为正数，金额须在可计算范围内')
    fx = format(rate.normalize(), 'f')
    customer, plan, project, call, original = '', row['套餐'], row['项目ID'], row['调用ID'], row['原收款单号']
    if row['客户']:
        user = c.execute('SELECT id FROM users WHERE id=? OR email=?', (row['客户'],row['客户'].lower())).fetchone()
        if not user:
            raise ValueError('客户邮箱或账号 ID 不存在')
        customer = user[0]
    if kind not in BILLS and (project or call):
        raise ValueError('收退款行请留空项目和调用 ID')
    if kind != 'refund' and original:
        raise ValueError('仅退款行填写原收款单号')
    if kind == 'receipt' and not (customer and plan):
        raise ValueError('收款必须指定客户与套餐')
    if kind == 'refund':
        receipt = c.execute("SELECT * FROM finance_entries WHERE kind='receipt' AND source=? AND ref=?",
                            (source,original)).fetchone()
        if not receipt or receipt['currency'] != currency or day < receipt['day']:
            raise ValueError('请核对同来源的原收款单号、币种和退款日期')
        customer = identified(customer, receipt['customer'], '客户')
        plan = identified(plan, receipt['plan'], '套餐')
        # Exclude this id to make a repeated import an idempotent check.
        returned = sum(r[0] for r in c.execute("""SELECT amount FROM finance_entries
            WHERE kind='refund' AND source=? AND original=? AND ref!=?""", (source,original,ref)))
        if returned + amount > receipt['amount']:
            raise ValueError('累计退款超过原币收款金额')
    old = c.execute('SELECT * FROM finance_entries WHERE kind=? AND source=? AND ref=?', (kind,source,ref)).fetchone()
    if kind in BILLS:
        if not old and c.execute("SELECT 1 FROM finance_entries WHERE kind IN ('model_bill','service_bill') AND source=? AND ref=?",
                                 (source,ref)).fetchone():
            raise ValueError('同一供应商的账单行已使用另一类型入账')
        call = call or (old['call_id'] if old else '')
        if call:
            call, customer, project = match_call(c, kind, day, call, customer, project, old)
        if project:
            owner = c.execute('SELECT user_id FROM projects WHERE id=?', (project,)).fetchone()
            if not owner:
                raise ValueError('项目 ID 不存在')
            customer = identified(customer, owner[0], '客户')
    amounts = dict(day=day, currency=currency, amount=amount, fx=fx, usd=usd, original=original)
    attribution = dict(customer=customer, plan=plan, project=project, call_id=call)
    key = dict(kind=kind, source=source, ref=ref)
    if old:
        if any(old[k] != v for k,v in amounts.items()):
            raise ValueError('此来源和单号已入账，金额或原始字段冲突')
        for k,v in attribution.items():
            if old[k] and v and old[k] != v:
                raise ValueError('此单号的归属与已入账记录冲突')
        if any(v and not old[k] for k,v in attribution.items()):
            c.execute("""UPDATE finance_entries SET customer=:customer,plan=:plan,project=:project,call_id=:call_id
                WHERE kind=:kind AND source=:source AND ref=:ref""",
                {**key, **{k:v or old[k] for k,v in attribution.items()}})
            return 'assigned'
        return 'duplicate'
    c.execute("""INSERT INTO finance_entries VALUES (:kind,:source,:ref,:day,:customer,:plan,:currency,:amount,
              :fx,:usd,:original,:project,:call_id)""", {**key, **amounts, **attribution})
    return 'added'


def import_statement(c, content, preview, actor, request_id):
    counts = dict(added=0, duplicate=0, assigned=0)
    booked = amounts()
    for line, row in parse_csv(content):
        try:
            status = write_entry(c, row)
            counts[status] += 1
            if status == 'added':
                kind = KINDS[row['类型']]
                value = c.execute('SELECT usd FROM finance_entries WHERE kind=? AND source=? AND ref=?',
                                  (kind,row['来源'],row['单号'])).fetchone()[0]
                amount_rollup(booked,kind,value)
        except ValueError as exc:
            raise ValueError(f'第 {line} 行：{exc}') from exc
    if preview:
        c.rollback()
    elif counts['added'] or counts['assigned']:
        audit.record(c, actor, 'finance.import', '', counts, request_id)
    return dict(counts, booked=booked)


def amounts():
    return dict(received=0, refunds=0, cost=0, bills=0, model_bills=0, calls=0)


def profit(row):
    net = row['received'] - row['refunds']
    gross = net - row['cost'] if row['bills'] else None
    return dict(row, net=net, gross=gross, margin=round(100 * gross / net, 2) if net > 0 and gross is not None else None)


def amount_rollup(row, kind, usd):
    if kind == 'receipt':
        row['received'] += usd
    elif kind == 'refund':
        row['refunds'] += usd
    else:
        row['bills'] += 1
        row['model_bills'] += int(kind == 'model_bill')
        row['cost'] += usd


def report(c, bounds, plan_filter=None):
    customers, plans, daily = defaultdict(amounts), defaultdict(amounts), defaultdict(amounts)
    names = {}
    total = amounts()
    missing = dict(customer=0, project=0, plan=0)
    sql = """SELECT f.kind,f.usd,f.customer,f.project,f.plan,f.day,u.email
            FROM finance_entries f LEFT JOIN users u ON u.id=f.customer WHERE f.day>=? AND f.day<?"""
    args = bounds
    if plan_filter is not None:
        sql += ' AND f.plan=?'
        args = (*bounds, plan_filter)
    for entry in c.execute(sql,args):
        user, plan, kind = entry['customer'], entry['plan'], entry['kind']
        names[user] = entry['email'] or ('已注销客户' if user else '待归属客户')
        for group in (total, customers[user], plans[plan], daily[entry['day']]):
            amount_rollup(group, kind, entry['usd'])
        if kind in BILLS:
            for field in missing:
                if not entry[field] and (field != 'project' or kind == 'model_bill'):
                    missing[field] += 1
    calls = c.execute(f"""
        SELECT m.user_id,u.email,count(*) AS calls FROM (
            SELECT e.user_id FROM external_calls e WHERE e.day>=? AND e.day<? AND {admin_overview.MODEL_FILTER}
            UNION ALL
            SELECT b.customer FROM finance_billed_calls b WHERE b.day>=? AND b.day<?
                AND NOT EXISTS (SELECT 1 FROM external_calls e WHERE e.id=b.id)
        ) m LEFT JOIN users u ON u.id=m.user_id GROUP BY m.user_id""", (*bounds,*bounds)) if plan_filter is None else ()
    for row in calls:
        user = row['user_id']
        customers[user]['calls'] = row['calls']
        total['calls'] += row['calls']
        names[user] = row['email'] or '已注销客户'
    by_user = [dict(profit(row), id=k, name=names[k]) for k,row in customers.items()]
    by_plan = [dict(profit(row), id=k, name=k or '待归属套餐') for k,row in plans.items()]
    def ordering(row):
        return -row['net'], -row['cost'], row['name'], row['id']
    return dict(total=profit(total), customers=sorted(by_user,key=ordering), plans=sorted(by_plan,key=ordering),
                pending=missing, daily=[dict(profit(daily[day]),day=day) for day in sorted(daily)])


def project_comparison(c, bounds, user):
    project_rows = {}
    def project(key, name=None):
        if key not in project_rows:
            project_rows[key] = dict(id=key, name=name or ('未归属项目' if not key else key), actual=0, bills=0,
                                     calls=0, measured=0, estimated=0, matched=0, matched_estimate=0, matched_actual=0)
        return project_rows[key]
    invoiced = defaultdict(int)
    billed_projects = {}
    for row in c.execute("""SELECT f.project,p.name,f.call_id,f.usd FROM finance_entries f
            LEFT JOIN projects p ON p.id=f.project
            WHERE f.customer=? AND f.day>=? AND f.day<? AND f.kind='model_bill'""", (user,*bounds)):
        group = project(row['project'],row['name'])
        group['actual'] += row['usd']
        group['bills'] += 1
        if row['call_id']:
            invoiced[(row['project'],row['call_id'])] += row['usd']
            if row['project']:
                billed_projects[row['call_id']] = (row['project'], row['name'])
    def include_call(group, call_id, estimate):
        group['calls'] += 1
        if estimate is not None:
            group['measured'] += 1
            group['estimated'] += estimate
            if (group['id'],call_id) in invoiced:
                group['matched'] += 1
                group['matched_estimate'] += estimate
                group['matched_actual'] += invoiced[group['id'],call_id]
    if user:
        for row in admin_overview.model_calls(c,bounds,'project', billing_user=user):
            group = project(*(billed_projects.get(row['id']) or (row['group_id'] or '',row['group_name'])))
            include_call(group,row['id'],admin_overview.usage_for_call(row)['estimated'])
        for row in c.execute("""SELECT b.*,p.name FROM finance_billed_calls b LEFT JOIN projects p ON p.id=b.project
                WHERE b.customer=? AND b.day>=? AND b.day<? AND NOT EXISTS
                (SELECT 1 FROM external_calls e WHERE e.id=b.id)""",(user,*bounds)):
            include_call(project(row['project'],row['name']),row['id'],row['estimated'])
    for group in project_rows.values():
        if not group['bills']:
            group['actual'] = None
        if not group['measured']:
            group['estimated'] = None
        comparable = group['bills'] and group['measured'] and group['measured'] == group['calls']
        group['difference'] = group['actual'] - group['estimated'] if comparable else None
        group['matched_delta'] = group['matched_actual'] - group['matched_estimate'] if group['matched'] else None

    return sorted(project_rows.values(),key=lambda g: (-(g['actual'] or 0),g['name'],g['id']))


def entry_page(c, bounds, user, kind, page, issues=False):
    condition = 'f.day>=? AND f.day<?'
    params = list(bounds)
    if issues:
        condition += """ AND f.kind IN ('model_bill','service_bill') AND
            (f.customer='' OR f.plan='' OR (f.kind='model_bill' AND f.project=''))"""
    else:
        condition += ' AND f.customer=?'
        params.append(user)
    if kind:
        condition += ' AND f.kind=?'
        params.append(kind)
    count = c.execute('SELECT count(*) FROM finance_entries f WHERE ' + condition, params).fetchone()[0]
    pages = max(1, (count + PAGE_SIZE-1)//PAGE_SIZE)
    page = min(page,pages)
    rows = c.execute(f"""SELECT f.*,u.email,p.name AS project_name, orig.day AS original_day,orig.amount AS original_amount,b.refs AS archived_refs,
            (SELECT group_concat(r.ref,', ') FROM provider_call_refs r WHERE r.call_id=f.call_id) AS provider_refs
            FROM finance_entries f LEFT JOIN projects p ON p.id=f.project LEFT JOIN users u ON u.id=f.customer
            LEFT JOIN finance_billed_calls b ON b.id=f.call_id
            LEFT JOIN finance_entries orig ON f.kind='refund' AND orig.kind='receipt'
                AND orig.source=f.source AND orig.ref=f.original
            WHERE {condition} ORDER BY f.day DESC,f.source,f.ref,f.kind LIMIT ? OFFSET ?""",
            (*params,PAGE_SIZE,(page-1)*PAGE_SIZE))
    entries = []
    for row in rows:
        entry = dict(row)
        refs = entry.pop('archived_refs')
        if refs and not entry['provider_refs']:
            entry['provider_refs'] = ', '.join(json.loads(refs))
        entries.append(entry)
    return dict(entries=entries, page=page, pages=pages, count=count)
