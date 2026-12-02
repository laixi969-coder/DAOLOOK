"""Build an OpenMotion v0.2 portable folder inside the storyboard ZIP."""
import hashlib
import html
import io
import json
import re
import zipfile

from . import remake_models, remake_motion

TRACKER = ('https://github.com/nexu-io/openmotion/blob/05fc0d6b9bac7f1cefec5e481d399dd0a47fc834/'
           'skills/openmotion-recreate/scripts/measure_motion.py')


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def md(value):
    # Treat titles, model text and user dialogue as prose in the exported Markdown.
    value = html.escape(' '.join(value.splitlines()), quote=False)
    return re.sub(r'([\\`*_{}\[\]()#+!|~>])', r'\\\1', value)


def build(row, data, materials):
    out = io.BytesIO()
    inventory = []
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        def add(path, role, value):
            raw = value.encode() if isinstance(value, str) else value
            archive.writestr(path, raw)
            inventory.append({'path': path, 'role': role, 'sha256': hashlib.sha256(raw).hexdigest()})

        title, actor, shots = row['title'], data['actor_name'], data['shots']
        sound = {'silent': '静音', 'native': '模型配音', 'actor': '所选人物的声音'}.get(data.get('sound'), '生成时选择')
        production = '演示分镜样片' if row['mode'] == 'demo' else '模型生成'
        text = [title, '出镜人物 ' + actor, data['summary']]
        if row['mode'] == 'demo':
            text.insert(0, production)
        motion = [f'# {md(title)}', '', md(data['summary']), '',
                  f'出镜人物为 {md(actor)}。制作方式为{production}，成片声音为{sound}。',
                  '构图与用色参见 [DESIGN.md](DESIGN.md)。逐镜测量见 [运动记录](motion-evidence.json)。']
        design = [f'# {md(title)} · 视觉设定', '', f'竖屏 9:16，交付尺寸 720 × 1280。出镜人物为 {md(actor)}。']
        style = data.get('visual_style')
        if style and any(style.values()):
            add('style.json', 'design', json_bytes(style))
            design.extend(['', '## 全片视觉风格', '', '[复用这份风格记录](style.json)', ''])
            design.extend(f'- {field}　{md(style[field])}' for field in remake_models.STYLE_FIELDS if style.get(field))
        garment = data.get('garment_name') if materials.get('garment') else None
        if garment:
            add('wardrobe/garment.jpg', 'asset', materials['garment'])
            wardrobe = f'以[服装参考图](wardrobe/garment.jpg)中的 {md(garment)} 为准，保持款式、面料和颜色。'
            design.extend(['', wardrobe])
            motion.extend(['', wardrobe])
            text.append('服装参考　'+garment+'（wardrobe/garment.jpg）')
        evidence = []
        output = data.get('output_motion') or []
        at = 0
        for i, shot in enumerate(shots):
            end, prefix = at + shot['seconds'], f'shot-{i+1:02d}'
            heading = f'{i+1:02d}  {at}–{end}s  {shot["title"]}'
            source_range = f'原片 {shot["start"]:g}–{shot["end"]:g} 秒，取帧 {shot["at"]:g} 秒'
            text.extend(['', heading, source_range, remake_models.visual_prompt(shot, style), '台词  ' + shot['dialogue']])
            links = []
            for slot, ext, role, label in (('frame', 'jpg', 'reference', '原片关键帧'),
                                           ('board', 'jpg', 'asset', '人物分镜图'), ('motion', 'mp4', 'reference', '无声动作参考')):
                raw = materials.get(f'{slot}-{i}')
                if raw:
                    path = f'{prefix}/{slot}.{ext}'
                    add(path, role, raw)
                    links.append(f'[{label}]({path})')
            source = shot.get('source_motion')
            observed = output[i] if i < len(output) else None
            evidence.append({'shot': i+1, 'source': source, 'output': observed})
            motion.extend(['', '## '+md(heading), '', source_range, '', md(shot['purpose']),
                           md(shot['action']), md(shot['prompt']), '', '台词　'+md(shot['dialogue'] or '无对白'),
                           '', '原片运动　'+remake_motion.description(source)])
            if observed:
                motion.append('成片运动　'+remake_motion.description(observed))
                if observed.get('possibleSuppressedMotion'):
                    motion.append('成片在该区间的动幅偏小，回看人物动作和机位。')
            motion.extend(['', ' · '.join(links)])
            design.extend(['', '## '+md(shot['title']), '', md(shot['scene']), '', md(shot['camera'])])
            at = end
        add('分镜提示词.txt', 'documentation', '\n'.join(text))
        add('storyboard.json', 'material', json_bytes({'title': title, 'mode': row['mode'], 'actor': actor,
                                                       'garment': garment, 'shots': shots}))
        add('MOTION.md', 'motion', '\n'.join(motion)+'\n')
        add('DESIGN.md', 'design', '\n'.join(design)+'\n')
        add('motion-evidence.json', 'evidence', json_bytes({'method': TRACKER, 'scope': 'whole-frame feature travel',
            'unit': 'spanPercent = 100 × hypot(spanX / width, spanY / height)', 'shots': evidence}))
        add('RIGHTS.txt', 'license', '素材、人物形象和声音的使用范围遵循各自权利人给予的授权。此导出不授予额外传播许可。\n')
        manifest = {'specVersion': '0.2', 'name': 'daolook-remake-'+row['id'], 'version': f'1.0.{row["revision"]}',
                    'description': title, 'license': 'LicenseRef-Project-Materials', 'licenseFile': 'RIGHTS.txt',
                    'motion': 'MOTION.md', 'design': {'path': 'DESIGN.md', 'format': 'markdown'},
                    'files': sorted(inventory, key=lambda entry: entry['path'])}
        archive.writestr('motion-package.json', json_bytes(manifest))
    return out.getvalue()
