const TOKEN = document.querySelector('meta[name=token]').content;
const $ = (s) => document.querySelector(s);
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; /* хранилище недоступно или переполнено */ } },
};
const api = (path, body, signal) => fetch(path, {
  method: body === undefined ? 'GET' : 'POST', signal,
  headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' },
  body: body === undefined ? undefined : JSON.stringify(body),
});
const getJSON = async (p) => (await api(p)).json();

// Анимация появления (.pop) — только у сообщений с индексом ≥ popFrom; полная перерисовка чата не должна «мигать» всеми сообщениями.
let popFrom = Infinity;
const S = {
  lang: store.get('lang', (navigator.language || 'ru').toLowerCase().startsWith('ru') ? 'ru' : 'en'),
  theme: store.get('theme', matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'),
  view: 'scan', st: null, sel: null, model: store.get('model', null),
  chats: [], groups: [], of: {}, gEdit: null, chat: store.get('chat', null), think: store.get('think', false),
  streaming: null, job: null, poll: null, jobTried: null,
  upd: null, updBusy: false, pending: [], pendingFiles: [],
  stat: null, statFor: null, speed: store.get('speed', {}), pcBusy: false,
  pathEdit: null, pathErr: '', pathBusy: false,
  app: null, appLater: '',
  docs: null, docsOn: store.get('docsOn', false), docsErr: '', docsEdit: false, docJob: null, docPoll: null, helper: null,
  addr: { edit: false, url: '', busy: false, ok: '', err: '' }, ctx: null, modelsErr: '',
  tab: 'catalog', hf: { q: '', items: null, kind: '', error: '', busy: false, check: '', fail: {} },
};

const t = (k, v = {}) => (I18N[S.lang][k] ?? I18N.ru[k] ?? k).replace(/\{(\w+)\}/g, (_, n) => v[n] ?? '');
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const fmtGB = (n) => (n >= 10 ? n.toFixed(0) : n.toFixed(1)).replace('.', S.lang === 'ru' ? ',' : '.');
const fmtB = (b) => b >= 1024 ** 3 ? `${(b / 1024 ** 3).toFixed(2)} ${t('gb')}` : `${(b / 1024 ** 2).toFixed(0)} ${S.lang === 'ru' ? 'МБ' : 'MB'}`;
const fmtSpeed = (b) => b > 0 ? ` · ${(b / 1024 ** 2).toFixed(1)} ${S.lang === 'ru' ? 'МБ/с' : 'MB/s'}` : '';
const modelById = (id) => S.st?.models.find((m) => m.id === id);
// Модель с Hugging Face: hf.co/<автор>/<модель>:<вариант>. В заголовках — название без адреса и «GGUF».
const hfRef = (id) => { const m = /^(?:hf\.co|huggingface\.co)\/([^/]+)\/([^:]+):?(.*)$/.exec(id || ''); return m && { author: m[1], title: m[2].replace(/[-_.]?gguf$/i, '') || m[2], quant: m[3], page: `${m[1]}/${m[2]}` }; };
const titleOf = (id) => modelById(id)?.title || hfRef(id)?.title || id;
const recommended = () => S.st.models.find((m) => m.recommended);
const installedIds = () => S.st.installed.map((m) => m.id);
// Свой адрес Ollama: noLink — не отвечает (программа её не запускает), farAway — она на другом компьютере.
const noLink = () => !!S.st?.address?.custom && !S.st.engine.running;
const farAway = () => !!S.st?.address && !S.st.address.local;
const addrHost = () => S.st.address.url.replace(/^https?:\/\//, '');
const fmtNum = (n) => Number(n).toLocaleString(S.lang === 'ru' ? 'ru-RU' : 'en-US');
// Возможности: у установленной модели — из Ollama, у остальных — из каталога.
const capsOf = (id) => S.st?.installed.find((m) => m.id === id)?.caps || modelById(id)?.caps || [];

/* ---------- значки возможностей ---------- */
const CAPS = ['text', 'code', 'think', 'vision', 'tools', 'image_gen', 'video_gen'];
const ICON = {
  text: '<path d="M4 6h16M4 12h16M4 18h10"/>',
  code: '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5"/>',
  think: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.8.7 1 1.5 1 2.5h6c0-1 .2-1.8 1-2.5A6 6 0 0 0 12 3z"/>',
  vision: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  tools: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z"/>',
  image_gen: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 16l5-5 4 4 3-3 6 6"/><circle cx="8.5" cy="8.5" r="1.5"/>',
  video_gen: '<rect x="3" y="6" width="13" height="12" rx="2"/><path d="M16 10l5-3v10l-5-3z"/>',
  translate: '<path d="M3 5h10M8 3v2M11 5c-1 4-4 7-8 9M5 9c1 2 3 4 6 5M12 21l4.500-10L21 21M13.500 18h6"/>',
  fix: '<path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"/>',
  summary: '<path d="M4 5h16M4 10h16M4 15h9"/><path d="M15 18l2 2 4-4"/>',
  letter: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
  file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
};
const icon = (k, size = 14) => `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON[k]}</svg>`;
// all — показать и то, чего модель не умеет (в том числе генерацию рисунков и видео).
const capChips = (caps, all) => `<div class="caps">${CAPS.filter((k) => all || caps.includes(k)).map((k) => {
  const yes = caps.includes(k);
  return `<span class="cap ${yes ? 'yes' : 'no'}" title="${esc(t('capd_' + k))}">${icon(k)}${t('cap_' + k)}${yes ? '' : ` — ${t('capNo')}`}</span>`;
}).join('')}</div>`;

/* ---------- оболочка: язык, тема, виды ---------- */
function applyLang() {
  document.documentElement.lang = S.lang;
  document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
  document.querySelectorAll('#langSeg button').forEach((b) => b.classList.toggle('on', b.dataset.lang === S.lang));
  $('#helpBtn').title = t('helpTip');
  $('#contactBtn').title = t('contactTip');
  $('#themeBtn').title = t('theme');
  $('#newGroupBtn').title = t('grpNew'); $('#newGroupBtn').setAttribute('aria-label', t('grpNew'));
  renderVersion(); renderMode(); renderAppUpdate(); renderFallback(); render();
}
function renderVersion() {
  const v = S.st?.version;
  $('#appVer').hidden = !v;
  $('#appVer').textContent = v ? t('appVer', { v }) : '';
}
function applyTheme() { document.documentElement.dataset.theme = S.theme; }
function show(view) {
  S.view = view;
  ['scan', 'welcome', 'install', 'chat'].forEach((v) => { $('#v-' + v).hidden = v !== view; });
  $('#modelChip').hidden = view !== 'chat';
}
function render() {
  if (!S.st) return;
  if (S.view === 'welcome') renderWelcome();
  if (S.view === 'install') renderInstall();
  if (S.view === 'chat') renderChat();
  if (!$('#modelsModal').hidden) renderModels();
  if (!$('#aboutModal').hidden) renderAbout();
  if (!$('#pcModal').hidden) renderPc();
  if (!$('#docsModal').hidden) renderDocs();
}

/* ---------- подтверждение ---------- */
// o.yes / o.no — свои подписи; o.cancel — третья кнопка, тогда ответ true / false / null.
// o.extra — HTML под текстом (галочки), o.valid() — можно ли нажать «Да» при текущих галочках, o.danger — красная «Да».
function confirmDlg(title, text, o = {}) {
  return new Promise((resolve) => {
    $('#cTitle').textContent = title; $('#cText').textContent = text;
    const yes = $('#cYes'), ex = $('#cExtra');
    yes.textContent = o.yes || t('cYes'); $('#cNo').textContent = o.no || t('cNo');
    yes.className = 'btn ' + (o.danger ? 'danger-fill' : 'primary');
    ex.innerHTML = o.extra || '';
    const check = () => { yes.disabled = o.valid ? !o.valid(ex) : false; };
    ex.onchange = check; check();
    const c = $('#cCancel'); c.hidden = !o.cancel; c.textContent = o.cancel || '';
    const m = $('#confirmModal'); m.hidden = false;
    const done = (v) => { m.hidden = true; yes.onclick = $('#cNo').onclick = c.onclick = ex.onchange = null; resolve(v); };
    yes.onclick = () => done(true); $('#cNo').onclick = () => done(false); c.onclick = () => done(null);
    (o.danger ? $('#cNo') : yes).focus();   // для необратимого по Enter — отказ
  });
}

/* ---------- приветствие и подбор ---------- */
const modeBadge = (m) => {
  const cls = { gpu: 'good', mixed: 'warn', cpu: 'warn', no: 'bad' }[m.mode];
  return `<span class="badge ${cls}">${t('mode_' + m.mode)}</span>`;
};
const modelBadges = (m) => modeBadge(m)
  + `<span class="badge">${fmtGB(m.size)} ${t('gb')}</span>`
  + (m.fast_cpu ? `<span class="badge">${t('fastCpu')}</span>` : '')
  + (!m.disk_ok ? `<span class="badge bad">${t('noDisk')}</span>` : '');

const hwStatsHTML = (hw) => {
  const gpu = hw.gpu;
  return `
    <div class="stat full"><b title="${esc(gpu ? gpu.name : t('noGpu'))}">${esc(gpu ? gpu.name : t('noGpu'))}</b><span>${t('gpu')}${gpu ? '' : ' — ' + t('cpuMode')}</span></div>
    <div class="stat"><b>${gpu ? fmtGB(hw.vram_gb) + ' ' + t('gb') : '—'}</b><span>${t('vram')}</span></div>
    <div class="stat"><b>${fmtGB(hw.ram_gb)} ${t('gb')}</b><span>${t('ram')}</span></div>
    <div class="stat full"><b>${fmtGB(hw.disk_free_gb)} ${t('gb')}</b><span>${t('disk')}${drive(S.st.paths?.models.path)}</span></div>`;
};
const drive = (p) => (/^[a-z]:/i.test(p || '') ? ' ' + p.slice(0, 2).toUpperCase() : '');

/* ---------- куда ставить ---------- */
const shortPath = (p) => (p.length > 30 ? `${p.slice(0, 9)}…${p.slice(-20)}` : p);
function pathsHTML() {
  if (S.st.address.custom) return `<div class="paths"><div class="ptitle">${t('whereTitle')}</div><p class="muted small">${t('addrPaths')}</p></div>`;
  const P = S.st.paths;
  const row = (k, label) => {
    const p = P[k];
    const body = S.pathEdit === k
      ? `<input class="pinput" data-pin="${k}" value="${esc(p.path)}" spellcheck="false">
         <button type="button" class="btn sm primary" data-pok="${k}" ${S.pathBusy ? 'disabled' : ''}>OK</button>
         <button type="button" class="btn sm" data-pno>${t('cancel')}</button>`
      : `<div class="pv"><code title="${esc(p.path)}">${esc(shortPath(p.path))}</code>
         <small class="muted">${t('freeGb', { n: fmtGB(p.free_gb) })}</small></div>
         <button type="button" class="btn sm" data-pchg="${k}" ${S.pathBusy ? 'disabled' : ''}>${t('change')}</button>`;
    return `<div class="prow"><span class="pk">${label}</span>${body}</div>`;
  };
  return `<div class="paths"><div class="ptitle">${t('whereTitle')}</div>
    ${row('engine', t('pEngine'))}${row('models', t('pModels'))}
    ${S.pathErr ? `<p class="err small">${esc(S.pathErr)}</p>` : ''}</div>`;
}
function bindPaths(root) {
  root.querySelectorAll('[data-pchg]').forEach((b) => { b.onclick = () => changePath(b.dataset.pchg); });
  root.querySelectorAll('[data-pok]').forEach((b) => { b.onclick = () => applyPath(b.dataset.pok, root.querySelector(`[data-pin="${b.dataset.pok}"]`).value); });
  root.querySelectorAll('[data-pno]').forEach((b) => { b.onclick = () => { S.pathEdit = null; S.pathErr = ''; render(); }; });
  const inp = root.querySelector('[data-pin]');
  if (!inp) return;
  inp.focus(); inp.select();
  inp.onkeydown = (e) => {
    if (e.key === 'Enter') applyPath(inp.dataset.pin, inp.value);
    if (e.key === 'Escape') { S.pathEdit = null; S.pathErr = ''; render(); }
  };
}
// В окне pywebview — системный выбор папки, в браузере (демо, запасной режим) — ввод пути.
async function changePath(kind) {
  S.pathErr = '';
  if (!window.pywebview?.api?.pick_folder) { S.pathEdit = kind; return render(); }
  const p = await window.pywebview.api.pick_folder(S.st.paths[kind].path);
  if (p) applyPath(kind, p);
}
async function applyPath(kind, path) {
  if (S.pathBusy) return;
  S.pathBusy = true; S.pathErr = ''; render();
  try {
    const chk = await (await api('/api/paths/check', { kind, path })).json();
    if (!chk.ok) throw new Error(chk.error);
    if (chk.same) { S.pathEdit = null; return; }
    let move = false;
    if (kind === 'engine' && S.st.engine.installed
      && !(await confirmDlg(t('cEngineDirTitle'), t('cEngineDirText', { path: chk.path })))) return;
    if (kind === 'models' && chk.old?.count) {
      // Смена папки меняет список установленных моделей — только с подтверждением.
      const r = await confirmDlg(t('cModelsDirTitle'), t('cModelsDirText', { n: chk.old.count, size: fmtGB(chk.old.gb), old: chk.old.path, path: chk.path }),
        { yes: t('moveModels'), no: t('redownload'), cancel: t('cancel') });
      if (r === null) return;
      move = r;
    }
    if (!(await stopDocsJob())) return;
    if (S.streaming) S.streaming.abort();
    const r = await (await api('/api/paths', { kind, path: chk.path, move })).json();
    if (!r.ok) throw new Error(r.error);
    S.pathEdit = null;
    if (r.job) { $('#pcModal').hidden = true; watchJob(); return; }
    S.st = await getJSON('/api/state'); S.statFor = null;
  } catch (e) {
    S.pathErr = errText(e.message);
  } finally {
    S.pathBusy = false; render();
  }
}

/* ---------- адрес Ollama ---------- */
function addrHTML() {
  const a = S.addr, now = S.st.address, off = a.busy ? 'disabled' : '';
  const row = a.edit
    ? `<input class="pinput" id="addrIn" value="${esc(a.url)}" placeholder="${esc(now.default_url)}" aria-label="${esc(t('addrTitle'))}" spellcheck="false" autocomplete="off">
       <button type="button" class="btn sm" id="addrCheck" ${off}>${t('addrCheck')}</button>
       <button type="button" class="btn sm primary" id="addrSave" ${off}>${t('addrSave')}</button>
       <button type="button" class="btn sm" id="addrNo">${t('cancel')}</button>`
    : `<div class="pv"><code title="${esc(now.url)}">${esc(now.url)}</code></div>
       <button type="button" class="btn sm" id="addrCheck" ${off}>${t('addrCheck')}</button>
       <button type="button" class="btn sm" id="addrEdit" ${off}>${t('change')}</button>
       ${now.custom ? `<button type="button" class="btn sm" id="addrReset" ${off}>${t('addrReset')}</button>` : ''}`;
  const err = a.err || now.error;
  const state = a.busy ? `<p class="muted small">${t('checking')}</p>` : err ? errHTML(err) : a.ok ? `<p class="small">${esc(a.ok)}</p>` : '';
  return `<div class="paths"><div class="ptitle">${t('addrTitle')}</div><div class="prow wrap">${row}</div>${state}
    ${farAway() && now.custom ? `<p class="err small">${t('addrFarNow', { host: esc(now.host) })}</p>` : ''}
    <p class="muted small">${t(now.custom ? 'addrOwn' : 'addrHint')}</p></div>`;
}
function bindAddr() {
  const a = S.addr, inp = $('#addrIn'), on = (id, f) => { if ($(id)) $(id).onclick = f; };
  const leave = () => { Object.assign(a, { edit: false, ok: '', err: '' }); renderPc(); };
  on('#addrEdit', () => { Object.assign(a, { edit: true, url: S.st.address.url, ok: '', err: '' }); renderPc(); $('#addrIn').focus(); $('#addrIn').select(); });
  on('#addrNo', leave);
  on('#addrCheck', () => checkAddr(a.edit ? a.url : S.st.address.url));
  on('#addrSave', () => saveAddr(a.url));
  on('#addrReset', () => saveAddr(S.st.address.default_url));
  if (!inp) return;
  inp.oninput = () => { a.url = inp.value; };
  inp.onkeydown = (e) => { if (e.key === 'Enter') saveAddr(a.url); if (e.key === 'Escape') leave(); };
}
async function checkAddr(url) {
  const a = S.addr;
  if (a.busy) return null;
  Object.assign(a, { busy: true, ok: '', err: '' }); renderPc();
  let r;
  try { r = await (await api('/api/address/check', { url })).json(); } catch (e) { r = { error: 'net_lost:' + e.message }; }
  a.busy = false;
  if (!r.ok) a.err = r.error;
  else a.ok = r.running ? t('addrOk', { v: r.version || '?', n: fmtNum(r.models.length) }) : t('addrDefaultOff');
  renderPc();
  return r.ok ? r : null;
}
// Другой адрес — другой список моделей, а если он не на этом ПК, туда уйдёт и переписка: всегда с подтверждением.
async function saveAddr(url) {
  const a = S.addr, now = S.st.address, r = await checkAddr(url);
  if (!r) return;
  if (r.url === now.url && !now.error) { a.edit = false; return renderPc(); }
  const notes = [];
  if (!r.local) notes.push(['err', t('addrFarWarn', { host: r.url.replace(/^https?:\/\//, '') }) + (r.url.startsWith('http:') ? ' ' + t('addrFarHttp') : '')]);
  if (!r.default) notes.push(['', t('addrOwn')]);
  if (S.model && r.running && !r.models.includes(S.model)) notes.push(['', r.models.length ? t('addrNoModel', { sel: titleOf(S.model) }) : t('addrNoModels')]);
  const extra = notes.map(([c, x]) => `<p class="${c || 'small'}">${esc(x)}</p>`).join('');
  const text = r.default ? t('addrBackText', { url: r.url }) : t('addrSaveText', { url: r.url, ok: a.ok });
  if (!(await confirmDlg(t('addrSaveTitle'), text, { extra, yes: t(r.local ? 'addrSaveYes' : 'addrFarYes'), no: t('cancel'), danger: !r.local }))) return;
  if (!(await stopDocsJob())) return;
  if (S.streaming) S.streaming.abort();
  a.busy = true; renderPc();
  let s;
  try { s = await (await api('/api/address', { url: r.url, remote_ok: !r.local })).json(); } catch (e) { s = { error: 'net_lost:' + e.message }; }
  a.busy = false;
  if (!s.ok) { a.err = s.error; a.ok = ''; return renderPc(); }
  a.edit = false; S.upd = null;
  await reconnect();
  checkUpdates(false);
}
async function reconnect() {
  S.st = await getJSON('/api/state');
  S.statFor = S.stat = S.ctx = S.hf.items = null;
  if (installedIds().length) { ensureModel(); show('chat'); } else show('welcome');
  render(); loadDocs();
}
// Свой адрес молчит: ставить Ollama незачем — её надо запустить там, где она есть.
function renderNoLink() {
  const moved = S.st.address.error;
  $('#recCard').innerHTML = `<h3>${t('addrTitle')}</h3><div class="name">${t('addrOffTitle')}</div>
    <div class="desc"><code>${esc(S.st.address.url)}</code></div>
    <div class="desc">${t(moved ? 'err_' + moved : 'err_addr_off')}</div><div style="flex:1"></div>
    ${moved ? '' : `<button class="btn primary big" id="linkRetry" ${S.pcBusy ? 'disabled' : ''}>${t(S.pcBusy ? 'checking' : 'recheck')}</button>`}
    <button class="link" id="linkEdit">${t('addrOther')}</button><button class="link" id="linkReset">${t('addrReset')}</button>`;
  if ($('#linkRetry')) $('#linkRetry').onclick = async () => { S.pcBusy = true; renderNoLink(); try { await reconnect(); } catch { /* программа закрывается */ } S.pcBusy = false; render(); };
  $('#linkEdit').onclick = () => { openPc(); $('#addrEdit').click(); };
  $('#linkReset').onclick = () => { openPc(); saveAddr(S.st.address.default_url); };
}

function renderWelcome() {
  $('#hwStats').innerHTML = hwStatsHTML(S.st.hw);
  $('.hero p').textContent = t(farAway() ? 'heroTextFar' : 'heroText', { host: S.st.address.host });
  if (noLink()) return renderNoLink();
  const m = modelById(S.sel) || recommended();
  S.sel = m.id;
  $('#recCard').innerHTML = `
    <h3>${m.recommended ? t('recommended') : t('chooseOther')}</h3>
    <div class="name">${esc(m.title)}</div>
    <div class="desc">${t('tag_' + m.tag)}</div>
    <div class="badges">${modelBadges(m)}</div>
    ${capChips(m.caps, true)}
    <div style="flex:1"></div>
    ${pathsHTML()}
    <button class="btn primary big" id="installBtn" ${S.pathBusy ? 'disabled' : ''}>${t('install')}</button>
    <button class="link" id="otherBtn">${t('chooseOther')}</button>
    <button class="link" id="addrBtn">${t(S.st.address.custom ? 'addrOther' : 'addrWelcome')}</button>`;
  bindPaths($('#recCard'));
  $('#installBtn').onclick = () => startInstall(m.id);
  $('#otherBtn').onclick = () => openModels();
  $('#addrBtn').onclick = () => { openPc(); $('#addrEdit').click(); };
}

async function startInstall(id) {
  if (!(await stopDocsJob())) return;
  S.jobTried = id;
  const r = await (await api('/api/setup', { model: id })).json();
  if (r.error) return;
  watchJob();
}

/* ---------- установка ---------- */
function watchJob() {
  show('install');
  clearInterval(S.poll);
  const tick = async () => {
    S.job = await getJSON('/api/job');
    renderInstall();
    if (!S.job || S.job.state === 'running') return;
    clearInterval(S.poll);
    if (S.job.state === 'done' && S.job.kind === 'uninstall') return uninstallDone(S.job);
    if (S.job.state === 'done') {
      S.st = await getJSON('/api/state'); S.statFor = null;
      if (S.job.kind !== 'install') {
        // Обновили или перенесли движок/модели — возвращаемся в тот же чат и перепроверяем обновления.
        show('chat'); render(); checkUpdates(true);
        return;
      }
      S.model = S.job.model; store.set('model', S.model);
      newChat(); show('chat'); render(); checkUpdates(false);
    }
  };
  S.poll = setInterval(tick, 700); tick();
}

function renderInstall() {
  const j = S.job;
  if (!j) return;
  const what = j.model ? titleOf(j.model) : 'Ollama';
  $('#instTitle').textContent = j.state === 'error' ? t('errTitle') : j.state === 'cancelled' ? t('cancelled')
    : j.kind === 'uninstall' ? t('uninstalling') : j.kind === 'move' ? t('movingModels') : j.target ? t('movingEngine')
      : `${t(j.kind === 'update' ? 'updating' : 'installing')}: ${what}`;
  const order = j.steps.indexOf(j.step);
  $('#instSteps').innerHTML = j.steps.map((s, i) => {
    const finished = j.state === 'done' || i < order;
    const active = j.state === 'running' && i === order;
    const counted = j.phase === 'download' || j.phase === 'copy' || j.phase === 'delete';
    const busy = active && (!counted || !j.total);
    const pct = finished ? 100 : active ? j.percent : 0;
    let info = t('waiting');
    if (finished) info = t('done');
    else if (active) info = `${t('ph_' + (j.phase || 'start'), { n: j.attempt })}` + (j.total && counted ? ` — ${fmtB(j.done)} / ${fmtB(j.total)}${fmtSpeed(j.speed)}` : '');
    return `<div class="step ${!finished && !active ? 'pending' : ''}">
      <div class="step-head"><span>${i + 1}. ${t('step_' + s)}${s === 'model' && j.model ? ` · ${esc(titleOf(j.model))}` : ''}</span><small>${pct && !busy ? Math.round(pct) + '%' : ''}</small></div>
      <div class="bar ${busy ? 'busy' : ''}"><i style="width:${busy ? 100 : pct}%"></i></div>
      <small class="muted">${info}</small></div>`;
  }).join('');
  const err = j.state === 'error' ? errHTML(j.error) : '';
  const un = j.kind === 'uninstall';
  $('#instNote').innerHTML = err || (j.state === 'running' ? t(un ? 'uNote' : 'installNote') : '');
  const failed = j.state === 'error' || j.state === 'cancelled';
  // Удаление не отменяется: деинсталлятор Ollama не прервать, а половина удалённого — хуже, чем всё.
  $('#instActions').innerHTML = j.state === 'running' && un ? '' : j.state === 'running'
    ? `<button class="btn" id="cancelBtn">${t('cancel')}</button>`
    : failed ? `<button class="btn primary" id="retryBtn">${t('retry')}</button><button class="btn" id="backBtn">${t('back')}</button>` : '';
  if ($('#cancelBtn')) $('#cancelBtn').onclick = () => api('/api/cancel', {});
  if ($('#retryBtn')) $('#retryBtn').onclick = () => retryJob(j);
  if ($('#backBtn')) $('#backBtn').onclick = () => (installedIds().length ? (show('chat'), render()) : (show('welcome'), render()));
}
async function retryJob(j) {
  if (j.kind === 'uninstall') { if ((await (await api('/api/uninstall', { parts: j.target })).json()).started) watchJob(); return; }
  if (!j.target) return j.kind === 'update' ? startUpdate(j.model) : startInstall(j.model);
  const r = await (await api('/api/paths', { kind: j.kind === 'move' ? 'models' : 'engine', path: j.target, move: true })).json();
  if (r.job) watchJob(); else { show('chat'); render(); }
}
function errText(e) {
  const code = (e || '').split(':')[0];
  return I18N[S.lang]['err_' + code] ? t('err_' + code) : e;
}
// Ошибка «код:подробности»: понятное объяснение, а исходный текст — под «Подробности» (его просят при обращении за помощью).
function errHTML(e) {
  const text = errText(e), raw = (e || '').slice((e || '').indexOf(':') + 1);
  return `<div class="errbox small"><p class="err">${esc(text)}</p>${text !== e && raw !== e ? `<details><summary>${t('details')}</summary><pre>${esc(raw)}</pre></details>` : ''}</div>`;
}

/* ---------- каталог моделей ---------- */
function openModels() { S.modelsErr = ''; $('#modelsModal').hidden = false; renderModels(); }
const tabsHTML = () => `<div class="tabs" role="tablist">${[['catalog', t('tabCatalog')], ['hf', 'Hugging Face']].map(([k, n]) =>
  `<button type="button" role="tab" aria-selected="${S.tab === k}" class="${S.tab === k ? 'on' : ''}" data-tab="${k}">${n}</button>`).join('')}</div>`;
function bindModels(root) {
  root.querySelectorAll('[data-tab]').forEach((b) => { b.onclick = () => { S.tab = b.dataset.tab; renderModels(); }; });
  root.querySelectorAll('[data-use]').forEach((b) => { b.onclick = () => useModel(b.dataset.use); });
  root.querySelectorAll('[data-del]').forEach((b) => { b.onclick = () => removeModel(b.dataset.del); });
  root.querySelectorAll('[data-page]').forEach((b) => { b.onclick = () => api('/api/hf/page', { id: b.dataset.page }); });
}
// Кнопки установленной модели — одинаковые для каталога и Hugging Face.
const ownedButtons = (id) => (id === S.model ? `<span class="badge good">${t('inUse')}</span>`
  : `<button class="btn sm primary" data-use="${esc(id)}">${t('use')}</button><button class="btn sm danger" data-del="${esc(id)}">${t('remove')}</button>`);
function renderModels() {
  if (S.tab === 'hf') return renderHF();
  const inChat = installedIds().length > 0;
  const rows = S.st.models;
  const have = new Set(installedIds());
  const row = (m, extra) => `<div class="mrow ${m.id === S.model && inChat ? 'on' : ''}">
    <div class="info"><div class="t">${esc(m.title)} ${m.recommended ? `<span class="star">★ ${t('recommended')}</span>` : ''}</div>
    <div class="d">${t('tag_' + m.tag)}</div><div class="badges" style="margin-top:6px">${modelBadges(m)}</div>
    ${capChips(capsOf(m.id), false)}</div>${extra}</div>`;
  let html = S.modelsErr ? errHTML(S.modelsErr) : '';
  if (farAway()) html += `<p class="warnt small">${t('addrFit', { host: esc(S.st.address.host) })}</p>`;
  if (inChat) {
    html += `<div class="sect">${t('installed')}</div>`;
    html += rows.filter((m) => have.has(m.id)).map((m) => row(m, ownedButtons(m.id))).join('');
    const extra = S.st.installed.filter((i) => !modelById(i.id));
    html += extra.map((i) => { const h = hfRef(i.id); return `<div class="mrow ${i.id === S.model ? 'on' : ''}"><div class="info"><div class="t">${esc(titleOf(i.id))}</div>
      ${h ? `<div class="d">Hugging Face · ${esc(t('hfAuthor', { a: h.author }))} · <button type="button" class="link in" data-page="${esc(h.page)}">${t('hfPage')}</button></div>` : ''}
      <div class="badges" style="margin-top:6px">${i.mode ? modeBadge(i) : ''}<span class="badge">${fmtGB(i.size)} ${t('gb')}</span>${h?.quant ? `<span class="badge">${esc(h.quant)}</span>` : ''}</div>
      ${capChips(i.caps || [], false)}</div>${ownedButtons(i.id)}</div>`; }).join('');
    html += `<div class="sect">${t('available')}</div>`;
  }
  // Предлагаем только то, что подходит этому ПК (fits из catalog.recommend); если ничего — хотя бы рекомендованную.
  const fit = rows.filter((m) => !have.has(m.id) && m.fits);
  const list = fit.length ? fit : rows.filter((m) => !have.has(m.id) && m.recommended);
  if (list.length) html += `<p class="muted small">${t(fit.length ? 'fitNote' : 'noFit')}</p>`;
  html += list.map((m) => row(m,
    `<button class="btn sm primary" data-get="${m.id}">${inChat ? t('installModel') : t('use')}</button>`)).join('');
  html += `<p class="muted small note">${t('noGenNote')}</p>`;
  const body = $('#modelsBody');
  body.dataset.view = 'catalog';
  body.innerHTML = tabsHTML() + html;
  bindModels(body);
  body.querySelectorAll('[data-get]').forEach((b) => { b.onclick = () => pickModel(b.dataset.get, inChat); });
}

/* ---------- модели с Hugging Face ---------- */
// Почему «быстро / медленно / не потянет» — одной фразой.
const hfWhy = (m) => (!m.disk_ok ? t('vd_disk', { size: fmtGB(m.size) }) : m.mode === 'no' ? t('vd_no', { need: fmtGB(m.need) })
  : m.mode === 'gpu' ? t('vd_gpu') : m.moe ? t('vd_moe') : m.verdict === 'fast' ? t('vd_small') : t('vd_' + m.mode));
const hfLicense = (m) => (m.license ? t('hfLicense', { l: m.license }) : t('hfNoLicense'));
function renderHF() {
  const body = $('#modelsBody'), view = 'hf:' + S.lang;
  // Строку поиска не пересоздаём: иначе при каждой перерисовке терялись бы курсор и набранный текст.
  if (body.dataset.view !== view) {
    body.dataset.view = view;
    body.innerHTML = `${tabsHTML()}<p class="muted small note">${t('hfAbout')}</p>
      <form class="hf-search" id="hfForm"><input class="pinput" id="hfQ" value="${esc(S.hf.q)}" placeholder="${esc(t('hfSearch'))}" aria-label="${esc(t('hfSearch'))}" spellcheck="false" autocomplete="off">
      <button type="submit" class="btn sm primary">${t('hfFind')}</button><button type="button" class="btn sm" id="hfReset">${t('hfReset')}</button></form>
      <div id="hfList" class="hf-list" aria-live="polite"></div><p class="muted small note">${t('hfThird')}</p>`;
    bindModels(body);
    $('#hfQ').oninput = (e) => { S.hf.q = e.target.value; };
    $('#hfForm').onsubmit = (e) => { e.preventDefault(); loadHF(S.hf.q.trim()); };
    $('#hfReset').onclick = () => { S.hf.q = ''; $('#hfQ').value = ''; loadHF(''); };
  }
  if (!S.hf.items && !S.hf.busy && !S.hf.error) return loadHF(S.hf.q.trim());
  renderHFList();
}
let hfSeq = 0;
async function loadHF(q) {
  const seq = ++hfSeq;
  Object.assign(S.hf, { busy: true, error: '', items: null, asked: q, fail: {} });
  renderHFList();
  let r;
  try { r = await getJSON('/api/hf?q=' + encodeURIComponent(q)); } catch (e) { r = { items: [], error: String(e.message) }; }
  if (seq !== hfSeq) return;   // уже ищут другое
  Object.assign(S.hf, { busy: false, error: r.error || '', items: r.items, kind: r.kind });
  if (!$('#modelsModal').hidden && S.tab === 'hf') renderHF();
}
function hfRow(m) {
  const own = S.st.installed.find((i) => i.id.toLowerCase() === m.name.toLowerCase());
  const bad = m.problem || S.hf.fail[m.id];
  const cls = { fast: 'good', slow: 'warn', no: 'bad' }[m.verdict];
  const meta = [t('hfAuthor', { a: m.author }), t('hfDownloads', { n: fmtNum(m.downloads) }), hfLicense(m)].map(esc).join(' · ');
  const btn = own ? ownedButtons(own.id) : bad || m.verdict === 'no' ? ''
    : `<button class="btn sm primary" data-hf="${esc(m.id)}" ${S.hf.check ? 'disabled' : ''}>${S.hf.check === m.id ? t('hfCheck') : t('installModel')}</button>`;
  return `<div class="mrow ${own && own.id === S.model ? 'on' : ''} ${!own && (bad || m.verdict === 'no') ? 'dim' : ''}"><div class="info"><div class="t">${esc(m.title)}</div>
    <div class="d">${meta} · <button type="button" class="link in" data-page="${esc(m.id)}">${t('hfPage')}</button></div>
    ${bad ? errHTML(bad) : `<div class="badges" style="margin-top:6px"><span class="badge ${cls}">${t('v_' + m.verdict)}</span><span class="badge">${fmtGB(m.size)} ${t('gb')}</span>${m.quant ? `<span class="badge" title="${esc(t('hfQuant'))}">${esc(m.quant)}</span>` : ''}<span class="why">${esc(hfWhy(m))}</span></div>
    ${capChips(own ? own.caps : m.caps, false)}`}</div>${btn}</div>`;
}
function renderHFList() {
  const box = $('#hfList'), h = S.hf;
  if (!box) return;
  const head = { popular: 'hfPopular', search: 'hfFound', link: 'hfLink', variants: 'hfVariants' }[h.kind];
  box.innerHTML = h.busy ? `<div class="hf-wait"><div class="spinner"></div><p class="muted small">${t('hfLoading')}</p></div>`
    : h.error ? `${errHTML(h.error)}<div class="row"><button class="btn sm" id="hfRetry">${t('retry')}</button></div>`
      : h.items?.length ? `<div class="sect">${t(head)}</div>${h.items.map(hfRow).join('')}` : `<p class="muted small">${t('hfEmpty')}</p>`;
  bindModels(box);
  if ($('#hfRetry')) $('#hfRetry').onclick = () => loadHF(h.asked);
  box.querySelectorAll('[data-hf]').forEach((b) => { b.onclick = () => installHF(h.items.find((m) => m.id === b.dataset.hf)); });
}
// Перед вопросом «скачать?» сервер сверяет с Hugging Face, что именно скачает Ollama, и точный размер.
async function installHF(m) {
  if (S.hf.check) return;
  S.hf.check = m.id; renderHFList();
  let r;
  try { r = await (await api('/api/hf/check', { id: m.id, file: m.file })).json(); } catch (e) { r = { error: 'net_lost:' + e.message }; }
  S.hf.check = '';
  if (r.error) { S.hf.fail[m.id] = r.error; return renderHFList(); }
  Object.assign(m, r); renderHFList();
  if (m.verdict === 'no' || $('#modelsModal').hidden) return;
  const text = t('cHfText', { sel: `${m.title}${m.quant ? ` (${m.quant})` : ''}`, size: fmtGB(m.size), why: `${t('v_' + m.verdict)}: ${hfWhy(m)}` });
  const extra = `<p class="small">${S.st.engine.installed ? '' : `${esc(t('cHfEngine'))}<br>`}${esc(t('cHfWarn', { a: m.author, l: hfLicense(m) }))}</p>`;
  if (!(await confirmDlg(t('cHfTitle'), text, { extra, yes: t('installModel'), no: t('cancel') }))) return;
  $('#modelsModal').hidden = true;
  if (S.streaming) S.streaming.abort();
  startInstall(m.name);
}

// Спрашиваем подтверждение везде, где меняется выбор модели.
async function pickModel(id, inChat) {
  const m = modelById(id), rec = recommended();
  if (inChat) {
    if (!(await confirmDlg(t('cInstallTitle'), t('cInstallText', { sel: m.title, size: fmtGB(m.size) })))) return;
    $('#modelsModal').hidden = true; return startInstall(id);
  }
  if (id !== rec.id) {
    const why = m.mode === 'no' ? t('whyNo') : !m.disk_ok ? t('whyDisk') : m.mode === 'gpu' ? t('whyFine', { size: fmtGB(m.size) }) : t('whySlow');
    if (!(await confirmDlg(t('cOtherTitle'), t('cOtherText', { rec: rec.title, sel: m.title, why })))) return;
  }
  S.sel = id; $('#modelsModal').hidden = true; renderWelcome();
}
async function useModel(id) {
  if (!(await confirmDlg(t('cSwitchTitle'), t('cSwitchText', { sel: titleOf(id) })))) return;
  S.model = id; store.set('model', id); $('#modelsModal').hidden = true; render();
}
async function removeModel(id) {
  if (!(await confirmDlg(t('cRemoveTitle'), t('cRemoveText', { sel: titleOf(id) }) + (S.st.address.custom ? ' ' + t('addrRemove', { host: addrHost() }) : '')))) return;
  const r = await (await api('/api/delete', { model: id })).json();
  S.modelsErr = r.ok ? '' : 'delete';
  S.st = await getJSON('/api/state');
  renderModels();
}

/* ---------- о модели и обновления ---------- */
function openAbout() { $('#aboutModal').hidden = false; S.info = S.ctx = null; renderAbout(); loadAbout(); }
async function loadAbout() {
  const id = S.model;
  try { const r = await api('/api/model?name=' + encodeURIComponent(id)); S.info = r.ok ? await r.json() : {}; } catch { S.info = {}; }
  if (S.model === id && !$('#aboutModal').hidden) renderAbout();
  if (S.model === id && S.info.id === id) { S.stat = S.info; if (S.view === 'chat') renderSideStats(); }
  if (!S.upd) checkUpdates(false);
}
async function checkUpdates(force) {
  if (S.updBusy) return;
  S.updBusy = true; render();
  try { S.upd = await getJSON('/api/updates' + (force ? '?force' : '')); } catch { S.upd = null; }
  S.updBusy = false; render();
}
function renderChip() {
  $('#modelChipName').textContent = titleOf(S.model);
  $('#modelChipCaps').innerHTML = capsOf(S.model).filter((k) => k !== 'text').map((k) => `<span title="${esc(t('cap_' + k))}">${icon(k, 13)}</span>`).join('');
  $('#modelChipUpd').hidden = !(S.upd && (S.upd.engine?.available || S.upd.models?.[S.model]?.available));
  $('#modelChip').title = t('about');
}
function renderAbout() {
  const body = $('#aboutBody'), i = S.info, typing = document.activeElement?.id === 'ctxIn';
  if (!i) { body.innerHTML = `<p class="muted">${t('loading')}</p>`; return; }
  const title = titleOf(S.model);
  const caps = i.caps || capsOf(S.model);
  const w = i.where;
  const where = w ? `${t('where_' + w.mode)}${w.mode !== 'cpu' ? ` · ${t('whereVram', { pct: w.vram_pct })}` : ''}` : t('whereIdle');
  const ctx = i.ctx_max ? t('ctxVal', { max: fmtNum(i.ctx_max) }) + (w && w.ctx ? ` <small class="muted">(${t('ctxNow', { now: fmtNum(w.ctx) })})</small>` : '') : '—';
  const u = S.upd, e = u?.engine, mu = u?.models?.[S.model];
  const unknown = S.updBusy ? t('checking') : t('updUnknown');
  const eLine = e?.foreign ? t('updForeign') : !e || e.error ? unknown : e.available ? t('updAvail', { v: e.latest }) : t('upToDate');
  const mLine = !mu || mu.error ? unknown : !mu.checked ? t('updNotChecked') : mu.available ? t('modelUpd') : t('modelFresh');
  body.innerHTML = `
    <div class="about-head"><div class="info"><div class="name">${esc(title)}</div>
      <div class="muted small">${esc([S.model, i.params, i.quant].filter(Boolean).join(' · '))}</div></div>
      <button class="btn sm" id="aboutModels">${t('changeModel')}</button></div>
    <div class="sect">${t('caps')}</div>
    <div class="cap-grid">${CAPS.map((k) => { const yes = caps.includes(k); return `<div class="capitem ${yes ? 'yes' : 'no'}">
      <span class="ic">${icon(k, 16)}</span><div><b>${t('cap_' + k)}</b> <em>${t(yes ? 'capYes' : 'capNo')}</em><small>${t('capd_' + k)}</small></div></div>`; }).join('')}</div>
    <div class="sect">${t('modelSect')}</div>
    <div class="kv">
      <span>${t('diskSize')}</span><b>${i.size ? fmtGB(i.size) + ' ' + t('gb') : '—'}</b>
      <span>${t('ctxLen')}</span><b>${ctx}</b>
      <span>${t('where')}</span><b>${where}</b>
      <span>${t('ollamaVer')}</span><b>${esc(i.version || '—')}</b>
    </div>
    ${ctxHTML(i)}
    <div class="sect">${t('updates')}</div>
    <div class="mrow"><div class="info"><div class="t">Ollama ${esc(e?.current || i.version || '')}</div><div class="d ${e?.available ? 'warnt' : ''}">${eLine}</div></div>
      ${e?.available ? `<button class="btn sm primary" id="updEngine">${t('update')}</button>` : ''}</div>
    <div class="mrow"><div class="info"><div class="t">${esc(title)}</div><div class="d ${mu?.available ? 'warnt' : ''}">${mLine}</div></div>
      ${mu?.available ? `<button class="btn sm primary" id="updModel">${t('update')}</button>` : ''}</div>
    <div class="row"><button class="btn sm" id="updCheck" ${S.updBusy ? 'disabled' : ''}>${S.updBusy ? t('checking') : t('checkNow')}</button></div>`;
  bindCtx(typing);
  $('#aboutModels').onclick = () => { $('#aboutModal').hidden = true; openModels(); };
  $('#updCheck').onclick = () => checkUpdates(true);
  if ($('#updEngine')) $('#updEngine').onclick = updateEngine;
  if ($('#updModel')) $('#updModel').onclick = () => updateModel(S.model);
}
/* ---------- контекст модели ---------- */
// S.ctx — выбранное на экране: {model, mode, text, fit, err, saved}; сохранённое — в S.info.ctx_cfg.
function ctxState(i) {
  const c = i.ctx_cfg;
  if (S.ctx?.model !== S.model) { S.ctx = { model: S.model, mode: c.mode, text: String(c.value || ''), fit: null, err: '', saved: false }; loadFit(); }
  return S.ctx;
}
const ctxNumber = (s) => { const m = /^(\d+)([kк]?)$/i.exec(s.replace(/[\s\u00a0.,_]/g, '')); return m ? m[1] * (m[2] ? 1024 : 1) : 0; };
function ctxHTML(i) {
  const c = i.ctx_cfg;
  if (!c) return '';
  const x = ctxState(i), f = x.fit;
  const note = x.mode === 'auto' ? t('ctxAutoNote') : x.mode === 'file' ? (c.file ? t('ctxFileNote', { n: fmtNum(c.file) }) : t('ctxFileNone'))
    : t('ctxOwnNote', { min: fmtNum(c.min), max: fmtNum(c.max) });
  const warn = f && f.mode !== 'gpu' ? t({ mixed: 'ctxMixed', cpu: 'ctxCpu', no: 'ctxNoFit' }[f.mode], { ctx: fmtNum(f.ctx), need: fmtGB(f.need), vram: fmtGB(f.vram) })
    : farAway() && x.mode !== 'auto' ? t('ctxFar') : '';
  return `<div class="ctxset"><span class="muted small">${t('ctxLen')}</span><div class="seg" role="group" aria-label="${esc(t('ctxLen'))}">${['auto', 'file', 'own'].map((k) =>
    `<button type="button" data-ctx="${k}" class="${x.mode === k ? 'on' : ''}" aria-pressed="${x.mode === k}">${t('ctxM_' + k)}</button>`).join('')}</div>
    ${x.mode === 'own' ? `<input class="pinput" id="ctxIn" value="${esc(x.text)}" list="ctxList" inputmode="numeric" aria-label="${esc(t('ctxLen'))}" spellcheck="false" autocomplete="off">
      <datalist id="ctxList">${[4096, 8192, 16384, 32768, 65536, 131072].filter((n) => n <= c.max).map((n) => `<option value="${n}">`).join('')}</datalist>
      <button type="button" class="btn sm primary" id="ctxSave">${t('ctxApply')}</button>` : ''}
    <p class="muted small">${note}</p>${x.err ? `<p class="err small">${esc(errText(x.err))}</p>` : ''}
    <p class="warnt small" id="ctxWarn" ${warn ? '' : 'hidden'}>${warn}</p>${x.saved ? `<p class="small">${t('ctxSaved')}</p>` : ''}</div>`;
}
function bindCtx(typing) {
  const inp = $('#ctxIn'), x = S.ctx;
  $('#aboutBody').querySelectorAll('[data-ctx]').forEach((b) => { b.onclick = () => {
    const k = b.dataset.ctx;
    Object.assign(x, { mode: k, err: '', saved: false, fit: null });
    if (k !== 'own') return saveCtx(k);
    if (!ctxNumber(x.text)) x.text = String(S.info.where?.ctx || S.info.ctx_cfg.file || 8192);
    renderAbout(); $('#ctxIn').focus(); $('#ctxIn').select(); loadFit();
  }; });
  if (!inp) return;
  if (typing) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
  let timer;
  inp.oninput = () => { x.text = inp.value; x.saved = false; clearTimeout(timer); timer = setTimeout(loadFit, 300); };
  inp.onkeydown = (e) => { if (e.key === 'Enter') saveCtx(ctxNumber(x.text)); };
  $('#ctxSave').onclick = () => saveCtx(ctxNumber(x.text));
}
async function loadFit() {
  const x = S.ctx, value = x.mode === 'own' ? ctxNumber(x.text) : x.mode, asked = `${x.mode}:${value}`;
  x.asked = asked;
  if (value === 'auto' || !value) x.fit = null;
  else {
    const r = await getJSON(`/api/ctx?name=${encodeURIComponent(x.model)}&value=${value}`).catch(() => ({}));
    if (x.asked !== asked) return;   // уже набрали другое
    x.fit = r.fit;
  }
  if (S.ctx === x && S.info?.ctx_cfg && !$('#aboutModal').hidden) renderAbout();
}
async function saveCtx(value) {
  const x = S.ctx, r = await (await api('/api/ctx', { model: x.model, value })).json().catch(() => ({ error: 'ctx_bad' }));
  if (S.ctx !== x) return;
  x.err = r.ok ? '' : r.error; x.saved = !!r.ok;
  if (r.ok) { S.info.ctx_cfg = r.ctx_cfg; if (x.mode === 'own') x.text = String(r.ctx_cfg.value); }
  renderAbout(); loadFit();
}
// Обновления — тоже изменение модели/движка, поэтому только после подтверждения.
async function updateEngine() {
  const e = S.upd.engine;
  if (!(await confirmDlg(t('cUpdEngineTitle'), t('cUpdEngineText', { latest: e.latest, cur: e.current })))) return;
  startUpdate(null);
}
async function updateModel(id) {
  if (!(await confirmDlg(t('cUpdModelTitle'), t('cUpdModelText', { sel: titleOf(id) })))) return;
  startUpdate(id);
}
async function startUpdate(model) {
  if (!(await stopDocsJob())) return;
  if (S.streaming) S.streaming.abort();
  $('#aboutModal').hidden = true;
  const r = await (await api('/api/update', model ? { model } : {})).json();
  if (r.error) return;
  S.upd = null; watchJob();
}

/* ---------- ваш компьютер ---------- */
function openPc() { S.pathEdit = null; S.pathErr = ''; Object.assign(S.addr, { edit: false, ok: '', err: '' }); $('#pcModal').hidden = false; renderPc(); }
function renderPc() {
  $('#pcStats').innerHTML = hwStatsHTML(S.st.hw);
  $('#pcAddr').innerHTML = addrHTML(); bindAddr();
  $('#pcPaths').innerHTML = pathsHTML();
  bindPaths($('#pcPaths'));
  $('#pcVersion').textContent = `Local AI ${S.st.version}`;
  const b = $('#pcRecheck');
  b.disabled = S.pcBusy; b.textContent = S.pcBusy ? t('checking') : t('recheck');
}
async function recheckPc() {
  if (S.pcBusy) return;
  S.pcBusy = true; renderPc();
  try { S.st = await getJSON('/api/state?refresh'); } catch { /* оставляем прежние данные */ }
  S.pcBusy = false; render();
}

/* ---------- полное удаление ---------- */
// Два подтверждения: что удалять (галочки) и «точно?». Удаление моделей и движка — тоже изменение модели, поэтому только через confirmDlg.
async function uninstallAll() {
  const u = await getJSON('/api/uninstall');
  const item = (k, title, info, on = true) => `<label class="${on ? '' : 'off'}"><input type="checkbox" data-u="${k}" ${on ? 'checked' : 'disabled'}>
    <span><b>${title}</b><small>${info}</small></span></label>`;
  const extra = `<div class="uchecks">
    ${u.foreign ? `<p class="small">${t('uForeign')}</p>` : item('models', t('uModels'), u.models.count ? t('uModelsInfo', { n: u.models.count, size: fmtGB(u.models.gb), path: esc(u.models.path) }) : t('uModelsNone', { path: esc(u.models.path) }))}
    ${u.foreign ? '' : item('engine', t('uEngine'), u.engine.installed ? t('uEngineInfo', { path: esc(u.engine.path) }) : t('uEngineNone'), u.engine.installed)}
    ${item('app', t('uApp'), t('uAppInfo', { path: esc(u.app.data) }) + (u.app.exe ? ' ' + t('uAppExe', { path: esc(u.app.exe) }) : ''))}</div>`;
  const picked = (ex) => [...ex.querySelectorAll('[data-u]:checked')].map((x) => x.dataset.u);
  if (!(await confirmDlg(t('uTitle'), t('uText'), { extra, yes: t('uNext'), no: t('cancel'), danger: true, valid: (ex) => picked(ex).length > 0 }))) return;
  const parts = picked($('#cExtra'));
  const text = t('uSureText', { list: parts.map((p) => t('uL_' + p)).join(', ') }) + (parts.includes('app') ? ' ' + t('uSureApp') : '');
  if (!(await confirmDlg(t('uSureTitle'), text, { yes: t('uYes'), no: t('cancel'), danger: true }))) return;
  if (S.streaming) S.streaming.abort();
  const r = await (await api('/api/uninstall', { parts })).json();
  if (!r.started) return;
  $('#pcModal').hidden = true;
  watchJob();
}
// После удаления программы окно закрывает сервер (/api/quit); в демо и браузере просто остаётся экран «Удалено».
function uninstallDone(j) {
  const app = j.target.includes('app');
  $('#instTitle').textContent = t('uninstalled');
  $('#instNote').textContent = app ? t(S.st.demo ? 'uDoneAppDemo' : 'uDoneApp') : t('uDone');
  if (app) { setTimeout(() => api('/api/quit', {}).catch(() => {}), 2500); return; }
  $('#instActions').innerHTML = `<button class="btn primary" id="backBtn">${t('back')}</button>`;
  $('#backBtn').onclick = async () => {
    S.st = await getJSON('/api/state'); S.statFor = null;
    if (installedIds().length) { ensureModel(); show('chat'); } else show('welcome');
    render();
  };
}

/* ---------- статистика модели в боковой панели ---------- */
async function loadStats() {
  const id = S.model;
  S.statFor = id;
  try { const r = await api('/api/model?name=' + encodeURIComponent(id)); S.stat = r.ok ? await r.json() : { id }; } catch { S.stat = { id }; }
  if (S.model === id && S.view === 'chat') renderSideStats();
}
function renderSideStats() {
  const i = S.stat?.id === S.model ? S.stat : null, w = i?.where;
  const where = !i ? '…' : w ? t('wshort_' + w.mode) : t('notLoaded');
  // Загруженная модель — фактический контекст из /api/ps, иначе максимальный.
  const ctx = w?.ctx ? fmtNum(w.ctx) : i?.ctx_max ? fmtNum(i.ctx_max) : '—';
  const sp = S.speed[S.model];
  $('#sideStats').title = t('about');
  $('#sideStats').innerHTML = `<div class="ttl" title="${esc(S.model)}">${esc(titleOf(S.model))}</div>
    <span>${t('diskSize')}</span><b>${i?.size ? fmtGB(i.size) + ' ' + t('gb') : '—'}</b>
    <span>${t('where')}</span><b>${where}</b>${w && w.mode !== 'cpu' ? `<small>${t('vramPct', { pct: w.vram_pct })}</small>` : ''}
    <span>${t('ctxLen')}</span><b title="${i?.ctx_max ? esc(t('ctxVal', { max: fmtNum(i.ctx_max) })) : ''}">${ctx}</b>
    <span>${t('speed')}</span><b>${sp ? t('tps', { n: fmtNum(sp.toFixed(1)) }) : `<i class="muted">${t('noSpeed')}</i>`}</b>
    <span>Ollama</span><b>${esc(i?.version || '—')}</b>${S.st.address.custom ? `<span>${t('addrShort')}</span><b class="${farAway() ? 'warnt' : ''}" title="${esc(S.st.address.url)}">${esc(addrHost())}</b>` : ''}`;
}

/* ---------- вопросы по документам ---------- */
const docsReady = () => S.docs?.files > 0;
const docsActive = () => S.docsOn && docsReady() && !S.helper;   // помощник работает с присланным текстом, а не с папкой
const docsBusy = () => S.docJob?.state === 'running';
async function loadDocs(check) {
  try {
    const d = await getJSON('/api/docs' + (check ? '?check' : ''));
    if (d.error) S.docsErr = d.error; else S.docs = d;
  } catch { /* программа закрывается */ }
  if (S.view === 'chat') { renderTools(capsOf(S.model)); renderMode(); }
  renderDocs();
}
function openDocs() { S.docsErr = ''; S.docsEdit = false; $('#docsModal').hidden = false; renderDocs(); loadDocs(true); }
function renderDocs() {
  const j = docsBusy() ? S.docJob : null;
  $('#docsBtnPct').textContent = j ? `${Math.round(j.percent)}%` : '';
  if ($('#docsModal').hidden) return;
  const d = S.docs, body = $('#docsBody');
  if (!d) { body.innerHTML = S.docsErr ? errHTML(S.docsErr) : `<p class="muted">${t('loading')}</p>`; return; }
  const intro = `<p>${t('docsIntro')}</p><p class="small ${farAway() ? 'warnt' : ''}">${t(farAway() ? 'docsPrivateFar' : 'docsPrivate', { host: esc(S.st.address.host) })}</p>`;
  const err = S.docsErr ? errHTML(S.docsErr) : '';
  if (j) {
    const dl = j.step === 'model', counted = dl ? j.phase === 'download' && j.total : j.phase === 'index' && j.total;
    const line = dl ? `${t('ph_' + (j.phase || 'start'), { n: j.attempt })}${counted ? ` — ${fmtB(j.done)} / ${fmtB(j.total)}${fmtSpeed(j.speed)}` : ''}`
      : j.phase === 'scan' || !j.info.n ? t('docsScan') : t('docsFile', { i: fmtNum(j.info.i), n: fmtNum(j.info.n), name: j.info.file });
    body.innerHTML = `${intro}<div class="docs-folder">${icon('folder', 18)}<code>${esc(j.target)}</code></div>
      <div class="step"><div class="step-head"><span>${t(dl ? 'docsModelStep' : 'docsIndexStep')}</span><small>${counted ? Math.round(j.percent) + '%' : ''}</small></div>
      <div class="bar ${counted ? '' : 'busy'}"><i style="width:${counted ? j.percent : 100}%"></i></div><small class="muted">${esc(line)}</small></div>
      <div class="row"><button class="btn" id="docsCancel">${t('cancel')}</button></div><p class="small">${t('docsBg')}</p>`;
    $('#docsCancel').onclick = () => api('/api/cancel', {});
    return;
  }
  // Путь вводят только в браузере (демо, запасной режим); в окне программы — системный выбор папки.
  const edit = S.docsEdit ? `<div class="prow"><input class="pinput" id="docsPath" value="${esc(d.folder)}" placeholder="D:\\…" spellcheck="false">
    <button class="btn sm primary" id="docsOk">OK</button><button class="btn sm" id="docsNo">${t('cancel')}</button></div>` : '';
  if (!d.folder) {
    body.innerHTML = `${intro}${err}${edit || `<div class="row"><button class="btn primary" id="docsPick">${t('docsPick')}</button></div>`}`;
  } else {
    const when = d.updated ? new Date(d.updated * 1000).toLocaleString(S.lang === 'ru' ? 'ru-RU' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' }) : '';
    const state = d.missing ? `<p class="err small">${t('err_docs_folder')}</p>` : !d.embed.installed ? `<p class="warnt small">${t('err_docs_no_model')}</p>`
      : !d.updated ? `<p class="warnt small">${t('docsPartial')}</p>` : d.changes ? `<p class="warnt small">${t('docsChanges', { n: fmtNum(d.changes) })}</p>` : '';
    const skips = d.skipped.length ? `<details class="skips"><summary>${t('docsSkipped', { n: fmtNum(d.skipped.length) })}</summary><ul>${d.skipped.map((s) => `<li>${esc(s.name)}<small>${t('skip_' + s.reason)}</small></li>`).join('')}</ul></details>` : '';
    body.innerHTML = `${intro}<div class="docs-folder">${icon('folder', 18)}<code>${esc(d.folder)}</code></div>
      <div class="kv"><span>${t('docsFiles')}</span><b>${fmtNum(d.files)}</b><span>${t('docsChunks')}</span><b>${fmtNum(d.chunks)}</b>${when ? `<span>${t('docsWhen')}</span><b>${when}</b>` : ''}</div>
      ${!d.files && d.updated ? `<p class="warnt small">${t('docsNone')}</p>` : ''}${state}${err}${skips}${edit}
      <div class="row"><button class="btn ${d.changes || !d.updated || !d.embed.installed ? 'primary' : ''} sm" id="docsRefresh" ${d.missing ? 'disabled' : ''}>${t('docsRefresh')}</button>
        <button class="btn sm" id="docsPick">${t('docsOther')}</button><span style="flex:1"></span><button class="btn sm danger" id="docsDelete">${t('docsDelete')}</button></div>`;
    $('#docsRefresh').onclick = () => indexDocs(d.folder);
    $('#docsDelete').onclick = deleteDocs;
  }
  if ($('#docsPick')) $('#docsPick').onclick = pickDocs;
  if (!S.docsEdit) return;
  const inp = $('#docsPath'), no = () => { S.docsEdit = false; S.docsErr = ''; renderDocs(); };
  inp.focus();
  $('#docsOk').onclick = () => indexDocs(inp.value); $('#docsNo').onclick = no;
  inp.onkeydown = (e) => { if (e.key === 'Enter') indexDocs(inp.value); if (e.key === 'Escape') no(); };
}
async function pickDocs() {
  S.docsErr = '';
  if (!window.pywebview?.api?.pick_folder) { S.docsEdit = true; return renderDocs(); }
  const p = await window.pywebview.api.pick_folder(S.docs?.folder || '');
  if (p) indexDocs(p);
}
async function indexDocs(path) {
  S.docsErr = '';
  const chk = await (await api('/api/docs/index', { path, check: true })).json();
  if (chk.error) { S.docsErr = chk.error; return renderDocs(); }
  const d = S.docs;
  if (d.folder && d.folder !== chk.path && d.files
    && !(await confirmDlg(t('docsOtherTitle'), t('docsOtherText', { old: d.folder, path: chk.path })))) return;
  if (!d.embed.installed && !(await confirmDlg(t('docsModelTitle'), t('docsModelText', { sel: d.embed.title, size: fmtGB(d.embed.size) }), { yes: t('docsModelYes'), no: t('cancel') }))) return;
  const r = await (await api('/api/docs/index', { path: chk.path })).json();
  if (!r.started) { S.docsErr = r.error || 'busy'; return renderDocs(); }
  S.docsEdit = false; watchDocs();
}
function watchDocs() {
  clearInterval(S.docPoll);
  const tick = async () => {
    const j = await getJSON('/api/job').catch(() => null);
    if (!j || j.kind !== 'docs') { S.docJob = null; clearInterval(S.docPoll); return loadDocs(); }
    S.docJob = j;
    if (j.state === 'running') return renderDocs();
    clearInterval(S.docPoll);
    if (S.docPoll === null) return;
    S.docPoll = null;
    S.docsErr = j.state === 'error' ? j.error : j.state === 'cancelled' ? 'docs_cancelled' : '';
    if (j.state === 'done') { S.docsOn = true; store.set('docsOn', true); }
    await loadDocs(true);
  };
  S.docPoll = setInterval(tick, 500); tick();
}
// Установка, обновление и перенос не идут одновременно с индексацией: предлагаем её остановить (сделанное сохранится).
async function stopDocsJob() {
  if (!docsBusy()) return true;
  if (!(await confirmDlg(t('docsStopTitle'), t('docsStopText'), { yes: t('docsStopYes'), no: t('cancel') }))) return false;
  await api('/api/cancel', {});
  for (let i = 0; i < 100 && docsBusy(); i++) await new Promise((r) => { setTimeout(r, 200); });
  return true;
}
async function deleteDocs() {
  const d = S.docs;
  const extra = d.embed.installed ? `<div class="uchecks"><label><input type="checkbox" id="docsDelModel"><span><b>${t('docsDelModel')}</b><small>${t('docsDelModelInfo', { sel: esc(d.embed.title), size: fmtGB(d.embed.size) })}</small></span></label></div>` : '';
  if (!(await confirmDlg(t('docsDelTitle'), t('docsDelText'), { extra, yes: t('remove'), no: t('cancel'), danger: true }))) return;
  const r = await (await api('/api/docs/delete', { model: !!$('#docsDelModel')?.checked })).json();
  S.docsErr = r.error || '';
  if (!r.error) { S.docsOn = false; store.set('docsOn', false); }
  loadDocs();
}
async function openSource(path) {
  const r = await (await api('/api/docs/open', { path })).json().catch(() => ({ error: 'docs_gone' }));
  renderAttach(!r.error ? '' : r.error === 'demo' ? t('docsDemoOpen') : errText(r.error));
}
// Источники под ответом: если модель поставила номера — только они, иначе всё, что она получила.
function sourcesHTML(m) {
  if (!m.sources) return '';
  if (!m.sources.length) return `<div class="sources">${t('docsNothing')}</div>`;
  const used = new Set();
  for (const x of (m.content || '').matchAll(/[[【]([\d\s,;]+)[\]】]/g)) x[1].split(/[\s,;]+/).forEach((n) => used.add(+n));
  const cited = m.sources.filter((s) => used.has(s.n));
  return `<div class="sources">${t(cited.length ? 'docsSources' : 'docsLooked')} ${(cited.length ? cited : m.sources).map((s) => `<button type="button" class="source" data-src="${esc(s.path)}" title="${esc(t('docsOpen', { path: s.path }))}"><i>${s.n}</i><span>${esc(s.name)}</span>${s.page ? `<small>${t('docsPage', { n: s.page })}</small>` : ''}</button>`).join('')}</div>`;
}

/* ---------- помощники ---------- */
const HELPERS = [['translate', 'translate'], ['fix', 'fix'], ['summary', 'summary'], ['letter', 'letter'], ['code', 'code']];
// Строка кнопок у поля ввода — в начатом чате; в пустом вместо неё карточки посередине.
function renderMode() {
  const h = S.helper, c = curChat(), row = $('#helpRow'), bar = $('#modeBar');
  $('#input').placeholder = t(h ? 'hp_' + h : docsActive() ? 'docsPlaceholder' : 'placeholder');
  row.hidden = !c?.messages.length;
  row.innerHTML = HELPERS.map(([k, ic]) => `<button type="button" class="${h === k ? 'on' : ''}" data-helper="${k}" aria-pressed="${h === k}" title="${esc(t('hd_' + k))}">${icon(ic, 14)}${t('h_' + k)}</button>`).join('');
  bar.hidden = !h;
  bar.innerHTML = h ? `<b>${icon(h, 14)}${t('h_' + h)}</b><button type="button" data-helper="${h}" title="${t('removeImg')}" aria-label="${t('removeImg')}">✕</button>` : '';
}
function toggleHelper(k) {
  S.helper = S.helper === k ? null : k;
  renderMode(); renderTools(capsOf(S.model));
  if (!curChat()?.messages.length) renderMessages();
  $('#input').focus();
}

/* ---------- картинки ---------- */
// Уменьшаем до 1024 px по длинной стороне: моделям больше не нужно, а история хранится в localStorage.
function shrink(file, max = 1024) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file), img = new Image();
    img.onload = () => {
      const k = Math.min(1, max / Math.max(img.width, img.height));
      const c = document.createElement('canvas');
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
      g.drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(url);
      resolve(c.toDataURL('image/jpeg', 0.85).split(',')[1]);
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('image')); };
    img.src = url;
  });
}
async function addImages(files) {
  let bad = false;
  for (const f of files) {
    if (!f.type.startsWith('image/')) { bad = true; continue; }
    try { S.pending.push(await shrink(f)); } catch { bad = true; }
  }
  renderAttach(bad ? t('imgErr') : '');
}

/* ---------- текстовые файлы ---------- */
const TEXT_EXTS = ['txt', 'md', 'markdown', 'csv', 'tsv', 'json', 'jsonl', 'xml', 'yaml', 'yml', 'toml', 'ini', 'cfg', 'conf', 'log',
  'html', 'htm', 'css', 'scss', 'js', 'mjs', 'cjs', 'ts', 'tsx', 'jsx', 'vue', 'py', 'ipynb', 'java', 'kt', 'c', 'h', 'cpp', 'hpp', 'cc',
  'cs', 'go', 'rs', 'rb', 'php', 'swift', 'sql', 'sh', 'bat', 'cmd', 'ps1', 'lua', 'r', 'pl', 'tex', 'srt', 'env', 'gitignore'];
const FILE_MAX_KB = 200, FILES_MAX = 5;   // ~50 тыс. токенов на файл — больше всё равно не влезет в контекст
const isText = (f) => TEXT_EXTS.includes(f.name.split('.').pop().toLowerCase()) || f.type.startsWith('text/');
const fmtKB = (b) => `${fmtNum(Math.max(1, Math.round(b / 1024)))} ${S.lang === 'ru' ? 'КБ' : 'KB'}`;
async function addFiles(files) {
  let err = '';
  for (const f of files) {
    if (S.pendingFiles.length >= FILES_MAX) { err = t('fileMany', { n: FILES_MAX }); break; }
    if (!isText(f)) { err = t('fileType', { name: f.name }); continue; }
    if (f.size > FILE_MAX_KB * 1024) { err = t('fileBig', { name: f.name, max: FILE_MAX_KB }); continue; }
    const text = await f.text().catch(() => null);
    if (text === null || text.includes('\u0000')) { err = t('fileType', { name: f.name }); continue; }
    S.pendingFiles.push({ name: f.name, size: f.size, text });
  }
  renderAttach(err);
}
// Содержимое файлов уходит модели перед текстом сообщения; в пузыре — только чипы с именами.
const withFiles = (m) => {
  const text = plainText(m), ask = m.helper && I18N[m.helperLang]?.['hi_' + m.helper];
  return ask ? `${ask}\n\n${text}` : text;   // задание помощника — перед текстом пользователя
};
const plainText = (m) => {
  const fs = (m.files || []).filter((f) => f.text != null);
  return fs.length ? fs.map((f) => `<file name="${f.name}">\n${f.text}\n</file>`).join('\n\n') + (m.content ? `\n\n${m.content}` : '') : m.content;
};
const fileChip = (f, i) => `<span class="fchip" title="${esc(f.name)}">${icon('file', 14)}<span class="fn">${esc(f.name)}</span><small>${fmtKB(f.size)}</small>${i === undefined ? '' : `<button type="button" data-file="${i}" title="${t('removeImg')}">✕</button>`}</span>`;

function renderAttach(err) {
  const box = $('#attachList');
  box.hidden = !S.pending.length && !S.pendingFiles.length && !err;
  box.innerHTML = S.pending.map((b, i) => `<div class="th"><img src="data:image/jpeg;base64,${b}" alt=""><button type="button" data-img="${i}" title="${t('removeImg')}">✕</button></div>`).join('')
    + S.pendingFiles.map(fileChip).join('')
    + (err ? `<span class="err small">${esc(err)}</span>` : '');
  box.querySelectorAll('[data-img]').forEach((b) => { b.onclick = () => { S.pending.splice(+b.dataset.img, 1); renderAttach(); }; });
  box.querySelectorAll('[data-file]').forEach((b) => { b.onclick = () => { S.pendingFiles.splice(+b.dataset.file, 1); renderAttach(); }; });
}

/* ---------- значки возможностей в поле ввода ---------- */
const canSee = () => capsOf(S.model).includes('vision');
function renderTools(caps) {
  const tools = [['files', caps.includes('text'), 'file'], ['image', caps.includes('vision'), 'image_gen'],
    ['video', false, 'video_gen'], ['think', caps.includes('think'), 'think'], ['docs', true, 'folder']];
  $('#compTools').innerHTML = tools.map(([k, ok, ic]) => {
    const on = k === 'docs' ? docsActive() : k === 'think' && ok && S.think;
    const tip = k === 'docs' ? t(!docsReady() ? 'tool_docsSetup' : on ? 'tool_docsOn' : 'tool_docsOff') : !ok ? t('toolNo_' + k) : k === 'think' ? t(on ? 'tool_thinkOn' : 'tool_thinkOff') : t('tool_' + k, { max: FILE_MAX_KB });
    return `<button type="button" class="tool ${ok ? '' : 'off'} ${on ? 'on' : ''}" data-tool="${k}" aria-disabled="${!ok}"
      ${(k === 'think' && ok) || k === 'docs' ? `aria-pressed="${on}"` : ''} title="${esc(tip)}">${icon(ic, 16)}<span>${t('toolL_' + k)}</span></button>`;
  }).join('');
}

/* ---------- чат ---------- */
const curChat = () => S.chats.find((c) => c.id === S.chat);
// Чаты хранит программа (по файлу на чат, см. app/chats.py); запись и удаление — строго по очереди.
let saveQueue = Promise.resolve(), saveFailed = false;
const filled = (m) => m.role === 'user' || m.content || m.thinking || m.error;
function queueChat(path, body) {
  const data = JSON.stringify(body);   // снимок сейчас: пока очередь дойдёт, чат изменится
  saveQueue = saveQueue.then(async () => {
    const r = await (await api(path, JSON.parse(data))).json();
    if (!r.ok) throw new Error(r.error);
    saveFailed = false;
  }).catch(() => { if (!saveFailed) renderAttach(t(path.endsWith('groups') ? 'grpSaveErr' : 'saveErr')); saveFailed = true; });
  return saveQueue;
}
function saveChat(c) {
  store.set('chat', S.chat);
  if (!c || !c.messages.some(filled)) return saveQueue;   // пустой чат не храним
  return queueChat('/api/chats/save', { ...c, messages: c.messages.filter(filled).map((m) => { const { status, ...rest } = m; return rest; }) });
}
async function loadChats() {
  S.chats = await getJSON('/api/chats');
  const g = await getJSON('/api/chats/groups'); S.groups = g.groups; S.of = g.of;
  // Версия 1.0 держала чаты в localStorage — переносим. Убираем оттуда, только когда программа записала все.
  const old = store.get('chats', null);
  if (!Array.isArray(old)) return;
  const have = new Set(S.chats.map((c) => c.id));
  let ok = true;
  for (const c of old) {
    if (!c?.messages?.length || have.has(c.id)) continue;
    const moved = { ...c, created: parseInt(c.id, 36) || 0 };
    try {
      if (!(await (await api('/api/chats/save', moved)).json()).ok) throw new Error();
    } catch { ok = false; }
    S.chats.push(moved);
  }
  S.chats.sort((x, y) => (y.created || 0) - (x.created || 0));
  if (ok) localStorage.removeItem('chats');
}
// gid — группа, в которой открыть чат; пустой текущий чат не плодим, а переносим.
function newChat(gid = null) {
  const c = curChat();
  if (c && !c.messages.length) return setGroup(c.id, gid);
  const now = Date.now(), n = { id: now.toString(36), created: now, title: t('newChat'), messages: [] };
  S.chats = S.chats.filter((x) => x.messages.length || void delete S.of[x.id]);
  if (gid) S.of[n.id] = gid;
  S.chats.unshift(n); S.chat = n.id; store.set('chat', S.chat);
}
function ensureModel() {
  if (noLink()) return;   // связь вернётся — и выбранная модель тоже
  const ids = installedIds();
  if (!ids.includes(S.model)) { S.model = ids[0] || null; store.set('model', S.model); }
}
function renderChat() {
  ensureModel();
  if (!S.model || noLink()) { show('welcome'); return renderWelcome(); }
  if (!curChat()) newChat();
  const caps = capsOf(S.model);
  renderChip();
  if (S.statFor !== S.model) loadStats();
  renderSideStats();
  renderTools(caps); renderMode();
  if (!caps.includes('vision') && S.pending.length) { S.pending = []; renderAttach(); }
  renderChatList();
  renderMessages();
}

/* ---------- список чатов и группы ---------- */
// Группы — отдельно от чатов (S.groups, S.of: чат → группа): сохранение чата во время ответа их не касается.
const NAME_MAX = 60;
const groupById = (id) => S.groups.find((g) => g.id === id);
const saveGroups = () => queueChat('/api/chats/groups', { groups: S.groups, of: S.of });
function setGroup(cid, gid) {
  if ((S.of[cid] || null) === (gid || null)) return;
  if (gid) S.of[cid] = gid; else delete S.of[cid];
  saveGroups();
}
function toggleGroup(g, collapsed = !g.collapsed) {
  if (g.collapsed === collapsed) return;
  g.collapsed = collapsed; saveGroups();
}

let listBusy = false, shownChat = null, rowKey = '';
function renderChatList() {
  const list = $('#chatList'), act = document.activeElement, was = list.contains(act) ? act : null;
  const key = was?.closest('[data-key]')?.dataset.key, part = was?.dataset.part;
  const caret = was?.matches('input') ? [was.selectionStart, was.selectionEnd] : null;
  const by = new Map(S.groups.map((g) => [g.id, []])), free = [];
  S.chats.forEach((c) => (by.get(S.of[c.id]) || free).push(c));
  const edit = (key) => `<div class="chat-item edit" data-key="${key}"><input class="pinput" data-part="name" maxlength="${NAME_MAX}" value="${esc(S.gEdit.text)}" placeholder="${esc(t('grpName'))}" aria-label="${esc(t('grpName'))}" spellcheck="false"></div>`;
  const tool = (part, tip, label) => `<button type="button" class="row-act" data-part="${part}" title="${esc(tip)}" aria-label="${esc(tip)}"${part === 'menu' ? ' aria-haspopup="menu"' : ''}>${label}</button>`;
  const chat = (c) => `<div class="chat-item ${c.id === S.chat ? 'on' : ''}" data-key="c:${c.id}">
    <button type="button" class="row-main" data-part="main" tabindex="-1" title="${esc(c.title)}"${c.id === S.chat ? ' aria-current="true"' : ''}><span>${esc(c.title)}</span></button>${tool('menu', t('chatMenu'), '⋯')}${tool('del', t('deleteChat'), '✕')}</div>`;
  const group = (g) => {
    const own = by.get(g.id), has = g.collapsed && own.some((c) => c.id === S.chat);
    const head = S.gEdit?.id === g.id ? edit('g:' + g.id) : `<div class="chat-item grp-head ${has ? 'has' : ''}" data-key="g:${g.id}">
      <button type="button" class="row-main" data-part="main" tabindex="-1" title="${esc(g.name)}" aria-expanded="${!g.collapsed}"><svg viewBox="0 0 24 24" width="12" height="12" aria-hidden="true"><path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="2.500" stroke-linecap="round" stroke-linejoin="round"/></svg><span>${esc(g.name)}</span><small>${own.length || ''}</small></button>${tool('add', t('grpNewChat'), '＋')}${tool('menu', t('grpMenu'), '⋯')}</div>`;
    return `<div class="grp" data-drop="${g.id}">${head}${g.collapsed ? '' : `<div class="grp-body">${own.map(chat).join('') || `<p class="muted">${t('grpEmpty')}</p>`}</div>`}</div>`;
  };
  listBusy = true;   // удаление поля ввода из страницы вызывает blur — это не «закончили ввод»
  list.innerHTML = (S.gEdit && !S.gEdit.id ? edit('g:') : '') + S.groups.map(group).join('')
    + (S.groups.length ? `<div class="grp free" data-drop=""><div class="free-title">${t('noGroup')}</div>${free.map(chat).join('')}</div>` : free.map(chat).join(''));
  listBusy = false;
  const rows = [...list.querySelectorAll('.row-main')], rowOf = (k) => rows.find((b) => b.parentElement.dataset.key === k);
  // В список попадают одним Tab, дальше — стрелками.
  const tab = rowOf(rowKey) || rowOf('c:' + S.chat) || rows[0];
  if (tab) tab.tabIndex = 0;
  if (was) {
    const row = list.querySelector(`[data-key="${key}"]`), el = row?.querySelector(`[data-part="${part}"]`) || row?.querySelector('.row-main') || tab;
    el?.focus({ preventScroll: true });
    if (caret && el?.matches('input')) el.setSelectionRange(...caret);
  }
  if (shownChat !== S.chat) { shownChat = S.chat; list.querySelector('.chat-item.on')?.scrollIntoView({ block: 'nearest', behavior: 'instant' }); }
}
function focusRow(key, part = 'main') {
  const row = $('#chatList').querySelector(`[data-key="${key}"]`);
  (row?.querySelector(`[data-part="${part}"]`) || $('#chatList').querySelector('.row-main[tabindex="0"]'))?.focus();
}

function openChat(id) {
  if (S.streaming) return;
  S.chat = id; store.set('chat', S.chat); renderChat();
}
function dropChats(ids) {
  S.chats = S.chats.filter((c) => !ids.includes(c.id));
  ids.forEach((id) => { queueChat('/api/chats/delete', { id }); });
  if (ids.filter((id) => S.of[id] && delete S.of[id]).length) saveGroups();
  if (!S.chats.length) newChat(); else if (!curChat()) S.chat = S.chats[0].id;
  store.set('chat', S.chat);
}
function newChatIn(g) {
  if (S.streaming) return;
  g.collapsed = false; newChat(g.id); saveGroups(); renderChat(); $('#input').focus();
}

// Имя группы вводится прямо в списке. id нет — группа новая, chat — чат, который сразу в неё перенести.
function editGroup(id, chat) {
  endEdit(S.gEdit, true);
  S.gEdit = { id, chat, text: id ? groupById(id).name : '' };
  renderChatList();
  const inp = $('#chatList input'); inp.scrollIntoView({ block: 'nearest' }); inp.focus(); inp.select();
}
function endEdit(e, ok) {
  if (!e || S.gEdit !== e) return;
  S.gEdit = null;
  const name = e.text.replace(/\s+/g, ' ').trim(), g = groupById(e.id);
  if (ok && name && name !== g?.name) {
    if (g) g.name = name;
    else {
      e.id = Date.now().toString(36);
      S.groups.unshift({ id: e.id, name, collapsed: false });
      if (e.chat && S.chats.some((c) => c.id === e.chat)) S.of[e.chat] = e.id;
    }
    saveGroups();
  }
  renderChatList();
}
async function deleteGroup(g, withChats) {
  const own = () => S.chats.filter((c) => S.of[c.id] === g.id), n = own().filter((c) => c.messages.length).length;
  if (n && !(await confirmDlg(t(withChats ? 'grpDelAllTitle' : 'grpDelTitle'), t(withChats ? 'grpDelAllText' : 'grpDelText', { name: g.name, n }),
    { yes: t(withChats ? 'grpDelAllYes' : 'grpDelYes'), no: t('cancel'), danger: withChats }))) return focusRow('g:' + g.id);
  if (withChats && S.streaming) return;
  const ids = own().map((c) => c.id);
  S.groups = S.groups.filter((x) => x !== g);
  if (!withChats) ids.forEach((id) => { delete S.of[id]; });
  saveGroups();
  if (withChats) { dropChats(ids); renderChat(); } else renderChatList();   // без чатов можно и во время ответа: сообщения не трогаем
  focusRow('');
}

/* меню чата и группы */
let menuEnd = null;
function closeMenu(back) { const f = menuEnd; menuEnd = null; f?.(back); }
// items: {label, act, icon, danger, off, on} или {head}; at — куда поставить, key — строка списка, которой вернуть фокус.
function openMenu(items, at, key) {
  closeMenu();
  const m = document.createElement('div'), row = $('#chatList').querySelector(`[data-key="${key}"]`);
  m.className = 'cmenu'; m.setAttribute('role', 'menu');
  m.innerHTML = items.map((x, i) => (x.head !== undefined ? `<div class="cm-head">${esc(x.head)}</div>`
    : `<button type="button" role="${x.on === undefined ? 'menuitem' : 'menuitemradio'}" ${x.on === undefined ? '' : `aria-checked="${x.on}"`} class="${x.danger ? 'danger' : ''}" data-i="${i}" tabindex="-1" aria-disabled="${!!x.off}" title="${esc(x.off || x.label)}"><span>${esc(x.label)}</span>${x.on ? '<i>✓</i>' : ''}</button>`)).join('');
  document.body.append(m); row?.classList.add('menu-on');
  const w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = `${Math.max(8, Math.min(at.x, innerWidth - w - 8))}px`;
  m.style.top = `${Math.max(8, at.y + h + 8 > innerHeight && at.top !== undefined && at.top - h > 8 ? at.top - h : Math.min(at.y, innerHeight - h - 8))}px`;
  const btns = [...m.querySelectorAll('button')], away = (e) => { if (!m.contains(e.target)) closeMenu(); }, gone = () => closeMenu();
  const run = (b) => { const x = items[b.dataset.i]; if (x.off) return; closeMenu(true); x.act(); };
  m.onclick = (e) => { const b = e.target.closest('button'); if (b) run(b); };
  m.oncontextmenu = (e) => e.preventDefault();
  m.onkeydown = (e) => {
    const i = btns.indexOf(document.activeElement), go = { ArrowDown: i + 1, ArrowUp: i < 0 ? -1 : i - 1, Home: 0, End: -1 }[e.key];
    if (go !== undefined) btns.at(go % btns.length).focus();
    else if (e.key === 'Escape' || e.key === 'Tab') closeMenu(true);
    else return;
    e.preventDefault(); e.stopPropagation();
  };
  addEventListener('pointerdown', away, true); addEventListener('blur', gone); addEventListener('resize', gone); $('#chatList').addEventListener('scroll', gone);
  menuEnd = (back) => {
    m.remove(); $('#chatList').querySelector('.menu-on')?.classList.remove('menu-on');
    removeEventListener('pointerdown', away, true); removeEventListener('blur', gone); removeEventListener('resize', gone); $('#chatList').removeEventListener('scroll', gone);
    if (back) focusRow(key);
  };
  btns[0].focus();
}
function rowMenu(key, at) {
  const [kind, id] = key.split(':'), wait = S.streaming ? t('grpWait') : '';
  if (kind === 'g') {
    const g = groupById(id), full = S.chats.some((c) => S.of[c.id] === id && c.messages.length);
    return openMenu([{ label: t('grpNewChat'), off: wait, act: () => newChatIn(g) }, { label: t('grpRename'), act: () => editGroup(id) },
      { label: t(full ? 'grpDelKeep' : 'grpDel'), act: () => deleteGroup(g, false) },
      ...(full ? [{ label: t('grpDelAll'), danger: true, off: wait, act: () => deleteGroup(g, true) }] : [])], at, key);
  }
  const cur = groupById(S.of[id])?.id || null, move = (gid) => { setGroup(id, gid); renderChatList(); };
  openMenu([{ head: t('grpMove') }, ...S.groups.map((g) => ({ label: g.name, on: g.id === cur, act: () => move(g.id) })),
    ...(S.groups.length ? [{ label: t('noGroup'), on: !cur, act: () => move(null) }] : []),
    { label: t('grpNewDots'), act: () => editGroup(null, id) }, { head: '' },
    { label: t('deleteChat'), danger: true, off: wait, act: () => { dropChats([id]); renderChat(); } }], at, key);
}

/* события списка — одни на весь список: его содержимое часто перерисовывается */
function bindChatList() {
  const list = $('#chatList');
  let drag = null, pressed = false;
  addEventListener('pointerdown', () => { pressed = true; }, true);
  addEventListener('pointerup', () => { pressed = false; }, true);
  addEventListener('pointercancel', () => { pressed = false; }, true);
  $('#newGroupBtn').onclick = () => editGroup(null);
  list.onclick = (e) => {
    const row = e.target.closest('[data-key]'), part = e.target.closest('[data-part]')?.dataset.part || 'main';
    if (!row || part === 'name' || row.classList.contains('edit') || drag?.on) return;
    const key = row.dataset.key, [kind, id] = key.split(':');
    if (part === 'menu') { const r = e.target.getBoundingClientRect(); return rowMenu(key, { x: r.left, y: r.bottom + 4, top: r.top - 4 }); }
    if (part === 'add') return newChatIn(groupById(id));
    if (part === 'del') { if (!S.streaming) { dropChats([id]); renderChat(); } return; }
    if (kind === 'g') { toggleGroup(groupById(id)); renderChatList(); } else openChat(id);
  };
  list.addEventListener('contextmenu', (e) => {
    const row = e.target.closest('[data-key]');
    if (!row || row.classList.contains('edit')) return;
    e.preventDefault(); rowMenu(row.dataset.key, { x: e.clientX, y: e.clientY });
  });
  list.addEventListener('focusin', (e) => {
    const main = e.target.closest('[data-key]')?.querySelector('.row-main');
    if (!main) return;
    rowKey = main.parentElement.dataset.key;
    list.querySelectorAll('.row-main').forEach((b) => { b.tabIndex = b === main ? 0 : -1; });
  });
  list.addEventListener('input', (e) => { if (S.gEdit) S.gEdit.text = e.target.value; });
  list.addEventListener('focusout', (e) => {
    const ed = S.gEdit;
    if (listBusy || !ed || !e.target.matches('input') || !document.hasFocus()) return;
    // Щелчок мимо поля: список перерисуем после него, иначе кнопка исчезнет из-под мыши.
    if (pressed) addEventListener('pointerup', () => setTimeout(() => endEdit(ed, true)), { once: true }); else endEdit(ed, true);
  });
  list.addEventListener('keydown', (e) => {
    const row = e.target.closest('[data-key]');
    if (!row) return;
    const key = row.dataset.key, [kind, id] = key.split(':');
    if (e.target.matches('input')) {
      if (e.isComposing || (e.key !== 'Enter' && e.key !== 'Escape')) return;
      const ed = S.gEdit; e.preventDefault(); endEdit(ed, e.key === 'Enter'); return focusRow('g:' + ed.id);
    }
    const rows = [...list.querySelectorAll('.row-main')], i = rows.indexOf(row.querySelector('.row-main')), g = kind === 'g' && groupById(id);
    const go = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: rows.length - 1 }[e.key];
    if (go !== undefined) rows[Math.max(0, Math.min(go, rows.length - 1))].focus();
    else if (e.key === 'F2' && g) editGroup(id);
    else if (e.key === 'ArrowRight' && g) { toggleGroup(g, false); renderChatList(); }
    else if (e.key === 'ArrowLeft' && g) { toggleGroup(g, true); renderChatList(); }
    else if (e.key === 'ArrowLeft' && groupById(S.of[id])) focusRow('g:' + S.of[id]);
    else return;
    e.preventDefault();
  });

  // Перетаскивание — на событиях указателя, а не HTML5 drag: не зависит от WebView2 и не путается с файлами в поле ввода.
  const stop = () => {
    if (!drag) return;
    clearInterval(drag.timer); drag.ghost?.remove(); mark(undefined); document.body.classList.remove('dragging');
    drag = null;
  };
  const mark = (gid) => list.querySelectorAll('.grp').forEach((el) => el.classList.toggle('drop', el.dataset.drop === gid));
  const over = () => {
    const el = document.elementFromPoint(drag.x, drag.y)?.closest('#chatList .grp');
    drag.to = el && el.dataset.drop !== (groupById(S.of[drag.id])?.id || '') ? el.dataset.drop : undefined;
    mark(drag.to);
  };
  list.addEventListener('pointerdown', (e) => {
    stop();
    const row = e.target.closest('[data-key^="c:"]');
    if (e.button || e.pointerType !== 'mouse' || !row || !S.groups.length || e.target.closest('.row-act')) return;
    drag = { id: row.dataset.key.slice(2), x0: e.clientX, y0: e.clientY };
  });
  addEventListener('pointermove', (e) => {
    if (!drag) return;
    if (!(e.buttons & 1)) return stop();   // кнопку отпустили за окном
    drag.x = e.clientX; drag.y = e.clientY;
    if (!drag.on) {
      if (Math.hypot(drag.x - drag.x0, drag.y - drag.y0) < 6) return;
      drag.on = true; list.setPointerCapture(e.pointerId); document.body.classList.add('dragging');
      drag.ghost = document.createElement('div'); drag.ghost.className = 'drag-ghost';
      drag.ghost.textContent = S.chats.find((c) => c.id === drag.id)?.title || ''; document.body.append(drag.ghost);
      drag.timer = setInterval(() => {
        const r = list.getBoundingClientRect(), d = drag.y < r.top + 24 ? -8 : drag.y > r.bottom - 24 ? 8 : 0;
        if (d && drag.x < r.right) { list.scrollTop += d; over(); }
      }, 30);
    }
    drag.ghost.style.transform = `translate(${drag.x + 12}px, ${drag.y + 8}px)`;
    over();
  });
  addEventListener('pointerup', () => {
    if (!drag?.on) { drag = null; return; }
    const { id, to } = drag;
    setTimeout(stop);   // после click: он не должен открыть чат
    if (to !== undefined && S.chats.some((c) => c.id === id)) { setGroup(id, to); renderChatList(); }
  });
  addEventListener('pointercancel', stop); addEventListener('blur', stop);
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && drag?.on) { e.stopPropagation(); stop(); } }, true);
}

