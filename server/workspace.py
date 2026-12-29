"""Bounded project reads with stable keyset cursors and lazy private media."""
import base64
import datetime
import json
import os
import statistics
from zoneinfo import ZoneInfo
from . import result_imports, workbench
from .db import db
from .ranking import score
from . import catalog, delivery_metrics, draft_sources, editing, production

COLLECTIONS={'sources':'source_contents','creations':'creation_outputs','assets':'assets','images':'generated_images'}


def source_view(c,row):
    value=dict(row)
    value['data']=json.loads(value['data'])
    if value['data'].get('kind')!='brief':
        value['ranking']=score(value['data'])
        value['classification']=catalog.classify(value['data'])
        value['selection_reasons']=catalog.evidence(value['data'],value['ranking'])
        analysis=c.execute('SELECT data FROM analysis_outputs WHERE source_id=? ORDER BY created_at DESC LIMIT 1',(value['id'],)).fetchone()
        value['analysis']=json.loads(analysis[0]) if analysis else {}
    return value


def creation_view(c,row,review_facts=False,source_versions=None):
    value=dict(row);ident=value['id']
    value['data']=json.loads(value['data'])
    value['revision']=c.execute('SELECT COALESCE(MAX(revision),0) FROM creation_revisions WHERE creation_id=?',(ident,)).fetchone()[0]
    value['source_digest'] = draft_sources.signature(c, ident, row['project_id'], row['task_id'], source_versions)
    ready=c.execute('SELECT confirmed_at,source_digest FROM creation_readiness WHERE creation_id=? AND revision=?',(ident,value['revision'])).fetchone()
    value['readiness_stale'] = bool(ready and ready['source_digest'] != value['source_digest'])
    value['ready_at']=ready['confirmed_at'] if ready and not value['readiness_stale'] else None
    choice = c.execute("SELECT picked_at FROM batch_choices WHERE project_id=? AND batch=? AND creation_id=?",
                       (row["project_id"], row["task_id"] or ident, ident)).fetchone()
    value["picked_at"] = choice[0] if choice else None
    value['tracking']=production.row_view(c.execute('SELECT * FROM creation_tracking WHERE creation_id=?',(ident,)).fetchone(), result_imports.binding(c,ident))
    results=c.execute('SELECT data,updated_at FROM creation_results WHERE creation_id=?',(ident,)).fetchone()
    result_data = json.loads(results[0]) if results else {}
    value['results'] = {**result_data, 'recorded_at': results[1]} if production.has_results(result_data) else {}
    if 'windows' in value['results']:
        value['results']['windows'] = production.current_windows(value['results'],value['tracking'].get('published_at'))
    unpublished = value['tracking']['status'] != 'published'
    if unpublished and (value['readiness_stale'] or review_facts or ready or editing.checks_expired(value['data'])):
        platform = c.execute('SELECT platform FROM source_contents WHERE id=?', (row['source_id'],)).fetchone()
        if platform:
            value['data'] = editing.with_current_facts(c, ident, row['project_id'], value['data'], platform[0], value['revision'])
            if ready and (value['data'].get('quality') or {}).get('blockers'):
                value['readiness_stale'] = True
                value['ready_at'] = None
    # A revision must not inherit the generated copy's recommendation.
    review = value["data"].pop("platform_review", None)
    if review and not value["revision"] and unpublished and not value["data"].get("quality", {}).get("blockers"):
        value["platform_review"] = review
    return value


def image_view(row, project):
    value = dict(row)
    value['data'] = json.loads(value['data']) if isinstance(value['data'], str) else dict(value['data'])
    url = value['data'].get('url', '')
    # Historical provider URLs stay navigable without a cross-origin fetch. Inline
    # media remains private and is only read when the browser displays/exports it.
    if not isinstance(url, str) or not url.startswith('https://') or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        url = f"/api/media/images/{value['id']}?project_id={project}"
    value['data']['url'] = url
    return value


