/* Store lossless PNGs and UTF-8 text in a standard ZIP; PNGs are already compressed. */
(function () {
  'use strict';
  const utf8 = new TextEncoder();
  const crcTable = Uint32Array.from({ length: 256 }, (_, index) => {
    let value = index;
    for (let bit = 0; bit < 8; bit++) value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1;
    return value >>> 0;
  });

  function zip(entries) {
    const blocks = [],
      directory = [];
    let offset = 0,
      directorySize = 0;
    for (const [name, bytes] of entries) {
      const filename = utf8.encode(name);
      let crc = 0xffffffff;
      for (const byte of bytes) crc = crcTable[(crc ^ byte) & 255] ^ (crc >>> 8);
      crc = (crc ^ 0xffffffff) >>> 0;
      const local = new DataView(new ArrayBuffer(30));
      local.setUint32(0, 0x04034b50, true);
      local.setUint16(4, 20, true);
      local.setUint16(6, 0x0800, true); // UTF-8 names, no data descriptor.
      local.setUint16(12, 0x21, true); // 1980-01-01, the earliest DOS date.
      local.setUint32(14, crc, true);
      local.setUint32(18, bytes.length, true);
      local.setUint32(22, bytes.length, true);
      local.setUint16(26, filename.length, true);
      blocks.push(local.buffer, filename, bytes);
      const central = new DataView(new ArrayBuffer(46));
      central.setUint32(0, 0x02014b50, true);
      central.setUint16(4, 20, true);
      new Uint8Array(central.buffer).set(new Uint8Array(local.buffer).subarray(4), 6);
      central.setUint32(42, offset, true);
      directory.push(central.buffer, filename);
      directorySize += 46 + filename.length;
      offset += 30 + filename.length + bytes.length;
    }
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, entries.length, true);
    end.setUint16(10, entries.length, true);
    end.setUint32(12, directorySize, true);
    end.setUint32(16, offset, true);
    return new Blob([...blocks, ...directory, end.buffer], { type: 'application/zip' });
  }

  if (typeof module !== 'undefined') {
    module.exports = { zip };
    return;
  }

  const roles = { cover: '封面', detail: '内页一', scene: '内页二' };
  const palettes = {
    暖纸墨蓝: ['#f3ebde', '#182c35', '#be692f'],
    雾蓝朱红: ['#f8f4eb', '#243648', '#b82d35'],
    松绿琥珀: ['#f5f1df', '#263c2c', '#e19a27'],
    黑白银灰: ['#f6f6f6', '#171717', '#828282'],
  };
  const scopes = { reference: '仅参考', generate: '可用于生成', deliver: '可生成及对外交付', revoked: '已撤销' };
  const kinds = {
    pack_note: '笔记提图',
    pack_image: '生成底图',
    pack_vision: '灵感分析',
    pack_motion: '微动视频',
  };
  const fields = ['构图', '光线', '机位', '动作', '场景', '商品关系', '留字区'];
  const levels = ['保持', '低', '中', '高'];
  const label = (title, control) => `<label class="field"><span>${esc(title)}</span>${control}</label>`;
  const options = (values, selected) =>
    Object.entries(values)
      .map(([k, v]) => `<option value="${esc(k)}" ${String(selected) === k ? 'selected' : ''}>${esc(v)}</option>`)
      .join('');
  const choose = (key, values, value, attrs = '') =>
    `<select name="${key}" ${attrs}>${options(values, value)}</select>`;
  const field = (key, value = '', hint = '') =>
    `<input name="${key}" maxlength="200" value="${esc(value)}" placeholder="${esc(hint)}">`;
  const btn = (action, title, value = '', cls = 'secondary small', attrs = '') =>
    `<button type="button" class="btn ${cls}" data-pack="${action}" data-value="${esc(value)}" ${attrs}>${esc(title)}</button>`;
  const checkbox = (key, title, checked = false, attrs = '') =>
    `<label class="check-row"><input type="checkbox" name="${key}" ${checked ? 'checked' : ''} ${attrs}>${esc(title)}</label>`;
  const mapped = (xs) => Object.fromEntries(xs.map((x) => [x, x]));
  function paletteField(page) {
    const cover = page.role === 'cover';
    const choices = { '': cover ? '默认配色' : '沿用封面配色', ...mapped(Object.keys(palettes)) };
    let selected = Object.keys(palettes).find((k) => palettes[k].join() === page.palette?.join());
    if (page.palette && !selected) {
      choices.custom = '当前取色';
      selected = 'custom';
    }
    return label(cover ? '整组配色' : '本页配色', choose('palette', choices, selected || '', `data-role="${page.role}"`));
  }
  const notice = (message) => `<p class="pk-alert">${esc(message)}</p>`;
  const endpoint = (id) => '/api/creations/' + id + '/publish-pack/studio';
  const edit = (id) => {
    close();
    return openDraftEditor(id);
  };
  const filesum = async (bytes) =>
    Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), (n) =>
      n.toString(16).padStart(2, '0'),
    ).join('');
  function download(blob, name) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  function asData(file) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(r.result);
      r.onerror = () => reject(new Error('文件读取失败'));
      r.readAsDataURL(file);
    });
  }
  actions['pack-check'] = async (el) => {
    const { id, revision } = el.dataset,
      space = workspaceKey();
    const check = await post(endpoint(id), body({ revision: +revision, action: 'check' }));
    if (space !== workspaceKey()) return;
    modal(
      '配图检查',
      `<p>3 页目前关联了 ${check.photos} 张照片，还需补 ${3 - check.photos} 页。</p>
      ${check.needs_edit ? notice('内页缺少两段独立文案，请先补写正文。') : ''}
      <p>在「发布与反馈」确认当前稿件后，即可打开图文发布包。</p>
      <button type="button" class="btn primary" data-action="edit-draft" data-id="${esc(id)}">打开稿件</button>`,
    );
  };

  actions['publish-pack'] = async (el) => {
    const { id } = el.dataset,
      revision = +el.dataset.revision,
      project = S.project,
      space = workspaceKey();
    modal('小红书图文发布包', '<div id="publish-pack">正在准备预览…</div>', true);
    const panel = $('#publish-pack'),
      dialog = panel.closest('.dialog');
    dialog.classList.add('pk-dialog');
    const find = (s) => panel.querySelector(s),
      all = (s) => [...panel.querySelectorAll(s)];
    const live = () => panel.isConnected && workspaceKey() === space;
    const data = (action, args) => ({ project_id: project, revision, state: pack?.state, action, ...args });
    const call = async (action, args = {}) => {
      if (!live()) throw new Error('当前项目已切换');
      const result = await post(endpoint(id), data(action, args));
      if (!live()) throw new Error('当前项目已切换');
      return result;
    };
    let pack,
      tab = el.dataset.tab || 'preview',
      phone = false,
      gray = false,
      busy = false,
      timer,
      quote,
      selected = '',
      epoch = 0;
    let sourceId = '',
      reference = '',
      product = '',
      strategy = 'missing',
      currentRole = 'cover',
      oldSettings = {},
      motionRole = 'cover';
    const cache = new Map(),
      urls = new Set();
    const clean = () => {
      clearTimeout(timer);
      urls.forEach((url) => URL.revokeObjectURL(url));
      urls.clear();
    };
    const watcher = new MutationObserver(() => {
      if (!live()) {
        clean();
        watcher.disconnect();
      }
    });
    watcher.observe($('#overlay'), { childList: true });
    const asset = (aid) => pack.choices.find((a) => a.id === aid);
    const job = (vid) => pack.history.find((v) => v.id === vid);
    const photoName = (a) => a.name + (a.illustration ? ' · AI 示意' : '');
    const photos = (productOnly = false) =>
      Object.fromEntries(pack.choices
        .filter((a) => a.scope !== 'revoked' && !(productOnly && a.illustration))
        .map((a) => [a.id, photoName(a)]));
    const read = () =>
      Object.fromEntries(
        all('input[name],select[name],textarea[name]').map((el) => [
          el.name,
          el.type === 'checkbox' ? el.checked : el.value,
        ]),
      );
    const pageOf = (role) => pack.pages.find((p) => p.role === role);
    const refreshPack = async () => {
      pack = await call('view');
    };
    const setPage = async (role, patch) => {
      const expanded = all('[data-layout][open]').map((el) => el.dataset.layout);
      pack = await call('update', { role, patch });
      if (role === 'detail' && patch.photo && patch.photo !== 'text') product = patch.photo;
      draw();
      for (const key of expanded) find('[data-layout="' + key + '"]')?.setAttribute('open', '');
    };
    const photoFrame = 'data:image/svg+xml;base64,' + btoa(
      '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1440">' +
      '<rect width="1080" height="1440" fill="#d5d7cf"/>' +
      '<path d="M0 0L1080 1440M1080 0L0 1440" stroke="#a6aa9f" stroke-width="4"/></svg>',
    );
    const svgUrl = (p, photo = pack.images[p.digest]) =>
      'data:image/svg+xml;charset=utf-8,' +
      encodeURIComponent(
        p.resolved.svg.replace(
          'xlink:href="daolook-pack-photo"',
          () => `xlink:href="${photo || ''}"`,
        ),
      );
    function error(e) {
      if (!live()) return;
      const box = find('.pk-error');
      if (!box) {
        panel.innerHTML = notice(e.message) + btn('edit', '打开稿件');
        return;
      }
      box.innerHTML = esc(e.message) + ' ' + btn('reload', '重新预览');
      box.focus();
    }
    async function run(fn) {
      if (busy || !live()) return;
      busy = true;
      panel.setAttribute('aria-busy', 'true');
      try {
        if (find('.pk-error')) find('.pk-error').textContent = '';
        await fn();
      } catch (e) {
        error(e);
      } finally {
        busy = false;
        panel.removeAttribute('aria-busy');
      }
    }
    function shootList(count) {
      if (count === pack.pages.filter((p) => !p.text_only).length) return '';
      const seen = new Set();
      const missing = ['detail', 'cover', 'scene'].map(pageOf).filter((p) => {
        if (p.text_only) return false;
        if (!p.digest || seen.has(p.digest)) return true;
        seen.add(p.digest);
        return false;
      });
      const shots = missing.map((p) => {
        let shot;
        if (p.role === 'cover') {
          shot = {
            method: '竖拍主体全貌，窄幅构图，主体放在画面中轴。',
            overlay: p.resolved.crop === 'bottom' ? '主体放下半部，上方留干净背景放标题。' : '主体放上半部，下方留干净背景放标题。',
            brand: '正面拍全主体，四周留出裁切空间，避开杂物。',
            portrait: '竖拍使用中的主体，关键动作放在画面中间。',
          }[p.resolved.style];
        } else if (p.fact) {
          shot = '正面拍清对应的实物标签或公示信息，避免反光，适用条件拍全。';
        } else {
          shot = p.role === 'detail' ? '靠近拍能说明这句话的实物细节，用侧光，焦点落在细节上。'
            : '退后一步，拍下实际使用动作和周围环境，避开无关人脸。';
        }
        return `<li><strong>${roles[p.role]}</strong> · ${esc(shot)} ${btn('pick', '选图', p.role, 'secondary small', p.locked ? 'disabled' : '')}</li>`;
      });
      return `<details class="pk-details"><summary>补拍清单 · ${shots.length} 张</summary><ul>${shots.join('')}</ul></details>`;
    }
    function preview() {
      const count = new Set(pack.pages.map((p) => p.digest).filter(Boolean)).size;
      const pending = pack.pages.filter((p) => p.photo && p.digest && p.scope !== 'deliver');
      const blocked = pack.pages.some((p) => p.review || p.warning) || pack.issues.length || pending.length;
      const cards = pack.pages
        .map((p, i) => {
          const name = roles[p.role],
            image = p.digest || p.text_only;
          const ready = !p.warning && !p.review && !pending.includes(p) &&
            !pack.issues.some((issue) => issue.startsWith(name + ' · '));
          const version = p.version
            ? { [p.version]: (pack.demo ? '演示' : '生成') + ' · ' + p.version.slice(0, 6) }
            : {};
          const title = ['主张', '实物细节', '使用场景'][i];
          return `<figure>
          <div class="pk-row"><strong>${name}</strong><span>${title}</span>
          ${btn('lock', p.locked ? '已锁定' : '锁定', p.role, 'pk-lock', `aria-pressed="${p.locked}" aria-label="${p.locked ? '解锁' : '锁定'}${name}"`)}</div>
          <button type="button" class="pack-zoom" data-pack="zoom" aria-label="放大${name}"><img src="${esc(svgUrl(p, image ? undefined : photoFrame))}" alt="${name}${image ? '' : '排版预览'}"></button>
          ${image ? '' : btn('pick', '＋ 选择或上传照片', p.role, 'secondary small', p.locked ? 'disabled' : '')}
          <figcaption>${esc(p.text)}</figcaption>
          ${choose(
            'photo',
            { '': '选择底图', ...photos(), ...version, text: '只用文字' },
            p.text_only ? 'text' : p.version || p.photo,
            `aria-label="${name}底图" data-role="${p.role}" ${p.locked ? 'disabled' : ''}`,
          )}
          ${p.warning ? notice(p.warning) : p.review ? notice('关联文案或资料已变化') : p.fact ? '<small>涉及事实，限实拍或文字页</small>' : ''}
          ${p.review || (p.warning && p.digest) ? btn('reviewed', '已重新核对', p.role) : ''}
          <details class="pk-details" data-layout="${p.role}"><summary>排版与来源</summary>
          ${!i ? label('标题位置', choose('style', { '': '沿用封面', brand: '上方', portrait: '下方', method: '左侧', overlay: p.text_only ? '反色居中' : '图上落字' }, p.style, `data-role="${p.role}"`)) : ''}
          ${!p.text_only ? label('裁切位置', choose('crop', { '': '默认 · ' + { top: '靠上', center: '居中', bottom: '靠下' }[p.resolved.crop], top: '靠上', center: '居中', bottom: '靠下' }, p.crop, `data-role="${p.role}"`)) : ''}
          ${paletteField(p)}
          ${p.photo ? btn('palette', '从照片取色', p.role) : ''}
          <p>${esc(p.version ? '生成版本 · ' + p.version.slice(0, 8) : asset(p.photo)?.name || '本地排版')}</p>
          <div class="actions">${p.photo ? btn('asset', '来源与授权', p.photo) : p.version ? btn('version', '查看版本', p.version) : ''}
          ${!p.locked && !p.fact && pack.capabilities.enabled ? btn('redo', '重做本页', p.role) : ''}
          ${p.digest && pack.capabilities.enabled ? btn('motion', '制作微动', p.role) : ''}
          ${btn('single', '下载静图', p.role, 'secondary small', ready ? '' : 'disabled')}</div></details>
        </figure>`;
        })
        .join('');
      const attachments = pack.history.filter((v) => v.kind === 'pack_motion' && v.review === 'approved');
      const attach = attachments.length
        ? `<details class="pk-details"><summary>可选微动附件 · ${attachments.length}</summary>
        ${attachments.map((v) => checkbox('pair', roles[v.config.role] + ' · ' + v.config.name + ' · ' + v.config.size + ' · ' + v.id.slice(0, 6), false, 'value="' + v.id + '"')).join('')}
        ${btn('pairs', '单独下载所选 MP4 与静图')}</details>`
        : '';
      return `<div class="pk-row pk-count"><strong>3 页目前用了 ${count} 张照片</strong>
        ${shootList(count)}
        ${btn('phone', phone ? '三联预览' : '手机缩略图', '', 'secondary small', `aria-pressed="${phone}"`)}
        ${btn('gray', gray ? '恢复彩色' : '去色灰度', '', 'secondary small', `aria-pressed="${gray}"`)}
        ${pack.capabilities.enabled ? btn('tab', '补齐组图', 'shoot', 'primary small') : ''}</div>
        <div class="pack-pages ${phone ? 'pk-phone' : ''} ${gray ? 'pk-gray' : ''}">${cards}</div><div id="pk-colors"></div>
        ${pending.length ? `<div class="pk-row pk-alert">${esc([...new Set(pending.map((p) => asset(p.photo)?.name))].join('、'))} · 待确认交付权限 ${btn('asset', '核对授权', pending[0].photo)}</div>` : ''}
        ${pack.issues.length ? notice(pack.issues.join(' / ')) + btn('edit', '打开稿件') : ''}
        ${attach}
        <details class="pk-details"><summary>正文与话题</summary><p class="draft-body">${esc(CreationTools.publicCopy(pack.copy))}</p></details>
        <div class="pk-row pk-bottom">${checkbox('checked', '已核对文字、颜色、商品与授权', false, blocked ? 'disabled' : '')}
          ${btn('copy', '复制正文')}${btn('export', '下载图文发布包 ZIP', '', 'primary', 'disabled')}</div>`;
    }

    function modelField(kind) {
      const models = pack.capabilities.models[kind],
        unit = pack.capabilities.prices[kind];
      return models.length
        ? label(`${kinds[kind]} · ${unit} 积分/项`, choose(kind, mapped(models), oldSettings[kind]))
        : notice(
            kind === 'pack_note'
              ? '授权提图渠道未启用，可上传或从库中选取。'
              : '当前没有可用模型，请选择本地排版。',
          );
    }
    function framing(prefix, value, title) {
      return `<div class="pk-ref">${label(title, choose(prefix, { '': '不使用', ...photos(prefix === 'product') }, value))}
        <div class="pk-frame"><img data-ref="${prefix}" alt="${title}" hidden></div>
        <details><summary>旋转、裁切与关注区域</summary>
        ${label('旋转', choose(prefix + 'Rotate', { 0: '不旋转', 90: '90°', 180: '180°', 270: '270°' }, oldSettings[prefix + 'Rotate']))}
        ${label('中心裁切', choose(prefix + 'Crop', { 100: '原图', 90: '保留 90%', 75: '保留 75%' }, oldSettings[prefix + 'Crop'] || 100))}
        ${label('关注区域', field(prefix + 'Focus', oldSettings[prefix + 'Focus'], '如左上角的标识'))}
        <small>裁切可能使边缘主体出框，原件保留。</small></details></div>`;
    }
    function shoot() {
      const s = oldSettings;
      const pages = pack.pages
        .map((p) => {
          const r = p.role,
            off = p.locked || p.fact || (strategy === 'missing' && !p.missing);
          const chosen = !off && (s[r] ?? (strategy === 'missing' || r === currentRole));
          return `<section>${checkbox(r, roles[r] + (p.locked ? ' · 已锁定' : p.fact ? ' · 须实拍' : ''), chosen, off ? 'disabled' : '')}
          <p>${esc(p.text)}</p>${
            off
              ? '<small>' + esc(asset(p.photo)?.name || '沿用当前页') + '</small>'
              : `<div class="pk-grid">${label('背景', choose(r + 'bg', mapped(levels), s[r + 'bg'] || '中'))}
          ${label('展示', choose(r + 'display', mapped(levels), s[r + 'display'] || '保持'))}</div>
          <details ${s[r + '场景'] ? 'open' : ''}><summary>编辑拍摄方案</summary>${fields.map((k) => label(k, field(r + k, s[r + k], k === '场景' ? (r === 'cover' ? '窗边茶席' : '办公室冲泡') : k === '留字区' ? '顶部或暗面留出连续低纹理空处' : ''))).join('')}</details>`
          }</section>`;
        })
        .join('');
      return `<div class="pk-row">${label('任务名', field('name', s.name || '灵感创作 · ' + pack.copy.title.slice(0, 30)))}
        ${label('补图策略', choose('strategy', { missing: '只补缺页', redo: '重做所选页', free: '自由创作', original: '沿用实拍' }, strategy))}
        ${label('拍法数量', choose('variants', { 1: '每页一版', 2: '单页两版', 3: '单页三版' }, s.variants || 1))}
        ${btn('tab', '上传或管理授权', 'library')}</div>
        <div class="pk-plans">${pages}</div>
        <div class="pk-row">${label('品类', choose('category', mapped(['通用', '服饰']), s.category))}
        ${label('商品', choose('productMode', { keep: '保持商品', replace: '替换商品', scene: '纯场景' }, s.productMode || 'keep'))}
        ${s.productMode === 'scene' ? '' : label('不可改区域', field('locks', s.locks || '颜色、材质、款式、数量、Logo'))}</div>
        <div class="pk-grid">
          ${s.productMode === 'scene' ? '' : framing('product', product, '商品实拍 · 决定商品')}
          ${framing('reference', reference, '灵感参考 · 仅提取拍法')}
        </div>
        ${reference ? `<div class="pk-row">${modelField('pack_vision')}${btn('quote', '分析参考图', 'pack_vision')}</div>` : ''}
        <div class="pk-row pk-bottom">${modelField('pack_image')}
          ${infoTip('变化强度', '保持沿用场景和展示。低档调整光线或角度，中档调整环境或景别，高档切换场景或构图。商品、光线和人物授权始终优先。当前仅支持整图重做。')}
          ${btn('quote', '查看逐页报价', 'pack_image', 'primary', pack.capabilities.models.pack_image.length ? '' : 'disabled')}</div>`;
    }
    function motion() {
      const caps = pack.capabilities;
      return `<h3>微动视频 · 无声 MP4</h3>
        ${pack.demo ? notice('演示仅模拟镜头轻移，输出尺寸不代表原生清晰度。') : ''}
        <div class="pk-row">${pack.pages.map((p) => checkbox(p.role, roles[p.role], p.role === motionRole, p.digest ? '' : 'disabled')).join('')}
        ${btn('tab', '从资产库选图', 'library')}</div>
        <div class="pk-grid">${label('任务名', field('name', '微动 · ' + pack.copy.title.slice(0, 30)))}
        ${label('动作', choose('preset', mapped(['通用', '手持手机', '发饰轻抬头', '首饰轻反光', '戒指轻转腕', '服饰小幅转身', '自定义'])))}
        <div id="pk-prompt" hidden>${label('自定义', field('prompt', '', '镜头缓慢前后轻晃'))}</div>
        ${label('短边 · 约 3 秒', choose('size', Object.fromEntries(['480p', '720p', '1080p'].map((x) => [x, x + (caps.sizes.includes(x) ? ' · ' + caps.prices.pack_motion + ' 积分' : ' · 当前服务未启用')])), caps.sizes[0]))}
        ${modelField('pack_motion')}</div>
        ${checkbox('withText', '保留本页静止文字与排版', true)}
        <div class="pk-row pk-bottom">${checkbox('confirmed', '已确认所选静图与人物授权')}${btn('quote', '查看费用', 'pack_motion', 'primary', caps.sizes.length ? '' : 'disabled')}</div>`;
    }
    const rights = { reference: scopes.reference, generate: scopes.generate, deliver: scopes.deliver };
    function library() {
      const a = asset(sourceId);
      const notes = pack.history.filter((v) => v.kind === 'pack_note');
      const note = notes.find((n) => n.id === selected) || notes[0];
      const candidates = note?.extra.items || [];
      const count = candidates.filter((c) => !c.error).length;
      return `<div class="pk-grid pk-library"><section>
        <h3>项目照片与配图资产</h3>
        ${label('选择原件', choose('asset', { '': '请选择', ...Object.fromEntries(pack.choices.map((a) => [a.id, photoName(a) + ' · ' + (scopes[a.scope] || '待授权')])) }, sourceId))}
        ${
          a
            ? `<img class="pk-original" data-asset="${a.id}" alt="${esc(a.name)}" hidden>
          <div class="pk-row">${label('使用权限', choose('scope', { '': '确认使用范围', ...scopes }, a.scope))}
          ${btn('scope', '保存权限', a.id)}</div>
          <details><summary>来源记录</summary>${a.origins.map((o) => `<p>${esc(o.link ? o.link + ' · 第 ' + o.index + ' 张' : o.name + ' · ' + date(o.time))} ${esc(roles[o.role] || '')}</p>`).join('')}</details>
          ${
            a.scope !== 'revoked'
              ? `<div class="pk-row">${label('用于', choose('assign', pack.capabilities.enabled ? { ...roles, ...(a.illustration ? {} : { product: '商品实拍' }), reference: '灵感参考' } : roles, currentRole))}
          ${btn('assign', '使用这张照片', a.id, 'primary small')}</div>`
              : ''
          }`
            : '<p>暂无选中照片</p>'
        }
        </section><section>
        <h3>添加照片</h3>
        <div class="pk-grid">${label('候选用途', choose('usage', roles, currentRole))}
        ${label('已确认的授权', choose('permission', { '': '请选择', ...rights }, ''))}</div>
        <label class="pk-drop">拖入或选择图片<small>超过 2 MB 会在本机等比压缩</small><input type="file" accept="image/png,image/jpeg,image/webp" multiple name="upload"></label>
        ${checkbox('illustration', '这批图片由 AI 生成，导出时标注示意')}
        ${btn('upload', '确认入库')}
        ${
          pack.capabilities.enabled
            ? `<details class="pk-details" ${notes.length ? 'open' : ''}><summary>授权笔记提图</summary>
          ${label('小红书分享链接', '<textarea maxlength="3000" name="link"></textarea>')}
          ${modelField('pack_note')}
          ${pack.capabilities.models.pack_note.length ? checkbox('authorized', '已获笔记访问授权') + btn('quote', '核对提图费用', 'pack_note') : ''}
          ${
            note
              ? `${label('提图任务', choose('note', Object.fromEntries(notes.map((v) => [v.id, date(v.created_at) + ' · ' + v.config.link])), note.id))}
          ${note.error ? notice(note.error) : ''}${
            candidates.length
              ? `<div class="pk-row">可选 ${count} 张 ${btn('select', '全选', 'all')}${btn('select', '取消全选')}</div>
          <div class="pk-plans">${candidates
            .map((it) =>
              it.error
                ? notice(it.index + ' · ' + it.error)
                : `<label><img data-note="${note.id}" data-index="${it.index}" alt="笔记图 ${it.index}"><input type="checkbox" name="index" value="${it.index}">第 ${it.index} 张</label>`,
            )
            .join('')}</div>
          ${note.extra.omitted ? notice('超出单次 18 张限制，另有 ' + note.extra.omitted + ' 张未读取') : ''}
          ${btn('import', '导入所选图片', note.id)}`
              : esc(note.state === 'SUCCEEDED' ? '缓存已失效，请重新提取' : '')
          }`
              : ''
          }
        </details>`
            : ''
        }
        <details class="pk-details"><summary>图片溯源</summary>
          ${label('按文件摘要匹配', '<input type="file" name="lookup" accept="image/*,video/mp4">')}
          <div id="pk-match"></div></details>
        </section></div>`;
    }
    const running = (v) => ['PENDING', 'PROCESSING'].includes(v.state);
    function history() {
      const v = job(selected);
      const list = pack.history
        .map((item) => {
          const p = item.config || {},
            used = pack.pages.some((page) => page.version === item.id);
          const status = {
            PENDING: '排队中',
            PROCESSING: '生成中',
            CANCELLED: '已取消',
            FAILED: '失败',
            INVALID: '来源失效',
            SUCCEEDED:
              item.kind === 'pack_vision' || item.kind === 'pack_note'
                ? '已完成'
                : used
                  ? '已采用'
                  : { pending: '待质检', approved: '已通过', rejected: '已拒收' }[item.review],
          };
          return `<div class="pk-task"><button type="button" data-pack="version" data-value="${item.id}" aria-pressed="${selected === item.id}">
          <strong>${esc(roles[p.role] || '')} ${esc(kinds[item.kind] || item.error)}</strong>
          <span>${esc(status[item.state])}</span>
          <small>${esc(item.created_at ? date(item.created_at) : '')} · ${item.id.slice(0, 6)} · ${item.cost || 0} 积分</small></button>
          ${running(item) && (pack.demo || item.state === 'PENDING') ? btn('cancel', '取消', item.id) : ''}</div>`;
        })
        .join('');
      if (!list) return '<p>暂无配图任务</p>' + btn('tab', '返回预览', 'preview');
      const c = v?.config,
        media = v?.state === 'SUCCEEDED' && ['pack_image', 'pack_motion'].includes(v.kind);
      const video = v?.kind === 'pack_motion';
      return `<div class="pk-jobs"><aside>${list}</aside><section>${
        !v
          ? '选择任务查看详情'
          : `
        <h3>${esc(c?.name || '版本不可用')}</h3>
        ${v.error ? notice(v.error) : ''}
        ${
          media
            ? `<div class="pk-compare">${Object.entries({
                reference: '灵感参考',
                product: '商品实拍',
                photo: '静图',
              })
                .map(([k, title]) =>
                  c[k]
                    ? `<figure><img data-asset="${c[k]}" alt="${title}"><figcaption>${title}</figcaption></figure>`
                    : '',
                )
                .join('')}
          <figure>${
            video
              ? `<video controls playsinline muted data-video="${v.id}"></video>
            ${checkbox('loop', '循环播放')}<small>${v.extra.width} × ${v.extra.height} · ${v.extra.fps} fps · ${v.extra.duration} 秒</small>`
              : `<img data-result="${v.id}" alt="生成底图">`
          }<figcaption>${pack.demo ? '演示样图' : 'AI 生成'} · ${esc(roles[c.role])}</figcaption></figure></div>
          ${v.extra.demo ? notice(v.extra.demo) : ''}
          ${
            v.review === 'pending'
              ? `${checkbox('quality', video ? '已检查首中尾帧，无多手、穿模、闪烁、漂移或夸张动作' : '已核对颜色、数量、纹理、标识、真实比例与人物授权')}
            <div class="actions">${btn('approve', video ? '通过并保存为附件' : '通过质检', v.id, 'primary small')}${btn('reject', '拒收', v.id)}</div>`
              : ''
          }
          ${
            v.review === 'approved'
              ? video
                ? `<div class="actions">${btn('video-download', '下载微动视频 MP4', v.id, 'primary small')}${btn('still', '下载配套静图', v.id)}</div>
             <details class="pk-details"><summary>复制至视频复刻</summary>
              ${label('目标项目', choose('target', { '': '选择目标项目', ...Object.fromEntries(S.boot.projects.map((p) => [p.id, p.name])) }))}
              ${checkbox('transfer', '确认此项目有权使用该镜头')}${btn('transfer', '新建备选镜头', v.id)}</details>`
                : btn('adopt', '采用到' + roles[c.role], v.id, 'primary small')
              : ''
          }`
            : ''
        }
        ${v.kind === 'pack_note' ? btn('tab', '查看笔记图片', 'library') : ''}
        ${v.extra?.suggestions ? `<p>${esc(Object.values(v.extra.suggestions).join(' · '))}</p>${btn('suggest', '套用到拍摄方案', v.id)}` : ''}
        ${v.resumable ? btn('resume', '继续查询原视频任务', v.id) : c?.role && !running(v) ? btn('redo', video ? '重新制作微动' : '整图重做', c.role) : ''}
        ${
          c
            ? `<details class="pk-details"><summary>来源与版本详情</summary>
          <p>稿件 ${esc(id)} · 修订 ${c.revision} · ${esc(c.route)}</p>
          <p>供应商实际账单 · ${v.supplier_usd == null ? '未回填' : '$' + esc(v.supplier_usd)}</p>
          <p>父版本 ${esc(c.parent || '无')} · ${esc(v.review)}</p>
          ${Object.keys(c.refs)
            .map((a) => btn('asset', asset(a)?.name || '失效原件', a))
            .join('')}
          <pre>${esc(JSON.stringify(c, null, 2))}</pre></details>`
            : ''
        }`
      }</section></div>`;
    }
    function quoteView() {
      const proofs = Object.entries(quote.proofs || {}).map(([role, svg]) => {
          return `<figure><img src="${esc(svgUrl({ resolved: { svg } }, photoFrame))}" alt="${roles[role]}排版预览">
            <figcaption>${roles[role]}</figcaption></figure>`;
        }).join('');
      const items = quote.items
        .map(
          (p) => `<div class="pk-row"><strong>${esc(roles[p.role] || kinds[quote.kind])}</strong>
        <span>${esc(p.background ? '背景 ' + p.background + ' · 展示 ' + p.display + ' · 拍法 ' + (p.variant + 1) : p.size || p.route)}</span>
        <b>${quote.unit} 积分</b></div>`,
        )
        .join('');
      const first = quote.items[0];
      const summary = [
        first.product ? '商品 · ' + asset(first.product)?.name : '',
        first.reference ? '拍法 · ' + asset(first.reference)?.name : '',
        first.prompt || '',
        first.route,
      ]
        .filter(Boolean)
        .join(' / ');
      return `<h3>确认${kinds[quote.kind]}</h3><p>${esc(summary)}</p>
        ${proofs ? `<small>排版预览 · 灰框为待生成照片</small><div class="pk-proofs">${proofs}</div>` : ''}
        ${items}
        ${pack.demo ? notice('本次仅演示流程，不调用真实模型。') : ''}
        <div class="pk-row pk-bottom"><strong>共 ${quote.items.length} 项 · 上限 ${quote.total} 积分</strong>
        ${btn('back', '返回修改')}${btn('submit', '确认提交 · ' + quote.total + ' 积分', quote.token, 'primary')}</div>`;
    }
    function draw(reset = false) {
      if (!live()) return;
      clean();
      const seq = ++epoch;
      if (reset) dialog.scrollTop = 0;
      if (pack.needs_edit) {
        panel.innerHTML = notice('请补充两段独立的内页文字，保存后重新确认稿件。') + btn('edit', '打开稿件');
        return;
      }
      const tabs = {
        preview: '三页预览',
        ...(pack.capabilities.enabled ? { shoot: '拍摄方案' } : {}),
        library: '资产库',
        ...(pack.capabilities.enabled ? { motion: '微动 MP4' } : {}),
        history: '任务与版本',
      };
      const nav = Object.entries(tabs)
        .map(([k, v]) => btn('tab', v, k, 'pk-tab', `aria-pressed="${k === tab}"`))
        .join('');
      if (tab === 'history' && !selected) selected = pack.history[0]?.id;
      const html = quote ? quoteView() : { preview, shoot, library, motion, history }[tab]();
      panel.innerHTML = `<nav class="pk-nav">${nav}${pack.demo ? '<small>演示模式</small>' : ''}</nav>
        <div class="pk-error inline-error" role="alert" tabindex="-1"></div>${html}`;
      if (quote) return;
      for (const img of all('[data-asset],[data-ref],[data-result],[data-note]')) {
        const a = img.dataset;
        const aid = a.asset || (a.ref === 'reference' ? reference : a.ref === 'product' ? product : '');
        if (!aid && !a.note && !a.result) continue;
        if (aid && asset(aid)?.scope === 'revoked') continue;
        const get = a.note
          ? call('candidate', { id: a.note, index: +a.index })
          : a.result
            ? call('media', { id: a.result })
            : call('photo', { id: aid });
        get
          .then((r) => {
            if (seq !== epoch) return;
            img.src = r.photo;
            img.hidden = false;
            if (aid) img.dataset.digest = r.digest;
            if (a.ref) framePreview(a.ref);
          })
          .catch(() => {
            img.alt = '来源已失效';
            img.hidden = false;
          });
      }
      if (find('video')) loadVideo(find('video')).catch(error);
      if (tab === 'preview') checkColors(seq);
      const poll = async () => {
        if (!live() || seq !== epoch) return;
        try {
          const previous = pack.history;
          pack.history = await call('history');
          if (seq !== epoch) return;
          if (tab === 'history' && !find('video') && !busy && !find('[name=quality]')) draw();
          else if (previous.filter(running).length !== pack.history.filter(running).length)
            toast('配图任务已更新，请查看任务与版本');
          if (seq === epoch && pack.history.some(running)) timer = setTimeout(poll, 2500);
        } catch (e) {
          error(e);
        }
      };
      if (pack.history.some(running)) timer = setTimeout(poll, 2400);
    }
    async function checkColors(seq) {
      const [colors, contrasts] = await Promise.all([
        Promise.all(Object.values(pack.images).map((src) => CoverPalette.fromImage(src).catch(() => []))),
        Promise.all(
          pack.pages.map((p) =>
            (p.digest || p.text_only) && typeof CoverPalette.inspectSvg === 'function'
              ? CoverPalette.inspectSvg(svgUrl(p))
                  .then((stat) => (stat ? { role: p.role, ...stat } : null))
                  .catch(() => null)
              : null,
          ),
        ),
      ]);
      if (seq !== epoch || !find('#pk-colors')) return;
      const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
      const diff = colors.some(
        ([a]) => a && colors.some(([b]) => b && Math.hypot(...rgb(a).map((n, i) => n - rgb(b)[i])) > 110),
      );
      const lowContrast = contrasts
        .filter((item) => item && item.level !== 'pass')
        .map((item) => `${roles[item.role]} · ${item.issue || ('最弱行对比 P10 ' + item.p10 + ':1，建议调整配色')}`);
      const notes = [
        diff ? '底图主色差异较大，请核对同款商品颜色。' : '',
        lowContrast.length ? lowContrast.join('。') : '',
        phone ? '请检查缩略图中的标题与主体是否被裁切或遮挡。' : '',
        gray ? '当前为去色灰度检视，核对视觉最重区域是否落在重点信息上。' : '',
      ].filter(Boolean);
      if (notes.length) find('#pk-colors').innerHTML = notice(notes.join(''));
    }
    function framePreview(prefix) {
      const img = find('[data-ref="' + prefix + '"]'),
        values = read();
      if (img)
        img.style.transform =
          'rotate(' + values[prefix + 'Rotate'] + 'deg) scale(' + 100 / +values[prefix + 'Crop'] + ')';
    }
    async function videoBlob(vid, download = false) {
      const res = await fetch(endpoint(id), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data('media', { id: vid, download })),
      });
      if (!res.ok) throw new Error((await res.json()).error);
      return res.blob();
    }
    async function loadVideo(video) {
      const blob = await videoBlob(video.dataset.video);
      if (!video.isConnected) return;
      const url = URL.createObjectURL(blob);
      urls.add(url);
      video.src = url;
      video.ontimeupdate = () => {
        if (
          video.played.length === 1 &&
          video.played.start(0) < 0.1 &&
          video.played.end(0) >= video.duration - 0.1
        )
          video.dataset.watched = 'yes';
      };
    }
    const selectedRoles = (s) => Object.keys(roles).filter((r) => s[r]);
    function quoteArgs(kind, s) {
      const frame = (prefix) => ({
        rotate: +(s[prefix + 'Rotate'] || 0),
        crop: +(s[prefix + 'Crop'] || 100),
        focus: s[prefix + 'Focus'],
      });
      const args = { kind, model: s[kind], name: s.name, roles: selectedRoles(s) };
      if (kind === 'pack_note') return { ...args, link: s.link, authorized: s.authorized };
      if (kind === 'pack_motion')
        return {
          ...args,
          size: s.size,
          confirmed: s.confirmed,
          with_text: s.withText,
          prompt: s.preset === '自定义' ? s.prompt : s.preset === '通用' ? '固定镜头，光影缓慢变化' : s.preset,
        };
      const settings = {};
      for (const r of args.roles)
        settings[r] = {
          background: s[r + 'bg'],
          display: s[r + 'display'],
          ...Object.fromEntries(fields.map((k) => [k, s[r + k] || ''])),
        };
      return {
        ...args,
        settings,
        product: s.product || '',
        reference,
        strategy,
        category: s.category,
        product_mode: s.productMode,
        locks: s.locks || '',
        variants: +s.variants,
        framing: frame('reference'),
        product_frame: frame('product'),
      };
    }
    async function exportPages(role) {
      const confirmed = read().checked ||
        (role && confirm('已核对' + roles[role] + '的文案、商品与照片授权，确认下载这张静图？'));
      if (!confirmed) return;
      const pages = role ? [pageOf(role)] : pack.pages;
      const entries = [],
        files = [];
      for (const p of pages) {
        const key = [p.digest, p.resolved.svg].join();
        if (!cache.has(key)) {
          if (cache.size >= 6) cache.delete(cache.keys().next().value);
          const url = svgUrl(p);
          const stat = await CoverPalette.inspectSvg(url);
          if (!stat || stat.issue) throw new Error(roles[p.role] + ' · ' + (stat?.issue || '无法核对实际排版，请重新预览'));
          cache.set(key, await rasterizeCover(url, 'png'));
        }
        const bytes = new Uint8Array(await cache.get(key).arrayBuffer());
        files.push(await filesum(bytes));
        entries.push([pack.pages.indexOf(p) + 1 + '-' + roles[p.role] + '.png', bytes]);
      }
      const copy = CreationTools.publicCopy(pack.copy);
      await call('export', {
        confirmed,
        files,
        roles: pages.map((p) => p.role),
        digests: pack.pages.map((p) => p.digest || ''),
      });
      if (role) download(new Blob([entries[0][1]], { type: 'image/png' }), entries[0][0]);
      else
        download(
          zip([...entries, ['正文.txt', utf8.encode(copy)]]),
          '小红书图文-' + id.slice(0, 8) + '-v' + revision + '.zip',
        );
    }
    async function upload(s) {
      const files = Array.from(find('[name=upload]').files);
      if (!files.length || !s.permission) throw new Error('请选图并确认使用范围');
      let count = 0,
        reused = 0;
      const errors = [];
      for (const f of files) {
        try {
          const r = await call('upload', {
            name: f.name,
            scope: s.permission,
            role: s.usage,
            illustration: s.illustration,
            photo: await photoDataURL(f),
          });
          sourceId = r.ids[0];
          reused += r.reused;
          count++;
        } catch (e) {
          errors.push(f.name + ' · ' + e.message);
        }
      }
      await refreshPack();
      draw();
      toast('成功 ' + count + ' 张，复用 ' + reused + ' 张');
      if (errors.length) throw new Error(errors.join(' / '));
    }
    function go(next) {
      tab = next;
      quote = null;
      draw(true);
    }
    async function companion(vid) {
      const r = await call('still', { id: vid });
      if (!r.svg) return dataBlob(r.photo);
      return rasterizeCover(
        'data:image/svg+xml;charset=utf-8,' +
          encodeURIComponent(r.svg.replace('daolook-pack-photo', () => r.photo)),
        'png',
      );
    }
    async function click(b) {
      const act = b.dataset.pack,
        v = b.dataset.value,
        s = read();
      if (tab === 'shoot' && !quote) oldSettings = s;
      switch (act) {
        case 'pick':
          currentRole = v;
          pack.history = await call('history');
          return go('library');
        case 'tab':
          if (v === 'history' || v === 'library') pack.history = await call('history');
          return go(v);
        case 'reload':
          await refreshPack();
          return go('preview');
        case 'edit':
          return edit(id);
        case 'phone':
          phone = !phone;
          return draw();
        case 'gray':
          gray = !gray;
          return draw();
        case 'zoom': {
          const figure = b.closest('figure'),
            enlarged = figure.classList.toggle('enlarged');
          figure.parentNode.classList.toggle('zoomed', enlarged);
          b.setAttribute('aria-label', (enlarged ? '缩小' : '放大') + b.firstElementChild.alt);
          return;
        }
        case 'lock':
          return setPage(v, { locked: !pageOf(v).locked });
        case 'reviewed':
          return setPage(v, { reviewed: true });
        case 'palette':
          return setPage(v, { palette: await CoverPalette.fromImage(pack.images[pageOf(v).digest]) });
        case 'asset':
          sourceId = v;
          return go('library');
        case 'scope': {
          const digest = find('[data-asset]')?.dataset.digest || asset(v)?.digest;
          if (!s.scope || !digest) throw new Error('请查看原件并选择授权范围');
          if (s.scope === 'revoked' && !confirm('撤销后，关联版本将不能用于新生成和下载。确认撤销？')) return;
          await call('scope', { id: v, digest, scope: s.scope });
          await refreshPack();
          toast('已更新使用权限');
          return go('preview');
        }
        case 'upload':
          return upload(s);
        case 'assign':
          if (s.assign === 'product' || s.assign === 'reference') {
            if (!pack.capabilities.enabled) throw new Error('配图试点未开启');
            if (s.assign === 'product') product = v;
            else reference = v;
            return go('shoot');
          }
          await setPage(s.assign, { photo: v });
          return go('preview');
        case 'select':
          all('[name=index]').forEach((i) => (i.checked = v === 'all'));
          return;
        case 'import': {
          const r = await call('import', {
            id: v,
            role: s.usage,
            scope: s.permission,
            indices: all('[name=index]:checked').map((i) => +i.value),
          });
          sourceId = r.ids[0];
          await refreshPack();
          draw();
          toast('成功 ' + r.ids.length + ' 张，复用 ' + r.reused + ' 张');
          return;
        }
        case 'redo': {
          const prior = tab === 'history' ? job(selected) : null;
          if (prior?.kind === 'pack_motion') {
            motionRole = v;
            return go('motion');
          }
          currentRole = v;
          strategy = 'redo';
          const cfg = prior?.config;
          if (cfg) {
            product = cfg.product;
            reference = cfg.reference;
            oldSettings = {
              name: cfg.name,
              category: cfg.category,
              productMode: cfg.product_mode,
              locks: cfg.locks,
              [v + 'bg']: cfg.background,
              [v + 'display']: cfg.display,
              ...Object.fromEntries(fields.map((k) => [v + k, cfg.brief?.[k] || ''])),
            };
          }
          for (const role of Object.keys(roles)) oldSettings[role] = role === v;
          return go('shoot');
        }
        case 'motion':
          motionRole = v;
          return go('motion');
        case 'quote': {
          const result = await call('quote', quoteArgs(v, s));
          if (!result.items.length) {
            toast('全部保持，直接预览原件');
            return go('preview');
          }
          quote = result;
          return draw(true);
        }
        case 'resume': {
          const c = job(v).config;
          quote = await call('quote', {
            kind: 'pack_motion',
            name: c.name,
            roles: [c.role],
            model: c.route,
            resume: v,
          });
          return draw(true);
        }
        case 'back':
          quote = null;
          return draw(true);
        case 'submit': {
          const layers = {};
          for (const item of quote.items) {
            if (!item.with_text || item.resume) continue;
            const rawSvg = pageOf(item.role).resolved.svg;
            const isOverlay = /data-overlay="1"/.test(rawSvg);
            let svg = rawSvg.replace(/<image\b[^>]*\/>/g, '');
            if (isOverlay) svg = svg.replace(/<rect\b[^>]*data-bg="1"[^>]*\/>/g, '');
            layers[item.role] = await asData(
              await rasterizeCover('data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg), 'png', isOverlay),
            );
          }
          const r = await call('submit', { token: v, layers });
          selected = r.task_ids[0];
          pack.history = await call('history');
          go('history');
          return;
        }
        case 'version':
          selected = v;
          return go('history');
        case 'cancel':
          await post('/api/tasks/cancel', { id: v });
          pack.history = await call('history');
          return draw();
        case 'suggest': {
          const j = job(v);
          reference = j.config.reference;
          for (const r of Object.keys(roles)) for (const k of fields) oldSettings[r + k] = j.extra.suggestions?.[k] || '';
          return go('shoot');
        }
        case 'approve':
        case 'reject':
          await call('review', {
            id: v,
            checked: s.quality,
            watched: find('video')?.dataset.watched === 'yes',
            review: act === 'approve' ? 'approved' : 'rejected',
          });
          pack.history = await call('history');
          return draw();
        case 'adopt':
          await setPage(job(v).config.role, { version: v });
          return go('preview');
        case 'video-download': {
          const blob = await videoBlob(v, true);
          if (live()) download(blob, '微动-' + v.slice(0, 8) + '.mp4');
          return;
        }
        case 'still': {
          const cfg = job(v).config;
          const blob = await companion(v);
          if (live()) download(blob, roles[cfg.role] + '-' + v.slice(0, 8) + '.' + blob.type.split('/')[1]);
          return;
        }
        case 'pairs': {
          const checked = all('[name=pair]:checked'),
            entries = [],
            failed = [];
          if (!checked.length || checked.length > 6) throw new Error('请勾选 1–6 组附件');
          for (const input of checked) {
            const vid = input.value,
              prefix = roles[job(vid).config.role] + '-' + vid.slice(0, 8);
            try {
              const still = await companion(vid),
                video = await videoBlob(vid, true);
              entries.push(
                [prefix + '.mp4', new Uint8Array(await video.arrayBuffer())],
                [prefix + '.' + still.type.split('/')[1], new Uint8Array(await still.arrayBuffer())],
              );
              input.checked = false;
            } catch (e) {
              failed.push(prefix + ' · ' + e.message);
            }
          }
          if (entries.length && live()) download(zip(entries), '微动附件-' + id.slice(0, 8) + '.zip');
          if (failed.length) throw new Error('可单独补下 ' + failed.join(' / '));
          return;
        }
        case 'transfer':
          await call('transfer', { id: v, target: s.target, confirmed: s.transfer });
          return toast('已在目标项目的视频复刻中创建备选镜头');
        case 'copy':
          await navigator.clipboard.writeText(CreationTools.publicCopy(pack.copy));
          return toast('已复制正文与话题');
        case 'export':
        case 'single':
          return exportPages(v);
      }
    }
    function dataBlob(src) {
      const raw = atob(src.split(',')[1]);
      return new Blob([Uint8Array.from(raw, (ch) => ch.charCodeAt(0))], { type: src.slice(5, src.indexOf(';')) });
    }
    async function change(input) {
      const k = input.name,
        v = input.value,
        role = input.dataset.role;
      if (k === 'checked') {
        all('[data-pack=export]').forEach((b) => (b.disabled = !input.checked));
        return;
      }
      if (k === 'palette') return setPage(role, { palette: palettes[v] || null });
      if (role) return setPage(role, { [k]: v });
      if (k === 'asset') {
        sourceId = v;
        return draw();
      }
      if (k === 'note') {
        selected = v;
        return draw();
      }
      if (k === 'loop') {
        find('video').loop = input.checked;
        return;
      }
      if (k === 'preset') {
        find('#pk-prompt').hidden = v !== '自定义';
        return;
      }
      if (k === 'lookup' && input.files[0]) {
        const r = await call('lookup', { digest: await filesum(await input.files[0].arrayBuffer()) });
        find('#pk-match').innerHTML = r.matches.length
          ? `<pre>${esc(JSON.stringify(r.matches, null, 2))}</pre>`
          : '未找到来源';
        return;
      }
      if (tab === 'shoot') {
        oldSettings = read();
        if (k === 'strategy') {
          if (v === 'original') {
            strategy = 'missing';
            return go('preview');
          }
          strategy = v;
          if (v === 'free') {
            oldSettings.productMode = 'scene';
            reference = '';
          }
          for (const role of Object.keys(roles)) delete oldSettings[role];
        }
        if (k === 'reference') reference = v;
        if (k === 'product') product = v;
        if (['strategy', 'reference', 'product', 'productMode'].includes(k)) draw();
        if (/Rotate|Crop/.test(k)) framePreview(k.replace(/Rotate|Crop/, ''));
      }
    }
    panel.onclick = (e) => {
      const b = e.target.closest('[data-pack]');
      if (b) run(() => click(b));
      if (e.target.matches('.pk-compare img')) e.target.closest('figure').classList.toggle('pk-full');
    };
    panel.onchange = (e) => run(() => change(e.target));
    panel.ondragover = (e) => {
      if (e.target.closest('.pk-drop')) e.preventDefault();
    };
    panel.ondrop = (e) => {
      if (!e.target.closest('.pk-drop')) return;
      e.preventDefault();
      find('[name=upload]').files = e.dataTransfer.files;
    };
    await run(async () => {
      await refreshPack();
      if (pack.needs_edit) return draw();
      product = pack.pages[1].photo || pack.pages[0].photo || '';
      sourceId = product || pack.choices[0]?.id || '';
      draw();
    });
  };
})();