function renderMessages() {
  const c = curChat(), box = $('#messages');
  if (!c.messages.length) {
    box.innerHTML = `<div class="empty"><h2>${t('emptyTitle')}</h2><p>${t(farAway() ? 'emptyTextFar' : 'emptyText', { host: esc(S.st.address.host) })}</p>
      <div class="helpers">${HELPERS.map(([k, ic]) => `<button type="button" class="helper ${S.helper === k ? 'on' : ''}" data-helper="${k}">${icon(ic, 18)}<span><b>${t('h_' + k)}</b><small>${t('hd_' + k)}</small></span></button>`).join('')}</div>
      <div class="sugg">${['s1', 's2', 's3'].map((k) => `<button data-s="${k}">${t(k)}</button>`).join('')}</div></div>`;
    box.querySelectorAll('[data-s]').forEach((b) => { b.onclick = () => { S.helper = null; send(t(b.dataset.s), true); }; });
    return;
  }
  box.innerHTML = c.messages.map((m, i) => msgHTML(m, i === c.messages.length - 1 && S.streaming, i >= popFrom)).join('');
  box.scrollTop = box.scrollHeight;
}
function msgHTML(m, live, pop) {
  const cls = pop ? ' pop' : '';
  if (m.role === 'user') {
    const imgs = m.images?.length ? `<div class="imgs">${m.images.map((b) => `<img src="data:image/jpeg;base64,${b}" alt="">`).join('')}</div>`
      : m.imagesDropped ? `<div class="small" style="opacity:.8">[${t('imageMsg')}]</div>` : '';
    const files = m.files?.length ? `<div class="fchips">${m.files.map((f) => fileChip(f)).join('')}</div>` : '';
    return `<div class="msg user${cls}"><div class="bubble">${imgs}${m.helper ? `<div class="fchips"><span class="fchip">${icon(m.helper, 14)}${t('h_' + m.helper)}</span></div>` : ''}${files}${m.content ? `<div class="utext">${esc(m.content)}</div>` : ''}</div></div>`;
  }
  return `<div class="msg ai${cls}"><div class="avatar">AI</div><div class="bubble"${bubblePh(m, live)}>${bubbleInner(m, live)}</div></div>`;
}
// Фаза анимаций (--ph) — чтобы пересозданные индикаторы не начинали цикл заново.
function bubblePh(m, live) { return live && !m.content && !m.error ? ` style="--ph:-${Date.now() % 3600}ms"` : ''; }
// Содержимое пузыря ответа: во время потока обновляется только оно, сам .msg не пересоздаётся (иначе pop играет на каждый кусок).
function bubbleInner(m, live) {
  const thinkingNow = live && !m.content && !m.error;
  const think = m.thinking ? `<details class="think" ${thinkingNow ? 'open' : ''}><summary>${thinkingNow ? `<span class="dots">${t('thinkingNow')}</span>` : t('thinking')}</summary>${esc(m.thinking).replace(/\n/g, '<br>')}</details>` : '';
  // До первого токена пузырь пуст — показываем, что происходит (загрузка модели в память может идти долго).
  const wait = thinkingNow && !m.thinking ? `<div class="typing"><span class="spin"></span><span class="dots">${t(m.status === 'loading' ? 'loadingModel' : m.status === 'search' ? 'docsSearching' : 'waitReply')}</span></div>` : '';
  return `${think}${wait}<div class="md ${live && !wait ? 'cursor' : ''}">${md(m.content)}${m.error ? errHTML(m.error) : ''}</div>${live || m.error ? '' : sourcesHTML(m)}${noteHTML(m, live)}${!live && answerText(m) ? `<div class="acts"><button type="button" class="copy-msg" title="${esc(t('copyReplyTip'))}">${icon('copy', 14)}<span>${t('copy')}</span></button></div>` : ''}`;
}

