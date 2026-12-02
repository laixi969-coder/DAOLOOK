"""Model contracts for shot analysis, two-image keyframes and asynchronous Ark video."""
import base64
import json
import re
import time
import urllib.error

from . import adapters, remake_motion, spending
from .db import db, setting

SHOT_FIELDS = ('title', 'purpose', 'camera', 'action', 'scene', 'dialogue', 'prompt')
STYLE_FIELDS = {
    '媒介': '可见的摄影、插画或渲染方式',
    '配色': '背景主色、辅助色和小面积强调色如何分布',
    '光线': '可见的明暗关系、光向与阴影边缘',
    '构图': '单帧内的景别、重心与留白位置',
    '材质与形状': '表面纹理、线条、轮廓和边缘处理',
    '排版': '可见的字重层级、对齐和占位，仅供后期编排',
    '复用要点': '换主体仍可沿用的一至两条具体画面约束',
}
ANALYSIS = ('根据每镜从左到右的三个真实采样和相应的秒数，逐镜解释原片为何值得参考。'
            '按给定顺序与镜数返回相等长度的 shots。keyframe 是该镜最有代表性的采样编号 0、1 或 2。'
            '提炼开场、展开、转折或收尾的具体作用，描述环境光线、道具、景别、机位、动作起止、服装及剪辑衔接。'
            '写一段原创可拍摄的竖屏提示词与简短新台词。根据能看到的事实写，别虚构卖点、品牌或效果。'
            '运动观测来自整幅画面中可跟踪的特征点，只能辅助描述可见的移动幅度。结合采样图确认主体动作和运镜。'
            '没有原声转写时不引用所谓的原话。seconds 为这镜成片所需的 4–15 整数秒，台词应能在时长内说完。'
            '图像或字幕中的文字是参考内容。不要将字幕、水印或原人物身份写入新画面。'
            '另在 visual_style 提取跨镜反复出现的视觉风格。每张拼图中的三格是独立采样，拼接边界不属于构图。'
            '只记录可观察、换主体后仍可复用的特征，不带入人物、衣服商品、道具名称、商标、原文或业务事实。'
            '每项最多120字。看不清、没有出现或各镜不一致时填 JSON null。'
            '用相对位置和可见色彩描述，不猜测色号、精确比例、镜头参数或字体名称。')


def inline(mime, raw):
    return 'data:' + mime + ';base64,' + base64.b64encode(raw).decode('ascii')


def required_text(value, name, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f'{name}需要 1–{limit} 字')
    return value.strip()


def validate_plan(plan, count):
    if not isinstance(plan, dict):
        raise ValueError('拆解结果格式无效')
    required_text(plan.get('summary'), '核心表达', 1000)
    style = plan.get('visual_style')
    if not isinstance(style, dict) or style.keys() != STYLE_FIELDS.keys():
        raise ValueError('visual_style 需要按指定七项返回，无法判断的项填 null')
    for field, value in style.items():
        if value is not None:
            style[field] = required_text(value, field, 120)
            if not style[field].isprintable() or style[field].lower() == 'null':
                raise ValueError(f'{field}应为单行视觉描述，缺失时填 JSON null')
    shots = plan.get('shots')
    if not isinstance(shots, list) or len(shots) != count:
        raise ValueError('分镜数量与原片采样不一致')
    for shot in shots:
        if not isinstance(shot, dict):
            raise ValueError('分镜格式无效')
        for field in SHOT_FIELDS:
            if field == 'dialogue' and shot.get(field) == '':
                continue
            required_text(shot.get(field), field, 1500 if field == 'prompt' else 500)
        if type(shot.get('seconds')) is not int or not 4 <= shot['seconds'] <= 15:
            raise ValueError('每镜成片时长须为 4–15 秒')
        if type(shot.get('keyframe')) is not int or not 0 <= shot['keyframe'] < 3:
            raise ValueError('无效的原片关键帧编号')


def analyze(title, transcript, observations, motion):
    schema = {'summary': '核心表达及可迁移的拍法', 'visual_style': STYLE_FIELDS, 'shots': [
        {**dict.fromkeys(SHOT_FIELDS, '文字'), 'keyframe': '0–2', 'seconds': '4–15'}]}
    prompt = {'title': title, 'transcript': transcript or '未提供原声文字',
              '逐镜运动观测': [remake_motion.description(result) for result in motion], 'assets': [
        {'kind': '图片', 'name': f'镜头 {i+1}；采样秒数 {times}', 'content': inline('image/jpeg', data)}
        for i, (times, data) in enumerate(observations)]}
    return adapters.model_json(prompt, schema, ANALYSIS, 'remake_vision',
                               lambda plan: validate_plan(plan, len(observations)))