def stats(project):
    """生产看板统计（PRD 9.5）：全项目口径，不受工作区分页影响。

    方向配比按稿件 data.direction 原值统计；效果合计只统计正式稿件
    （演示稿不进入效果数字，与看板原口径一致）。
    """
    with db() as c:
        c.execute('BEGIN')
        rows = c.execute(
            "SELECT s.platform AS platform,o.data AS data,o.created_at AS created_at,"
            "CASE WHEN julianday(k.published_at)>julianday('now') THEN 'draft' ELSE k.status END AS status,"
            "k.published_at,k.account_id,f.data AS result,o.task_id,t.created_at AS submitted_at,"
            "v.first_confirmed_at,b.traffic_type,a.name AS account_name FROM creation_outputs o "
            "JOIN source_contents s ON s.id=o.source_id "
            "LEFT JOIN creation_tracking k ON k.creation_id=o.id "
            "LEFT JOIN publication_bindings b ON b.creation_id=o.id AND b.account_id=k.account_id "
            "LEFT JOIN assets a ON a.id=k.account_id AND a.project_id=o.project_id AND a.kind='账号' "
            "LEFT JOIN creation_results f ON f.creation_id=o.id "
            "LEFT JOIN tasks t ON t.id=o.task_id LEFT JOIN creation_readiness v ON v.creation_id=o.id "
            "WHERE o.project_id=? AND o.deleted_at IS NULL",
            (project,),
        ).fetchall()
        cohort = delivery_metrics.project_report(c, project)
    timezone = ZoneInfo(os.environ.get('DAOLOOK_DISPLAY_TIMEZONE', 'Asia/Shanghai'))
    today = datetime.datetime.now(timezone).date()
    value = {
        "today": 0,
        "directions": {},
        "published": 0,
        "total": len(rows),
        "results": {"recorded": 0, "views": 0, "leads": 0, "orders": 0},
        "metric_counts": {"views": 0, "leads": 0, "orders": 0},
        "delivery": {"formal": 0, "published": 0},
        "account_published": {},
        "cohort": cohort,
    }
    first_ready, groups, by_account = {}, {}, {}
    for row in rows:
        data = json.loads(row["data"])
        try:
            created = datetime.datetime.fromisoformat(row["created_at"])
        except (TypeError, ValueError):
            created = None
        if created is not None and created.tzinfo is None:
            created = created.replace(tzinfo=datetime.timezone.utc)
        if created is not None and created.astimezone(timezone).date() == today:
            value["today"] += 1
        direction = data.get("direction")
        if isinstance(direction, str) and direction.strip() and row["platform"] in ("xhs", "douyin"):
            platform = value["directions"].setdefault(row["platform"], {})
            key = direction.strip()
            platform[key] = platform.get(key, 0) + 1
        if row["status"] == "published":
            value["published"] += 1
            if row['account_id']:
                counts = value['account_published']
                counts[row['account_id']] = counts.get(row['account_id'],0) + 1
        if data.get("demo"):
            continue
        delivery = value['delivery']
        delivery['formal'] += 1
        confirmed = production.moment(row['first_confirmed_at'])
        submitted = production.moment(row['submitted_at'])
        if confirmed and submitted:
            elapsed = (confirmed - submitted).total_seconds()
            if elapsed >= 0:
                task = row['task_id']
                first_ready[task] = min(elapsed, first_ready.get(task,elapsed))
        if row['status'] != 'published':
            continue
        delivery['published'] += 1
        if row["result"]:
            result = json.loads(row["result"])
            windows = production.current_windows(result, row['published_at'])
            for period, snapshot in windows.items():
                platform, goal = data.get('target_platform') or row['platform'], data.get('goal')
                production.add_goal_window(groups, platform, goal, period, snapshot)
                key = (row['account_id'], row['account_name'], row['traffic_type'] or 'unknown')
                production.add_goal_window(by_account.setdefault(key, {}), platform, goal, period, snapshot)
            known = [k for k in ("views", "leads", "orders") if type(result.get(k)) is int]
            if known or type(result.get('spend')) in (int, float) or windows:
                value["results"]["recorded"] += 1
                for key in known:
                    value["metric_counts"][key] += 1
                    value["results"][key] += result[key]
    value['delivery'].update(confirmed_batches=len(first_ready), first_ready_seconds=statistics.median(first_ready.values()) if first_ready else None)
    value['goal_windows'] = sorted(groups.values(), key=lambda g:(g['platform'],g['goal'],production.WINDOWS[g['window']]))
    value['account_goal_windows'] = sorted(
        ({**group, 'account_id': account_id, 'account_name': name, 'traffic_type': traffic}
         for (account_id, name, traffic), metrics in by_account.items() for group in metrics.values()),
        key=lambda g: (g['account_name'] or '', g['account_id'] or '', g['traffic_type'], g['platform'],
                       g['goal'], production.WINDOWS[g['window']]),
    )
    return value