// Ответ для копирования: исходный Markdown без рассуждений. Часть моделей пишет их прямо в ответ и закрывает </think>.
const answerText = (m) => (m.content || '').replace(/^(?:(?!```)[\s\S])*?(?<!`)<\/think>/, '').trim();
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* нет доступа или окно не в фокусе — старым способом */ }
  const ta = document.createElement('textarea');
  ta.value = text; ta.style.cssText = 'position:fixed;opacity:0'; document.body.append(ta); ta.select();
  const ok = document.execCommand('copy');
  ta.remove(); return ok;
}
async function copyBtn(label, text) {
  label.textContent = t(await copyText(text) ? 'copied' : 'copyFail');
  setTimeout(() => { label.textContent = t('copy'); }, 1200);
}

// Пояснения под ответом: диалог не поместился в контекст, ответ оборвался.
function noteHTML(m, live) {
  const out = [];
  if (m.warn) out.push(t('ctx_' + m.warn.kind, { ctx: fmtNum(m.warn.ctx), need: fmtNum(m.warn.need) }));
  if (!live && m.cut) out.push(t('cut_' + m.cut));
  return out.map((x) => `<div class="mnote">${esc(x)}</div>`).join('');
}

/* мини-Markdown: экранирование, затем разметка */
function inline(s) {
  const codes = [];
  s = esc(s).replace(/`([^`\n]+)`/g, (_, c) => `\u0000${codes.push(c) - 1}\u0000`);
  s = s.replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>').replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<i>$2</i>');
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[i]}</code>`);
}
function textBlocks(src) {
  let out = '', list = null, para = [];
  const flush = () => { if (para.length) { out += `<p>${para.join('<br>')}</p>`; para = []; } };
  const close = () => { if (list) { out += `</${list}>`; list = null; } };
  for (const line of src.split('\n')) {
    let m;
    if ((m = line.match(/^(#{1,3})\s+(.*)/))) { flush(); close(); out += `<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`; }
    else if ((m = line.match(/^\s*([-*•]|\d+[.)])\s+(.*)/))) {
      flush(); const tag = /\d/.test(m[1]) ? 'ol' : 'ul';
      if (list !== tag) { close(); out += `<${tag}>`; list = tag; }
      out += `<li>${inline(m[2])}</li>`;
    } else if (!line.trim()) { flush(); close(); }
    else { close(); para.push(inline(line)); }
  }
  flush(); close(); return out;
}
function md(src) {
  return src.split('```').map((p, i) => {
    if (i % 2 === 0) return textBlocks(p);
    const nl = p.indexOf('\n');
    const code = nl === -1 ? p : p.slice(nl + 1);
    return `<div class="codeblock"><button type="button" class="copy">${t('copy')}</button><pre><code>${esc(code.replace(/\n$/, ''))}</code></pre></div>`;
  }).join('');
}

// plain — готовый вопрос из пустого чата: он не про документы.
async function send(text, plain) {
  const c = curChat();
  text = (text || '').replace(/^(?:[^\S\n]*\n)+/, '').trimEnd();   // отступ первой строки сохраняем: это может быть код
  const images = S.pending, files = S.pendingFiles;
  if ((!text && !images.length && !files.length) || S.streaming) return;
  const msg = { role: 'user', content: text }, askDocs = !plain && !!text && docsActive();
  if (S.helper) { msg.helper = S.helper; msg.helperLang = S.lang; }
  if (images.length) msg.images = images;
  if (files.length) msg.files = files;
  c.messages.push(msg);
  if (c.messages.length === 1) c.title = ((msg.helper ? t('h_' + msg.helper) + ': ' : '') + (text.trim() || files[0]?.name || t('imageMsg'))).slice(0, 40);
  S.helper = null; S.pending = []; S.pendingFiles = []; renderAttach();
  const reply = { role: 'assistant', content: '', thinking: '' };
  c.messages.push(reply);
  const ctrl = new AbortController(), model = S.model;
  S.streaming = ctrl; setSendMode(true);
  $('#input').value = ''; autosize();
  popFrom = c.messages.length - 2; renderChat(); popFrom = Infinity;
  // Сообщение сохраняем сразу, ответ — по ходу: окно могут закрыть раньше, чем он закончится.
  reply.cut = 'closed'; saveChat(c);
  let saved = Date.now();
  // Неудавшиеся ответы (пустые, с ошибкой) модели не показываем.
  const history = c.messages.slice(0, -1).filter((m) => m.role === 'user' || m.content).map((m) => (m.images ? { role: m.role, content: withFiles(m), images: m.images } : { role: m.role, content: withFiles(m) }));
  // Перерисовка по таймеру, а не requestAnimationFrame: rAF замирает, если WebView2 считает окно перекрытым.
  let frame = 0, finish = null;
  const paint = () => { frame = 0; const box = $('#messages'); const near = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    const bub = box.querySelector('.msg.ai:last-child .bubble');
    if (bub) {
      bub.innerHTML = bubbleInner(reply, true);
      if (!reply.content && !reply.error) bub.style.setProperty('--ph', `-${Date.now() % 3600}ms`); else bub.style.removeProperty('--ph');
    }
    if (near) box.scrollTop = box.scrollHeight; };
  try {
    const resp = await api('/api/chat', { model, messages: history, think: S.think, ...(askDocs ? { docs: true, query: text } : {}), ...(msg.helper ? { helper: msg.helper, lang: S.lang } : {}) }, ctrl.signal);
    const reader = resp.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
        if (!line) continue;
        const o = JSON.parse(line);
        if (o.error) reply.error = errText(o.error) !== o.error ? o.error : `${t('chatError')}: ${o.error}`;
        if (o.warn) reply.warn = { kind: o.warn, ctx: o.ctx, need: o.need };
        if (o.done_reason === 'length') finish = 'length';
        if (o.status !== undefined) reply.status = o.status;
        if (o.sources) reply.sources = o.sources;
        const mm = o.message || {};
        if (mm.content) reply.content += mm.content;
        if (mm.thinking) reply.thinking += mm.thinking;
        // Последняя строка потока Ollama: eval_count токенов за eval_duration наносекунд.
        if (o.done && o.eval_count && o.eval_duration) { S.speed[model] = o.eval_count / (o.eval_duration / 1e9); store.set('speed', S.speed); }
        if (!frame) frame = setTimeout(paint, 40);
        if (Date.now() - saved > 3000) { saved = Date.now(); saveChat(c); }
      }
    }
  } catch (e) {
    if (e.name !== 'AbortError') reply.error = `${t('chatError')}: ${e.message}`;
  }
  clearTimeout(frame);
  delete reply.status; delete reply.cut;
  if (finish) reply.cut = finish;
  S.streaming = null; setSendMode(false);
  if (!reply.content && !reply.thinking && !reply.error) c.messages.pop();
  saveChat(c); renderChat();
  if (S.model === model) loadStats();
}
function setSendMode(stop) {
  const b = $('#sendBtn');
  b.classList.toggle('stop', stop);
  b.title = stop ? t('stop') : t('send');
  b.innerHTML = stop ? '<svg viewBox="0 0 24 24" width="16" height="16"><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/></svg>'
    : '<svg viewBox="0 0 24 24" width="18" height="18"><path d="M5 12l14-7-5 14-2-6-7-1z" fill="currentColor"/></svg>';
}
function autosize() { const el = $('#input'); el.style.height = 'auto'; el.style.height = Math.min(el.scrollHeight, 180) + 'px'; }

/* ---------- события ---------- */
$('#composer').onsubmit = (e) => { e.preventDefault(); if (S.streaming) S.streaming.abort(); else send($('#input').value); };
$('#input').addEventListener('input', autosize);
$('#input').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!S.streaming) send($('#input').value); } });
$('#compTools').onclick = (e) => {
  const b = e.target.closest('[data-tool]');
  if (!b || b.classList.contains('off')) return;
  const k = b.dataset.tool;
  if (k === 'files') $('#docInput').click();
  if (k === 'image') $('#fileInput').click();
  if (k === 'docs') {
    if (!docsReady()) return openDocs();
    S.docsOn = !docsActive(); S.helper = null; store.set('docsOn', S.docsOn); renderChat(); $('#input').focus();
  }
  if (k === 'think') { S.think = !S.think; store.set('think', S.think); renderTools(capsOf(S.model)); }
};
$('#docInput').accept = TEXT_EXTS.map((x) => '.' + x).join(',');
$('#docInput').onchange = (e) => { addFiles([...e.target.files]); e.target.value = ''; };
$('#newChatBtn').onclick = () => { if (!S.streaming) { newChat(); renderChat(); } };
bindChatList();
document.addEventListener('click', (e) => { const b = e.target.closest('[data-helper]'); if (b) toggleHelper(b.dataset.helper); });
$('#messages').addEventListener('click', (e) => {
  const src = e.target.closest('[data-src]'); if (src) { openSource(src.dataset.src); return; }
  const b = e.target.closest('.copy, .copy-msg'); if (!b) return;
  if (b.classList.contains('copy')) copyBtn(b, b.parentElement.querySelector('code').textContent);
  else copyBtn(b.querySelector('span'), answerText(curChat().messages[[...$('#messages').children].indexOf(b.closest('.msg'))]));
});
// Правая кнопка без выделения: выделяем блок кода или всё сообщение, чтобы в меню было «Копировать».
$('#messages').addEventListener('contextmenu', (e) => {
  const sel = getSelection(), bub = e.target.closest('.bubble');
  if (!bub || !sel.isCollapsed || e.target.closest('img, button, a')) return;
  const el = e.target.closest('.codeblock')?.querySelector('code') || e.target.closest('.think') || bub.querySelector('.md, .utext');
  if (el) sel.selectAllChildren(el);
});
$('#modelChip').onclick = openAbout;
$('#aboutClose').onclick = () => { $('#aboutModal').hidden = true; };
$('#aboutModal').onclick = (e) => { if (e.target.id === 'aboutModal') $('#aboutModal').hidden = true; };
$('#fileInput').onchange = (e) => { addImages([...e.target.files]); e.target.value = ''; };
$('#input').addEventListener('paste', (e) => {
  const files = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith('image/'));
  // Word и Excel кладут рядом с текстом его снимок — тогда нужен текст.
  if (files.length && canSee() && !e.clipboardData.getData('text/plain')) { e.preventDefault(); addImages(files); }
});
$('.comp-box').addEventListener('dragover', (e) => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); });
// Перетаскивание: картинки — если модель их понимает, остальное — как текстовые файлы.
$('.comp-box').addEventListener('drop', (e) => {
  const all = [...e.dataTransfer.files];
  if (!all.length) return;
  e.preventDefault();
  const imgs = all.filter((f) => f.type.startsWith('image/'));
  if (imgs.length && !canSee()) renderAttach(t('toolNo_image'));
  else if (imgs.length) addImages(imgs);
  const docs = all.filter((f) => !f.type.startsWith('image/'));
  if (docs.length) addFiles(docs);
});
$('#pickModelBtn').onclick = openModels;
$('#pcBtn').onclick = openPc;
$('#docsBtn').onclick = openDocs;
$('#docsClose').onclick = () => { $('#docsModal').hidden = true; };
$('#docsModal').onclick = (e) => { if (e.target.id === 'docsModal') $('#docsModal').hidden = true; };
$('#pcRecheck').onclick = recheckPc;
$('#pcUninstall').onclick = uninstallAll;
$('#sideStats').onclick = openAbout;
$('#pcClose').onclick = () => { $('#pcModal').hidden = true; };
$('#pcModal').onclick = (e) => { if (e.target.id === 'pcModal') $('#pcModal').hidden = true; };
$('#modelsClose').onclick = () => { $('#modelsModal').hidden = true; };
$('#modelsModal').onclick = (e) => { if (e.target.id === 'modelsModal') $('#modelsModal').hidden = true; };
$('#helpBtn').onclick = async () => { try { await api('/api/help', {}); } catch { window.open('https://dalink.to/olegche', '_blank'); } };
$('#contactBtn').onclick = async () => { try { await api('/api/contacts', {}); } catch { window.open('https://t.me/ZeroCool77', '_blank'); } };
$('#themeBtn').onclick = () => { S.theme = S.theme === 'dark' ? 'light' : 'dark'; store.set('theme', S.theme); applyTheme(); };
document.querySelectorAll('#langSeg button').forEach((b) => { b.onclick = () => { S.lang = b.dataset.lang; store.set('lang', S.lang); applyLang(); }; });

