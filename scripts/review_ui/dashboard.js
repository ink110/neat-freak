function pendingView(data, done) {
  if (!done.size) return { items: data.items, charts: data.charts };
  const { space, desktop } = data.charts;
  const pending = (id) => !done.has(id);
  const removed = new Map(data.items.filter((x) => done.has(x.id)).map((x) => [x.path, x]));
  const parent = (path) => path.slice(0, Math.max(0, path.lastIndexOf('/')));
  const deductions = new Map();
  // Count a completed directory once, even when the report also lists its children.
  for (const x of removed.values()) {
    const parents = [];
    for (let p = parent(x.path); p; p = parent(p)) parents.push(p);
    if (parents.some((p) => removed.has(p))) continue;
    for (const p of [x.path, ...parents]) {
      const d = deductions.get(p) || { bytes: 0, files: 0 };
      d.bytes += x.size;
      d.files += x.type === 'dir' ? (x.count ?? 0) : 1;
      deductions.set(p, d);
    }
  }
  const counts = new Map();
  for (const x of data.items)
    if (pending(x.id) && x.dup != null) counts.set(x.dup, (counts.get(x.dup) || 0) + 1);
  const items = data.items.filter((x) => pending(x.id)).map((row) => {
    let x = row;
    if (row.trashParts?.some((id) => done.has(id))) {
      x = {
        ...row, title: '项目剩余资料', purpose: row.path,
        outcome: '其他资料仍保留在原目录。', art: 'dir', previews: [], extra: [],
        warning: '', why: '', advice: '', basis: '', subtitle: '', lastFile: '', events: [],
        lock: row.manualCleanup ? row.lock : row.trashNote || '整组受保护。请保留其他项目和版本记录。',
      };
    }
    const d = deductions.get(x.path);
    if (d) {
      x = { ...x, size: Math.max(0, x.size - d.bytes) };
      if (x.count != null) x.count = Math.max(0, x.count - d.files);
      if (x.lastFile && removed.has(x.path + '/' + x.lastFile)) {
        x.events = x.events?.filter((e) => !e.text.includes(x.lastFile));
        delete x.lastFile;
      }
    }
    if (x.dup != null && counts.get(x.dup) < 2) {
      x = { ...x, tags: x.tags.filter((t) => t !== 'copies') };
      delete x.dup;
    }
    if (x.refs?.length) x = { ...x, refs: x.refs.filter(([path]) => !removed.has(path)) };
    return x;
  });
  // Each named slice has disjoint owners. Attribute the balance to the unsplit remainder.
  const sources = new Map(data.items.map((x) => [x.id, x]));
  let bytes = data.charts.total, files = space.reduce((n, g) => n + g.files, 0);
  for (const path of removed.keys()) {
    const d = deductions.get(path);
    if (d) {
      bytes -= d.bytes;
      files -= d.files;
    }
  }
  const remaining = [];
  for (const g of space) {
    if (g.other) continue;
    const slice = { ...g, ids: g.ids.filter(pending) };
    if (!slice.ids.length) continue;
    for (const id of g.ids) {
      const x = sources.get(id);
      const d = deductions.get(x?.path);
      if (!x || (!d && pending(id))) continue;
      slice.bytes -= d?.bytes ?? x.size;
      slice.files -= d?.files ?? (x.type === 'dir' ? x.count : 1);
    }
    slice.bytes = Math.max(0, slice.bytes);
    slice.files = Math.max(0, slice.files);
    bytes -= slice.bytes;
    files -= slice.files;
    if (slice.bytes || slice.files) remaining.push(slice);
  }
  remaining.sort((a, b) => b.bytes - a.bytes);
  const other = space.find((g) => g.other);
  if (other && (bytes > 0 || files > 0))
    remaining.push({ ...other, bytes: Math.max(0, bytes), files: Math.max(0, files), ids: other.ids.filter(pending) });
  const ids = desktop.ids.filter(pending);
  const groups = desktop.groups.map((g) => ({ ...g, ids: g.ids.filter(pending) })).filter((g) => g.ids.length >= 2);
  return {
    items,
    charts: {
      total: remaining.reduce((n, g) => n + g.bytes, 0),
      space: remaining,
      desktop: { ...desktop, ids, groups, count: Math.max(0, desktop.count - (desktop.ids.length - ids.length)) },
    },
  };
}

let total, space, desktop, folders;
const hiddenRoots = new Set();
const cards = new Map(),
  expanded = new Set(),
  association = new Map(),
  touched = new Set();
