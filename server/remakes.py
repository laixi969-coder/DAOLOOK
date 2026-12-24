"""Project-owned reference videos, reusable actors and the three-stage remake workflow."""
import base64
import hashlib
import json
import re
import tempfile
import urllib.parse
from pathlib import Path

from . import adapters, remake_media as media, remake_models as models, remake_motion, remake_package, resource_limits, spending
from .db import db, dumps, ledger, now, setting, uid

RESOURCES = Path(__file__).parent / 'resources' / 'remake'
TERMINAL = ('SUCCEEDED', 'PARTIAL', 'FAILED', 'CANCELLED')
STAGES = {'remake_analyze': 'source', 'remake_board': 'analyzed', 'remake_render': 'board'}
NEXT = {'remake_analyze': 'analyzed', 'remake_board': 'board', 'remake_render': 'complete'}
SAMPLE_ACTOR = 'example'
SOURCE_ACTOR = 'source'
PUBLIC_SLOTS = re.compile(r'original|final|garment|(?:frame|board|motion)-[0-5]')


def row_for(c, project, ident, *, deleting=False):
    row = c.execute('SELECT * FROM video_remakes WHERE id=? AND project_id=?', (ident, project)).fetchone()
    if not row:
        raise ValueError('这份视频复刻不存在或不属于当前项目')
    data = json.loads(row['data'])
    if not deleting and data.get('pack_version'):
        from . import pack_jobs
        version = pack_jobs.version(c, data['pack_project'], data['pack_creation'], data['pack_version'], 'deliver', False)
        pack_jobs.check_attachment(c, data['pack_project'], data['pack_creation'], version)
    return row


def last_task(c, row):
    if row['task_id']:
        task = c.execute('SELECT id,kind,state,error,result FROM tasks WHERE id=?', (row['task_id'],)).fetchone()
        if task:
            return {**dict(task), 'result': json.loads(task['result'] or '{}')}
    return None


def editable(c, project, ident, revision, *, deleting=False):
    row = row_for(c, project, ident, deleting=deleting)
    task = last_task(c, row)
    if task and task['state'] not in TERMINAL:
        raise ValueError('这份作品正在处理中，请等待当前任务结束')
    if type(revision) is not int or row['revision'] != revision:
        raise ValueError('作品版本已更新，请刷新后重试')
    return row


def save_blob(c, ident, slot, raw):
    c.execute('INSERT OR REPLACE INTO remake_media VALUES (?,?,?)', (ident, slot, raw))


def blob(ident, slot):
    with db() as c:
        row = c.execute('SELECT bytes FROM remake_media WHERE remake_id=? AND slot=?', (ident, slot)).fetchone()
    if not row:
        raise ValueError('分镜素材缺失，请重新准备作品')
    return row[0]


def check_capacity(c, project):
    if c.execute('SELECT COUNT(*) FROM video_remakes WHERE project_id=?', (project,)).fetchone()[0] >= 150:
        raise ValueError('项目最多保存 150 份视频复刻，请先删除旧作品')


def create(user, project, args, upload=None):
    mode = setting('mode')
    title = str(args.get('title') or '视频复刻').strip()[:140] or '视频复刻'
    data = {'transcript': str(args.get('transcript') or '').strip()[:12000]}
    if upload is not None:
        if not 12 <= len(upload) <= media.MAX_BYTES or upload[4:8] != b'ftyp':
            raise ValueError('请上传 25 MB 以内的有效 MP4 文件')
        data['origin'] = 'upload'
    elif args.get('sample') is True and mode == 'demo':
        data['origin'], title = 'sample', '四个镜头看外套搭配'
    else:
        if mode == 'demo':
            raise ValueError('演示模式可上传本地原片或体验示例；分享链接解析需启用真实服务')
        text = models.required_text(args.get('url'), '原片链接', 3000)
        match = re.search(r'https?://[^\s<>"]+', text)
        if not match:
            raise ValueError('请粘贴原片分享链接或 HTTPS 视频直链')
        url = match.group().rstrip('，。；！）)')
        direct = urllib.parse.urlsplit(url).path.lower().endswith('.mp4')
        if direct:
            adapters.public_https_url(url)
        else:
            adapters.platform(url)
        data.update(origin='direct' if direct else 'share', url=url)
    ident = uid()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        check_capacity(c, project)
        resource_limits.check_storage(c, user, len(upload or b'') + len(dumps(data).encode()))
        c.execute('INSERT INTO video_remakes VALUES (?,?,?,?,?,?,?,?,?)',
                  (ident, project, title, mode, 'source', 0, dumps(data), None, now()))
        if upload is not None:
            save_blob(c, ident, 'upload', upload)
    return ident