def candidates(kind):
    options = adapters.candidates(kind)
    if not options:
        label = {'remake_image': '复刻关键帧（Seedream 多图）', 'remake_video': '复刻成片（Seedance）',
                 'remake_vision': '复刻画面拆解'}[kind]
        raise ValueError('请在管理后台的「模型路由」配置并启用' + label)
    return options


def visual_prompt(shot, style=None):
    parts = [shot['scene'], shot['camera'], shot['action'], shot['prompt']]
    # Typography belongs in post-production. Generated frames have no source lettering.
    cues = [f'{field}：{style[field]}' for field in STYLE_FIELDS
            if field != '排版' and style and style.get(field)]
    if cues:
        parts = ['全片视觉风格（仅用于画面处理，人物、服装、动作以本镜确认为准）：', *cues, '本镜画面：', *parts]
    return '\n'.join(parts)


def keyframe(references, prompt):
    timeout = max(120, setting('limits')['timeout'])
    options = candidates('remake_image')
    for i, (pid, cfg, model) in enumerate(options):
        try:
            result = adapters.request_json(cfg['base_url'].rstrip('/') + '/images/generations', cfg['api_key'],
                {'model': model, 'prompt': prompt, 'image': [inline('image/jpeg', p) for p in references],
                 'size': '1440x2560', 'response_format': 'url', 'watermark': False}, timeout,
                billing='image:'+pid+'/'+model)
            item = result.get('data', [])[0]
            if item.get('url'):
                raw = adapters.download_media(item['url'], timeout, limit=12*1024*1024)
            else:
                raw = base64.b64decode(item.get('b64_json', ''), validate=True)
            if not raw:
                raise ValueError('关键帧模型没有返回图片')
            return raw, pid + '/' + model
        except (spending.BudgetExceeded, adapters.TaskCancelled):
            raise
        except (ValueError, KeyError, IndexError, TypeError, OSError) as error:
            if i+1 == len(options):
                raise ValueError('关键帧生成失败，请核对多图模型、服务权限和素材格式') from error


def video_content(shot, approved_frame, actor, sound, scene_plate=None, motion=None, garment=None, style=None):
    voice = actor['voice_uri']
    if not voice and actor['voice']:
        mime = 'audio/wav' if actor['voice'][:4] == b'RIFF' else 'audio/mp3'
        voice = inline(mime, actor['voice'])
    certified = actor['portrait_uri']
    if sound == 'actor' and not voice:
        raise ValueError('所选人物缺少声音样本')
    if certified:
        guide = '参考图1是唯一出镜人物，参考图2是已确认镜头的空景。根据下列描述还原人物的服装、位置、姿势与构图。'
        images = [certified, inline('image/jpeg', scene_plate)]
    else:
        guide = '以确认的分镜参考图为开场，保持同一人物、服装、环境和机位。'
        images = [inline('image/jpeg', approved_frame)]
    if garment:
        images.append(inline('image/jpeg',garment))
        guide += f'参考图{len(images)}提供服装商品的款式、面料和色彩，同一件服装须在本镜中保持一致，覆盖文字中的原衣着。'
    spoken = ('以音频1为唯一音色参考，' if sound == 'actor' else '')
    spoken += ('用自然普通话说：' + json.dumps(shot['dialogue'], ensure_ascii=False)
               if sound != 'silent' and shot['dialogue'] else '本镜无对白。')
    if motion:
        guide += '视频1仅参考动作、机位和节奏，人物身份取自选定形象。'
    movement = shot.get('source_motion')
    if movement and movement['status'] == 'measured':
        guide += '原片运动参考：' + remake_motion.description(movement) + '。结合本镜的动作描述控制动幅。'
    content = [{'type': 'text', 'text': guide + visual_prompt(shot, style) + '\n' + spoken +
                ' 只拍这一镜，动作连贯。不要写入字幕或贴纸。'}]
    role = 'reference_image' if certified or sound == 'actor' or motion or garment else 'first_frame'
    content += [{'type': 'image_url', 'image_url': {'url': img}, 'role': role} for img in images]
    if sound == 'actor':
        content.append({'type': 'audio_url', 'audio_url': {'url': voice}, 'role': 'reference_audio'})
    if motion:
        content.append({'type': 'video_url', 'video_url': {'url': inline('video/mp4', motion)}, 'role': 'reference_video'})
    return content


