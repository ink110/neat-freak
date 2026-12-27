(async () => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  let data = JSON.parse($('#payload').textContent);
  if (data.gzip) {
    try {
      const bytes = Uint8Array.from(atob(data.gzip), (c) => c.charCodeAt(0));
      const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
      data = await new Response(stream).json();
    } catch (e) {
      $('#loading').textContent = '这份报告包含压缩数据。请用新版 Safari 或 Chrome 打开完整的 HTML 文件。';
      return;
    }
  }
  $('#payload').remove();
  const token = new URLSearchParams(location.hash.slice(1)).get('token');
  const live = Boolean(token && location.hostname === '127.0.0.1' && location.protocol === 'http:');
  const key = 'neat:' + data.reportId;
  let items = data.items,
    by = new Map(items.map((x) => [x.id, x]));
  const icons = {
    home: 'M3 4h7v7H3zM14 4h7v7h-7zM3 15h7v6H3zM14 15h7v6h-7z',
    desktop: 'M3 4h18v13H3zM12 17v4M8 21h8',
    risk: 'M12 2l9 4v6q-1 7-9 10Q4 19 3 12V6zM12 8v5m0 3v.2',
    folder: 'M3 5h7l2 3h9v12H3zM3 11h18',
    copy: 'M9 8h12v13H9zM15 5V3H3v13h3',
    check: 'M4 12l5 5L20 6',
    down: 'M6 9l6 6 6-6',
    right: 'M9 5l7 7-7 7',
    arrow: 'M4 12h16m-6-6 6 6-6 6',
    menu: 'M3 6h18M3 12h18M3 18h18',
    close: 'M6 6l12 12M18 6 6 18',
    trash: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
    star: 'M12 3q0 9-9 9 9 0 9 9 0-9 9-9-9 0-9-9M5 2v5M2.5 4.5h5',
    note: 'M5 3h10l4 4v14H5zM14 3v6h5m-10 4h6m-6 4h4',
    merge: 'M5 20v-3q0-3 3-3h8q3 0 3 3v3M12 14V3M8 7l4-4 4 4',
    video: 'M2 6h14v13H2zM16 10l6-3v11l-6-3z',
    image: 'M3 3h18v18H3zM3 17l6-6 6 6 3-3 3 3M15 8h.1',
    hold: 'M6 3h12v18l-6-4-6 4z',
    time: 'M4 10a8 8 0 1 1 1 7M4 5v5h5M12 8v5l3 2',
    upload: 'M12 16V3M7 8l5-5 5 5M3 15v6h18v-6',
    download: 'M12 3v13M7 11l5 5 5-5M3 16v5h18v-5',
    search: 'M18 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M16 15l5 6',
    help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 0 1 6 0c0 2-3 2-3 5m0 3h.1',
    pack: 'M3 7l9-4 9 4v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7 5l9 5',
    code: 'M8 6l-6 6 6 6M16 6l6 6-6 6M14 3l-4 18',
    checklist: 'M9 6h12M9 12h12M9 18h12M2 5l2 2 2-3M2 11l2 2 2-3M2 17l2 2 2-3',
    book: 'M12 6q-4-3-10-2v15q6-1 10 2 4-3 10-2V4q-6-1-10 2v15',
    drive: 'M6 4h12l4 10v6H2v-6zM2 14h20M17 17h1M7 17h1',
  };
  const icon = (n) =>
    `<i aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[n] || icons.note}"/></svg></i>`;
  document.querySelectorAll('[data-icon]').forEach((e) => (e.outerHTML = icon(e.dataset.icon)));
  const esc = (v) =>
    String(v ?? '').replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
    );
  const name = (x) => x.title || x.path.split('/').pop();
  const size = (n) => {
    let a = 0;
    while (n >= 1024 && a < 4) {
      n /= 1024;
      a++;
    }
    return (a ? n.toFixed(n >= 100 && a < 3 ? 1 : 2) : n) + ' ' + ['B', 'KiB', 'MiB', 'GiB', 'TiB'][a];
  };
  const day = (t) => (t ? new Date(t * 1000).toLocaleDateString('sv-SE') : '无记录');
  const date = (t) => (t ? day(t) + ' ' + new Date(t * 1000).toTimeString().slice(0, 5) : '无记录');
  const tag = (x, t) => x.tags.includes(t);
  const kind = (x) =>
    x.type === 'dir'
      ? 'dir'
      : {
          mp4: 'video',
          mov: 'video',
          wav: 'video',
          jpg: 'image',
          png: 'image',
          md: 'doc',
          pdf: 'red',
          epub: 'book',
          dmg: 'pack',
          zip: 'pack',
          html: 'code',
          py: 'code',
        }[x.path.split('.').pop().toLowerCase()] || 'doc';
  function ico(x) {
    const type = kind(x);
    return `<i class="ico ${type}">${icon({ dir: 'folder' }[type] || type)}</i>`;
  }
  const act = {
    keep: ['保留', 'hold', '让文件留在原处，同时保护它不被上级目录的操作带走。'],
    move: ['移入新文件夹', 'folder', '在归档位置新建文件夹，移入选中的原件。'],
    merge: ['合并归档', 'merge', '将多项放进同一个新文件夹，保留各自内部结构和文件名。'],
    trash: ['移到废纸篓', 'trash', '可从废纸篓取回。清空前仍会占用磁盘。'],
    delete: ['永久删除', 'close', '完全删除原件，不经过废纸篓。执行时需再次输入确认文字。'],
    clear: ['取消标记', 'close', '回到待判断状态。'],
  };
  const plan = new Map(),
    selected = new Set(),
    done = new Set(data.completed || []);
  let main;
  const groups = new Map();
  let view = 'all',
    limit = 12,
    sort = 'priority',
    query = '',
    saving = Promise.resolve(),
    undo = null,
    busy = false;
  const action = (x) => plan.get(x.id)?.action;
  const num = (n) => n.toLocaleString('en-US');
  const uniqueSum = (list) => {
    const paths = new Set(list.map((x) => x.path));
    return list.reduce((n, x) => {
      let p = x.path;
      while (p.lastIndexOf('/') > 0) {
        p = p.slice(0, p.lastIndexOf('/'));
        if (paths.has(p)) return n;
      }
      return n + x.size;
    }, 0);
  };
  const button = (cmd, text, cls = '', id = '') =>
    `<button class="${cls}" data-cmd="${cmd}" data-id="${id}">${text}</button>`;
  const close = () => {
    if (!busy) $('#modal').close();
  };
  const modal = $('#modal');
  let focusKey = '';
  function rememberFocus() {
    const b = document.activeElement;
    focusKey = b?.dataset.cmd
      ? '[data-cmd="' + b.dataset.cmd + '"]' + (b.dataset.id !== undefined ? '[data-id="' + b.dataset.id + '"]' : '')
      : '';
  }
  modal.addEventListener('close', () => {
    const el =
      focusKey &&
      [...document.querySelectorAll(focusKey)].find((e) => e.getClientRects().length && !e.closest('dialog'));
    if (el) el.focus({ preventScroll: true });
    else if (focusKey) $('#review').focus({ preventScroll: true });
  });
  function popup(title, body, foot = '', cls = '') {
    modal.className = cls;
    modal.innerHTML = `<div class="modal-head"><h2 id="dialogTitle">${esc(title)}</h2><button data-cmd="close" aria-label="关闭">${icon('close')}</button></div><div class="body">${body}<div id="problem" class="alert" role="alert" hidden></div></div>${foot ? `<div class="dialog-foot">${foot}</div>` : ''}`;
    const wasOpen = modal.open;
    if (!wasOpen) {
      rememberFocus();
      modal.showModal();
      present(modal, cls === 'side' ? { x: 30, y: 0 } : { scale: 0.986, y: 9 });
    } else {
      present(modal.querySelector('.body'), { y: 4, duration: 0.18 });
    }
    modal.scrollTop = 0;
    modal.querySelector('[data-cmd=close]').focus({ preventScroll: true });
  }
  function error(msg) {
    if (!modal.open) popup('操作未完成', '');
    $('#problem').textContent = msg;
    $('#problem').hidden = false;
    $('#problem').scrollIntoView({ block: 'nearest' });
  }
  let timer;
  function toast(msg) {
    clearTimeout(timer);
    $('#toast').textContent = msg;
    $('#toast').hidden = false;
    timer = setTimeout(() => ($('#toast').hidden = true), 3000);
  }
  async function call(type, body = {}) {
    if (!live) throw Error('请先打开同一目录的「启动整理.command」。');
    let r;
    try {
      r = await fetch('/api/' + type, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Neat-Token': token },
        body: JSON.stringify(body),
      });
      return await r.json();
    } catch {
      throw Error('本机会话已断开，请重新打开「启动整理.command」。');
    }
  }
  function stateText(msg) {
    $('#status').textContent = msg;
    if (/失败|未能|无法/.test(msg)) toast(msg);
  }
  function getPlan() {
    return [...plan.values()];
  }
  function persist() {
    const values = getPlan();
    if (!live) {
      try {
        localStorage.setItem(key, JSON.stringify(values));
        stateText('选择已保存在当前浏览器');
      } catch {
        stateText('浏览器无法保存，请导出方案');
      }
      return;
    }
    stateText('正在保存方案…');
    saving = saving
      .catch(() => {})
      .then(async () => {
        const r = await call('state', { plan: values });
        if (!r.ok) throw Error(r.errors.join('\n'));
        stateText('方案已保存到报告目录');
      });
    saving.catch(() => stateText('保存失败，请导出方案备份'));
  }
  function setPlan(rows) {
    if (!Array.isArray(rows) || rows.length > 20000) throw Error('方案格式有误或超过 20,000 条上限。');
    const idx = new Map();
    for (const v of rows) {
      if (done.has(v?.id)) throw Error('方案包含已处理的项目，无法再次加入。请核对当前方案。');
      if (
        !v ||
        !by.has(v.id) ||
        idx.has(v.id) ||
        !['move', 'merge', 'trash', 'delete', 'keep'].includes(v.action) ||
        typeof v.folder !== 'string' ||
        (by.get(v.id).lock && v.action !== 'keep')
      )
        throw Error('方案有未知、重复或受保护的条目。');
      idx.set(v.id, { id: v.id, action: v.action, folder: v.folder });
    }
    plan.clear();
    idx.forEach((v, k) => plan.set(k, v));
  }
  function projectParts(x) {
    return (x.trashParts || []).map((id) => by.get(id)).filter((part) => part?.trashParent === x.id);
  }
  function manualNote(x) {
    if (x.manualCleanup) return x.manualNote || '建议核对内容和关联项目后再决定是否清理。';
    if (by.get(x.trashParent)?.manualCleanup) return '可在所属项目的「自主清理」里单独选择这个文件夹。';
    return '';
  }
  function canPick(x) {
    return (x?.manualCleanup || (x?.lock && projectParts(x).length)) &&
      !x.missing && !done.has(x.id) && !action(x) && !parentPlan(x);
  }
  function partButton(x, cls) {
    const parent = by.get(x.trashParent);
    const owner = parent?.manualCleanup && !x.manualCleanup ? parent : x;
    if (!canPick(owner) || action(x) || x.missing) return '';
    return button('partPicker', owner.manualCleanup ? '自主清理' : '分开清理', cls, owner.id);
  }
  function partConflict(part) {
    if (part.missing || done.has(part.id)) return '原位置找不到这项资料。';
    if (action(part) || blocked(part)) return '已有整理或保留标记。若要改选，请先在整理方案中撤回对应项。';
    for (const id of selected) {
      const path = by.get(id)?.path;
      if (path && (path === part.path || path.startsWith(part.path + '/') || part.path.startsWith(path + '/')))
        return '与已勾选的资料重叠，请先取消勾选。';
    }
    return '';
  }
  function partPicker(x, previous = []) {
    if (!canPick(x)) return error('请先核对项目或上级文件夹的保留标记和整理方案。');
    const parts = projectParts(x);
    const manual = x.manualCleanup;
    const permanent = previous[0]?.action === 'delete';
    const checked = new Set(previous.map((r) => r.id));
    const row = (part) => {
      const whole = part === x;
      const reason = partConflict(part);
      const label = whole && part.type === 'dir'
        ? (x.trashParts || tag(x, 'project') ? '整个项目文件夹' : '整个文件夹')
        : name(part);
      const path = whole ? x.path.split('/').pop() : part.path.slice(x.path.length + 1);
      return `<label class="partRow">
 <input type="checkbox" ${whole ? 'data-whole' : 'data-part'}="${esc(part.id)}" ${reason ? 'disabled' : checked.has(part.id) ? 'checked' : ''}>
 <span><b>${esc(label)}</b><small>${esc(path)}${part.count != null ? ' · 体检时 ' + num(part.count) + ' 份文件' : ''}</small>
 ${part.linkCount ? `<small>含 ${num(part.linkCount)} 个链接，只处理链接本身。</small>` : ''}
 ${reason ? `<small class="negative">${esc(reason)}</small>` : ''}</span>
 <b>${size(part.size)}</b></label>`;
    };
    const split = parts.length ? `
 <div class="partHeading"><label><input type="checkbox" data-all-parts>${manual ? '全选下列子文件夹' : '全选可清理项'}</label>
 ${manual ? '<small>可单独勾选</small>' : ''}</div>${parts.map(row).join('')}
 ${!manual && x.trashNote ? `<p class="tip">${esc(x.trashNote)}</p>` : ''}` : '';
    const title = manual ? '自主清理' : '分开清理';
    const compare = manual && parts.length > 0;
    popup(
      title,
      `<div class="cleanupOptions"><h2>${esc(name(x))}</h2><p class="muted">${esc(x.path)}</p>
 <p>${manual ? '只处理这次勾选的内容，原方案保持不变。' : '只把勾选的文件夹移到废纸篓。其他内容留在原处，原整理方案不会执行。'}</p>
 ${manual ? `<div class="cleanupModes" role="radiogroup" aria-label="清理方式">
 <label><input type="radio" name="cleanupMode" value="trash" ${permanent ? '' : 'checked'}>移到废纸篓</label>
 <label><input type="radio" name="cleanupMode" value="delete" ${permanent ? 'checked' : ''}>永久删除</label>
 </div>
 <p class="alert dangerNote" data-delete-warning role="alert" hidden>永久删除会跳过废纸篓，无法撤销。请先确认没有需要保留的内容。</p>
 ${compare && x.trashNote ? `<p class="tip" data-split-note hidden>${esc(x.trashNote)}</p>` : ''}` : ''}</div>
 <div class="cleanupScope">${manual ? `${row(x)}<div class="alert">${esc(manualNote(x))}</div>
 ${parts.length ? '<div class="scopeDivider">或仅清理部分内容</div>' : ''}` : ''}
 ${split}</div>
 ${live ? '' : `<p class="alert">请双击报告文件夹里的「启动整理.command」，在本机页面打开「${title}」。</p>`}`,
      '<div role="status" id="partCount"></div>' +
        button('close', '取消', 'secondary') + button('partPreview', '核验并预览', 'primary', x.id),
      compare ? 'cleanupPicker compareScope' : 'cleanupPicker',
    );
    updateParts();
  }
  function updateParts(changed) {
    const boxes = [...modal.querySelectorAll('[data-part]:enabled')];
    const whole = modal.querySelector('[data-whole]');
    const toggle = modal.querySelector('[data-all-parts]');
    if (changed === toggle && toggle) boxes.forEach((b) => (b.checked = toggle.checked));
    if (whole && changed?.checked) {
      if (changed === whole) boxes.forEach((b) => (b.checked = false));
      else if (changed === toggle || boxes.includes(changed)) whole.checked = false;
    }
    const picked = boxes.filter((b) => b.checked).map((b) => by.get(b.dataset.part));
    if (toggle) {
      toggle.disabled = !boxes.length;
      toggle.checked = boxes.length > 0 && picked.length === boxes.length;
      toggle.indeterminate = picked.length > 0 && picked.length < boxes.length;
    }
    if (whole) {
      if (whole.checked) picked.push(by.get(whole.dataset.whole));
      if ($('[data-split-note]')) $('[data-split-note]').hidden = whole.checked || !picked.length;
      $('[data-delete-warning]').hidden = !$('[name=cleanupMode][value=delete]').checked;
    }
    const scope = whole?.checked && toggle ? '整个项目' : `已选 ${picked.length} 项`;
    $('#partCount').textContent = picked.length ? `${scope} · ${size(uniqueSum(picked))}` : '请勾选要清理的内容';
    modal.querySelector('[data-cmd=partPreview]').disabled = !live || !picked.length;
  }
  function detail(x) {
    const id = x.id,
      caution = manualNote(x),
      refs = x.refs || [],
      g = groups.get(x.group) || [];
    const events =
      x.events ||
      [
        { time: x.created, text: '文件创建时间记录', source: '文件系统' },
        { time: x.modified, text: '文件最后修改', source: '文件系统' },
        { time: x.lastUsed, text: '系统记录了最后一次使用', source: 'Spotlight' },
      ].filter((v) => v.time);
    let extra = '';
    const previews = (x.previews || []).filter((p) => /^data:image\/(jpeg|png);base64,[A-Za-z0-9+/]+=*$/.test(p.src));
    const gallery = previews.length
      ? `<details open class="gallery"><summary>本地预览 · ${previews.length} 张</summary>${previews.map((p) => `<figure><figcaption>${esc(p.label)}</figcaption><img alt="${esc(p.label)}" src="${esc(p.src)}"></figure>`).join('')}</details>`
      : '';
    if (x.dup !== undefined) {
      const [hash, all] = data.groups[x.dup];
      const ids = all.filter((id) => by.has(id));
      extra += `<details><summary>核对相同内容 · ${ids.length} 份</summary><div>SHA-256 · ${esc(hash)}</div>${ids.map((t) => `<div class="line"><span>${esc(by.get(t).path)}</span>${t === id ? '当前项' : button('detail', '查看', 'secondary', t)}</div>`).join('')}</details>`;
    }
    if (refs.length)
      extra += `<details><summary>提及此项的文档 · ${refs.length} 条</summary>${refs.map(([s, n, t, k]) => `<div>${esc(s)} · 第 ${n} 行<br><small>${k === 'internal' ? '内部 ' : ''}${esc({ absolute: '绝对路径', relative: '相对路径', filename: '文件名线索', ambiguous: '同名待查' }[t] || t)}</small></div>`).join('')}</details>`;
    if (x.extra?.length)
      extra += `<details open><summary>关联位置与补充说明</summary>${x.extra.map((t) => `<div>${esc(t)}</div>`).join('')}</details>`;
    if (g.length > 1 && !x.missing)
      extra += `<details><summary>同组 · ${esc(x.group)} · ${g.length} 项</summary>${g.map((a) => `<div class="line"><span>${esc(name(a))}</span>${button('detail', '详情', 'secondary', a.id)}</div>`).join('')}${button('group', '勾选可整理项', 'secondary', id)}</details>`;
    const note =
      [x.purpose, x.outcome].filter(Boolean).join(' ') ||
      x.why ||
      (x.dup !== undefined
        ? '在此次体检范围内找到了字节相同的文件。逐项对照使用位置，检查项目是否需要独立副本。'
        : x.type === 'dir'
          ? '此目录包含已扫描的子文件。请结合路径和最近变动判断用途。'
          : '文件用途还需结合来源和引用核对。');
    popup(
      '文件详情',
      `<div class="inline">${ico(x)}<small>${size(x.size)} ${x.count != null ? ' · ' + num(x.count) + ' 份文件' : ''} · ${esc(x.priority || '待判断')}</small></div>
 <h2 style="margin:12px 0">${esc(name(x))}</h2><p>${esc(note)}</p>
 ${x.basis ? '<p><small>依据 · ' + esc(x.basis) + '</small></p>' : ''}
 <div class="path">${esc(x.path)}</div>
 <div class="inline">${button('copy', '复制路径', '', id)}${live ? button('reveal', '在访达中显示', '', id) : ''}</div>
 ${!caution && x.advice && x.advice !== x.lock ? `<div class="tip">${esc(x.advice)}</div>` : ''}
 ${caution ? `<div class="alert">${esc(caution)}</div>` : x.lock ? `<div class="alert">已保护 · ${esc(x.lock)}</div>` : ''}
 ${gallery}
 <h3>时间记录</h3>
 ${[
   ['创建时间', x.created],
   ['最后修改', x.modified],
   ['系统最后使用', x.lastUsed],
 ]
   .map(([t, v]) => `<div class="line"><span>${t}</span><b>${date(v)}</b></div>`)
   .join('')}
 <p><small>${esc(data.hints[x.hint])} 这些记录无法还原完整的操作历史。</small></p>
 ${
   events.length
     ? `<h3>发生过什么</h3><ul>${events
         .sort((a, b) => b.time - a.time)
         .map((v) => `<li>${esc(v.text)}<small>${date(v.time)} · ${esc(v.source)}</small></li>`)
         .join('')}</ul>`
     : ''
 }
 ${extra}`,
      (done.has(id) || x.missing || blocked(x)
        ? esc(itemState(x))
        : button('hold', action(x) === 'keep' ? '取消保留' : '标记保留', 'secondary', id) +
            (x.lock ? '' : button('choose', '选择处理方式', 'primary', id))) +
        partButton(x, 'primary'),
      'side',
    );
  }
  let editing = [],
    draft = '',
    draftFolder = '';
  function choose(ids, initial) {
    editing = ids;
    const rows = ids.map((t) => by.get(t));
    if (!rows.length) return;
    const first = rows[0];
    const one = rows.length === 1;
    draft = initial || (one ? action(first) : '') || '';
    const suggested = first.group && rows.every((x) => x.group === first.group) ? first.group : '';
    draftFolder = plan.get(first.id)?.folder || suggested || '整理归档 ' + day(data.started);
    const locked = rows.some((x) => x.lock);
    if (locked && draft && draft !== 'keep') draft = '';
    const options = Object.entries(act).filter(([a]) =>
      a === 'clear' ? ids.some((k) => plan.has(k)) : a === 'keep' || !locked,
    );
    popup(
      one ? '选择处理方式' : '批量处理 ' + ids.length + ' 项',
      `<h3 style="margin:0">${one ? esc(name(first)) : size(uniqueSum(rows))}</h3>
 <p class="muted">${one ? esc(first.path) : '所勾选的项目采用相同操作，可在执行前逐项修改。'}</p>
 ${!one ? `<details><summary>调整已选的 ${rows.length} 项</summary><div class="batchCheck">${rows.map((x) => `<label class="fileChoice"><input type="checkbox" data-edit="${x.id}" checked><span title="${esc(x.path)}">${esc(name(x))}</span><small>${size(x.size)}</small></label>`).join('')}</div></details>` : ''}
 ${locked ? '<div class="alert">' + esc(first.lock) + '</div>' : ''}
 ${options.map(([a, [label, n, desc]]) => `<button class="choice ${a === 'delete' ? 'negative' : ''}" data-cmd="option" data-id="${a}">${icon(n)}<span><b>${label}</b><small>${desc}</small></span></button>`).join('')}
 <div id="folderBlock"><h3>新文件夹名称</h3><input type="text" id="folderName" maxlength="150" aria-label="新文件夹名称" value="${esc(draftFolder)}"><small id="dest"></small><p id="mergeHint" class="muted"></p></div>`,
      button('close', '取消', 'secondary') + button('apply', '加入方案', 'primary'),
    );
    showChoice();
  }
  function showChoice() {
    document.querySelectorAll('.choice').forEach((b) => b.classList.toggle('chosen', b.dataset.id === draft));
    const folder = ['move', 'merge'].includes(draft);
    $('#folderBlock').hidden = !folder;
    $('#mergeHint').textContent =
      draft === 'merge'
        ? '至少两项使用同一个新文件夹名。若只选了一项，可再添加其他文件。'
        : '只移动选中的原件，现有同名目录不会覆盖。';
    $('#dest').textContent = data.archive + '/' + $('#folderName').value;
    const b = $('[data-cmd="apply"]');
    b.disabled = !draft || !editing.length;
    b.textContent = draft === 'clear' ? '取消标记' : draft === 'keep' ? '标记保留' : '加入方案';
  }
  function apply() {
    const folder = ['move', 'merge'].includes(draft) ? $('#folderName').value.trim() : '';
    if (['move', 'merge'].includes(draft) && (!folder || /^[.]|[\\/:\x00-\x1f]/.test(folder) || folder.endsWith('.')))
      return error('请使用单层文件夹名称，不能以点开头，不能包含斜线或冒号。');
    if (!draft) return;
    if (!['keep', 'clear'].includes(draft)) {
      const paths = new Set(editing.map((id) => by.get(id).path));
      if (editing.some((id) => ancestors(by.get(id).path).some((p) => paths.has(p))))
        return error('选中了目录和内部文件，请只选其中一层。');
    }
    undo = getPlan();
    const next = new Map(plan);
    for (const id of editing) {
      if (draft === 'clear') next.delete(id);
      else next.set(id, { id, action: draft, folder });
    }
    setPlan([...next.values()]);
    persist();
    for (const id of editing) selected.delete(id);
    close();
    redraw();
    toast(draft === 'clear' ? '标记已取消' : '已更新选择，尚未改变文件');
    return true;
  }
  function saveAs() {
    const payload = JSON.stringify(
      {
        version: 1,
        reportId: data.reportId,
        plan: getPlan(),
        details: getPlan().map((v) => ({ name: name(by.get(v.id)), action: act[v.action][0], folder: v.folder })),
      },
      null,
      2,
    );
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([payload], { type: 'application/json' }));
    a.download = '整理方案-' + day(data.started) + '.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }
  let incoming;
  async function readFile(file) {
    if (!file) return;
    try {
      if (file.size > 16 * 1024 * 1024) throw Error('方案文件太大。');
      const obj = JSON.parse(await file.text());
      if (obj.reportId !== data.reportId || !Array.isArray(obj.plan))
        throw Error('这份方案和当前体检报告不匹配。请使用同一份报告导出的 JSON。');
      incoming = obj.plan;
      popup(
        '导入整理方案',
        `<p>载入 ${incoming.length} 项选择，替换当前的 ${plan.size} 项标记。导入后仍需预览确认才会执行。</p>`,
        button('close', '取消', 'secondary') + button('load', '确认导入', 'primary'),
      );
    } catch (e) {
      error(e.message);
    }
  }
  const checks = () => {
    const paths = new Map(getPlan().map((v) => [by.get(v.id).path, v]));
    const issues = new Set(),
      counts = {},
      names = new Set();
    for (const v of plan.values()) {
      const x = by.get(v.id);
      let p = x.path;
      while (p.lastIndexOf('/') > 0) {
        p = p.slice(0, p.lastIndexOf('/'));
        const parent = paths.get(p);
        if (parent && (parent.action !== 'keep' || v.action !== 'keep'))
          issues.add('目录和内部条目有选择冲突，请复核「' + name(x) + '」。');
      }
      if ((x.missing || x.lock) && v.action !== 'keep') issues.add('有文件不在原位或受保护，请撤回该项。');
      if (v.action === 'merge') counts['#' + v.folder] = (counts['#' + v.folder] || 0) + 1;
      if (v.folder) {
        const dest = (v.folder + '/' + x.path.split('/').pop()).normalize().toLowerCase();
        if (names.has(dest)) issues.add('目标有同名文件，请分开处理。');
        names.add(dest);
      }
    }
    for (const [f, c] of Object.entries(counts)) if (c < 2) issues.add('合并到「' + f.slice(1) + '」至少需要两项。');
    return [...issues];
  };

  function reviewBuckets() {
    const collected = new Map();
    for (const v of getPlan()) {
      const x = by.get(v.id);
      const k = JSON.stringify([v.action, v.folder, v.folder ? '' : x.group || x.path]);
      if (!collected.has(k)) collected.set(k, []);
      collected.get(k).push(v);
    }
    return [...collected.values()].sort(
      (a, b) => Number(b[0].action === 'delete') - Number(a[0].action === 'delete'),
    );
  }
  function review() {
    const all = getPlan(),
      work = all.filter((v) => v.action !== 'keep'),
      permanent = work.filter((v) => v.action === 'delete');
    const problems = checks();
    const line = (v) => {
      const x = by.get(v.id);
      return `<div class="line planLine"><span><b>${esc(name(x))}</b><small>${esc(x.path)} · ${size(x.size)}</small></span>${button('choose', '修改', 'secondary', x.id)}${button('remove', '撤回', '', x.id)}</div>`;
    };
    const list = reviewBuckets()
      .map((values) => {
        const first = values[0],
          item = by.get(first.id),
          grouped = values.length > 1;
        const title = first.folder || (grouped ? item.group : name(item)),
          destructive = first.action === 'delete';
        const total = uniqueSum(values.map((v) => by.get(v.id)));
        const rest = grouped
          ? `<details><summary>查看并调整 ${num(values.length)} 项</summary>${values.map(line).join('')}</details>`
          : '';
        return `<div class="planGroup">
   <div class="groupSummary"><i class="opIcon ${destructive ? 'neg' : ''}">${icon(destructive ? 'trash' : act[first.action][1])}</i><div><strong>${esc(title)}</strong>
   <small>${esc(act[first.action][0])} · ${values.length} 项 · ${size(total)}</small>
   ${first.folder ? `<small>移至 ${esc(data.archive + '/' + first.folder)}</small>` : grouped ? '' : `<small>${esc(item.path)}</small>`}</div>
   <div class="groupActions">${first.folder ? button('renameGroup', '整组改名', 'secondary', first.id) : grouped ? '' : button('choose', '修改', 'secondary', first.id)}
   ${button(grouped ? 'removeGroup' : 'remove', grouped ? '整组撤回' : '撤回', '', first.id)}</div></div>
   ${rest}</div>`;
      })
      .join('');
    const n = work.length,
      kept = all.length - n;
    popup(
      '整理方案',
      `<div class="big">${n} 项待处理${kept ? ' · ' + kept + ' 项保留' : ''}</div>
 ${permanent.length ? `<div class="alert">${permanent.length} 项将永久删除，共 ${size(uniqueSum(permanent.map((v) => by.get(v.id))))}，不经过废纸篓。</div>` : ''}
 ${problems.length ? '<div class="alert">' + esc(problems.slice(0, 5).join('\n')) + '</div>' : ''}
 <p class="modeTip">${live ? '下一步核验原件和去向。输入确认文字后才会执行。' : '离线模式只保存选择。导出方案，双击同目录的「启动整理.command」，再导入方案并核对。'}</p>
 <div class="inline">${button('import', '导入方案', 'secondary') + (live ? button('export', '导出方案', 'secondary') : '')}${undo !== null ? button('undo', '撤销上次选择', 'secondary') : ''}</div>
 ${list || '<div class="empty">还没有选择。在卡片上选择保留、清理或归类。</div>'}`,
      button('close', '继续选择', 'secondary') +
        (live
          ? `<button class="primary" data-cmd="preview" ${work.length && !problems.length ? '' : 'disabled'}>核验并预览</button>`
          : button('export', '导出整理方案', 'primary')),
      'wide',
    );
  }

  let ticket, staged, word, recheckToken, partOwner;
  const editPreview = () => button(partOwner ? 'partBack' : 'review', '返回修改', 'secondary');
  function changeList(changes, editable = false) {
    return changes
      .map(({ id, path, details, blocked }) => {
        const operation = partOwner ? staged.find((v) => v.id === id)?.action : plan.get(id)?.action;
        const show = (line) => `<p><bdi>${esc(line)}</bdi></p>`;
        const extra = details.length > 6
          ? `<details><summary>展开其余 ${num(details.length - 5)} 条变化</summary>${show(details.slice(5).join('\n'))}</details>`
          : '';
        return `<article class="changeItem">
 <div class="changeTitle"><strong><bdi>${esc(path.split('/').pop())}</bdi></strong>
 ${blocked ? '<b class="negative">暂不可处理</b>' : ''}
 ${operation ? `<span class="${operation === 'delete' ? 'negative' : 'muted'}">${esc(act[operation][0])}</span>` : ''}
 ${editable && operation ? button(partOwner ? 'partRemove' : 'remove', '撤回这项', 'secondary', esc(id)) : ''}</div>
 <small><bdi>${esc(path)}</bdi></small>
 ${(extra ? details.slice(0, 5) : details).map(show).join('')}${extra}
 </article>`;
      })
      .join('');
  }
  function showChanges(result) {
    const { changes, errors } = result;
    ticket = null;
    recheckToken = result.recheckToken;
    const blocked = changes.filter((v) => v.blocked).length;
    popup(
      num(changes.length) + ' 项需要重新核验',
      `<p>已保留你的选择。重新核验只更新本次预览，不会移动或删除文件。</p>
 ${blocked ? `<p class="alert">${num(blocked)} 项暂不可处理。请先解决下方问题再核验，或撤回对应项。</p>` : ''}
 ${errors?.length ? '<div class="alert">' + esc(errors.join('\n')) + '</div>' : ''}
 ${changeList([...changes].sort((a, b) => Number(b.blocked) - Number(a.blocked)), true)}`,
      editPreview() + button('recheck', '一键重新核验', 'primary'),
      'wide',
    );
  }
  function retryCleanup(result) {
    ticket = recheckToken = null;
    popup(
      '请重新核验所选内容',
      `<div class="alert">${esc(result.errors.join('\n'))}</div>
 ${staged[0].action === 'trash' ? '<p>请先在访达核对原件和废纸篓。系统不会自动改为永久删除。</p>' : ''}
 <p>已保留你的选择。重新核验只更新预览，仍需你确认后才会执行。</p>
 ${staged.map((v) => `<div class="line"><span><b>${esc(act[v.action][0])}</b><small>${esc(by.get(v.id).path)}</small></span></div>`).join('')}`,
      editPreview() + button('recheck', '一键重新核验', 'primary'),
    );
  }
  async function preview(recheck = false, project = null) {
    const token = recheck && recheckToken;
    ticket = recheckToken = null;
    await saving;
    if (!recheck) {
      partOwner = project;
      const mode = project?.manualCleanup ? $('[name=cleanupMode]:checked')?.value : 'trash';
      staged = partOwner
        ? [...modal.querySelectorAll('[data-part]:enabled:checked,[data-whole]:enabled:checked')].map((b) => ({
            id: b.dataset.part || b.dataset.whole, action: mode, folder: '',
          }))
        : getPlan();
    }
    const manual = !!partOwner?.manualCleanup;
    const mode = staged[0]?.action;
    if (partOwner) {
      const whole = manual && staged.length === 1 && staged[0].id === partOwner.id;
      const scope = whole ? [partOwner] : projectParts(partOwner);
      const allowed = new Set(scope.filter((part) => !partConflict(part)).map((part) => part.id));
      if (!live || !canPick(partOwner) || !staged.length ||
          (mode !== 'trash' && !(manual && mode === 'delete')) ||
          staged.some((v) => v.action !== mode || !allowed.has(v.id)))
        return error('所选项目有冲突，请返回重新选择。');
    }
    let r;
    if (manual) {
      r = await call('cleanup', { id: partOwner.id, plan: staged });
      if (!r.ok && r.manual && !r.operations?.length) return retryCleanup(r);
    } else {
      if (token) r = await call('recheck', { plan: staged, recheckToken: token });
      // An expired check may discover new changes. Always show them before retrying.
      if (!r || r.expired) r = await call('preview', { plan: staged });
    }
    if (!r.ok && r.changes?.length) return showChanges(r);
    if (!r.ok) return error(r.errors.join('\n'));
    if (partOwner) {
      const ids = new Set(r.operations.map((v) => v.id));
      const target = staged.length === 1 ? by.get(staged[0].id).path.split('/').pop() : `${staged.length} 项`;
      const expected = mode === 'delete' ? '永久删除 ' + target : '移到废纸篓';
      if (manual !== !!r.manual || r.requiredConfirmation !== expected || r.operations.length !== staged.length ||
          staged.some((v) => !ids.has(v.id)) ||
          r.operations.some((v) => v.action !== mode || by.get(v.id)?.path !== v.source))
        return error('预览与勾选的内容或操作不一致，请重新核验。');
    }
    ticket = r.ticket;
    word = r.requiredConfirmation;
    const permanent = r.operations.filter((v) => v.action === 'delete').length;
    const nativeTrash = (v) => v.action === 'trash' && (v.nativeTrash || r.nativeTrash);
    const tip = permanent ? '包含 ' + permanent + ' 项永久删除，跳过废纸篓，无法撤销。'
      : r.operations.some(nativeTrash) ? '将交由 macOS 移到废纸篓。失败时不会改为永久删除。'
      : '移动前已检查目标和冲突。';
    popup(
      '最后核对',
      `<h2>${r.operations.length} 项文件操作</h2>
 ${partOwner ? '<p>只处理下列内容，不会执行原整理方案。</p>' : ''}
 ${manual && r.summary?.length ? `<div class="tip">${esc(r.summary.join('\n'))}</div>` : ''}
 ${r.changes?.length ? `<p class="tip">已按当前文件状态重新核验，尚未执行。退出或修改方案后需再次核验。</p>
 <details><summary>查看本次核验的 ${num(r.changes.length)} 项变化</summary>${changeList(r.changes)}</details>` : ''}
 <div class="${permanent ? 'alert dangerNote' : 'tip'}">${tip} 分批操作发生错误时已完成项不会自动回滚，结果会保存至本地。</div>
 ${r.operations.map((v) => `<div class="line"><span><b>${esc(act[v.action][0])}</b><small>${esc(v.source)}</small>${nativeTrash(v) ? '<small>→ macOS 废纸篓</small>' : v.destination ? '<small>→ ' + esc(v.destination) + '</small>' : ''}</span></div>`).join('')}
 <label for="confirm">输入「${esc(word)}」确认，上述核验 5 分钟内有效</label><input id="confirm" autocomplete="off" type="text" placeholder="${esc(word)}">`,
      editPreview() +
        `<button class="${permanent ? 'danger' : 'primary'}" data-cmd="execute" disabled>执行以上操作</button>`,
      'wide',
    );
  }
  async function execute() {
    if (!ticket || $('#confirm').value !== word) return;
    const confirmation = $('#confirm').value,
      pass = ticket;
    ticket = null;
    $('[data-cmd="execute"]').disabled = true;
    const r = await call('execute', { ticket: pass, plan: staged, confirmation });
    if (partOwner?.manualCleanup && r.manual && !r.ok && !r.operations?.length && !r.log) return retryCleanup(r);
    if (!r.ok && r.changes?.length && !r.operations?.length && !r.log) return showChanges(r);
    const completed = new Set((r.operations || []).map((v) => v.source));
    if (completed.size) {
      for (const x of items) {
        if (completed.has(x.path) || ancestors(x.path).some((a) => completed.has(a))) {
          done.add(x.id);
          selected.delete(x.id);
          plan.delete(x.id);
        }
      }
      undo = null;
      resetInventory();
      redraw();
    }
    if (r.ok && !r.errors?.length) {
      modal.close();
      modal.replaceChildren();
      if (items.length) toast('整理成功');
      return;
    }
    const checkTrash = !r.ok && !completed.size && staged.some((v) => v.action === 'trash');
    popup(
      r.ok ? '整理提醒' : '整理已暂停',
      `<p>${esc((r.errors || []).join('\n'))}</p>
 ${checkTrash ? '<p class="alert">请先在访达核对原件和废纸篓。确认原件仍在后，再返回修改。系统不会自动改为永久删除。</p>' : ''}
 ${r.log ? '<p>操作记录见报告目录中的 ' + esc(r.log) + '</p>' : ''}`,
      (checkTrash ? editPreview() : '') + button('close', '知道了', 'primary'),
    );
  }

  /*DASHBOARD*/
  function help() {
    popup(
      '怎样执行整理方案',
      `<p>${live ? '在「整理方案」里点「核验并预览」，核对每个文件的原路径和去向，输入页面提示的文字后执行。' : '当前是离线报告，草稿只保存在这个浏览器。先从「整理方案」导出，再双击同目录的「启动整理.command」。在新窗口打开「整理方案」，导入后点「核验并预览」，按提示确认。导入会替换本机已有方案。'}</p>
  <p>文件有变化时，先看每一项的变化说明，再点「一键重新核验」。你的选择会保留，确认执行前不会动文件。</p>
  ${items.some((x) => x.manualCleanup) ? '<p>带「自主清理」的项目可单独处理。勾选整个文件夹会带走里面的所有内容。如果只想清理某几个版本，请勾选对应的子文件夹。默认移到废纸篓，永久删除需要你主动选择。</p>' : ''}
  <h3>先做决定，随时能改</h3><p>核对上方可清理的内容和大小，再点「加入清理方案」。只有确认不要的文件会列入移到废纸篓的方案。筛选后只处理匹配项，勾选后只处理所选项。已安排、有保护或需要审核的文件都会跳过。永久删除需要单独选择。红色的过程产物也可能需要保留。</p><p>点「一键归类」可以修改文件夹名或取消单项。归档到 ${esc(data.archive)}，保留文件名和子目录。只支持同一磁盘。</p>
  <details><summary>扫描范围和时间说明</summary><p>图表只统计剩余资料，按扫描时的逻辑大小计算。实际释放量可能不同。创建时间可能来自复制，使用日期取自系统记录，不能据此判断是谁做了什么。点卡片查看时间线和引用。</p>${data.roots.filter((p) => !hiddenRoots.has(p)).map((p) => '<div>' + esc(p) + '</div>').join('')}<p>${esc((data.notices || []).join(''))}</p></details>
  <p>报告包含私人路径，请保存在本机。</p>`,
      (live ? button('disconnect', '关闭本机会话', 'secondary') : '') + button('review', '整理方案', 'primary'),
    );
  }
  async function command(cmd, id, b) {
    const x = by.get(id);
    switch (cmd) {
      case 'filter':
        filterBy(id);
        break;
      case 'slice':
        filterBy('space' + id, true);
        break;
      case 'clear':
        filterBy('all', true);
        break;
      case 'more':
        limit += 16;
        drawRows();
        break;
      case 'expand':
        toggleGroup(id);
        break;
      case 'batch':
        choose(available(targeted(cards.get(id))).map((x) => x.id));
        break;
      case 'save':
        direct(cards.get(id), 'keep');
        break;
      case 'unmark':
        direct(cards.get(id), 'clear');
        break;
      case 'recoverable': {
        const change = cards
          .get(id)
          .filter((x) => action(x) === 'delete' && !x.lock && !x.missing && !done.has(x.id));
        if (change.length) {
          editing = change.map((x) => x.id);
          draft = 'trash';
          apply();
        }
        break;
      }
      case 'quick':
        direct(id ? cards.get(id) : cleanScope(), 'trash');
        break;
      case 'tidyOne':
        tidy(String(association.get(id).index), id);
        break;
      case 'tidy':
        tidy(id);
        break;
      case 'tidySave':
        tidySave();
        break;
      case 'detail':
        detail(x);
        break;
      case 'partPicker':
        partPicker(x);
        break;
      case 'partBack':
      case 'partRemove':
        ticket = recheckToken = null;
        partPicker(partOwner, cmd === 'partRemove' ? staged.filter((v) => v.id !== id) : staged);
        break;
      case 'hold':
        editing = [id];
        draft = action(x) === 'keep' ? 'clear' : 'keep';
        apply();
        break;
      case 'removeGroup': {
        const group = reviewBuckets().find((v) => v[0].id === id);
        if (group) {
          undo = getPlan();
          for (const v of group) plan.delete(v.id);
          persist();
          redraw();
          review();
        }
        break;
      }
      case 'remove':
        undo = getPlan();
        plan.delete(id);
        persist();
        redraw();
        review();
        break;
      case 'undoHere':
      case 'undo':
        if (undo !== null) {
          setPlan(undo);
          undo = null;
          persist();
          redraw();
          if (modal.open) review();
          else toast('已撤销上次选择');
        }
        break;
      case 'copy':
        try {
          await navigator.clipboard.writeText(x.path);
          const prev = b.textContent;
          b.textContent = '已复制';
          setTimeout(() => (b.textContent = prev), 1300);
        } catch {
          error('请直接选择路径文字复制。');
        }
        break;
      case 'reveal': {
        const r = await call('reveal', { id });
        if (!r.ok) error(r.errors.join('\n'));
        break;
      }
      case 'none':
        selected.clear();
        drawRows();
        break;
      case 'group': {
        const g = groups.get(x.group) || [];
        for (const t of g) if (undecided(t)) selected.add(t.id);
        close();
        drawRows();
        break;
      }
      case 'choose':
        if (!done.has(id)) choose(id ? [id] : [...selected]);
        break;
      case 'bulkMove':
        choose([...selected], 'move');
        break;
      case 'bulkKeep':
        editing = [...selected];
        draft = 'keep';
        apply();
        break;
      case 'bulkMerge':
        choose([...selected], 'merge');
        break;
      case 'option':
        draft = id;
        showChoice();
        if (['move', 'merge'].includes(id)) $('#folderName').focus();
        break;
      case 'apply':
        apply();
        break;
      case 'export':
        saveAs();
        break;
      case 'import':
        $('#importer').click();
        break;
      case 'load':
        undo = getPlan();
        setPlan(incoming);
        selected.clear();
        persist();
        redraw();
        review();
        break;
      case 'review':
        review();
        break;
      case 'renameGroup': {
        const previous = plan.get(id);
        const ids = getPlan()
          .filter((v) => v.folder === previous.folder)
          .map((v) => v.id);
        popup(
          '整组改名',
          `<label for="groupName">${ids.length} 项将收进同一个新文件夹</label><input id="groupName" maxlength="150" type="text" value="${esc(previous.folder)}">`,
          button('review', '取消', 'secondary') + button('changeName', '保存名称', 'primary', id),
        );
        $('#groupName').select();
        break;
      }
      case 'changeName': {
        const previous = plan.get(id).folder,
          folder = $('#groupName').value.trim();
        if (!folder || /^[.]|[\\/:\x00-\x1f]/.test(folder) || folder.endsWith('.'))
          return error('请填写有效的文件夹名称。');
        if (
          getPlan().some(
            (v) =>
              v.folder &&
              v.folder !== previous &&
              v.folder.normalize().toLowerCase() === folder.normalize().toLowerCase(),
          )
        )
          return error('方案里已有同名文件夹。');
        undo = getPlan();
        setPlan(undo.map((v) => (v.folder === previous ? { ...v, folder } : v)));
        persist();
        redraw();
        review();
        break;
      }
      case 'preview':
      case 'partPreview':
      case 'recheck': {
        const label = b.textContent;
        b.disabled = true;
        b.textContent = '正在核验…';
        try {
          if (cmd === 'partPreview' && !x) return error('请返回重新选择项目。');
          await preview(cmd === 'recheck', cmd === 'partPreview' ? x : null);
        } finally {
          b.textContent = label;
          b.disabled = false;
        }
        break;
      }
      case 'execute':
        await execute();
        break;
      case 'disconnect':
        await saving;
        await call('close');
        popup('会话已关闭', '请关闭此页面。再次使用时可双击原来的启动文件。');
        break;
      case 'help':
        help();
        break;
      case 'close':
        close();
        break;
    }
  }
  document.addEventListener('click', async (e) => {
    if (busy) {
      if (e.target.closest('[data-part],[data-all-parts],[data-whole],[name=cleanupMode]')) e.preventDefault();
      return;
    }
    const t = e.target;
    if (t === modal) {
      const r = modal.getBoundingClientRect();
      if (e.clientX < r.left || e.clientY < r.top || e.clientX > r.right || e.clientY > r.bottom) close();
      return;
    }
    if (t.closest('input,select,label')) return;
    if (!t.closest('.hints details')) $('#overview details')?.removeAttribute('open');
    const b = t.closest('[data-cmd]'),
      row = t.closest('[data-row]');
    if (b?.classList.contains('cardContent') && window.getSelection()?.toString()) return;
    if (!b) {
      if (row && !window.getSelection()?.toString()) detail(by.get(row.dataset.row));
      return;
    }
    try {
      if (['preview', 'partPreview', 'recheck', 'execute', 'disconnect'].includes(b.dataset.cmd)) busy = true;
      await command(b.dataset.cmd, b.dataset.id, b);
    } catch (err) {
      error(err.message);
    } finally {
      busy = false;
    }
  });
  modal.addEventListener('cancel', (e) => {
    if (busy) e.preventDefault();
  });
  document.addEventListener('input', (e) => {
    if (e.target.id === 'folderName') showChoice();
    if (e.target.id === 'confirm') $('[data-cmd="execute"]').disabled = !ticket || e.target.value !== word;
  });
  document.addEventListener('change', (e) => {
    const b = e.target;
    if (b.matches('[data-part],[data-all-parts],[data-whole],[name=cleanupMode]')) {
      updateParts(b);
      return;
    }
    if (b.matches('[data-edit]')) {
      editing = [...modal.querySelectorAll('[data-edit]:checked')].map((c) => c.dataset.edit);
      $('#dialogTitle').textContent = '批量处理 ' + editing.length + ' 项';
      modal.querySelector('h3').textContent = size(uniqueSum(editing.map((id) => by.get(id))));
      modal.querySelector('summary').textContent = '调整已选的 ' + editing.length + ' 项';
      showChoice();
      return;
    }
    if (b.matches('[data-folder-group],[data-folder-file]')) {
      tidyUpdate(b);
      return;
    }
    if (b.dataset.pick) {
      const options = available(cards.get(b.dataset.pick));
      for (const x of options)
        if (b.checked) selected.add(x.id);
        else selected.delete(x.id);
      syncPicks();
    } else if (b.id === 'sort') {
      sort = b.value;
      limit = 12;
      drawRows();
    } else if (b.id === 'scope') {
      filterBy(b.value);
    } else if (b.id === 'importer') {
      readFile(b.files[0]);
      b.value = '';
    }
  });
  let debounce;
  $('#query').addEventListener('input', (e) => {
    query = e.target.value.toLocaleLowerCase().trim();
    limit = 12;
    clearTimeout(debounce);
    debounce = setTimeout(drawRows, 120);
  });
  async function start() {
    try {
      if (live) {
        const r = await call('state');
        if (!r.ok) throw Error(r.errors.join('\n'));
        (r.completed || []).forEach((id) => done.add(id));
        setPlan(r.plan);
        stateText('本机执行模式 · 选择自动保存');
      } else {
        setPlan(JSON.parse(localStorage.getItem(key) || '[]').filter((x) => !done.has(x.id)));
        stateText('离线报告 · 在本机保存选择');
      }
    } catch (e) {
      stateText('未能载入草稿，请导入备份');
      if (live) error(e.message);
    }

    resetInventory();
    redraw();
    appearCards();
    $('main').inert = false;
    $('#loading').remove();
  }
  start();
})();