def page(project,raw='',limit=25):
    if type(limit) is not int or not 1<=limit<=50:raise ValueError('每页数量需为 1–50')
    cursors={}
    if raw:
        try:
            if len(raw)>2000:raise ValueError()
            cursors=json.loads(base64.urlsafe_b64decode(raw+'='*(-len(raw)%4)))
            if not isinstance(cursors,dict) or set(cursors)-set(COLLECTIONS):raise ValueError()
            for value in cursors.values():
                if value is not False and (not isinstance(value,list) or len(value)!=2 or any(not isinstance(v,str) or len(v)>100 for v in value)):raise ValueError()
        except Exception:raise ValueError('分页游标无效')
    result={name:[] for name in (*COLLECTIONS,'briefs')};next_cursors={};more=False
    with db() as c:
        c.execute('BEGIN')
        source_versions = {}
        for name,table in COLLECTIONS.items():
            previous=cursors.get(name)
            if previous is False:
                next_cursors[name]=False;continue
            query=f'SELECT * FROM {table} WHERE project_id=?'
            if name=='assets':
                query="SELECT id,project_id,name,kind,CASE WHEN kind='图片' THEN '' ELSE substr(content,1,1000) END AS content,length(content)>1000 AND kind!='图片' AS content_truncated,created_at FROM assets WHERE project_id=?"
            if name=='images':
                query="SELECT id,project_id,creation_id,json_set(data,'$.url',CASE WHEN substr(json_extract(data,'$.url'),1,8)='https://' THEN json_extract(data,'$.url') ELSE '' END) AS data,task_id,created_at FROM generated_images WHERE project_id=?"
            values=[project]
            if name=='creations':query+=' AND deleted_at IS NULL'
            if previous:
                query+=' AND (created_at,id)<(?,?)';values.extend(previous)
            query+=' ORDER BY created_at DESC,id DESC LIMIT ?';values.append(limit+1)
            rows=c.execute(query,values).fetchall()
            has_more=len(rows)>limit;rows=rows[:limit]
            next_cursors[name]=[rows[-1]['created_at'],rows[-1]['id']] if has_more else False
            more=more or has_more
            for row in rows:
                if name=='sources':
                    value=source_view(c,row)
                    result['briefs' if value['data'].get('kind')=='brief' else 'sources'].append(value)
                    continue
                if name=='creations':value=creation_view(c,row,source_versions=source_versions)
                else:value=dict(row)
                if name=='assets' and value['kind']=='图片':
                    value['content']=f"/api/media/assets/{value['id']}?project_id={project}"
                if name=='images':
                    value=image_view(row,project)
                result[name].append(value)
        if not raw:
            result['workbench'] = workbench.dashboard(c, project)
            result['feedback_accounts'] = result_imports.account_summary(c, project)
        if result['assets']:
            placeholders=','.join('?'*len(result['assets']))
            by_asset={}
            for row in c.execute(
                f"SELECT f.asset_id,f.category,f.fact,f.quote,f.demo,f.updated_at FROM asset_facts f "
                f"JOIN assets a ON a.id=f.asset_id AND a.kind NOT IN ('图片','禁用词') AND instr(a.content,f.quote)>0 "
                f"WHERE f.project_id=? AND f.asset_id IN ({placeholders})",
                [project,*[a['id'] for a in result['assets']]],
            ):
                by_asset.setdefault(row['asset_id'],[]).append(
                    {'category':row['category'],'fact':row['fact'],'quote':row['quote'],'demo':bool(row['demo']),'updated_at':row['updated_at']})
            for value in result['assets']:
                value['facts']=by_asset.get(value['id'],[])
    result['pagination']={'more':more,'cursor':base64.urlsafe_b64encode(json.dumps(next_cursors).encode()).decode().rstrip('=') if more else None,'limit':limit}
    result['stats']=stats(project)
    return result
