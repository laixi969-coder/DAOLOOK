"""内容生产线（PRD 9.5）：稿件工序、发布账号与第一小时评论清单。

不回填平台数据、不给投放建议：点击率等数据由用户在平台后台查看。
"""

import datetime
import json
import os
from zoneinfo import ZoneInfo

STATUSES = ("draft", "published")
CHECKLIST = ("pinned", "knowledge", "atmosphere")
WINDOWS = {"24h": 24, "7d": 168, "30d": 720}
METRICS = ("views", "leads", "orders", "spend")


def moment(value):
    if not value:
        return None
    try:
        dt = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (ValueError, AttributeError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=ZoneInfo(os.environ.get('DAOLOOK_DISPLAY_TIMEZONE','Asia/Shanghai')))


def current_windows(result, published_at):
    return {period: entry for period, entry in result.get('windows', {}).items()
            if period in WINDOWS and published_at and entry.get('published_at') == published_at}


def has_results(result):
    """Legacy blank saves are inert. A measured zero and a customer note are meaningful."""
    return bool((result.get('note') or '').strip()) or any(
        entry.get(key) is not None
        for entry in (result, *result.get('windows', {}).values()) for key in METRICS
    )


def locked(c, ident):
    if c.execute("SELECT 1 FROM creation_tracking WHERE creation_id=? AND status='published'", (ident,)).fetchone():
        return True
    row = c.execute("SELECT data FROM creation_results WHERE creation_id=?", (ident,)).fetchone()
    return bool(row and has_results(json.loads(row[0])))


def publication_time(value):
    if not isinstance(value, str):
        raise ValueError("发布时间格式不正确")
    stamp = moment(value)
    if stamp is None:
        raise ValueError("发布时间格式不正确")
    if stamp > datetime.datetime.now(datetime.timezone.utc):
        raise ValueError("发布时间不能晚于现在，请核对日期和时区")
    return value if datetime.datetime.fromisoformat(value.replace('Z', '+00:00')).tzinfo else stamp.isoformat()


def merge_result(previous, values, period, published_at, stamp):
    """A fixed window is a cumulative snapshot for one publication. Never add overlapping snapshots."""
    note = values.get('note') or previous.get('note', '')
    if period == 'lifetime':
        return {**previous, **values, 'note': note}
    if not isinstance(period, str) or period not in WINDOWS:
        raise ValueError('请选择有效的观察期')
    published = moment(published_at)
    if not published or moment(stamp) - published < datetime.timedelta(hours=WINDOWS[period]):
        raise ValueError('请先标记发布时间，并在该观察期结束后填写')
    windows = dict(previous.get('windows', {}))
    original = current_windows(previous, published_at).get(period, {})
    metrics = {key:values[key] for key in METRICS if key in values}
    if metrics:
        windows[period] = {**original, **metrics, 'published_at': published_at, 'recorded_at': stamp}
    return {**previous, 'windows': windows, 'note': note}


def add_goal_window(groups, platform, goal, period, snapshot):
    metric = {'reach':'views', 'leads':'leads', 'sales':'orders'}.get(goal)
    count = snapshot.get(metric)
    if type(count) is not int:
        return
    group = groups.setdefault((platform,goal,period), {
        'platform':platform, 'goal':goal, 'window':period, 'posts':0, 'total':0,
        'paired_posts':0, 'paired_views':0, 'paired_actions':0,
    })
    group['posts'] += 1
    group['total'] += count
    views = snapshot.get('views')
    if type(views) is int and views > 0:
        group['paired_posts'] += 1
        group['paired_views'] += views
        group['paired_actions'] += count


def clean_checklist(value):
    if not isinstance(value, dict):
        raise ValueError("清单格式不正确")
    return {k: bool(value.get(k)) for k in CHECKLIST}


def row_view(row, binding=None):
    if not row:
        return {"status": "draft", "checklist": {}}
    when = moment(row["published_at"])
    future = when and when > datetime.datetime.now(datetime.timezone.utc)
    return {
        "status": "draft" if future else row["status"],
        "account_id": row["account_id"],
        **({k: binding[k] for k in ('platform', 'post_id', 'revision', 'traffic_type')} if binding and row['account_id']==binding['account_id'] else {}),
        "published_at": row["published_at"],
        "published_revision": row["published_revision"],
        "pack_version": row["pack_version"],
        "checklist": json.loads(row["checklist"] or "{}"),
        "updated_at": row["updated_at"],
    }