const sliceRows = (g) => g.ids.map((id) => by.get(id)).filter(Boolean);
const archiveName = data.archive.split('/').pop() === 'Documents' ? '文稿' : data.archive;
const desktopPlanned = () =>
  desktop.ids.filter((id) => plan.has(id) && plan.get(id).action !== 'keep').length;
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
function present(el, options = {}) {
  if (el && window.gsap && !reduced.matches)
    window.gsap.from(el, {
      opacity: 0.58,
      y: 6,
      duration: 0.24,
      ease: 'power2.out',
      clearProps: 'transform,opacity',
      ...options,
    });
}
const ancestors = (p) => {
  let a = [];
  while (p.lastIndexOf('/') > 0) {
    p = p.slice(0, p.lastIndexOf('/'));
    a.push(p);
  }
  return a;
};
const owners = new Map();
// Mirror the server check for protected descendants before showing bulk actions.
const parentsWithLocks = new Set();
for (const x of items) if (x.lock) for (const a of ancestors(x.path)) parentsWithLocks.add(a);
for (const x of items) if (!x.lock && parentsWithLocks.has(x.path)) x.lock = '这个目录含受保护的文件，请分别核对。';
const targeted = (rows) => (rows.some((x) => selected.has(x.id)) ? rows.filter((x) => selected.has(x.id)) : rows);
function stageRows(rows, which) {
  if (which === 'clear') {
    const mixed = rows.some((x) => action(x) && action(x) !== 'keep');
    return rows.filter((x) => action(x) && (!mixed || action(x) !== 'keep'));
  }
  return targeted(rows).filter(
    which === 'trash' ? cleanable : (x) => !action(x) && !blocked(x) && !x.missing && !done.has(x.id),
  );
}
function indexPlan() {
  owners.clear();
  touched.clear();
  for (const v of plan.values()) {
    const path = by.get(v.id).path;
    owners.set(path, v);
    for (const p of ancestors(path)) touched.add(p);
  }
}
const parentPlan = (x) =>
  ancestors(x.path)
    .map((p) => owners.get(p))
    .find(Boolean);