def variant(user, project, ident, args):
    token = args.get('request_id')
    if not isinstance(token, str) or not re.fullmatch(r'[a-f0-9]{32}', token):
        raise ValueError('创建新版本需要有效的请求编号')
    variant_id = hashlib.sha256(f'{user}/{project}/{ident}/{token}'.encode()).hexdigest()[:32]
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row_for(c, project, ident)
        if c.execute('SELECT 1 FROM video_remakes WHERE project_id=? AND id=?',(project,variant_id)).fetchone():
            return variant_id
        row = editable(c, project, ident, args.get('revision'))
        if row['stage'] not in ('board','complete'):
            raise ValueError('准备好人物分镜后就能制作新版本')
        if row['mode'] != setting('mode'):
            raise ValueError('请在作品原来的运行模式中制作新版本')
        check_capacity(c, project)
        data = json.loads(row['data'])
        root = data.get('variant_root',ident)
        base = data.get('variant_title',row['title'])
        version = 1 + c.execute("SELECT COALESCE(MAX(json_extract(data,'$.variant_number')),1) FROM video_remakes "
                                "WHERE project_id=? AND json_extract(data,'$.variant_root')=?",(project,root)).fetchone()[0]
        for key in ('output_motion','sound','use_motion'):
            data.pop(key, None)
        data.update(variant_root=root, variant_of=ident, variant_title=base, variant_number=version)
        c.execute('INSERT INTO video_remakes VALUES (?,?,?,?,?,?,?,?,?)',
                  (variant_id,project,base[:125]+f' · 版本 {version}',row['mode'],'board',0,dumps(data),None,now()))
        c.execute("INSERT INTO shot_marks SELECT ?,0,shot,status FROM shot_marks WHERE work=? AND revision=? AND status='changes'",
                  (variant_id, ident, row['revision']))
        c.execute("INSERT INTO remake_media SELECT ?,slot,bytes FROM remake_media WHERE remake_id=? AND "
                  "(slot IN ('original','garment') OR slot GLOB 'frame-[0-5]' OR slot GLOB 'board-[0-5]' "
                  "OR slot GLOB 'motion-[0-5]' OR slot GLOB 'plate-[0-5]')", (variant_id, ident))
        resource_limits.check_storage(c, user)
    return variant_id


def list_works(project):
    with db() as c:
        works = [dict(r) for r in c.execute('SELECT id,title,mode,stage,updated_at FROM video_remakes '
            'WHERE project_id=? ORDER BY updated_at DESC,id DESC LIMIT 150', (project,))]
        actors = [dict(r) for r in c.execute("SELECT id,name,(voice IS NOT NULL OR voice_uri!='') AS has_voice "
            "FROM remake_actors WHERE project_id=? ORDER BY name,id", (project,))]
        photos = [dict(r) for r in c.execute("SELECT id,name FROM assets WHERE project_id=? AND kind='图片' "
            "ORDER BY created_at DESC LIMIT 500", (project,))]
    return {'works': works, 'actors': actors, 'photos': photos}


def detail(project, ident):
    with db() as c:
        c.execute('BEGIN')
        row = row_for(c, project, ident)
        data = json.loads(row['data'])
        from .workbench import marks
        costs = [dict(r) for r in c.execute("""
            SELECT t.id,t.kind,t.state,t.created_at,t.cost,group_concat(l.kind) AS entries
            FROM tasks t LEFT JOIN credit_ledger l ON l.task_id=t.id
            WHERE t.project_id=? AND t.kind IN ('remake_analyze','remake_board','remake_render')
            AND json_extract(t.payload,'$.remake_id')=? GROUP BY t.id ORDER BY t.created_at DESC LIMIT 100
        """, (project, ident))]
        return {'costs': costs, 'marks': marks(c,row), 'id': ident, 'title': row['title'], 'mode': row['mode'], 'stage': row['stage'],
                'revision': row['revision'], 'task': last_task(c, row), **data}


