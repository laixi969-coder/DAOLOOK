"""Period analytics for the operator dashboard, using UTC calendar days."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import experience
from .spending import estimated_microusd


# SQL expressions are fixed here. Scope values are always bound parameters.
DIMENSIONS = {
    "user": ("u.id", "u.email", "NULL"),
    "project": ("p.id", "p.name", "owner.email"),
    "kind": ("t.kind", "t.kind", "NULL"),
}
LEVELS = ("user", "project", "kind", "calls")
COST_PAGE_SIZE = 8
CALL_PAGE_SIZE = 20
MODEL_FILTER = """(e.operation GLOB 'model:*' OR e.operation GLOB 'image:*'
            OR e.operation GLOB 'video:*' OR e.operation GLOB 'transcribe:*')"""
CUSTOMER_PAGE_SIZE = 8

# The same account population and activity definitions drive both the cards and
# their follow-up lists. Only the selected and immediately preceding period are read.
CUSTOMER_ACTIVITY = """
    WITH activity AS (
        SELECT user_id, count(*) FILTER (WHERE created_at < :start) AS prior,
               count(*) FILTER (WHERE created_at >= :start) AS submitted,
               count(*) FILTER (WHERE created_at >= :start AND state='SUCCEEDED' AND updated_at < :end) AS succeeded,
               count(*) FILTER (WHERE created_at >= :start AND state='FAILED' AND updated_at < :end) AS failed,
               max(created_at) AS last_task
        FROM tasks WHERE created_at >= :previous AND created_at < :end GROUP BY user_id
    ), customers AS (
        SELECT u.id, u.email, u.created_at AS registered, u.created_at >= :start AS is_new,
               coalesce(a.prior,0) AS prior, coalesce(a.submitted,0) AS submitted,
               coalesce(a.succeeded,0) AS succeeded, coalesce(a.failed,0) AS failed, a.last_task
        FROM users u LEFT JOIN activity a ON a.user_id=u.id
        WHERE u.role!='admin' AND u.id NOT IN (SELECT user_id FROM demo_accounts)
          AND u.created_at < :end AND (u.created_at >= :start OR a.user_id IS NOT NULL)
    )