const blocked = (x) => !action(x) && (touched.has(x.path) || !!parentPlan(x));
const undecided = (x) => !x.lock && !x.missing && !done.has(x.id) && !action(x) && !blocked(x);
const available = (rows) => rows.filter(undecided);
// A process label or matching hash is never permission to add an item to cleanup.
const ready = (x) => !done.has(x.id) && tag(x, 'ready') && !x.lock && !x.missing && !tag(x, 'risk') && x.state === '放弃';
const cleanable = (x) => ready(x) && undecided(x);
const process = (x) => tag(x, 'process') || x.containsProcess;
function itemState(x) {
  if (x.missing) return '已不在原位';
  if (action(x)) return action(x) === 'keep' ? '已保留' : '已选 · ' + act[action(x)][0];
  if (touched.has(x.path)) return '内部已有选择';
  const up = parentPlan(x);
  return up ? '随上级 · ' + act[up.action][0] : '';
}
function direct(rows, which) {
  const ids = stageRows(rows, which).map((x) => x.id);
  if (!ids.length) return;
  editing = ids;
  draft = which;
  if (!apply()) return;
  toast(
    which === 'trash'
      ? `${ids.length} 项已加入移到废纸篓的方案，尚未执行`
      : which === 'clear'
        ? '已撤回选择'
        : '已标记保留',
  );
}
function addGroup(g) {
  if (g.rows.length < 2 || g.rows.some((x) => association.has(x.id) || x.lock || x.missing)) return;
  for (const x of g.rows) association.set(x.id, g);
}
function resetInventory() {
  const remaining = pendingView(data, done);
  items = remaining.items;
  ({ total, space, desktop } = remaining.charts);
  by = new Map(items.map((x) => [x.id, x]));
  main = items.filter((x) => tag(x, 'main'));
  hiddenRoots.clear();
  for (const x of data.items) if (done.has(x.id)) hiddenRoots.add(x.path);
  groups.clear();
  for (const x of items) {
    if (!x.group) continue;
    if (!groups.has(x.group)) groups.set(x.group, []);
    groups.get(x.group).push(x);
  }
  if (view.startsWith('space')) view = 'all';
  expanded.clear();
  association.clear();
  folders = desktop.groups.map((g, index) => ({ ...g, index, rows: sliceRows(g) }));
  for (const g of folders) addGroup(g);
  for (const g of space) {
    const rows = sliceRows(g);
    if (!g.other && rows.every(ready)) addGroup({ ...g, rows });
  }
  const namedReady = new Map();
  for (const x of main)
    if (ready(x) && !association.has(x.id)) {
      const label = x.group || (/\.(mp4|webm|mkv|mov|m4v)$/i.test(x.path) ? '视频原片' : '');
      if (label) {
        const key = x.path.slice(0, x.path.lastIndexOf('/')) + '/' + label;
        if (!namedReady.has(key)) namedReady.set(key, { label, rows: [] });
        namedReady.get(key).rows.push(x);
      }
    }
  for (const g of namedReady.values()) addGroup(g);
}
const isFolder = (x) => !done.has(x.id) && !x.lock && !x.missing && association.get(x.id)?.index != null;
const isCheck = (x) => !done.has(x.id) && !x.missing && !x.lock && !ready(x) && !isFolder(x);
const filters = [
  ['all', '全部', () => true],
  ['ready', '可清理', ready],
  ['check', '待审核', isCheck],
  ['process', '过程产物', process],
  ['archive', '可归类', isFolder],
];
const others = [
  ['project', '项目', (x) => tag(x, 'project')],
  ['risk', '需谨慎', (x) => !!x.lock],
  ['desktop', '桌面', (x) => tag(x, 'desktop')],
  ['copies', '相同副本', (x) => tag(x, 'copies')],
  ['kept', '已保留', (x) => action(x) === 'keep'],
  ['past', '不在原位', (x) => x.missing],
];
const colors = ['#007aff', '#5ac8fa', '#38bbad', '#ff9f0a', '#ff6b62', '#d5d5da'];
// Keep unselected suggestions out of the user's actual plan.
function desktopEstimate(count, planned, possible, hasPlan) {
  const afterPlan = Math.max(0, count - planned);
  const afterSuggestions = Math.max(0, afterPlan - possible);
  if (!hasPlan && possible) {
    return { label: '按归类建议预计', remaining: afterSuggestions, note: `建议归类 ${possible} 项，尚未选择` };
  }
  return {
    label: hasPlan ? '按当前方案预计' : '当前数量',
    remaining: afterPlan,
    note: possible
      ? `再归类 ${possible} 项可剩 ${afterSuggestions} 项`
      : planned ? `已安排移出 ${planned} 项` : '暂无归类建议',
  };
}
function drawOverview() {
  const n = plan.size;
  $('#counter').textContent = num(n);
  $('#stamp').textContent =
    new Date(data.started * 1000).toLocaleDateString('zh-CN', { year: 'numeric', month: 'long', day: 'numeric' }) +
    ' 扫描';
  $('#mode').innerHTML = icon(live ? 'drive' : 'help') + `<span>${live ? '本机模式' : '如何执行'}</span>`;
  $('#mode').setAttribute('aria-label', live ? '本机模式与执行说明' : '如何执行');
  const permanent = getPlan().filter((v) => v.action === 'delete');
  const largest = space[0],
    s = largest?.bytes || 0;
  let start = 0;
  const ring = space
    .map((g, i) => {
      const length = total ? (g.bytes / total) * 100 : 0,
        offset = start;
      start += length;
      return `<circle cx="60" cy="60" r="51" pathLength="100" stroke="${i ? colors[i] : 'url(#ocean)'}" stroke-dasharray="${Math.max(length - 0.5, length * 0.75)} 100" stroke-dashoffset="${-offset}" data-cmd="slice" data-id="${i}"><title>${esc(g.label)} · ${size(g.bytes)}</title></circle>`;
    })
    .join('');
  const possible = folders.reduce((sum, g) => sum + available(g.rows).length, 0);
  const planned = desktopPlanned();
  const estimate = desktopEstimate(desktop.count, planned, possible, n > 0);
  const count = Math.min(36, desktop.count);
  const dots = Array.from(
    { length: count },
    (_, i) =>
      `<i class="${i < (count * possible) / desktop.count ? 'blue' : i < (count * (possible + planned)) / desktop.count ? 'queued' : ''}"></i>`,
  ).join('');
  const pct = total ? Math.round((s / total) * 100) : 0;
  const gallery = largest
    ? `<div class="donut">
 <svg viewBox="0 0 120 120" aria-hidden="true" fill="none" stroke-width="14">
 <defs><linearGradient id="ocean" gradientUnits="userSpaceOnUse" x1="12" y1="4" x2="96" y2="108"><stop stop-color="#50d3ff"/><stop offset=".5" stop-color="#0097ff"/><stop offset="1" stop-color="#2666e5"/></linearGradient></defs>${ring}</svg>
 <button data-cmd="slice" data-id="0" aria-label="查看占比最大的资料">${pct}<small>%</small></button></div>`
    : '';
  const [digits, units] = size(s).split(' ');
  const archive = possible
    ? button('tidy', `一键归类 ${possible} 项` + icon('right'), 'shortcut')
    : button('filter', '查看归类建议', 'shortcut', 'archive');
  const missingCount = main.filter((x) => x.missing).length;
  const legend = space
    .map((g, i) =>
      button(
        'slice',
        `<i style="background:${colors[i]}"></i><span>${esc(g.label)}</span><b>${size(g.bytes)}</b>`,
        'sliceKey',
        i,
      ),
    )
    .join('');
  const risk = permanent.length
    ? `<button data-cmd="review" class="warnPlan">${icon('risk')}已选永久删除 ${permanent.length} 项，${size(uniqueSum(permanent.map((v) => by.get(v.id))))}。尚未执行</button>`
    : n
      ? `<span>已选 ${n} 项，尚未执行</span>`
      : '<span>清理先加入方案，确认后才执行</span>';
  $('#overview').innerHTML = `<div class="wrap summary">
 <div class="panel">${gallery}<div class="facts">
 <div class="overline">最大占用 <span> / 共 ${size(total)}</span></div>
 <div class="metric"><strong>${digits}</strong> ${units}</div>
 <button data-cmd="slice" data-id="0" class="subject">${esc(largest?.label || '暂无项目')}</button>
 </div><div class="shortcuts"></div></div>
 <div class="panel"><button aria-label="查看可归类的资料" class="dots" data-cmd="filter" data-id="archive">${dots}</button>
 <div class="facts"><div class="overline">${esc(desktop.label)}图标 <span> / ${estimate.label}</span></div>
 <div class="metric"><strong>${num(desktop.count)}</strong>${estimate.remaining === desktop.count ? '' : icon('arrow') + '<strong>' + num(estimate.remaining) + '</strong>'}</div>
 ${possible ? button('filter', estimate.note, 'subject', 'archive') : '<span class="subject">' + estimate.note + '</span>'}</div>
 <div class="shortcuts">${archive}</div></div>
 </div>
 <div class="wrap hints"><details><summary>空间分布${icon('down')}</summary><div class="legend">${legend || '暂无统计'}</div></details>
 ${missingCount ? button('filter', missingCount + ' 项不在原位', 'subdued', 'past') : ''}
 ${risk}${undo !== null ? button('undoHere', '撤销上一步', 'link') : ''}</div>`;
}
function filterBy(next, clear = false) {
  const active = document.activeElement;
  const focusFilter = active?.closest('#filters');
  view = next;
  limit = 12;
  $('#overview details')?.removeAttribute('open');
  if (clear) {
    query = '';
    $('#query').value = '';
  }
  drawRows();
  if ($('#feed').getBoundingClientRect().top < 0) $('#feed').scrollIntoView({ block: 'start' });
  if (focusFilter) focusControl($('#filters'), active);
  if ($('#feed').getBoundingClientRect().top > innerHeight * 0.65) $('#feed').scrollIntoView({ block: 'start' });
  appearCards();
}
function redraw() {
  if (!items.length && done.size) {
    clearTimeout(debounce);
    cards.clear();
    $('#rows').replaceChildren();
    $('#bulk').hidden = true;
    $('header').hidden = true;
    $('#feed').parentElement.hidden = true;
    $('#overview').removeAttribute('aria-label');
    $('#overview').innerHTML = '<p class="nothingLeft" role="status">没有待处理的项目</p>';
    return;
  }
  const before = document.activeElement,
    anchor = before?.closest('article');
  const top = anchor?.getBoundingClientRect().top;
  indexPlan();
  for (const id of selected) if (!undecided(by.get(id))) selected.delete(id);
  drawOverview();
  drawRows();
  const after = anchor && document.getElementById(anchor.id);
  if (after) {
    const shift = after.getBoundingClientRect().top - top;
    if (Math.abs(shift) > 2) window.scrollBy(0, shift);
    focusControl(after, before);
    present(after.querySelector('.bottom'), { y: 3, duration: 0.2 });
  } else if (anchor) focusControl($('#filters'), null);
}
function toggleGroup(id) {
  const on = expanded.has(id);
  if (on) expanded.delete(id);
  else expanded.add(id);
  const anchor = document.getElementById('card-' + id);
  const top = anchor.getBoundingClientRect().top;
  drawRows();
  const current = document.getElementById('card-' + id);
  window.scrollBy(0, current.getBoundingClientRect().top - top);
  current.querySelector('[data-cmd=expand]')?.focus({ preventScroll: true });
  if (!on) present(current.querySelector('.children'));
}
let focusRows = [];
const cleanScope = () => (selected.size ? main.filter((x) => selected.has(x.id)) : focusRows);
function cardDecision(rows, plan, selected, inherited) {
  const actions = [
    ['delete', '待永久删除', 'trash'],
    ['trash', '待移到废纸篓', 'trash'],
    ['merge', '待合并归档', 'merge'],
    ['move', '待移入文件夹', 'folder'],
    ['keep', '已标记保留', 'hold'],
  ];
  const counts = new Map();
  let picked = 0;
  for (const row of rows) {
    const choice = plan.get(row.id);
    if (choice) counts.set(choice.action, (counts.get(choice.action) || 0) + 1);
    else if (selected.has(row.id)) picked++;
  }
  const total = rows.length;
  const amount = (n) => total === 1 ? '' : ` ${n}/${total}`;
  const active = actions.filter(([action]) => counts.has(action));
  if (active.length) {
    // Always spell out the most consequential choice, even on a mixed group.
    const [tone, label, symbol] = active[0];
    const other = active.slice(1).map(([key, text]) => `${text} ${counts.get(key)} 项`);
    if (picked) other.push(`另勾选 ${picked} 项`);
    return { tone, symbol, text: label + amount(counts.get(tone)), extra: other.join(' · ') };
  }
  if (picked) return { tone: 'pick', symbol: 'check', text: '已勾选' + amount(picked) };
  if (total === 1 && inherited) {
    const [tone, label, symbol] = actions.find(([key]) => key === inherited.action);
    return { tone, symbol, text: '随上级 · ' + label };
  }
  return null;
}
function syncDecision(key, rows) {
  const card = document.getElementById('card-' + key);
  const mark = cardDecision(rows, plan, selected, rows.length === 1 && parentPlan(rows[0]));
  const ribbon = card.querySelector(':scope > .cardContent > .flagline');
  const lead = ribbon.querySelector('.decisionMark');
  const extra = ribbon.querySelector('.decisionExtra');
  if (mark) {
    card.dataset.decision = mark.tone;
    lead.innerHTML = icon(mark.symbol) + esc(mark.text);
  } else {
    delete card.dataset.decision;
    lead.replaceChildren();
  }
  extra.textContent = mark?.extra || '';
}
function cleanupShortcut(rows) {
  const scope = selected.size ? '所选' : view !== 'all' || query ? '筛选内' : '可清理';
  const title = rows.length === 1 ? name(rows[0]) : `${scope} ${num(rows.length)} 项`;
  const target = `<span class="cleanTarget">${esc(title)}</span>`;
  const label = `<span>${size(uniqueSum(rows))} 加入清理方案${icon('right')}</span>`;
  return button('quick', target + label, 'shortcut cleanupOption');
}
function syncPicks() {
  for (const [key, rows] of cards) syncDecision(key, rows);
  const candidates = cleanScope().filter(cleanable);
  const tool = $('#overview .shortcuts');
  if (tool)
    tool.innerHTML = candidates.length
      ? cleanupShortcut(candidates)
      : space.length
        ? button('slice', '查看最大项' + icon('right'), 'shortcut', '0')
        : '';
  for (const a of document.querySelectorAll('[data-pick]')) {
    const k = a.dataset.pick,
      rows = cards.get(k);
    if (rows.length === 1) continue;
    const picked = available(rows).filter((x) => selected.has(x.id)).length;
    const actions = a.closest('article').querySelector('.bottom');
    for (const b of actions.querySelectorAll('[data-cmd=save],[data-cmd=quick],[data-cmd=batch],[data-cmd=tidy]')) {
      if (b.classList.contains('extras')) {
        b.setAttribute('aria-label', picked ? '其他操作，已选 ' + picked + ' 项' : '其他操作');
        continue;
      }
      if (!b.dataset.label) b.dataset.label = b.innerHTML;
      b.innerHTML = picked
        ? { save: '保留', quick: '移到废纸篓', batch: '其他操作', tidy: '归类' }[b.dataset.cmd] + ' ' + picked + ' 项'
        : b.dataset.label;
    }
  }

  for (const b of document.querySelectorAll('[data-pick]')) {
    const all = available(cards.get(b.dataset.pick)),
      n = all.filter((x) => selected.has(x.id)).length;
    b.checked = !!n && n === all.length;
    b.indeterminate = n > 0 && n < all.length;
  }
  const picked = [...selected].map((id) => by.get(id));
  $('#bulk').hidden = !picked.length;
  $('#bulk').innerHTML =
    `<strong>已选 ${num(picked.length)} 项 · ${size(uniqueSum(picked))}</strong>${button('bulkKeep', icon('hold') + '保留')}${button('bulkMove', '移入文件夹')}${picked.length > 1 ? button('bulkMerge', '合并归档') : ''}${button('choose', '更多操作', 'primary')}${button('none', '取消')}`;
}
function artwork(type, d, rows) {
  const isBook = type === 'book',
    film = type === 'video' || type === 'clapper';
  const allowed = (p) => p && /^data:image\/(?:jpeg|png);base64,[A-Za-z0-9+/]+=*$/.test(p.src);
  const examples = (d.previews || rows.flatMap((x) => x.previews || [])).filter(allowed);
  const images = Array.from(new Map(examples.map((p) => [p.src, p])).values()).slice(0, 3);
  const photo = (p, i) =>
    `<span class="shot layer${i}"><img decoding="async" loading="lazy" alt="" src="${esc(p.src)}"></span>`;
  if (images.length) {
    const variant = isBook
      ? 'shelf'
      : type === 'clapper'
        ? 'movie'
        : film
          ? 'reel'
          : rows.some((x) => tag(x, 'project'))
            ? 'sites'
            : 'photos';
    if (variant === 'movie')
      return `<div class="movie rig">${photo(images[0], 0)}
   <div class="cut"></div><div class="timeline">${images.map((p) => `<span><img loading="lazy" alt="" src="${esc(p.src)}"></span>`).join('')}</div></div>`;
    return `<div class="rig ${variant} n${images.length}">${images.map(photo).join('')}</div>`;
  }
  const short = rows[0].path.split('/').pop().split('.').pop();
  const suffix = /^[a-z0-9]{1,6}$/i.test(short) ? short.toUpperCase() : '';
  if (type === 'pack') {
    if (suffix === 'DMG') return `<div class="rig disk"><div><span>${icon('download')}</span></div><i></i></div>`;
    return `<div class="rig carton"><span></span><i></i><b>${suffix || 'ZIP'}</b></div>`;
  }
  if (type === 'dir')
    return `<div class="rig folio"><span></span><span></span><span></span><div>${icon(rows.some((x) => tag(x, 'project')) ? 'code' : 'folder')}</div></div>`;
  if (isBook) return `<div class="rig library"><span></span><span></span><span>${icon('book')}</span></div>`;
  if (film || type === 'image')
    return `<div class="rig stills"><span></span><span></span><span>${film ? '<em></em>' : icon('image')}</span></div>`;
  return `<div class="rig pages ${type === 'red' ? 'pdf' : ''}"><span></span><span></span><div>${icon(type === 'code' ? 'code' : 'note')}<b>${suffix || 'DOC'}</b></div></div>`;
}
function describe(g, rows) {
  const x = rows[0];
  if (!g) return { ...x, title: name(x) };
  const recollection = data.memories?.[x.id];
  const common = (k) => (x[k] && rows.every((y) => y[k] === x[k]) ? x[k] : '');
  const shared = rows.map((x) => x.purpose).filter((s) => s && s !== '原始目的未记录');
  const goals = Array.from(new Set(shared));
  const purpose = common('purpose') || (goals.length ? goals.slice(0, 2).join(' ') : '原始目的未记录');
  const examples = rows.slice(0, 3).map(name).join('、');
  return {
    title: g.label,
    purpose,
    outcome: common('outcome') || `包含 ${examples}${rows.length > 3 ? ' 等' : ''}。`,
    ...recollection,
  };
}
function dates(rows) {
  const c = rows.map((x) => x.created).filter(Boolean);
  const from = c.length ? day(Math.min(...c)) : '无记录',
    end = c.length ? day(Math.max(...c)) : '';
  const last = Math.max(...rows.map((x) => x.lastUsed || 0)),
    modified = Math.max(...rows.map((x) => x.modified || 0));
  const fmt = (t, year = false) =>
    t === '无记录'
      ? t
      : (year || t.slice(0, 4) !== from.slice(0, 4) ? t.slice(0, 4) + '年' : '') +
        Number(t.slice(5, 7)) +
        '月' +
        Number(t.slice(-2)) +
        '日';
  const range = fmt(from, true) + (end && from !== end ? ' – ' + fmt(end) : '');
  return {
    created: range === '无记录' ? '创建日期未知' : range + '创建',
    history: `<div class="dates"><span>修改 ${fmt(day(modified))}</span><span>最近使用 ${fmt(day(last))}</span></div>`,
  };
}
function appearCards() {
  if (reduced.matches || !window.gsap) return;
  const media = [...document.querySelectorAll('#rows > .card .rig')]
    .filter((el) => el.getBoundingClientRect().top < innerHeight)
    .slice(0, 6);
  if (media.length)
    window.gsap.fromTo(
      media,
      { opacity: 0.5, y: 12, scale: 0.965 },
      {
        opacity: 1,
        y: 0,
        scale: 1,
        duration: 0.52,
        stagger: 0.055,
        ease: 'power3.out',
        overwrite: 'auto',
        clearProps: 'transform,opacity',
      },
    );
}
function focusControl(root, control, prevent = true) {
  const matches = [...root.querySelectorAll('button[data-cmd]')];
  const target =
    matches.find((el) => el.dataset.cmd === control?.dataset.cmd && el.dataset.id === control?.dataset.id) ||
    matches.find((el) => el.getAttribute('aria-pressed') === 'true') ||
    matches[0];
  target?.focus({ preventScroll: prevent });
}
function priority(entry) {
  const { g, rows, size: bytes } = entry,
    x = rows[0];
  if (rows.every(ready)) return [0, -bytes];
  if (g?.index === 0) return [1, 0];
  if (process(x) && !x.lock && bytes > 100e6) return [2, -bytes];
  if (x.previews?.length && tag(x, 'project')) return [3, -bytes];
  if (g?.index != null) return [4, -rows.length];
  if (isCheck(x)) return [5, -bytes];
  if (process(x)) return [6, -bytes];
  return [7, -bytes];
}
function makeCard(entry, child = false) {
  const { g, rows, size: bytes } = entry,
    x = rows[0],
    d = describe(g, rows);
  const key = (g ? 'g' : 'i') + x.id;
  cards.set(key, rows);
  const open = expanded.has(key);
  const arch = g?.index != null,
    red = rows.some(process);
  const clean = rows.every(ready),
    locked = rows.some((x) => x.lock);
  const tagName = x.missing ? 'past' : locked ? 'risk' : clean ? 'ready' : arch || isFolder(x) ? 'archive' : 'check';
  const badge = (tone, label, ico) =>
    `<span class="badge ${tone}">${tone === 'process' ? '' : icon(ico)}${label}</span>`;
  const labels = {
    ready: ['可清理', 'check'],
    archive: [!g ? '可归类' : `${rows.length >= 3 ? '批量归类' : '可归类'} · ${rows.length} 项`, 'folder'],
    check: ['待审核', 'time'],
    past: ['已不在原位', 'time'],
    risk: [manualNote(x) ? '需谨慎' : '已保护', 'risk'],
  };
  const state =
    badge(tagName, ...labels[tagName]) +
    (red ? badge('process', rows.every((v) => tag(v, 'process')) ? '过程产物' : '含过程产物', 'code') : '');
  const eligible = available(rows),
    marked = rows.filter(action);

  const markedKeep = marked.filter((x) => action(x) === 'keep').length;
  const mixedKeep = markedKeep > 0 && markedKeep < marked.length;
  const clearLabel = markedKeep === marked.length ? '取消保留' : mixedKeep ? '撤回操作' : g ? '撤回整组' : '撤回';
  const current =
    marked.length === rows.length &&
    marked.every((y) => action(y) === action(x) && plan.get(y.id).folder === plan.get(x.id).folder)
      ? action(x)
      : '';
  const markedDelete = marked.filter((v) => action(v) === 'delete').length;
  const folder = current && plan.get(x.id).folder;
  const caption = folder ? '目标文件夹 · ' + folder : !g && touched.has(x.path) ? '内部已有选择' : '';
  const type = d.art || (arch && rows.some((y) => kind(y) !== kind(x)) ? 'dir' : kind(x));
  const title = esc(d.title),
    amount = g
      ? `${rows.length} 项`
      : x.count != null
        ? num(x.count) + ' 份文件'
        : x.path.split('/').pop().split('.').pop().slice(0, 10).toUpperCase();
  const parent = x.path.split('/').at(-2);
  const loc = arch ? desktop.label : { Desktop: '桌面', Documents: '文稿', Downloads: '下载' }[parent] || parent;
  const partial = marked.length > 0 && marked.length < rows.length;
  const link = button(
    g ? 'expand' : 'detail',
    g ? `${open ? '收起' : '展开'} ${rows.length} 项` + icon(open ? 'down' : 'right') : '详情' + icon('right'),
    'moreLink',
    g ? key : x.id,
  );
  const pick = eligible.length
    ? `<label class="pick" title="勾选未安排的 ${eligible.length} 项"><input type="checkbox" data-pick="${key}" aria-label="勾选 ${title} 的 ${eligible.length} 项"></label>`
    : '';
  const moreAction = (cmd, id, label) =>
    `<button type="button" class="extras" data-id="${id}" data-cmd="${cmd}" title="${label}" aria-label="${label}"><svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg></button>`;
  let actions = '';
  if (markedDelete && !locked && !x.missing) actions += button('recoverable', '改放废纸篓', 'plain', key);
  if (marked.length) actions += button('unmark', clearLabel, 'soft', key);
  if (eligible.length || (!g && x.lock && !marked.length && !blocked(x) && !x.missing)) {
    actions += button('save', icon('hold') + (partial ? '保留其余' : '保留'), 'plain', key);
    if (clean)
      actions += button('quick', icon('trash') + (partial ? '清理其余' : '移到废纸篓'), 'soft cleanButton', key);
    if (arch) actions += button('tidy', icon('folder') + '归类', 'soft actionBlue', g.index);
    if (!g && isFolder(x)) actions += button('tidyOne', icon('folder') + '归类', 'soft actionBlue', x.id);
    if (!g && !x.lock)
      actions +=
        clean || isFolder(x) ? moreAction('choose', x.id, '其他操作') : button('choose', '选择操作', 'soft', x.id);
  }
  if (!g) actions += partButton(x, 'soft actionBlue');
  if (g && eligible.length && !arch) actions += moreAction('batch', key, '其他操作');
  if (!g && current && current !== 'keep') actions += moreAction('choose', x.id, '修改处理方式');
  if (g && current && ['move', 'merge'].includes(current)) actions += button('renameGroup', '改名', 'plain', x.id);
  const why = d.purpose || d.why || '原始目的未记录。';
  const outcome =
    d.outcome ||
    (x.dup != null ? '扫描发现内容相同的文件，需核实各自的使用位置。' : x.subtitle || x.path.split('/').pop());
  const remark =
    manualNote(x) ||
    d.warning ||
    (x.missing ? '原路径未找到，保留上次扫描记录。' : locked ? x.lock : clean ? '你已确认不再需要。' : '');
  const children =
    open && g
      ? `<div class="children">${rows.map((y) => makeCard({ rows: [y], size: y.size }, true)).join('')}</div>`
      : '';
  const { created, history } = dates(rows);
  const meta = arch ? esc(loc) : `${esc(loc)} · ${esc(amount)}`;
  const captionNode = caption
    ? `<div class="caption">${icon(folder ? 'folder' : 'check')}${esc(caption)}</div>`
    : '';
  const media = artwork(type, d, rows);
  return `<article id="card-${key}" class="card ${red ? 'redEdge' : ''} ${open && g ? 'unfold' : ''} ${child ? 'child' : ''}">
 <div class="cardContent" ${g ? `data-cmd="expand" data-id="${key}"` : `data-row="${x.id}"`}>
 <div class="flagline"><strong class="decisionMark"></strong>${state}<span class="amount">${g ? '共 ' : ''}${size(bytes)}</span>${pick}<span class="decisionExtra"></span></div>
 <div class="stage" aria-hidden="true">${media}</div>
 <div class="identity"><h2>${title}</h2><div class="location"><span>${created}</span><span>${meta}</span></div></div>
 <div class="memory"><p><b>初衷</b><span>${esc(why)}</span></p><p><b>产出</b><span>${esc(outcome)}</span></p></div>
 ${remark ? `<div class="remark">${esc(remark)}</div>` : ''}
 <div class="factsEnd">${history}${captionNode}</div>
 </div>
 <div class="bottom"><div class="cardButtons">${link}${actions}</div></div>
 ${children}</article>`;
}
function drawRows() {
  cards.clear();
  const choices = [...filters, ...others];
  const slice = view.startsWith('space') ? space[Number(view.slice(5))] : null;
  const current = choices.find(([k]) => k === view);
  let source = view === 'copies' || (view === 'all' && query) || view === 'kept' ? items : main;
  if (slice) source = sliceRows(slice);
  else if (current) source = source.filter(current[2]);
  const search = query.normalize();
  if (query)
    source = source.filter((x) =>
      [name(x), x.path, x.purpose, x.outcome, x.group, x.why, x.basis, association.get(x.id)?.label]
        .join(' ')
        .normalize()
        .toLocaleLowerCase()
        .includes(search),
    );

  const hidePast = !query && !['past', 'kept'].includes(view) && !slice;
  if (hidePast) source = source.filter((x) => !x.missing);
  focusRows = source;
  const ids = new Set(source.map((x) => x.id)),
    seen = new Set(),
    list = [];
  for (const x of source) {
    if (seen.has(x.id)) continue;
    let g = association.get(x.id);
    if (g && (query || !g.rows.every((y) => ids.has(y.id)))) g = null;
    const rows = g ? g.rows : [x];
    for (const y of rows) seen.add(y.id);
    const entry = { g, rows, size: g ? uniqueSum(rows) : x.size };
    entry.rank = priority(entry);
    entry.sortBy =
      sort === 'size'
        ? entry.size
        : sort === 'count'
          ? g
            ? rows.length
            : (x.count ?? 1)
          : sort === 'priority'
            ? 0
            : Math.max(...rows.map((y) => y[{ used: 'lastUsed', changed: 'modified', new: 'created' }[sort]] || 0));
    list.push(entry);
  }
  list.sort((a, b) => b.sortBy - a.sortBy || a.rank[0] - b.rank[0] || a.rank[1] - b.rank[1]);
  $('#filters').innerHTML =
    filters
      .map(([k, label, f]) => {
        const n = main.filter((x) => !x.missing && f(x)).length;
        return `<button data-id="${k}" data-cmd="filter" aria-pressed="${k === view}" class="filter ${k}">${label}${k === 'all' ? '' : `<small>${n}</small>`}</button>`;
      })
      .join('') +
    `<select id="scope" aria-label="更多筛选"><option value="all">更多</option>${others.map(([k, label]) => `<option value="${k}" ${k === view ? 'selected' : ''}>${label}</option>`).join('')}</select>`;
  const notes = [];
  if (slice || query || others.some(([k]) => k === view))
    notes.push(
      `<span>${esc(slice?.label || current?.[1])} · ${num(source.length)} 项${slice ? ' · ' + size(slice.bytes) + (slice.other ? '，包含未单列的内容' : '') : ''}</span>${button('clear', '清除筛选' + icon('close'), 'link')}`,
    );
  $('#context').innerHTML = notes.join('');
  $('#context').hidden = !notes.length;
  $('#rows').innerHTML =
    list
      .slice(0, limit)
      .map((e) => makeCard(e))
      .join('') || `<div class="empty">没有符合条件的资料。${button('clear', '查看全部', 'link')}</div>`;
  $('#more').innerHTML =
    list.length > limit
      ? button('more', `再显示 ${Math.min(16, list.length - limit)} 组` + icon('down'), 'secondary')
      : '';
  syncPicks();
}
let batch = [];
function tidy(value, onlyId) {
  const requested = value === '' ? folders : [folders[Number(value)]];
  batch = requested
    .map((g) => ({
      g,
      rows: (onlyId ? g.rows.filter((x) => x.id === onlyId) : value === '' ? g.rows : targeted(g.rows)).filter(
        undecided,
      ),
    }))
    .filter((o) => o.rows.length);
  if (!batch.length) {
    if (value === '') return review();
    if (requested[0].rows.some(action)) return review();
    return review();
  }
  const rendered = batch
    .map(({ g, rows }, i) => {
      const label = g.label;
      const names = rows
        .map(
          (x) =>
            `<label class="fileChoice"><input data-folder-file="${i}" data-code="${x.id}" type="checkbox" checked><span>${esc(x.path.split('/').pop())}</span><small>${size(x.size)}</small></label>`,
        )
        .join('');
      return `<div class="suggest"><div><input type="checkbox" aria-label="选用分组 ${esc(label)}" data-folder-group="${i}" checked><input type="text" maxlength="150" data-folder-name="${i}" aria-label="新文件夹名称 ${i + 1}" value="${esc(label)}"><b data-folder-count="${i}">${rows.length} 项</b></div>
  <details${value === '' ? '' : ' open'}><summary>查看和调整文件</summary>${names}</details></div>`;
    })
    .join('');
  popup(
    '一键归类',
    `<div class="tidyHead"><span>${esc(desktop.label)}项目数量</span><strong>${num(desktop.count)}</strong>${icon('arrow')}<strong id="remaining"></strong></div><p>在「${esc(archiveName)}」中新建文件夹。可直接改名，取消勾选的文件留在原处。</p>
 ${rendered}<small>已保留、已安排和受保护的项目会跳过。加入方案后，仍需核对再执行。</small>`,
    button('close', '取消', 'secondary') + button('tidySave', '加入整理方案', 'primary'),
    'wide',
  );
  tidyUpdate();
}
function tidyUpdate(source) {
  let total = 0;
  batch.forEach(({ rows }, i) => {
    const group = $(`[data-folder-group="${i}"]`);
    const sub = Array.from(document.querySelectorAll(`[data-folder-file="${i}"]`));
    if (group === source) sub.forEach((c) => (c.checked = source.checked));
    const n = sub.filter((v) => v.checked).length;
    group.checked = n === rows.length;
    group.indeterminate = n > 0 && n < rows.length;
    $(`[data-folder-name="${i}"]`).disabled = n === 0;
    $(`[data-folder-count="${i}"]`).textContent = n + ' 项';
    total += n;
  });
  const target = $('#remaining');
  target.textContent = num(Math.max(0, desktop.count - desktopPlanned() - total));
  if (source) present(target, { duration: 0.18, y: 3 });
  const submit = $('[data-cmd="tidySave"]');
  submit.disabled = !total;
  submit.textContent = `${total} 项加入整理方案`;
}
function tidySave() {
  const next = new Map(plan),
    usedFolders = new Set([...plan.values()].filter((r) => r.folder).map((r) => r.folder.normalize().toLowerCase()));
  for (let i = 0; i < batch.length; i++) {
    const ids = Array.from(document.querySelectorAll(`[data-folder-file="${i}"]:checked`)).map((c) => c.dataset.code);
    if (!ids.length) continue;
    const input = $(`[data-folder-name="${i}"]`),
      folder = input.value.trim(),
      normalized = folder.normalize().toLowerCase();
    if (!folder || /^[.]|[\\/:\x00-\x1f]/.test(folder) || folder.endsWith('.')) {
      input.focus();
      return error('请填写有效的单层文件夹名称。');
    }
    if (usedFolders.has(normalized)) {
      input.focus();
      return error('方案里已有同名文件夹，请换个名称。');
    }
    usedFolders.add(normalized);
    for (const id of ids) next.set(id, { id, action: ids.length > 1 ? 'merge' : 'move', folder });
  }
  undo = getPlan();
  setPlan([...next.values()]);
  persist();
  for (const id of next.keys()) selected.delete(id);
  close();
  redraw();
  toast(`已将 ${next.size - undo.length} 项加入整理方案，文件尚未移动`);
}