def asset_uri(value):
    if not value:
        return ''
    if not isinstance(value, str) or not re.fullmatch(r'(?:asset://)?[a-zA-Z0-9_-]{1,160}', value.strip()):
        raise ValueError('请填写方舟素材库中的有效素材 ID')
    return 'asset://' + value.strip().removeprefix('asset://')


def create_actor(user, project, data):
    name = models.required_text(data.get('name'), '人物名称', 80)
    portrait_uri, voice_uri = asset_uri(data.get('portrait_uri')), asset_uri(data.get('voice_uri'))
    with db() as c:
        row = c.execute("SELECT content FROM assets WHERE id=? AND project_id=? AND kind='图片'",
                        (data.get('asset_id'), project)).fetchone()
    if not row:
        raise ValueError('请选择当前项目的人物照片')
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        photo = media.photo(folder, base64.b64decode(row[0].split(',', 1)[-1], validate=True), 'actor')
        voice = None
        if data.get('voice'):
            if voice_uri:
                raise ValueError('请在声音样本和方舟声音素材中选择一项')
            match = re.fullmatch(r'data:audio/(wav|x-wav|wave|mpeg|mp3);base64,([A-Za-z0-9+/=]+)', data['voice'])
            if not match:
                raise ValueError('声音样本需为 WAV 或 MP3')
            voice = media.voice_sample(folder, base64.b64decode(match[2], validate=True),
                                       'mp3' if match[1] in ('mpeg', 'mp3') else 'wav')
    ident = uid()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT count(*) FROM remake_actors WHERE project_id=?', (project,)).fetchone()[0] >= 100:
            raise ValueError('项目人物数量已达 100，请先删除不用的形象')
        resource_limits.check_storage(c, user, len(photo)+len(voice or b''))
        c.execute('INSERT INTO remake_actors VALUES (?,?,?,?,?,?,?)',
                  (ident, project, name, photo, voice, portrait_uri, voice_uri))
    return ident


def actor_for(c, project, ident, demo=False):
    if ident == SOURCE_ACTOR:
        return {'id': ident, 'name': '原片人物', 'photo': None, 'voice': None, 'portrait_uri': '', 'voice_uri': ''}
    if demo and ident == SAMPLE_ACTOR:
        return {'id': ident, 'name': '阿栗 · 示例角色', 'photo': (RESOURCES/'example-0.jpg').read_bytes(),
                'voice': None, 'portrait_uri': '', 'voice_uri': ''}
    row = c.execute('SELECT * FROM remake_actors WHERE id=? AND project_id=?', (ident, project)).fetchone()
    if not row:
        raise ValueError('请选择当前项目的出镜人物')
    return dict(row)


def delete_actor(project, ident):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT 1 FROM video_remakes w LEFT JOIN tasks t ON w.task_id=t.id WHERE w.project_id=? "
                     "AND (json_extract(w.data,'$.actor_id')=? OR (json_extract(t.payload,'$.actor_id')=? "
                     "AND t.state NOT IN ('SUCCEEDED','FAILED','PARTIAL','CANCELLED')))", (project, ident, ident)).fetchone():
            raise ValueError('此人物仍用于已保存的复刻，请先移除对应作品')
        if not c.execute('DELETE FROM remake_actors WHERE id=? AND project_id=?', (ident, project)).rowcount:
            raise ValueError('人物形象不存在')


def board_prefix(actor_id, garment_hash):
    return 'prep-'+actor_id+('-garment-'+garment_hash if garment_hash else '')+'-'