"""
FOLLOWUPS = {
    'onboarding': ('is_new AND succeeded=0', 'registered, id'),
    'quiet': ('prior>0 AND submitted=0', 'prior DESC, last_task DESC, id'),
    'failures': ('failed>0', 'failed DESC, last_task DESC, id'),
}


def customer_periods(days, today):
    start, end = period_bounds(days, today)
    previous, _ = period_bounds(days, today - timedelta(days=days))
    return dict(start=start, end=end, previous=previous)


def customer_summary(c, periods):
    measures = dict(registered='is_new', tried='is_new AND submitted>0', activated='is_new AND succeeded>0',
                    active='submitted>0', previous_active='prior>0', repeat='prior>0 AND submitted>0')
    measures.update({key: rule for key, (rule, _) in FOLLOWUPS.items()})
    fields = ', '.join(f'count(*) FILTER (WHERE {rule}) AS {key}' for key, rule in measures.items())
    return dict(c.execute(CUSTOMER_ACTIVITY + f'SELECT {fields} FROM customers', periods).fetchone())


def customer_list(c, periods, segment, page):
    rule, order = FOLLOWUPS[segment]
    rows = c.execute(CUSTOMER_ACTIVITY + f"""
        SELECT id,email,registered,prior,submitted,succeeded,failed,last_task FROM customers
        WHERE {rule} ORDER BY {order} LIMIT :size OFFSET :offset
    """, dict(periods, size=CUSTOMER_PAGE_SIZE + 1, offset=(page - 1) * CUSTOMER_PAGE_SIZE)).fetchall()
    return dict(customers=[dict(r) for r in rows[:CUSTOMER_PAGE_SIZE]], more=len(rows) > CUSTOMER_PAGE_SIZE)


def valid_scope(dimension, scope):
    if not isinstance(scope, dict) or dimension not in LEVELS:
        return False
    preceding = LEVELS[:LEVELS.index(dimension)]
    # Each tab can start a path, but drilling down never skips a level.
    if not any(set(scope) == set(preceding[i:]) for i in range(len(preceding) + 1)):
        return False
    if dimension == "calls" and "kind" not in scope:
        return False
    return all(value is None or isinstance(value, str) and 0 < len(value) <= 250 for value in scope.values())


def period_bounds(days, today):
    return ((today - timedelta(days=days - 1)).isoformat(), (today + timedelta(days=1)).isoformat())


def model_calls(c, bounds, dimension=None, scope=None, *, records=False, before=None, billing_user=None):
    fields = ""
    if dimension:
        key, name, owner = DIMENSIONS[dimension]
        fields = f"{key} AS group_id, {name} AS group_name, {owner} AS owner,"
    joins = ""
    if dimension or scope:
        joins = """LEFT JOIN users u ON u.id=e.user_id
                   LEFT JOIN tasks t ON t.id=e.task_id
                   LEFT JOIN projects p ON p.id=t.project_id
                   LEFT JOIN users owner ON owner.id=p.user_id"""
    sql = f"""
        SELECT {fields} e.id,e.created_at,e.day,e.operation,e.state,e.reserved,e.input_tokens,e.output_tokens,
               r.input_rate,r.output_rate,r.fixed_fee
        FROM external_calls e LEFT JOIN model_call_rates r ON r.call_id=e.id
        {joins}
        WHERE e.day>=? AND e.day<? AND {MODEL_FILTER}
    """
    args = list(bounds)
    if billing_user is not None:
        sql += " AND e.user_id=?"
        args.append(billing_user)
    for level, value in (scope or {}).items():
        column = DIMENSIONS[level][0]
        if value is None:
            sql += f" AND {column} IS NULL"
        else:
            sql += f" AND {column} = ?"
            args.append(value)
    if records:
        if before:
            sql += " AND (e.created_at,e.id)<(?,?)"
            args.extend(before)
        sql += " ORDER BY e.created_at DESC,e.id DESC LIMIT ?"
        args.append(CALL_PAGE_SIZE + 1)
    return c.execute(sql, args)


def usage_for_call(row):
    responded = row['state'] == 'responded'
    inputs = row['input_tokens'] if responded else None
    outputs = row['output_tokens'] if responded else None
    estimate = estimated_microusd(inputs, outputs, row['input_rate'], row['output_rate'], row['fixed_fee'])
    return dict(calls=1, failed=int(row['state'] == 'failed'), reserved=row['reserved'],
                input_tokens=inputs, output_tokens=outputs, estimated=estimate, measured=int(estimate is not None))


def add_usage(target, usage):
    for key, value in usage.items():
        if value is not None:
            target[key] = (target.get(key) or 0) + value
        else:
            target.setdefault(key, None)


def model_costs(c, bounds, daily=None):
    models = {}
    for row in model_calls(c, bounds):
        usage = usage_for_call(row)
        model = models.setdefault(row['operation'], dict(operation=row['operation']))
        add_usage(model, usage)
        if daily is None:
            continue
        day = daily[row['day']]
        day['model_calls'] += 1
        day['model_failed'] += usage['failed']
        day['model_reserved'] += usage['reserved']
        day['measured'] += usage['measured']
        for source, field in (('estimated', 'model_estimated'), ('input_tokens', 'input_tokens'),
                              ('output_tokens', 'output_tokens')):
            if usage[source] is not None:
                day[field] = (day[field] or 0) + usage[source]
    for day in (daily or {}).values():
        if day['model_calls'] == 0:
            day.update(model_estimated=0, input_tokens=0, output_tokens=0)
    return sorted(models.values(), key=lambda m: (-m['reserved'], m['operation']))


def cost_order(item):
    return (item['estimated'] is None, -(item['estimated'] or 0), -item['reserved'])


def add_model_usage(total, operation, usage):
    add_usage(total, usage)
    model = total['models'].setdefault(operation, dict(operation=operation))
    add_usage(model, usage)


def finish_model_totals(total):
    total['models'] = sorted(total['models'].values(), key=lambda m: (*cost_order(m), m['operation']))
    return total


def cost_groups(c, bounds, dimension, page=1, search='', scope=None):
    groups = {}
    summary = dict(calls=0, measured=0, estimated=None, models={})
    term = search.strip().casefold()
    unknown = {'user': '无关联账号', 'project': '未关联项目', 'kind': '未关联任务'}
    for row in model_calls(c, bounds, dimension, scope):
        group_id, owner = row['group_id'], row['owner']
        label = row['group_name'] or unknown[dimension]
        operation = row['operation']
        usage = usage_for_call(row)
        if scope:
            add_model_usage(summary, operation, usage)
        if term and term not in (' '.join((label, owner or '', group_id or ''))).casefold():
            continue
        if group_id not in groups:
            groups[group_id] = dict(id=group_id, name=label, owner=owner, models={})
        add_model_usage(groups[group_id], operation, usage)

    ordered = sorted(groups.values(), key=lambda g: (*cost_order(g), g['name'], g['id'] or ''))
    pages = max(1, (len(ordered) + COST_PAGE_SIZE - 1) // COST_PAGE_SIZE)
    page = min(page, pages)
    visible = ordered[(page - 1) * COST_PAGE_SIZE:page * COST_PAGE_SIZE]
    result = dict(groups=[finish_model_totals(g) for g in visible], total=len(ordered), page=page, pages=pages)
    if scope:
        result['summary'] = finish_model_totals(summary)
    return result


def call_page(c, bounds, scope, before=None):
    rows = list(model_calls(c, bounds, scope=scope, records=True, before=before))
    records = []
    for row in rows[:CALL_PAGE_SIZE]:
        usage = usage_for_call(row)
        records.append(dict(id=row['id'], created_at=row['created_at'], operation=row['operation'],
                            state=row['state'], input_tokens=usage['input_tokens'],
                            output_tokens=usage['output_tokens'], estimated=usage['estimated']))
    cursor = [records[-1]['created_at'], records[-1]['id']] if len(rows) > CALL_PAGE_SIZE else None
    result = dict(records=records, next_cursor=cursor)
    if before is None:
        # The leaf has one task kind. Read its totals in the same snapshot as page one.
        summary = dict(calls=0, measured=0, estimated=None, models={})
        for row in model_calls(c, bounds, scope=scope):
            add_model_usage(summary, row['operation'], usage_for_call(row))
        result['summary'] = finish_model_totals(summary)
    return result


def overview(c, days, today=None):
    today = today or datetime.now(timezone.utc).date()
    bounds = period_bounds(days, today)
    daily = {}
    for offset in range(days):
        day = (today - timedelta(days=days - 1 - offset)).isoformat()
        daily[day] = dict(day=day, tasks=0, failed=0, members=0, active=0, calls=0,
                          reserved=0, charged=0, refunded=0, model_calls=0, model_failed=0,
                          input_tokens=None, output_tokens=None,
                          model_reserved=0, model_estimated=None, measured=0)

    states, kinds = Counter(), Counter()
    for row in c.execute("""
        SELECT substr(created_at,1,10) AS day, state, kind, count(*) AS n
        FROM tasks WHERE created_at>=? AND created_at<?
        GROUP BY day, state, kind
    """, bounds):
        n = row['n']
        daily[row['day']]['tasks'] += n
        if row['state'] == 'FAILED':
            daily[row['day']]['failed'] += n
        states[row['state']] += n
        kinds[row['kind']] += n

    for day, count in c.execute("""
        SELECT substr(created_at,1,10), count(*) FROM users
        WHERE created_at>=? AND created_at<? AND role!='admin'
        AND id NOT IN (SELECT user_id FROM demo_accounts) GROUP BY 1
    """, bounds):
        daily[day]['members'] = count
    for day, count in c.execute("""
        SELECT substr(t.created_at,1,10), count(DISTINCT t.user_id)
        FROM tasks t JOIN users u ON u.id=t.user_id
        WHERE t.created_at>=? AND t.created_at<? AND u.role!='admin'
        AND u.id NOT IN (SELECT user_id FROM demo_accounts) GROUP BY 1
    """, bounds):
        daily[day]['active'] = count

    for day, calls, reserved in c.execute("""
        SELECT day, count(*), sum(reserved) FROM external_calls
        WHERE day>=? AND day<? GROUP BY day
    """, bounds):
        daily[day].update(calls=calls, reserved=reserved)

    # SETTLE ledger entries have zero balance delta. The finished task holds
    # the final charge after partial refunds and cache hits.
    for day, amount in c.execute("""
        SELECT substr(updated_at,1,10), sum(cost) FROM tasks
        WHERE updated_at>=? AND updated_at<? AND state IN ('SUCCEEDED','PARTIAL') GROUP BY 1
    """, bounds):
        daily[day]['charged'] = amount or 0
    for day, amount in c.execute("""
        SELECT substr(created_at,1,10), sum(amount) FROM credit_ledger
        WHERE kind='REFUND' AND created_at>=? AND created_at<? GROUP BY 1
    """, bounds):
        daily[day]['refunded'] = amount or 0

    outputs = {}
    for key, table in (('analyses', 'analysis_outputs'), ('drafts', 'creation_outputs'),
                       ('covers', 'generated_images')):
        # Seeded demo analyses have no originating task.
        outputs[key] = c.execute(
            f'SELECT count(*) FROM {table} WHERE created_at>=? AND created_at<? AND task_id IS NOT NULL',
            bounds).fetchone()[0]
    models = model_costs(c, bounds, daily)
    periods = customer_periods(days, today)
    previous_models = model_costs(c, (periods['previous'], periods['start']))
    cutoff = min(datetime.now(timezone.utc).isoformat(), bounds[1])
    return dict(experience=experience.report(c,bounds,cutoff), models=models, start=bounds[0], end=today.isoformat(), daily=list(daily.values()),
                previous_models=previous_models, previous_start=periods['previous'],
                previous_end=(today-timedelta(days=days)).isoformat(), customers=customer_summary(c, periods),
                states=states, kinds=kinds, outputs=outputs)