/* ---------- новая версия программы ---------- */
function renderAppUpdate() {
  const u = S.app, bar = $('#updBar');
  bar.hidden = !u || !(u.busy || u.error || (u.available && S.appLater !== u.latest));
  if (bar.hidden) return;
  const text = u.busy ? t(u.phase === 'restart' ? 'appRestart' : 'appLoading', { v: u.latest, pct: u.percent })
    : u.phase === 'demo' ? t('appDemo') : u.error ? errText(u.error) : t('appAvail', { v: u.latest });
  bar.innerHTML = `<span class="${u.error ? 'err' : ''}">${esc(text)}</span>`
    + (u.busy ? '' : `<button class="btn sm primary" id="appUpd">${t(!u.auto ? 'appPage' : u.error ? 'retry' : 'update')}</button>`
      + (u.error ? `<button class="btn sm" id="appPage">${t('appPage')}</button>` : '') + `<button class="btn sm" id="appLater">${t('later')}</button>`);
  if (u.busy) return;
  $('#appUpd').onclick = applyAppUpdate;
  if ($('#appPage')) $('#appPage').onclick = () => api('/api/app-update', { page: true });
  $('#appLater').onclick = () => { S.appLater = u.latest; S.app = { ...u, error: '', phase: '' }; renderAppUpdate(); };
}
async function pollApp() {
  try { S.app = await getJSON('/api/app-update'); } catch { return; /* программа закрывается */ }
  renderAppUpdate();
  clearTimeout(S.appTimer);
  S.appTimer = setTimeout(pollApp, S.app.busy ? 500 : S.app.latest ? 600000 : 15000);
}
async function applyAppUpdate() {
  if (S.streaming) S.streaming.abort();
  const r = await (await api('/api/app-update', {})).json();
  if (r.error) { S.app = { ...S.app, error: r.error }; return renderAppUpdate(); }
  if (!r.page) pollApp();
}