def snapshot_garment(c, project, row, payload):
    ident = payload.get('garment_asset_id') or ''
    if not isinstance(ident, str) or (ident and not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', ident)):
        raise ValueError('请选择当前项目的服装参考图')
    slot = 'input-garment-'+ident
    c.execute("DELETE FROM remake_media WHERE remake_id=? AND slot GLOB 'input-garment-*' AND slot!=?", (row['id'],slot))
    if not ident:
        return ''
    current = json.loads(row['data'])
    asset = c.execute("SELECT name,content FROM assets WHERE project_id=? AND id=? AND kind='图片'", (project,ident)).fetchone()
    if asset:
        raw = base64.b64decode(asset['content'].split(',',1)[-1], validate=True)
        save_blob(c,row['id'],slot,raw)
        payload['garment_name'] = asset['name']
    elif current.get('garment_asset_id') == ident:
        c.execute("INSERT OR REPLACE INTO remake_media SELECT remake_id,?,bytes FROM remake_media "
                  "WHERE remake_id=? AND slot='garment'", (slot,row['id']))
        payload['garment_name'] = current['garment_name']
        payload['garment_normalized'] = True
    stored = c.execute('SELECT bytes FROM remake_media WHERE remake_id=? AND slot=?',(row['id'],slot)).fetchone()
    if not stored:
        raise ValueError('服装参考图不存在或不属于当前项目')
    if not payload.get('garment_name'):
        payload['garment_name'] = '服装参考图'
    owner = c.execute('SELECT user_id FROM projects WHERE id=?',(project,)).fetchone()[0]
    resource_limits.check_storage(c,owner)
    payload['garment_hash'] = hashlib.sha256(stored[0]).hexdigest()
    return payload['garment_hash']


def admit(c, user, project, kind, payload, mode, task_id):
    row = editable(c, project, payload.get('remake_id'), payload.get('revision'))
    if row['stage'] != STAGES[kind] and not (kind == 'remake_board' and row['stage'] == 'board'):
        raise ValueError('请从作品当前所处的步骤继续')
    if row['mode'] != mode:
        raise ValueError('作品与当前运行模式不同，请新建对应模式的复刻')
    if kind == 'remake_analyze':
        if mode == 'live':
            models.candidates('remake_vision')
        transcript = payload.pop('transcript', '')
        if transcript:
            data = json.loads(row['data'])
            data['transcript'] = transcript
            c.execute('UPDATE video_remakes SET data=? WHERE id=?', (dumps(data), row['id']))
    if kind == 'remake_board':
        actor_for(c, project, payload.get('actor_id'), demo=mode == 'demo')
        garment_hash = snapshot_garment(c,project,row,payload)
        if mode == 'live':
            models.candidates('remake_image')
        # Reuse only preparation for the same person and garment.
        c.execute("DELETE FROM remake_media WHERE remake_id=? AND slot GLOB 'prep-*' AND slot NOT GLOB ?",
                  (row['id'], board_prefix(payload['actor_id'],garment_hash)+'[0-5]-*'))
    if kind == 'remake_render':
        data = json.loads(row['data'])
        if type(payload.get('motion', False)) is not bool:
            raise ValueError('动作参考选项无效')
        if payload.get('sound') not in ('actor', 'native', 'silent'):
            raise ValueError('请选择有效的声音方式')
        if mode == 'demo' and payload['sound'] != 'silent':
            raise ValueError('演示分镜样片使用静音')
        if payload['sound'] == 'actor' and not data.get('has_voice'):
            raise ValueError('此人物还没有声音样本')
        if mode == 'live':
            actor = c.execute('SELECT portrait_uri,voice_uri FROM remake_actors WHERE id=? AND project_id=?',
                              (data.get('actor_id'), project)).fetchone()
            if actor and models.uses_asset_library(actor, payload['sound']):
                # An administrator retrying a member's task still acts on that member's library.
                with spending.scope(user):
                    models.require_asset_provider(models.candidates('remake_video')[0][0])
    c.execute('UPDATE video_remakes SET task_id=?,updated_at=? WHERE id=?', (task_id, now(), row['id']))


def update_board(project, ident, args):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row = editable(c, project, ident, args.get('revision'))
        if row['stage'] != 'board':
            raise ValueError('只能编辑等待确认的分镜')
        data = json.loads(row['data'])
        changes = args.get('shots')
        if not isinstance(changes, list) or len(changes) != len(data['shots']):
            raise ValueError('镜头数量已变化，请刷新后重试')
        old = [dict(shot) for shot in data['shots']]
        for shot, change in zip(data['shots'], changes):
            if not isinstance(change, dict):
                raise ValueError('无效的分镜')
            shot['prompt'] = models.required_text(change.get('prompt'), '镜头提示词', 1500)
            line = change.get('dialogue')
            if not isinstance(line, str) or len(line) > 500:
                raise ValueError('单镜台词最多 500 字')
            shot['dialogue'] = line.strip()
            seconds = change.get('seconds')
            if type(seconds) is not int or not 4 <= seconds <= 15:
                raise ValueError('每镜成片时长须为 4–15 秒')
            shot['seconds'] = seconds
        c.execute('UPDATE video_remakes SET data=?,revision=revision+1,updated_at=? WHERE id=?', (dumps(data), now(), ident))
        for i, shot in enumerate(data["shots"]):
            if shot == old[i]:
                c.execute("UPDATE shot_marks SET revision=revision+1 WHERE work=? AND shot=? AND revision=?",
                          (ident,i,row["revision"]))
        owner = c.execute('SELECT user_id FROM projects WHERE id=?', (project,)).fetchone()[0]
        resource_limits.check_storage(c, owner)


def delete(project, ident, revision):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        editable(c, project, ident, revision, deleting=True)
        c.execute('DELETE FROM video_remakes WHERE id=?', (ident,))


def progress(task, message, done=0, total=0):
    with db() as c:
        c.execute("UPDATE tasks SET result=?,updated_at=? WHERE id=? AND state='PROCESSING'",
                  (dumps({'remake_id': task['work'], 'message': message, 'done': done, 'total': total}), now(), task['id']))
    adapters.ensure_task_active()


def sample_shots(edges, sample):
    titles = ('亮相与提问', '深色外套对照', '拉近查看细节', '回到全身搭配')
    cameras = ('固定中景，人物在窗边居中', '同机位切第二套造型', '拉近到上半身', '回到全身景别')
    lines = ('同一件外套，你会怎么搭？', '换个颜色，再看整体轮廓。', '拉近一点，看领口和衣摆。', '把镜头拉远，两种搭法都看清了。')
    return {'summary': '同一布景依次展示造型、颜色与局部细节，最后回到全身对照。' if sample else
            '已从上传原片提取实际画面，以下是演示用的分镜草稿。',
            'visual_style': {
                '媒介': '平面插画，以整块颜色塑形。', '配色': '背景用低饱和米灰色，深色集中于画面中央。',
                '光线': '整体明暗过渡少，底部有一小块椭圆投影。', '构图': '竖幅，主体居中，两侧保留背景空间。',
                '材质与形状': '轮廓简化，色块边缘清楚，内部纹理少。', '排版': None,
                '复用要点': '维持平涂色块和低饱和背景，使中央轮廓清晰。',
            } if sample else dict.fromkeys(models.STYLE_FIELDS),
            'shots': [
                {'title': titles[i] if sample else f'分镜 {i+1}', 'keyframe': 1,
                 'purpose': ('建立对照，给观众一个观察重点' if sample else '核对本段画面再决定拍法'),
                 'scene': '窗边、暖色墙面、低沙发和盆栽' if sample else '以原片关键帧中的环境为参考',
                 'camera': cameras[i] if sample else '核对参考画面的景别与机位',
                 'action': ('摆出搭配姿势，手臂朝衣身示意' if sample else '依据原片确认动作起止'),
                 'dialogue': lines[i] if sample else '', 'prompt': (cameras[i]+'。人物在窗边展示外套，留出手部空间。'
                 if sample else '保持参考构图，使用所选人物重新演绎本镜头。'),
                 'seconds': max(4, min(15, round(end-start)))} for i, (start, end) in enumerate(edges)]}


def analyze(task, data, folder, demo):
    progress(task, '正在读取原片')
    origin, title = data['origin'], task['title']
    sample = origin == 'sample'
    if sample:
        raw = (RESOURCES/'sample.mp4').read_bytes()
    elif origin == 'upload':
        raw = blob(task['work'], 'upload')
    else:
        url = data['url']
        if origin == 'share':
            source = adapters.TikHubAdapter().getContentDetail(url, adapters.platform(url))
            url = source.get('media_url')
            title = source.get('title') or title
            if not url and source['platform'] == 'xhs':
                adapter = adapters.TikHubAdapter()
                video = adapter.call('xhs', 'video', data['url'])
                url = adapters.normalize(video, 'xhs', data['url']).get('media_url')
            if not url:
                raise ValueError('分享链接没有可读取的视频，请上传原片 MP4')
        raw = adapters.download_media(url, setting('limits')['timeout'], limit=media.MAX_BYTES)
    source, duration, audio = media.prepare_source(folder, raw)
    transcript = data.get('transcript', '')
    basis = '手动提供' if transcript else '无原声' if not audio else '未转写'
    if audio and not transcript and not demo and adapters.transcription_provider():
        progress(task, '正在转写口播')
        transcript = (adapters.transcribe_blob(media.speech_track(folder, source), 'speech.mp3', 'audio/mpeg') or '')[:12000]
        basis = '模型转写' if transcript else '未识别到口播'
    edges = [(i*4., (i+1)*4.) for i in range(4)] if sample else media.ranges(source, duration)
    frames, observations = [], []
    for i, (start, end) in enumerate(edges):
        progress(task, f'正在提取原片第 {i+1} 镜', i, len(edges))
        pics, sheet = media.samples(folder, source, i, start, end)
        frames.append(pics)
        observations.append(([p[0] for p in pics], sheet))
    progress(task, '正在测量各镜头的运动幅度')
    movement = remake_motion.observe(source, edges)
    progress(task, '正在拆解内容结构和镜头动作')
    plan, model = ((sample_shots(edges, sample), 'demo-storyboard') if demo else
                   models.analyze(title, transcript, observations, movement))
    files = {'original': media.bounded_file(source)}
    shots = []
    for i, (shot, (start, end)) in enumerate(zip(plan['shots'], edges)):
        at, frame = frames[i][shot['keyframe']]
        files[f'frame-{i}'] = frame.read_bytes()
        files[f'motion-{i}'] = media.motion_clip(folder, source, start, end)
        shots.append({**{key: shot[key] for key in models.SHOT_FIELDS}, 'seconds': shot['seconds'],
                      'start': start, 'end': end, 'at': at, 'source_motion': movement[i]})
    data.update(duration=duration, summary=plan['summary'], visual_style=plan['visual_style'],
                shots=shots, transcript=transcript, transcript_source=basis)
    return title, model, files


def board(task, data, folder, actor, demo, payload):
    files, used = {}, set()
    garment_id = payload.get('garment_asset_id') or ''
    garment = None
    if garment_id:
        raw = blob(task['work'],'input-garment-'+garment_id)
        garment = raw if payload.get('garment_normalized') else media.photo(folder,raw,'garment')
        files['garment'] = garment
    for i, shot in enumerate(data['shots']):
        progress(task, f'正在准备第 {i+1} 镜的人物与场景', i, len(data['shots']))
        prefix = board_prefix(actor['id'],payload.get('garment_hash',''))+f'{i}-'
        with db() as c:
            cached = {r['slot'][len(prefix):]:r['bytes'] for r in c.execute(
                'SELECT slot,bytes FROM remake_media WHERE remake_id=? AND slot GLOB ?', (task['work'], prefix+'*'))}
        if 'model' in cached:
            used.update(json.loads(cached.pop('model')))
            files.update({f'{slot}-{i}':raw for slot, raw in cached.items()})
            continue
        ref = blob(task['work'], f'frame-{i}')
        if demo:
            raw = ((RESOURCES/f'example-{i}.jpg').read_bytes() if data['origin'] == 'sample' and actor['id'] == SAMPLE_ACTOR and not garment
                   else media.demo_frame(folder, ref, actor['photo'], garment))
            used.add('demo-storyboard')
        else:
            refs = [ref]
            prompt = '输出一张 9:16 竖屏关键帧。保持图1的机位、环境、动作和构图。'
            if actor['photo']:
                refs.append(actor['photo'])
                prompt += '图2为唯一出镜人物，保留其面部与外形。'
            else:
                prompt += '沿用图1中的出镜人物与外形。'
            if garment:
                refs.append(garment)
                prompt += f'服装完全以图{len(refs)}的商品为准，保持其廓形、颜色、纹理和细节，服装替换优先于镜头描述中的原衣着。'
            else:
                prompt += '沿用图1中的服装。'
            result, model = models.keyframe(refs, prompt+'去掉贴纸与文字。\n'+models.visual_prompt(shot, data.get('visual_style')))
            raw = media.photo(folder, result, 'board')
            shot_models = [model]
            prepared = {'board': raw}
            if actor['portrait_uri']:
                # Certified portraits go to Seedance by asset ID. Preserve the reviewed setting with a clean background plate.
                plate, model = models.keyframe([raw], '精确保留这张已确认分镜的房间、布景、道具、光线和机位，输出相同构图的空景，没有人物。')
                prepared['plate'] = media.photo(folder, plate, 'plate')
                files[f'plate-{i}'] = prepared['plate']
                shot_models.append(model)
            used.update(shot_models)
            with db() as c:
                c.execute('BEGIN IMMEDIATE')
                if not c.execute("SELECT 1 FROM tasks WHERE id=? AND state='PROCESSING'", (task['id'],)).fetchone():
                    raise adapters.TaskCancelled()
                for slot, item in prepared.items():
                    save_blob(c, task['work'], prefix+slot, item)
                save_blob(c, task['work'], prefix+'model', dumps(shot_models).encode())
                resource_limits.check_storage(c, task['user_id'])
        files[f'board-{i}'] = raw
    data.update(actor_id=actor['id'], actor_name=actor['name'], has_voice=bool(actor['voice'] or actor['voice_uri']),
                garment_asset_id=garment_id, garment_name=payload.get('garment_name',''))
    return task['title'], ', '.join(sorted(used)), files


def checkpoint(task, index, signature, handle=None, clip=None):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute("SELECT 1 FROM tasks WHERE id=? AND state='PROCESSING'", (task['id'],)).fetchone():
            raise adapters.TaskCancelled()
        c.execute('INSERT OR REPLACE INTO remake_segments VALUES (?,?,?,?,?)',
                  (task['work'], index, signature, dumps(handle) if handle else None, clip))
        resource_limits.check_storage(c, task['user_id'])


def render_movie(task, data, folder, actor, sound, demo, use_motion):
    clips, used = [], set()
    style = data.get('visual_style')
    library = not demo and models.uses_asset_library(actor, sound)
    garment = blob(task['work'],'garment') if data.get('garment_asset_id') else None
    wardrobe_hash = hashlib.sha256(garment).hexdigest() if garment else None
    for i, shot in enumerate(data['shots']):
        progress(task, f'正在生成第 {i+1} / {len(data["shots"])} 镜', i, len(data['shots']))
        inputs = [shot, actor['id'], sound, use_motion]
        if style and any(style.values()):
            inputs.append(style)
        if wardrobe_hash:
            inputs.append(wardrobe_hash)
        sig = hashlib.sha256(dumps(inputs).encode()).hexdigest()
        with db() as c:
            prev = c.execute('SELECT handle,clip FROM remake_segments WHERE remake_id=? AND shot=? AND signature=?',
                             (task['work'], i, sig)).fetchone()
        handle = json.loads(prev['handle']) if prev and prev['handle'] else None
        clip = prev['clip'] if prev else None
        if clip and library:
            models.require_asset_provider((handle or {}).get('provider'))
        if not clip:
            frame = blob(task['work'], f'board-{i}')
            if demo:
                clip = media.demo_clip(folder, frame, shot['seconds'], i)
            else:
                if not handle:
                    plate = blob(task['work'], f'plate-{i}') if actor['portrait_uri'] else None
                    motion = blob(task['work'], f'motion-{i}') if use_motion else None
                    content = models.video_content(shot, frame, actor, sound, plate, motion, garment, style=style)
                    handle = models.start_video(content, shot['seconds'], sound)
                    checkpoint(task, i, sig, handle)
                try:
                    clip = models.video_result(handle, library=library)
                    check = folder / 'check.mp4'
                    check.write_bytes(clip)
                    try:
                        length, audio = media.movie(check, max_duration=30)
                    except ValueError as error:
                        raise models.RemoteFailed('视频服务返回的文件无法播放，请重试此分镜') from error
                    if length < shot['seconds']-.4 or (sound != 'silent' and not audio):
                        raise models.RemoteFailed('生成的镜头时长或声音不符合要求，请重试该镜头')
                except models.RemoteFailed:
                    checkpoint(task, i, sig)
                    raise
            checkpoint(task, i, sig, handle, clip)
        used.add(handle['provider']+'/'+handle['model'] if handle else 'demo-storyboard')
        clips.append(clip)
    progress(task, '正在合成并校验竖屏 MP4', len(clips), len(clips))
    result = media.assemble(folder, clips, [s['seconds'] for s in data['shots']], sound != 'silent')
    progress(task, '正在对照原片与成片的逐镜运动', len(clips), len(clips))
    shots = data['shots']
    if any(not s.get('source_motion') or s['source_motion']['status'] == 'unavailable' for s in shots):
        original = folder / 'original.mp4'
        original.write_bytes(blob(task['work'], 'original'))
        for shot, observed in zip(shots, remake_motion.observe(original, [(s['start'], s['end']) for s in shots])):
            if not shot.get('source_motion') or shot['source_motion']['status'] == 'unavailable':
                shot['source_motion'] = observed
    data.update(sound=sound, use_motion=use_motion, output_motion=remake_motion.compare(folder / 'final.mp4', shots))
    return task['title'], ', '.join(sorted(used)), {'final': result}


def run(task, payload):
    ident, project, kind = payload['remake_id'], task['project_id'], task['kind']
    demo = payload['execution_mode'] == 'demo'
    with db() as c:
        row = row_for(c, project, ident)
        data = json.loads(row['data'])
        actor = (actor_for(c, project, payload.get('actor_id') or data.get('actor_id'), demo)
                 if kind != 'remake_analyze' else None)
    task = {**task, 'work': ident, 'title': row['title']}
    with tempfile.TemporaryDirectory(prefix='daolook-remake-') as directory:
        folder = Path(directory)
        if kind == 'remake_analyze':
            title, model, files = analyze(task, data, folder, demo)
        elif kind == 'remake_board':
            title, model, files = board(task, data, folder, actor, demo, payload)
        else:
            title, model, files = render_movie(task, data, folder, actor, payload['sound'], demo, payload.get('motion', False))
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        active = c.execute("SELECT 1 FROM tasks WHERE id=? AND state='PROCESSING'", (task['id'],)).fetchone()
        if not active:
            return
        updated = c.execute('UPDATE video_remakes SET title=?,stage=?,data=?,revision=revision+1,updated_at=? '
                            'WHERE id=? AND task_id=? AND revision=?', (title, NEXT[kind], dumps(data), now(),
                                                                        ident, task['id'], payload['revision']))
        if not updated.rowcount:
            raise ValueError('作品版本已变化，生成结果未覆盖当前版本')
        if kind == 'remake_render':
            c.execute("UPDATE shot_marks SET revision=revision+1 WHERE work=? AND revision=?", (ident,payload["revision"]))
        if kind == 'remake_board':
            c.execute("DELETE FROM remake_media WHERE remake_id=? AND (slot GLOB 'prep-*' OR slot GLOB 'plate-*' "
                      "OR slot GLOB 'input-garment-*' OR slot='garment')", (ident,))
        for slot, raw in files.items():
            save_blob(c, ident, slot, raw)
        if kind == 'remake_analyze':
            c.execute("DELETE FROM remake_media WHERE remake_id=? AND slot='upload'", (ident,))
        if kind in ('remake_render', 'remake_board'):
            c.execute('DELETE FROM remake_segments WHERE remake_id=?', (ident,))
        c.execute('UPDATE credit_accounts SET frozen=frozen-? WHERE user_id=?', (task['cost'], task['user_id']))
        ledger(c, task['user_id'], task['id'], 'SETTLE', 0, '结算：视频复刻')
        c.execute("UPDATE tasks SET state='SUCCEEDED',result=?,model=?,updated_at=? WHERE id=?",
                  (dumps({'remake_id': ident, 'charged': task['cost']}), model, now(), task['id']))
        resource_limits.check_storage(c, task['user_id'])


def prompt_pack(project, ident):
    with db() as c:
        c.execute('BEGIN')
        row = row_for(c, project, ident)
        if row['stage'] not in ('board', 'complete'):
            raise ValueError('请先准备人物分镜')
        data = json.loads(row['data'])
        materials = {r['slot']: r['bytes'] for r in c.execute(
            "SELECT slot,bytes FROM remake_media WHERE remake_id=? AND "
            "(slot GLOB 'frame-[0-5]' OR slot GLOB 'board-[0-5]' OR slot GLOB 'motion-[0-5]' OR slot='garment')", (ident,))}
    return remake_package.build(row, data, materials)
