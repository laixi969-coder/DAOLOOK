"""First-party, per-lane adoption. Never store the sample inputs or client IP."""
import re
from .db import db, now

LANES = ("discover", "overseas", "remakes")


def initialize(c):
    c.executescript("""
        CREATE TABLE IF NOT EXISTS first_visits(
            lane TEXT NOT NULL, visitor TEXT NOT NULL, cohort TEXT NOT NULL,
            account TEXT REFERENCES users(id) ON DELETE CASCADE,
            visited TEXT NOT NULL, tried TEXT, started TEXT, submitted TEXT,
            PRIMARY KEY(lane,visitor));
        CREATE INDEX IF NOT EXISTS visits_account ON first_visits(account,lane);
        CREATE INDEX IF NOT EXISTS visits_period ON first_visits(visited);
        CREATE TABLE IF NOT EXISTS handoffs(
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            target TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL,
            lane TEXT NOT NULL, task_id TEXT, delivered TEXT NOT NULL, formal INTEGER NOT NULL,
            PRIMARY KEY(project_id,target,revision,digest));
        CREATE INDEX IF NOT EXISTS handoffs_owner ON handoffs(user_id,formal,delivered);
    """)


def record(user, data):
    lane, event, token = data.get("lane"), data.get("event"), data.get("visitor")
    if (lane not in LANES or event not in ("visit", "try", "own")
            or not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token)):
        raise ValueError("体验记录无效")
    stamp = now()
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        guest = "guest:" + token
        # A signed-in visit can complete the anonymous journey only after a deliberate hand-off.
        if user:
            c.execute("""UPDATE first_visits SET account=? WHERE visitor=? AND lane=? AND account IS NULL
                         AND started IS NOT NULL AND julianday(?)-julianday(visited) BETWEEN 0 AND 7""",
                      (user, guest, lane, stamp))
        visitor = "user:" + user if user else guest
        c.execute("""INSERT INTO first_visits(lane,visitor,cohort,account,visited) VALUES(?,?,?,?,?)
                     ON CONFLICT(lane,visitor) DO NOTHING""",
                  (lane, visitor, "member" if user else "guest", user, stamp))
        if event != "visit":
            column = "tried" if event == "try" else "started"
            c.execute(f"UPDATE first_visits SET {column}=? WHERE lane=? AND visitor=? AND {column} IS NULL",
                      (stamp, lane, visitor))


def admitted(c, user, kind, payload):
    if kind not in ("original", "create", "remake_analyze"):
        return
    lane = ("remakes" if kind == "remake_analyze" else
            "overseas" if kind == "original" and payload.get("brief", {}).get("platform") not in ("xhs","douyin") else "discover")
    c.execute("UPDATE first_visits SET submitted=? WHERE lane=? AND account=? AND submitted IS NULL",
              (now(), lane, user))


def report(c, bounds, as_of):
    visits = [dict(r) for r in c.execute("""
        SELECT lane,cohort,count(*) AS visits,
          count(CASE WHEN julianday(tried)-julianday(visited) BETWEEN 0 AND 7 THEN 1 END) AS trials,
          count(CASE WHEN julianday(started)-julianday(visited) BETWEEN 0 AND 7 THEN 1 END) AS starts,
          count(CASE WHEN julianday(?)-julianday(visited)>=7 THEN 1 END) AS mature,
          count(CASE WHEN julianday(?)-julianday(visited)>=7
            AND julianday(submitted)-julianday(visited) BETWEEN 0 AND 7 THEN 1 END) AS converted
        FROM first_visits WHERE visited>=? AND visited<? GROUP BY lane,cohort ORDER BY lane,cohort
    """, (as_of, as_of, *bounds))]
    # An unrelated task, a demo, or finishing the same video is not reuse.
    reuse = [dict(r) for r in c.execute("""
        WITH first AS (
          SELECT *,row_number() OVER (PARTITION BY user_id ORDER BY delivered,target) AS n
          FROM handoffs WHERE formal=1
        )
        SELECT h.lane,count(*) AS mature,sum(EXISTS(
          SELECT 1 FROM tasks t
          WHERE t.user_id=h.user_id AND t.project_id=h.project_id AND t.created_at>h.delivered
          AND julianday(t.created_at)-julianday(h.delivered) BETWEEN 0 AND 7
          AND json_extract(t.payload,'$.execution_mode')='live' AND (
            (t.kind IN ('create','original') AND h.lane!='remakes' AND (
              json_extract(t.payload,'$.source_id')=json_extract(src.payload,'$.source_id')
              OR EXISTS (SELECT 1 FROM json_each(src.payload,'$.assets') a JOIN json_each(t.payload,'$.assets') b ON a.value=b.value)))
            OR (h.lane='remakes' AND t.kind IN ('remake_board','remake_render') AND EXISTS(
              SELECT 1 FROM video_remakes v WHERE v.id=json_extract(t.payload,'$.remake_id')
              AND v.project_id=h.project_id AND json_extract(v.data,'$.variant_of')=h.target))
          ))) AS reused
        FROM first h LEFT JOIN tasks src ON src.id=h.task_id
        WHERE h.n=1 AND h.delivered>=? AND h.delivered<? AND julianday(?)-julianday(h.delivered)>=7
        GROUP BY h.lane ORDER BY h.lane
    """, (*bounds, as_of))]
    return {"visits": visits, "reuse": reuse}
