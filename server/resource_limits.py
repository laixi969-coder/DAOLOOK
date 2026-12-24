"""Server-owned bounds; checked inside write transactions, never trusted from forms."""
import os
import shutil
from .db import dumps

MAX_ASSETS_PER_TASK = 12
MAX_TEXT_CHARS = 100000
MAX_INPUT_BYTES = 120000
MAX_IMAGES = 6
MAX_OUTPUT_TOKENS = 8192


def validate_inputs(payload):
    assets = payload.get('asset_snapshot', [])
    if len(assets) > MAX_ASSETS_PER_TASK or len(payload.get('assets', [])) > MAX_ASSETS_PER_TASK:
        raise ValueError('一次最多选择 12 份资料')
    images = [a for a in assets if a.get('kind') == '图片']
    if len(images) > MAX_IMAGES:
        raise ValueError('一次最多选择 6 张图片')
    text = {k: v for k, v in payload.items() if k != 'asset_snapshot'}
    text['asset_snapshot'] = [a for a in assets if a.get('kind') != '图片']
    if len(dumps(text).encode()) > MAX_INPUT_BYTES:
        raise ValueError('本次文字资料合计过大，请精简到约 3 万中文字以内')


def usage(c, user=None):
    total = 0
    for table, column in (('question_observations','data'),('assets','content'),('reviews','note'),('project_reviewers','name'),('asset_trash','data'),('source_contents','data'),('creation_outputs','data'),
                          ('generated_images','data'),('creation_revisions','data'),('creation_readiness','confirmed_at'),('overseas_ideas','data'),
                          ('creation_results','data'),('overseas_searches','ids'),('analysis_outputs','data'),('creation_tracking','checklist')):
        where = ' JOIN projects p ON p.id=t.project_id WHERE p.user_id=?' if user else ''
        if table in ('creation_revisions','creation_readiness'):
            where = ' JOIN creation_outputs o ON o.id=t.creation_id JOIN projects p ON p.id=o.project_id WHERE p.user_id=?' if user else ''
        if table == 'analysis_outputs':
            where = ' JOIN source_contents s ON s.id=t.source_id JOIN projects p ON p.id=s.project_id WHERE p.user_id=?' if user else ''
        total += c.execute(f'SELECT COALESCE(SUM(length(CAST(t.{column} AS BLOB))),0) FROM {table} t'+where,
                           (user,) if user else ()).fetchone()[0]
    total += c.execute('SELECT COALESCE(SUM(length(CAST(payload AS BLOB))+COALESCE(length(CAST(result AS BLOB)),0)+COALESCE(length(CAST(error AS BLOB)),0)),0) FROM tasks'+(' WHERE user_id=?' if user else ''),
                       (user,) if user else ()).fetchone()[0]
    for table, size, parent in (
        ('pack_sources', 'COALESCE(length(t.content),0)+length(CAST(t.origins AS BLOB))', ''),
        ('pack_plans', 'length(CAST(t.data AS BLOB))', ''),
        ('pack_versions', 'COALESCE(length(t.bytes),0)+length(CAST(t.extra AS BLOB))', ''),
        ('pack_orders', 'length(CAST(t.data AS BLOB))', ''),
        ('pack_events', 'length(CAST(t.data AS BLOB))', ''),
        ('video_remakes', 'length(CAST(t.data AS BLOB))', ''),
        ('remake_actors', 'length(t.photo)+COALESCE(length(t.voice),0)', ''),
        ('remake_media', 'length(t.bytes)', ' JOIN video_remakes w ON w.id=t.remake_id'),
        ('remake_segments', 'COALESCE(length(t.clip),0)', ' JOIN video_remakes w ON w.id=t.remake_id'),
    ):
        owner = ('w' if parent else 't') + '.project_id'
        scope = (f' JOIN projects p ON p.id={owner} WHERE p.user_id=?') if user else ''
        total += c.execute(f'SELECT COALESCE(SUM({size}),0) FROM {table} t'+parent+scope,
                           (user,) if user else ()).fetchone()[0]
    catalog_scope = (' JOIN personal_model_platforms p ON p.id=t.provider_id WHERE p.user_id=?'
                     if user else '')
    total += c.execute('SELECT COALESCE(SUM(length(CAST(t.models AS BLOB))),0) FROM platform_catalogs t'
                       + catalog_scope, (user,) if user else ()).fetchone()[0]
    return total


def check_storage(c, user, extra=0):
    from . import db as database
    if shutil.disk_usage(os.path.dirname(os.path.abspath(database.DB_PATH))).free < int(os.environ.get('DAOLOOK_MIN_FREE_BYTES', 128*1024*1024)):
        raise ValueError('存储空间不足，请联系管理员；未提交新任务')
    if user is not None and usage(c, user) + extra > int(os.environ.get('DAOLOOK_USER_STORAGE_BYTES',100*1024*1024)):
        raise ValueError('账号资料存储额度已满，请清理资料或联系管理员')
    if usage(c) + extra > int(os.environ.get('DAOLOOK_TOTAL_STORAGE_BYTES',1024*1024*1024)):
        raise ValueError('服务存储额度已满，请联系管理员')


def check_asset_capacity(c, user):
    count = c.execute('SELECT COUNT(*) FROM assets a JOIN projects p ON p.id=a.project_id WHERE p.user_id=?',
                      (user,)).fetchone()[0]
    if count >= 500:
        raise ValueError('账号最多保存 500 份资料，请先清理')
