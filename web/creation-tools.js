/* Observable preparation signals, not predicted engagement. */
(function (root) {
  'use strict';
  const fields = ['title', 'body', 'cover_text', 'hook', 'cta'];
  function editable(data) {
    const value = Object.fromEntries(fields.map(key => [key, data[key] || '']));
    value.tags = [...(data.tags || [])];
    if (data.comment_layout) value.comments = {
      atmosphere: (data.comment_layout.atmosphere || []).join('\n'),
      knowledge: (data.comment_layout.knowledge || []).join('\n'),
      pinned: data.comment_layout.pinned?.text || '',
    };
    return value;
  }
  function hashtags(tags) {
    const clean = (tags || []).map(t => t.replace(/^[#＃\s]+/, '').trim()).filter(Boolean);
    return [...new Set(clean)].map(t => '#' + t).join(' ');
  }
  function publicCopy(data) {
    return [data.title, data.body, hashtags(data.tags)].filter(Boolean).join('\n\n');
  }
  function fingerprint(value) {
    return JSON.stringify([...fields.map(key => value[key] || ''), value.tags || [],
      value.comments ? ['atmosphere','knowledge','pinned'].map(key => value.comments[key] || '') : null]);
  }
  // Compare what the reader learns, independently of a draft's approval and cover status.
  function decision(d) {
    const plan = d.topic_basis?.review_required || d.topic_basis?.status==='demo' ? null : d.topic_plan;
    const sentences = (d.body || '').replace(/^【演示稿】\s*/, '').trim().split(/\n|(?<=[。？！])/).map(s=>s.trim()).filter(Boolean);
    const opening = sentences.find(s=>s!==d.cover_text && s!==d.title) || sentences[0] || '';
    const shot = d.storyboard?.[0] || d.image_suggestions?.[0] || d.shooting_list?.[0] || d.brand_memory?.visual_anchor || '';
    const last = d.storyboard?.length>1 ? d.storyboard.at(-1) : '';
    const hook = d.hook?.replace(/^台词[：:]\s*/, '').split(/画面[：:]/)[0].trim();
    return {problem: plan?.problem || (d.demo && d.cover_text) || d.angle || '', opening: hook || opening, shot, last,
      answer: plan?.answer || (d.topic_basis?.review_required ? '' : d.value) || opening};
  }
  function contrasts(main, candidates) {
    const normalize = s => (s || '').normalize('NFKC').toLowerCase().replace(/[\p{P}\p{S}\s]/gu, '');
    const profile = c => {
      const d = decision(c.data);
      const text = normalize([d.problem, d.answer, d.shot].join(' ')).slice(0, 480);
      const pairs = new Set();
      for (let i=1;i<text.length;i++) pairs.add(text.slice(i-1,i+1));
      return {c, pairs, topic:normalize(d.problem), answer:normalize(d.answer), angle:normalize(c.data.angle)};
    };
    function difference(a,b) {
      if (a.topic && a.topic===b.topic && (a.answer===b.answer || a.angle===b.angle)) return 0;
      let overlap=0;
      for (const pair of a.pairs) if (b.pairs.has(pair)) overlap++;
      const total=a.pairs.size+b.pairs.size;
      if (!total) return Number(a.topic!==b.topic);
      return 1-2*overlap/total;
    }
    const selected=[profile(main)], pool=candidates.map(profile);
    while (selected.length<3 && pool.length) {
      // Maximize the smallest difference to every draft already on screen.
      const seen = new Set(selected.map(p=>p.c.data.ad_idea?.key));
      const fresh = pool.filter(p=>p.c.data.ad_idea?.key && !seen.has(p.c.data.ad_idea.key));
      const choices = fresh.length ? fresh : pool;
      const distances=choices.map(p=>Math.min(...selected.map(s=>difference(p,s))));
      const farthest=Math.max(...distances);
      if (!farthest && !fresh.length) break;
      const next = choices[distances.indexOf(farthest)];
      selected.push(...pool.splice(pool.indexOf(next),1));
    }
    return selected.slice(1).map(p=>p.c);
  }
  function reviewRank(c) {
    return c.revision || c.tracking?.status === 'published' || c.data.quality?.blockers?.length
      ? Infinity : c.platform_review?.rank || Infinity;
  }
  function priority(a, b) {
    return Number(!!b.picked_at)-Number(!!a.picked_at) ||
      Number(!!b.ready_at)-Number(!!a.ready_at) || reviewRank(a)-reviewRank(b) || 0;
  }
  function shortlist(items, workspace) {
    const first = items.find(c => c.tracking?.status !== 'published');
    if (!first) return null;
    const batch = items.filter(c => c.tracking?.status !== 'published' &&
      (first.task_id ? c.task_id === first.task_id : c.id === first.id));
    const facts = c => {
      const hasCover = workspace.images.some(i => i.creation_id === c.id);
      const hasPhoto = (c.data.image_asset_ids || []).some(id => workspace.assets.some(a => a.id === id && a.kind === '图片'));
      const q = c.data.quality;
      const issues = q?.issues?.length || 0;
      const readiness = q?.blockers?.length ? -1 : c.ready_at ? 4 : q?.status === 'checked' ? 3 : q?.status === 'review' ? 2 : q ? 0 : 1;
      const ideaScore = c.revision ? 0 : c.data.ad_idea?.score || 0;
      return {c, hasCover, hasPhoto, issues, readiness, ideaScore};
    };
    const ranked = batch.map(facts).sort((a,b) => priority(a.c,b.c) || b.readiness-a.readiness || a.issues-b.issues ||
      Number(b.hasCover)-Number(a.hasCover) || Number(b.hasPhoto)-Number(a.hasPhoto) || b.ideaScore-a.ideaScore);
    const best = ranked[0];
    if (best.readiness < 0 && !best.c.picked_at) return null;
    const reasons = [best.c.data.quality?.status === 'checked' ? '已通过基础交付检查' : best.c.data.quality?.status === 'review' ? '已有手动编辑稿，事实仍需核对' : best.issues ? `这篇仍有 ${best.issues} 项待核对，是本批待补项较少的稿件` : '本批暂时没有足够的检查信息，先从这篇核对'];
    if (best.c.ready_at) reasons[0] = '这版稿件已由你确认可发布';
    if (best.hasCover) reasons.push('已保存封面，可在下方下载');
    else if (best.hasPhoto) reasons.push('关联的产品或人物照片仍可用于制作封面');
    if (best.c.picked_at) reasons[0] = '已手动选用本篇';
    else if (Number.isFinite(reviewRank(best.c))) reasons[0] = best.c.platform_review.reason;
    else if (best.ideaScore) reasons.push('交付条件相同时，优先展示初稿模拟评分较高的创意');
    const picks = [best.c, ...contrasts(best.c, ranked.slice(1).map(entry=>entry.c))];
    return {main: best.c, alternatives: picks.slice(1), rest: items.filter(c => !picks.includes(c)), reasons};
  }
  function createEditStore(storage, now = Date.now) {
    const prefix = 'daolook-edit:';
    const clean = changes => {
      const value = editable(changes);
      if (changes.comments) value.comments = Object.fromEntries(
        ['atmosphere','knowledge','pinned'].map(k => [k, String(changes.comments[k] || '').slice(0,4000)]));
      return value;
    };
    return {
      save(key, revision, changes) {
        try { storage.setItem(prefix+key, JSON.stringify({at:now(), revision, changes:clean(changes)})); return true; } catch { return false; }
      },
      read(key) {
        try {
          const value = JSON.parse(storage.getItem(prefix+key));
          if (!value || !Number.isFinite(value.at) || value.at > now() || now()-value.at > 86400000 || !Number.isInteger(value.revision) || !value.changes || typeof value.changes.body !== 'string') { this.remove(key); return null; }
          return value;
        } catch { return null; }
      },
      remove(key) { try { storage.removeItem(prefix+key); } catch {} },
      clearUser(user) { try {for(let i=storage.length-1;i>=0;i--){const key=storage.key(i);if(key?.startsWith(prefix+user+':'))storage.removeItem(key);}}catch{} },
    };
  }
  const tools = {editable, hashtags, publicCopy, fingerprint, decision, contrasts, shortlist, createEditStore, priority, reviewRank};
  if (typeof module !== 'undefined') module.exports = tools;
  else root.CreationTools = tools;
})(typeof window !== 'undefined' ? window : this);