/* ---------- связь с программой ---------- */
// ?w=win — своё окно программы. Иначе страница открыта в браузере (запасной режим): программа живёт, пока страница
// отзывается, а та следит, не закрылась ли программа.
const OWN = new URLSearchParams(location.search).get('w') === 'win';
async function ping() {
  try {
    const r = await api('/api/ping' + location.search);
    if (!OWN && r.status === 403) return location.reload();   // программу запустили заново, у неё новый токен
    S.lost = 0;
  } catch { S.lost = (S.lost || 0) + 1; }
  if (OWN) return;
  const box = $('#lost'), on = S.lost > 2 && S.view !== 'install';   // на экране удаления своё сообщение
  if (box.hidden === on) { box.hidden = !on; box.querySelector('p').textContent = t('lostText'); box.querySelector('h2').textContent = t('lostTitle'); }
}
function startPing() {
  ping();
  const plain = () => setInterval(ping, 4000);
  if (OWN) return plain();
  // В скрытой вкладке таймеры страницы срабатывают раз в минуту, а у фонового потока (Worker) идут как обычно.
  try {
    const w = new Worker(URL.createObjectURL(new Blob(['setInterval(() => postMessage(0), 4000)'])));
    w.onmessage = ping;
    w.onerror = plain;
  } catch { plain(); }
  addEventListener('pagehide', () => { fetch('/api/bye' + location.search, { method: 'POST', keepalive: true, headers: { 'X-Token': TOKEN } }).catch(() => {}); });
}
// Почему программа в браузере и как вернуть окно. Закрытую плашку больше не показываем.
function renderFallback() {
  const bar = $('#winBar');
  bar.hidden = !S.st?.fallback || store.get('winBarOff', false);
  if (bar.hidden) return;
  bar.innerHTML = `<span>${esc(t('winFail'))}</span><button class="btn sm" id="winFix">${t('winFix')}</button><button class="btn sm" id="winOff">${t('winOff')}</button>`;
  $('#winFix').onclick = () => api('/api/webview2', {});
  $('#winOff').onclick = () => { store.set('winBarOff', true); renderFallback(); };
}

/* ---------- запуск ---------- */
async function boot() {
  applyTheme(); applyLang(); show('scan');
  startPing();
  S.st = await getJSON('/api/state');
  renderFallback();
  $('#demoBadge').hidden = !S.st.demo;
  renderVersion();
  await loadChats();
  pollApp(); loadDocs();
  const job = await getJSON('/api/job');
  if (job && job.state === 'running' && job.kind === 'docs') watchDocs();
  else if (job && job.state === 'running') { S.job = job; return watchJob(); }
  if (installedIds().length) { ensureModel(); show('chat'); } else show('welcome');
  render();
  if (installedIds().length) checkUpdates(false);
}
boot().catch((e) => { document.querySelector('#v-scan p').textContent = String(e); });