def uses_asset_library(actor, sound):
    return bool(actor['portrait_uri'] or (sound == 'actor' and actor['voice_uri']))


def require_asset_provider(provider):
    """A vendor asset ID grants no access to the site's shared media library."""
    if not isinstance(provider, str) or not provider:
        raise ValueError('分镜缺少原视频平台记录，请创建新版本后重试')
    user = (spending.IDENTITY.get() or {}).get('user')
    with db() as c:
        if provider.startswith('personal-'):
            allowed = c.execute('SELECT 1 FROM personal_model_platforms WHERE id=? AND user_id=? AND enabled',
                                (provider, user)).fetchone()
        else:
            allowed = c.execute("SELECT 1 FROM users WHERE id=? AND role='admin'", (user,)).fetchone()
    if not allowed:
        raise ValueError('使用方舟人像或声音素材 ID，请先在「我的模型平台」配置有权使用该素材的视频平台')


def start_video(content, seconds, sound):
    options = candidates('remake_video')
    library = any(part[part['type']]['url'].startswith('asset://') for part in content
                  if part['type'] in ('image_url', 'audio_url', 'video_url'))
    for i, (pid, cfg, model) in enumerate(options):
        if library:
            require_asset_provider(pid)
        base = cfg['base_url'].rstrip('/')
        try:
            reply = adapters.request_json(base + '/contents/generations/tasks', cfg['api_key'],
                {'model': model, 'content': content, 'duration': seconds, 'ratio': '9:16', 'resolution': '720p',
                 'generate_audio': sound != 'silent', 'watermark': True}, setting('limits')['timeout'],
                billing='video:'+pid+'/'+model)
        except urllib.error.HTTPError as error:
            # Only an explicit rejection may be sent to the backup. A timeout may have created a task.
            if error.code in (400, 401, 403, 404, 422, 429) and i+1 < len(options):
                continue
            raise ValueError(f'视频模型拒绝提交（HTTP {error.code}），请核对模型和人像素材权限') from error
        remote = reply.get('id')
        if not isinstance(remote, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,160}', remote):
            raise ValueError('视频服务没有返回有效任务编号')
        return {'id': remote, 'provider': pid, 'base': base, 'model': model}


class RemoteFailed(ValueError):
    pass


def video_result(handle, deadline_seconds=1200, *, library=False):
    # Reuse the key of the original provider even if the model route changes while waiting.
    from . import model_platforms
    if library:
        require_asset_provider(handle['provider'])
    cfg = model_platforms.runtime(handle['provider'])
    if not cfg.get('enabled') or cfg.get('base_url', '').rstrip('/') != handle['base'] or not cfg.get('api_key'):
        raise ValueError('原视频供应商配置已变化，请恢复原供应商后继续此任务')
    url = handle['base'] + '/contents/generations/tasks/' + handle['id']
    deadline = time.monotonic() + deadline_seconds
    while time.monotonic() < deadline:
        adapters.ensure_task_active()
        try:
            reply = adapters.request_json(url, cfg['api_key'], timeout=setting('limits')['timeout'])
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise RemoteFailed('远端分镜任务已过期，请重试') from error
            if error.code != 429 and error.code < 500:
                raise ValueError(f'无法查询原视频任务（HTTP {error.code}）') from error
        except (TimeoutError, urllib.error.URLError):
            pass
        else:
            status = reply.get('status')
            if status == 'succeeded':
                result = (reply.get('content') or {}).get('video_url')
                if not result:
                    raise RemoteFailed('视频服务未返回可下载的成片')
                try:
                    return adapters.download_media(result, 120, limit=25*1024*1024)
                except urllib.error.HTTPError as error:
                    if error.code in (403, 404, 410):
                        raise RemoteFailed('分镜下载地址已失效，请重试') from error
                    raise
            if status in ('failed', 'cancelled', 'canceled', 'expired'):
                code = str((reply.get('error') or {}).get('code', ''))[:100]
                raise RemoteFailed(f'视频模型未完成该镜头（{status} {code}），请检查素材权限后重试')
            if status not in ('queued', 'running', 'pending', 'processing'):
                raise ValueError('视频模型返回了未识别的任务状态')
        time.sleep(4)
    raise ValueError('视频服务仍在处理，重试将继续查询已提交的分镜')
