'use strict';
const $ = (sel, el = document) => el.querySelector(sel),
  $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const root = $('#root'),
  modal = $('#modal'),
  names = {
    high: '高意向',
    medium: '中意向',
    low: '低意向'
  };
const titles = {
  company_name: '企业抬头',
  industry: '行业',
  area: '地区',
  contact_name: '联系人',
  contact_title: '职位',
  phone: '电话',
  intent_level: '意向等级',
  intent_reason: '意向依据',
  demand_summary: '客户需求',
  mendian: '门店数',
  shejishi: '设计师人数',
  call_time: '通话时间',
  next_action: '下一步行动',
  confidence_score: '整体证据分',
  need_human_review: '需要审核',
  client: '客户类型',
  business: '业务类型'
};
const biz = ['新购咨询', '续费与增购', '售后服务', '待分类'],
  clientTypes = ['企业', '个人', '待确认'];
const states = ['处理中', 'AI 自动通过', '待人工审核', '人工审核通过', '人工订正完成', '处理异常'];
const paths = {
  add: 'M5 12h14M12 5v14',
  mic: 'M9 6a3 3 0 1 1 6 0v6a3 3 0 1 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2M12 19v3',
  export: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  upload: 'M12 16V3M7 8l5-5 5 5M4 15v5h16v-5',
  settings: 'M9 3h6l1 3 3 1 2 5-2 2-1 4-4 3-3-1-4 1-4-4v-4l-1-3 3-4 3-1zM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
  done: 'M20 12a8 8 0 1 1-5-7.5m-7 7.5 3 3 10-11',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  trend: 'M3 17l7-7 4 4 7-9M14 5h7v7',
  wave: 'M3 10v4m4-8v12m5-16v20m5-15v10m4-7v4',
  search: 'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5',
  doc: 'M5 3h10l4 4v14H5zM9 12h6m-6 4h6M14 3v5h5',
  close: 'M5 5l14 14M5 19 19 5',
  right: 'M9 5l7 7-7 7',
  left: 'M15 5l-7 7 7 7',
  play: 'M7 4l13 8-13 8z',
  pause: 'M8 5v14M16 5v14',
  back: 'M20 12H4m7-7-7 7 7 7',
  undo: 'M4 10h11a5 5 0 1 1 0 10h-5M9 5l-5 5 5 5',
  edit: 'M5 15 17 3l4 4L9 19l-5 1 1-5zM14 6l4 4',
  check: 'M4 12l5 5L20 6',
  archive: 'M3 4h18v5H3zM5 9v11h14V9M10 13h4',
};
const icon = k => `<svg viewBox="0 0 24 24" class="ico" aria-hidden="true"><path d="${paths[k]}"/></svg>`;
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
} [c]));
const val = v => v === null || v === undefined || v === '' ? '—' : Array.isArray(v) ? v.join('、') : typeof v === 'boolean' ? v ? '是' : '否' : names[v] || v;
const tm = n => `${Math.floor(n/60).toString().padStart(2,'0')}:${Math.floor(n%60).toString().padStart(2,'0')}`;
const when = s => s ? s.slice(5, 16).replace('T', ' ') : '—';
const opts = (items, v = '', zero = '') => (zero ? `<option value="">${zero}</option>` : '') + items.map(k => `<option value="${esc(k)}" ${v===k?'selected':''}>${esc(val(k))}</option>`).join('');
const tag = (t, color = '', i = '') => `<span class="tag ${color}">${i?icon(i):''}${esc(t)}</span>`;
const badge = s => tag(s, s === states[2] ? 'amber' : s === states[5] ? 'red' : s === states[0] ? 'blue' : 'green', s === states[2] || s === states[0] ? 'clock' : s === states[5] ? '' : 'done');
const level = r => r.intent ? tag(names[r.intent], {
  high: 'purple',
  medium: 'blue',
  low: ''
} [r.intent]) : r.business?.[0] === '售后服务' ? '不适用' : '—';
let rows = [],
  section = 'home',
  selection = new Set(),
  filter = {},
  page = 0,
  active = null,
  auth = {},
  poll, generation = 0;
let draftRoles = {},
  player = null,
  stopAt = null,
  currentTurn = null,
  fileList = [];
const pageSize = 10;
async function api(path, data) {
  const config = {
    headers: {
      'X-SDR': '1'
    }
  };
  if (data !== undefined) {
    config.method = 'POST';
    if (data instanceof FormData) config.body = data;
    else {
      config.headers['Content-Type'] = 'application/json';
      config.body = JSON.stringify(data)
    }
  }
  const r = await fetch('/api/' + path, config);
  if (!r.ok) {
    let e = await r.json().catch(() => ({}));
    throw Error(e.error || '请求失败，请检查输入与服务状态')
  }
  return r.json();
}

function toast(message) {
  const el = document.createElement('div');
  el.className = 'notice';
  el.textContent = message;
  $('#notices').append(el);
  setTimeout(() => el.remove(), 4000)
}

function fail(error) {
  const target = modal.open ? $('.error', modal) : $('#editError');
  if (target && !target.closest('[hidden]')) {
    target.textContent = error.message;
    target.scrollIntoView({
      block: 'nearest'
    })
  } else toast(error.message)
}
window.addEventListener('unhandledrejection', e => {
  e.preventDefault();
  fail(e.reason)
});

function pop(title, html, go, callback, wide = false) {
  modal.className = wide ? 'wide' : '';
  modal.innerHTML = `<div class="bar modalhead"><h2>${title}</h2><button class="bare" id="close" aria-label="关闭">${icon('close')}</button></div><div class="content stack">${html}<div class="error"></div></div>
 <div class="modalfoot row"><button id="cancel">取消</button><button id="go" class="main">${go}</button></div>`;
  $('#close').onclick = $('#cancel').onclick = () => modal.close();
  $('#go').onclick = async e => {
    const b = e.currentTarget;
    b.disabled = true;
    $('.error', modal).textContent = '';
    try {
      await callback(b)
    } catch (err) {
      fail(err)
    } finally {
      b.disabled = false
    }
  };
  if (!modal.open) modal.showModal()
}
async function config() {
  auth = await api('settings');
  $('#settings').innerHTML = `<span class="dot ${Object.values(auth).every(v=>v!=='未配置')?'ready':''}"></span>${icon('settings')} 服务设置`;
}
$('#settings').onclick = () => {
  const items = {
    DEEPSEEK_API_KEY: 'DeepSeek 官方 API',
    DASHSCOPE_API_KEY: '阿里云百炼 · 录音识别',
    QCC_API_KEY: '企查查 MCP'
  };
  pop('服务设置', `<p class="sub">密钥只在当前浏览器会话对应的服务内存中使用，最长 8 小时。留空保留原设置。</p>` + Object.entries(items).map(([k, n]) => `<label>${n}　${tag(auth[k],auth[k]==='未配置'?'amber':'green')}<input type="password" autocomplete="new-password" data-key="${k}" placeholder="填写新的 API Key"></label>`).join('') + `<label>审核人<input id="operator" maxlength="40" value="${esc(localStorage.reviewer||'本机审核员')}"></label>
 <label class="tick"><input id="reset" type="checkbox">清除会话密钥，恢复本机设置</label>`, '保存设置', async () => {
    const body = {};
    for (const input of $$('[data-key]')) {
      if ($('#reset').checked) body[input.dataset.key] = null;
      else if (input.value.trim()) body[input.dataset.key] = input.value.trim()
    }
    localStorage.reviewer = $('#operator').value.trim();
    await api('settings', body);
    await config();
    modal.close();
    toast('设置已保存')
  });
};
modal.addEventListener('close', () => {
  for (const x of $$('input[type=password]', modal)) x.value = ''
});
async function openImport(kind = 'audio') {
  fileList = [];
  pop('导入通话', `<div class="segmented"><button id="up">${icon('wave')}上传录音</button><button id="txt">${icon('doc')}粘贴文本</button></div>
 <div id="audioIn"><label class="drop" id="drop"><input id="file" type="file" multiple hidden accept=".mp3,.wav,.m4a,.ogg,.flac,.aac,.webm"><span class="symbol">${icon('upload')}</span><h3>选择录音，或拖放到这里</h3><p class="sub">MP3、WAV、M4A 等 · 单通 45 MB / 30 分钟</p></label><div class="files" id="files"></div></div>
 <div id="textIn" class="stack" hidden><label>通话标题<input id="callTitle" placeholder="选填"></label><label>通话记录<textarea id="text" rows="8" placeholder="销售：您好，想了解什么功能？&#10;客户：我想试一下企业版。"></textarea></label><button class="link sm" id="example">填入题面示例</button></div>
 <p class="sub">录音交由百炼转写。DeepSeek 分析对话，企业核验按需查询公开网页和企查查。请仅使用有权处理的内容。</p>
 <label class="tick"><input type="checkbox" id="fresh">重新调用服务，跳过本机分析缓存</label><small>相同内容默认复用历史 AI 结果。已有人工订正的记录会保留。</small>`, '开始分析', async b => {
    if (kind === 'audio' && !fileList.length) throw Error('请先选择录音');
    if (kind === 'text' && !$('#text').value.trim()) throw Error('请先粘贴对话');
    const files = kind === 'audio' ? fileList : [null];
    b.textContent = '正在提交…';
    let duplicates = 0;
    for (const f of files) {
      const data = new FormData();
      if (f) data.set('file', f);
      else {
        data.set('text', $('#text').value);
        data.set('title', $('#callTitle').value)
      }
      data.set('refresh', $('#fresh').checked);
      const res = await api('calls', data);
      duplicates += Number(res.duplicate)
    }
    modal.close();
    toast(duplicates ? `${duplicates} 条已有记录，已保留原结果` : `已提交 ${files.length} 条通话`);
    filter = {};
    page = 0;
    selection.clear();
    if (location.hash !== '#home') location.hash = 'home';
    else await route();
  });

  function switchMode(next) {
    kind = next;
    $('#audioIn').hidden = kind !== 'audio';
    $('#textIn').hidden = kind === 'audio';
    $('#up').classList.toggle('active', kind === 'audio');
    $('#txt').classList.toggle('active', kind !== 'audio')
  }
  switchMode(kind);
  $('#up').onclick = () => switchMode('audio');
  $('#txt').onclick = () => switchMode('text');
  $('#example').onclick = async () => {
    $('#text').value = await (await fetch('/assets/example.txt')).text();
    $('#callTitle').value = '木里木外 · 企业版试用'
  };
  const showFiles = files => {
    fileList = [...files];
    $('#files').innerHTML = fileList.map(f => `<div class="bar"><b class="cut">${esc(f.name)}</b><small class="no">${(f.size/1048576).toFixed(1)} MB</small></div>`).join('')
  };
  $('#file').onchange = e => showFiles(e.target.files);
  const box = $('#drop');
  box.ondragover = e => {
    e.preventDefault();
    box.classList.add('drag')
  };
  box.ondragleave = () => box.classList.remove('drag');
  box.ondrop = e => {
    e.preventDefault();
    box.classList.remove('drag');
    showFiles(e.dataTransfer.files)
  };
}


function matching() {
  return rows.filter(r => (section !== 'review' || r.status === states[2]) && (!filter.biz || r.business.includes(filter.biz)) &&
    (!filter.client || r.client === filter.client) && (!filter.intent || r.intent === filter.intent) &&
    (!filter.status || r.status === filter.status) && (!filter.reason || filter.reason in r.issues) &&
    (!filter.q || [r.title, r.label, r.contact, r.phone, r.summary].join(' ').toLowerCase().includes(filter.q.toLowerCase())))
}

function layout() {
  const archived = section === 'archive';
  root.innerHTML = `<div class="bar heading wrap"><div><h1>${archived?'已归档':section==='review'?'待我审核':'通话总览'}</h1><p class="sub" id="lead"></p></div>
 <div class="actions">${archived?'':`<button id="export">${icon('export')}导出线索</button><button id="new" class="main">${icon('add')}导入通话</button>`}</div></div>
 <div class="stats" id="stats" ${section==='home'?'':'hidden'}></div>
 <div class="panel"><div class="tabs" id="tabs">${['',...biz].map(b=>`<button data-biz="${b}">${b||'全部业务'}</button>`).join('')}</div>
 <div class="toolbar"><label class="search">${icon('search')}<input type="search" id="search" value="${esc(filter.q)}" placeholder="搜索录音、企业、电话或需求"></label><div class="flex"></div>
 ${[['client',clientTypes,'客户类型'],['intent',Object.keys(names),'意向等级'],['status',states,'处理状态']].map(([k,vs,l])=>section==='review'&&k==='status'?'':`<select data-filter="${k}" aria-label="${l}">${opts(vs,filter[k],l)}</select>`).join('')}
 <select data-filter="reason" aria-label="审核原因"><option value="">审核原因</option>${Object.entries({company_name:'企业抬头',intent_level:'意向等级',client:'客户身份',role:'说话人',business:'通话类型',conflict:'信息冲突',draft:'已暂存'}).map(([k,n])=>`<option value="${k}" ${filter.reason===k?'selected':''}>${n}</option>`).join('')}</select>
 <button class="bare sm" id="clear">重置</button></div>
 <div id="selected"></div><div id="body"></div></div>`;
  if (!archived) {
    $('#new').onclick = () => openImport();
    $('#export').onclick = download
  }
  $('#search').oninput = e => change('q', e.target.value.trim());
  for (const el of $$('[data-filter]')) el.onchange = () => change(el.dataset.filter, el.value);
  for (const el of $$('[data-biz]')) el.onclick = () => change('biz', el.dataset.biz);
  $('#clear').onclick = () => {
    filter = {};
    selection.clear();
    page = 0;
    layout()
  };
  paint()
}

function change(k, v) {
  filter[k] = v;
  page = 0;
  selection.clear();
  paint()
}

function paint() {
  if (!$('#body')) return;
  const view = matching(),
    count = rows.length,
    todo = rows.filter(r => r.status === states[2]).length;
  const qualified = rows.filter(r => r.first),
    auto = qualified.filter(r => r.first === states[1]).length;
  const high = rows.filter(r => r.intent === 'high'),
    ready = rows.filter(r => r.exportable);
  $('#lead').textContent = section === 'archive' ? '归档记录保留分析依据与订正历史，可随时恢复。' : section === 'review' ? `${todo} 条通话待核对，点击记录即可定位原话。` : `共 ${count} 条通话，${ready.length} 条线索可导出`;
  if ($('#export')) $('#export').disabled = !view.some(r => r.exportable);
  if (section !== 'archive') $('#navcount').textContent = todo;
  $('#stats').innerHTML = [
    ['通话总数', count, 'wave', '', `${rows.filter(r=>r.audio).length} 条录音 · ${rows.filter(r=>!r.audio).length} 条文本`],
    ['AI 自动通过率', qualified.length ? Math.round(100 * auto / qualified.length) + '%' : '—', 'done', 'green', `首次通过 ${auto} / ${qualified.length} 条销售通话`],
    ['待人工审核', todo, 'clock', 'amber', todo ? '查看待核对的字段 →' : '暂无待核对字段'],
    ['高意向线索', high.length, 'trend', 'purple', `${high.filter(r=>r.exportable).length} 条已通过`]
  ].map(([n, v, i, c, s], idx) => `<button class="stat" data-stat="${idx}"><span class="symbol ${c}">${icon(i)}</span>${n}<strong>${v}</strong><small>${s}</small></button>`).join('');
  $$('[data-stat]').forEach((b, i) => b.onclick = () => {
    filter = [{}, {
      status: states[1]
    }, {
      status: states[2]
    }, {
      intent: 'high'
    }][i];
    page = 0;
    selection.clear();
    layout()
  });
  $$('[data-biz]').forEach(b => b.classList.toggle('active', b.dataset.biz === (filter.biz || '')));
  const pages = Math.max(1, Math.ceil(view.length / pageSize));
  page = Math.min(page, pages - 1);
  const visible = view.slice(page * pageSize, (page + 1) * pageSize);
  $('#selected').innerHTML = selection.size ? `<div class="chosen row wrap"><b>已选 ${selection.size} 条</b><button class="link sm" id="cancelSelect">取消选择</button><div class="flex"></div><button class="sm" id="archive">${icon('archive')}${section==='archive'?'恢复记录':'归档'}</button>${section==='archive'?'':`<button class="sm main" id="bulk">${icon('edit')}批量订正</button>`}</div>` : '';
  if (selection.size) {
    $('#cancelSelect').onclick = () => {
      selection.clear();
      paint()
    };
    $('#archive').onclick = async () => {
      await api('archive', {
        ids: [...selection],
        archive: section !== 'archive'
      });
      selection.clear();
      await refresh()
    };
    if ($('#bulk')) $('#bulk').onclick = bulk
  }
  if (!view.length) {
    const start = !count && section === 'home';
    $('#body').innerHTML = `<div class="empty"><span class="symbol">${icon(start?'wave':'done')}</span><h2>${start?'导入第一通销售电话':section==='review'&&!todo?'待审记录已全部处理':'没有符合条件的通话'}</h2>
 <p class="sub">${start?'上传录音或粘贴已有的对话，自动提取企业抬头、客户需求和意向等级。':'可切换筛选条件或返回全部通话。'}</p>
 <div class="actions">${start?`<button id="paste">${icon('doc')}粘贴文本</button><button class="main" id="start">${icon('upload')}上传录音</button>`:'<a href="#home" id="all">返回全部通话</a>'}</div></div>`;
    if (start) {
      $('#paste').onclick = () => openImport('text');
      $('#start').onclick = () => openImport()
    } else $('#all').onclick = () => {
      filter = {};
      layout()
    };
    return
  }
  $('#body').innerHTML = `<div class="table"><table><thead><tr><th><input type="checkbox" aria-label="选择本页" id="checkAll" ${visible.every(r=>selection.has(r.id))?'checked':''}></th><th style="width:22%">通话记录</th><th style="width:19%">客户 / 企业抬头</th><th style="width:13%">业务类型</th><th style="width:10%">意向等级</th><th>处理状态</th><th>操作</th></tr></thead>
 <tbody>${visible.map(r=>{
 const processing=r.status===states[0],failed=r.status===states[5],todo=r.status===states[2];
 const reason=r.stage||Object.values(r.issues).join('、')||(r.business.length===1&&r.business[0]==='售后服务'?'已转服务记录':r.cached&&r.status===states[1]?'已复用历史分析':r.exportable?'可导出':'');
 return `<tr data-row="${r.id}" class="${selection.has(r.id)?'selected':''}"><td><input type="checkbox" aria-label="选择 ${esc(r.title)}" ${selection.has(r.id)?'checked':''}></td><td><div class="row"><span class="symbol">${icon(r.audio?'wave':'doc')}</span><div class="grow"><b class="cut" title="${esc(r.title)}">${esc(r.title)}</b><small class="num">${r.call_time?esc(showDate(r.call_time)):when(r.created)+" 导入"} · ${r.audio?(r.duration?tm(r.duration):'录音'):'文本'}</small></div></div></td>
 <td><b class="cut ${r.source_keys?.company_name==="external"?"lookupVal":""}" title="${esc(r.label)}">${esc(r.label||(r.client==='个人'?'个人客户':r.client?'未提供抬头':'—'))}</b><small>${esc(r.client||'')}${!r.verified&&r.label&&r.client!=='个人'?' · 原称':''}${r.contact?' · '+esc(r.contact):''}${r.phone?' · <span class="num">'+dial(r.phone)+'</span>':''}</small></td>
 <td>${r.business.map(esc).join('<br>')||'—'}</td><td>${level(r)}</td>
 <td>${badge(r.status)}<small class="cut" title="${esc(reason)}">${esc(reason)}</small></td>
 <td><button class="${todo?'tint':'link'} sm" ${processing?'disabled':''}>${processing?'分析中':failed?'重试':section==='archive'?'查看':todo?'去审核':'查看'}${processing?'':icon('right')}</button></td></tr>`
 }).join('')}</tbody></table></div><div class="bar foot"><span>共 ${view.length} 条记录</span><div class="row"><button id="prev" class="smallSquare" aria-label="上一页" ${page===0?'disabled':''}>${icon('left')}</button>${page+1} / ${pages}<button id="next" class="smallSquare" aria-label="下一页" ${page+1===pages?'disabled':''}>${icon('right')}</button></div></div>`;
  $('#checkAll').onchange = e => {
    visible.forEach(r => e.target.checked ? selection.add(r.id) : selection.delete(r.id));
    paint()
  };
  $$('[data-row]').forEach((el, i) => el.onclick = async e => {
    const r = visible[i];
    if(e.target.closest('.dial'))return;
    if (e.target.closest('td') === el.cells[0]) {
      selection.has(r.id) ? selection.delete(r.id) : selection.add(r.id);
      paint();
      return
    }
    if (r.status === states[0]) return;
    if (r.status === states[5]) {
      await api(`calls/${r.id}/retry`, {});
      return refresh()
    }
    location.hash = 'call/' + r.id
  });
  $('#prev').onclick = () => {
    page--;
    paint()
  };
  $('#next').onclick = () => {
    page++;
    paint()
  };
}
async function refresh() {
  clearTimeout(poll);
  const g = generation;
  const result = await api('calls' + (section === 'archive' ? '?archived=1' : ''));
  if (g !== generation) return;
  rows = result;
  paint();
  if (rows.some(r => r.status === states[0])) poll = setTimeout(refresh, 1500)
}
async function download() {
  const ids = selection.size ? [...selection] : matching().map(r => r.id),
    items = await api('export', {
      ids
    });
  if (!items.length) return toast('所选记录暂时没有可导出的线索');
  const url = URL.createObjectURL(new Blob([JSON.stringify(items, null, 2)], {
    type: 'application/json'
  }));
  const a = document.createElement('a');
  a.href = url;
  a.download = '销售线索-' + new Date().toISOString().slice(0, 10) + '.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast(`已导出 ${items.length} 条线索${ids.length!==items.length?'，跳过 '+(ids.length-items.length)+' 条未通过或非销售记录':''}`)
}


const dataAttr = (k, v) => `data-${k}="${esc(v)}"`;

function bulk() {
  const subset = rows.filter(r => selection.has(r.id));
  if (subset.some(r => [states[0], states[5]].includes(r.status))) return toast('请取消勾选处理中与异常记录');
  Promise.all(subset.map(r => api('calls/' + r.id))).then(details => {
    let submit = null;
    const draw = () => {
      pop('批量订正', `<div class="pair"><label class="grow">修改字段<select id="key">${Object.entries(titles).filter(([k])=>['company_name','intent_level','business','client'].includes(k)).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label>
 <label class="grow" id="to"></label></div><div id="bulkRows" class="stack"></div>
 <label id="same" class="tick"><input id="sameCompany" type="checkbox">已逐条核对，所选客户属于同一经营主体</label>`, '预览修改', async () => {
        const k = $('#key').value,
          v = $('#newValue').value.trim();
        if (!v) throw Error('请先填写新值');
        const items = details.map((d, i) => ({
          id: d.id,
          version: d.version,
          patch: {
            [k]: k === 'business' ? [v] : v
          },
          note: $('#n' + i).value.trim()
        }));
        if (items.some(r => !r.note)) throw Error('请逐条填写修改说明');
        const body = {
          items,
          same_company: $('#sameCompany').checked,
          reviewer: localStorage.reviewer
        };
        const checks = await api('review', {
          ...body,
          preview: true
        });
        submit = body;
        pop('确认本次订正', `<p class="sub">系统已校验 ${items.length} 条记录。未解决的其他问题会保留待审。可在修改记录中整批撤销。</p>` + details.map((d, i) => `<div class="box"><b>${esc(d.title)}</b>　${badge(checks.preview[i].status)}<p>${titles[k]}　${esc(val(d.analysis.sql[k]??d.analysis[k]))} → <strong>${esc(val(v))}</strong></p><small>${esc(items[i].note)}</small></div>`).join(''), '确认修改', async () => {
          await api('review', submit);
          modal.close();
          selection.clear();
          await refresh();
          toast('批量订正已保存')
        }, true)
      }, true);

      function rebuild() {
        const k = $('#key').value,
          choices = {
            client: clientTypes,
            intent_level: Object.keys(names),
            business: biz.slice(0, -1)
          };
        $('#to').innerHTML = `新值${choices[k]?`<select id="newValue">${opts(choices[k],'','请选择')}</select>`:'<input id="newValue" placeholder="填写完整登记名称">'}`;
        $('#same').hidden = k !== 'company_name';
        $('#bulkRows').innerHTML = details.map((d, i) => `<div class="box stack"><div class="bar"><b>${esc(d.title)}</b><span>原值　${esc(val(d.analysis.sql[k]??d.analysis[k]))}</span></div>
 <input id="n${i}" placeholder="填写修改说明"></div>`).join('');
      }
      $('#key').onchange = rebuild;
      rebuild()
    };
    draw()
  })
}

function evidence(ids = []) {
  return [...new Set(ids)].map(id => `<button type="button" class="cite" data-cite="${esc(id)}">${esc(id)}</button>`).join('')
}

function inputs(key, caption = titles[key]) {
  const v = active.analysis.sql[key];
  if(key==='call_time')return `<div><label for="f-call_time">通话时间</label><input id="f-call_time" data-patch="call_time" placeholder="YYYY-MM-DD HH:MM:SS" value="${esc(v)}"></div>`;
  return `<div><div class="row"><label for="f-${key}">${caption}</label></div>${['demand_summary','next_action','intent_reason'].includes(key)?`<textarea rows="2" id="f-${key}" data-patch="${key}">${esc(v)}</textarea>`:`<input id="f-${key}" data-patch="${key}" value="${esc(v)}" placeholder="未确认">`}</div>`
}


const signalLabel = {
  ask_price:'主动询价', ask_materials:'索要资料', ask_wechat:'要求加微信', ask_trial:'申请试用',
  ask_demo:'预约演示', commit:'确认安排', accept:'同意接收资料', evaluating:'了解功能',
  pain:'使用痛点', soon:'近期计划', window:'时间安排', accepted:'预算明确',pending:'预算待定',
  seats:'使用人数', decline:'明确拒绝', browsing:'初步了解', conflict:'表态冲突'
};

function intentHighlights(score) {
  const signals = score.evidence || [];
  // Select the final answer on a declined opportunity, even after earlier interest.
  if (score.intent_level === 'low') {
    const final = signals.findLast(t => t.kind === 'decline') || signals.findLast(t => t.kind === 'browsing');
    if (final) return [final];
  }
  if (score.intent_level === 'medium') {
    return ['pain', 'evaluating'].map(k => signals.findLast(t => t.kind === k)).filter(Boolean);
  }
  return Object.keys(signalLabel).map(k => signals.find(t => t.kind === k)).filter(Boolean).slice(0, 2);
}

function jumpTo(a, id, text=''){
  const t = a.turns.find(item=>item.id===id);
  if(!t)return '';
  const audio=t.start!=null;
  return `<button class="jump" data-cite="${esc(id)}" title="${esc(t.text)}">${icon(audio?'play':'doc')}${esc(text||'')}${audio?tm(t.start):'原文'}</button>`;
}

function industryHint(a){
  if(a.sql.industry || a.client!=='企业')return null;
  const spoken=a.turns.filter(t=>t.speaker==='客户'&&!/不是做|不做|不经营|没有做|不属于/.test(t.text));
  const term=spoken.find(t=>t.text.includes('全屋定制'));
  const products=spoken.find(t=>t.id!==term?.id&&/橱柜|衣柜|整装/.test(t.text));
  return term&&products?{label:'全屋定制',ids:[term.id,products.id]}:null;
}


function dial(number) {
  return /^1[3-9]\d{9}$/.test(number||'')?`<a class="dial" href="tel:${number}" title="拨打 ${number}">${number}</a>`:esc(number);
}
function showDate(s) {
  return String(s||'').replace('T',' ');
}
function sourceNote(a,k){
  const m=a.field_sources?.[k];
  if(!m)return '';
  const link=/^https:\/\/[^ <>"']+$/.test(m.url||'')?`<a target="_blank" href="${esc(m.url)}" rel="noopener noreferrer">查看原始资料 ↗</a>`:'';
  if(m.origin==='recording')return `<span class="sourceLabel local" title="${esc(m.quote)}">录音文件</span>`;
  const played=(m.turns||[]).map(t=>jumpTo(a,t)).join('');
  const checked=m.checked_at?`<small>查询于 ${esc(showDate(m.checked_at).slice(0,16))}</small>`:'';
  return `<details class="factSource"><summary>${esc(m.label||'外部查证')}</summary><div class="trace">
    ${m.subject?`<b>${esc(m.subject)}</b>`:''}<p>${esc(m.quote)}</p>
    <div class="row wrap">${link}${played}${checked}</div></div></details>`;
}
function sourceLegend(){
  return `<div class="originKey" aria-label="字段颜色说明">
    <span>通话与录音信息</span>
    <span class="lookupVal">外部查证补全</span>
    <span class="pendingKey">待核实</span>
  </div>`
}
function contactStrip(a){
  return `<div class="contactStrip readClass">${['phone','call_time'].map(k=>{
    if(!a.sql[k])return '';
    const file=a.field_sources?.[k]?.origin==='recording';
    const title=k==='phone'?(file?'录音号码':'联系电话'):'通话时间';
    return `<div><small>${title}</small><span class="num">${k==='phone'?dial(a.sql[k]):esc(showDate(a.sql[k]))}</span></div>`
  }).join('')}</div>`
}


function fieldGroups(d, focus) {
  const a=d.analysis,s=a.sql, hint=industryHint(a);
  const service=a.business.length===1&&a.business[0]===biz[2];
  const personal=a.client==='个人';
  const rows=[];
  const emptyReasons={
    company_name:service?'纯售后，无需生成企业线索':personal?'个人客户，抬头不适用':'未确认登记主体',
    industry:'未明确主营业务', contact_name:'未确认姓名或称呼',
    contact_title:'未确认职位', phone:'未确认联系号码', mendian:'未说明门店总数',
    shejishi:'未确认在岗人数',call_time:'未取得原通话开始时间',
    intent_level:service?'纯售后，不评定销售意向':'客户意向待核实',
    intent_reason:service?'纯售后，不适用':'尚未取得有效意向证据',
    demand_summary:'需求尚不清楚',next_action:'未确认后续安排'
  };
  // Keep the 15 SQL fields in a stable order across calls, even when values are missing.
  for(const [k,title] of Object.entries(titles).slice(0,15)){
    const origin=a.field_sources?.[k]?.origin;
    const empty=s[k]===null||s[k]===undefined||s[k]==='';
    const needs=Boolean(a.issues[k]);
    const source=a.resolved?.[k]?[]:a.proof[k]||[];
    const intentRef=k==='intent_level'&&source.length&&['medium','low'].includes(s.intent_level)
      ?intentHighlights(a.score)[0]?.turn:null;
    const id=k==='company_name'&&a.client==='企业'?focus:intentRef||source[0];
    let info='', value=empty?emptyReasons[k]||'暂无可靠信息':val(s[k]);
    if(k==='company_name' && needs && empty && a.facts.company_raw_name){
      value=`原称“${a.facts.company_raw_name}”，登记主体待核实`;
    }
    if(k==='call_time'&&!empty)value=showDate(s.call_time);
    if(k==='company_name'&&needs&&empty&&a.company.candidates?.length){
      info=`<details class="matched"><summary>企业库候选 · ${a.company.candidates.length} 家</summary>${a.company.candidates.map(x=>`<div>${esc(x)}</div>`).join('')}</details>`
    }
    if(k==='mendian'&&empty&&a.client==='企业'&&!service){
      value=!s.company_name?'需先核实经营主体，再确认该主体的门店总数':'暂无能证明该企业在营门店总数的资料';
    }
    if(k==='industry'&&hint){
      value=hint.label+'（建议值，尚未写入）';
      info=`<div class="row wrap">${hint.ids.map(t=>jumpTo(a,t)).join('')}${d.archived?'':'<button class="link sm" id="useHint">带入编辑</button>'}</div>`;
    }
    const pending = needs || (k==='industry' && hint);
    const label = k==='phone' && origin==='recording' ? '录音号码' : title;
    const text = k==='phone' && !empty ? dial(value) : esc(value);
    const showExternal = origin==='external' && !pending && !empty;
    const classes = ['field', pending?'toCheck':empty?'missingVal':''].filter(Boolean).join(' ');
    rows.push(`<div class="${classes}" data-field="${k}">
      <div><b title="${k}">${label}</b></div>
      <div>${showExternal?`<span class="lookupVal">${text}</span>`:text}
        ${origin ? sourceNote(a,k) : jumpTo(a,id)}${info}</div>
    </div>`);
  }
  const n=Object.values(s).filter(v=>v!==null&&v!==undefined&&v!=='').length;
  return `<div class="bar"><h2>已填 ${n} / 15 项</h2>${d.exportable?tag('可导出','green'):tag(service?'仅留档':'待核草稿','amber')}</div>
    ${sourceLegend()}
    ${d.exportable&&!d.archived&&s.company_name&&['industry','mendian','area','shejishi'].some(k=>!s[k]&&!a.overrides?.includes(k))?'<button id="supplement" class="link sm">按已保存的企业抬头补查缺失项</button>':''}
    ${rows.join('')}
    <details class="sqlFold"><summary>查看完整 JSON</summary><pre>${esc(JSON.stringify(s,null,2))}</pre></details>`
}

function buildReview(d){
  const a=d.analysis, c=a.company, s=a.sql, issues=a.issues;
  const personal=a.client==='个人', service=a.business.length===1&&a.business[0]===biz[2];
  const pending=Object.keys(issues).length>0;
  const raw=personal?null:c.company_raw_name;
  const refs=personal?a.proof.client||[]:a.proof.company_raw_name||[];
  const focus=refs.find(id=>{
    const text=a.turns.find(t=>t.id===id)?.text||'';
    return personal?/注册|营业执照|个人名义|个人购买/.test(text):raw&&text.includes(raw);
  })||refs[0];
  const labels={action:'客户行动',need:'业务需求',time:'时间计划',budget:'预算',scale:'使用规模'};
  const actionNames={web_fetch:'网页读取',web_search:'网页搜索',get_company_by_query:'企业检索',get_company_registration_info:'工商核验'};
  const links=(c.references||[]).filter(x=>/^https?:\/\/[^ <>"']+$/.test(x)).map((url,i)=>`<a rel="noopener noreferrer" target="_blank" href="${esc(url)}">来源 ${i+1} ↗</a>`);
  const last=d.history.find(h=>!h.undone);
  const signals=a.score.evidence||[];
  const sample=intentHighlights(a.score);
  const isEdited=a.resolved?.intent_level||a.resolved?.intent_reason||a.resolved?.role;
  const problem=issues.company_name||issues.client||issues.business;
  const proofCompany=`<details class="fold"><summary>核验依据</summary>
    <div class="evidenceBody">
    <p>${esc(c.reason)}</p>
    ${a.company_confirmation?`<div class="row wrap">销售核对 ${jumpTo(a,a.company_confirmation.question)} 客户确认 ${jumpTo(a,a.company_confirmation.answer)}</div>`:''}
    ${c.follow_up?`<p>可追问“${esc(c.follow_up)}”</p>`:''}
    ${c.binding?`<p>${esc(c.binding.quote)}</p>`:''}
    ${(c.matches||[]).length?`<p>名称库　${c.matches.map(m=>`${esc(m.term)}（${esc(m.match)}）`).join('、')}</p>`:''}
    <div class="row wrap">${[...new Set((c.tools||[]).map(v=>tag((actionNames[v.name]||v.name)+(v.status==='completed'?' · 已调用':' · 失败'),v.status==='completed'?'':'amber')))].join('')}${links.join(' ')}</div>
    <div class="row wrap">${evidence(refs)}</div></div></details>`;
  const company=`<section class="reviewBlock ${problem?'attention':''}">
   <div class="bar"><h2>${problem?esc(problem):'客户信息'}</h2>${jumpTo(a,focus)}</div>
   <div class="profile readClass">
     ${[['客户类型',a.unregistered?'未注册工作室':a.client],['业务类型',a.business.join('、')],['地区',s.area]].map(([k,v])=>`<div><small>${k}</small><p>${esc(v||'未确认')}</p></div>`).join('')}
   </div>
   ${contactStrip(a)}
   <div class="stack editClass">
    <div class="pair"><label>客户类型<select data-patch="client" id="f-client">${opts(clientTypes,a.client)}</select></label>
    <label>业务类型<select data-patch="business" id="f-business">${opts(biz,a.business.find(b=>b!==biz[2])||biz[2])}</select></label></div>
    <label class="tick" id="mixedLabel"><input type="checkbox" id="mixed" ${a.business.includes(biz[2])?'checked':''}>同时涉及售后服务</label>
   </div>
   <div class="readFirm">${personal||service?`<p class="sub">${service?'纯售后通话，无需生成销售线索。':'按个人名义对接，无需填写企业抬头。'}</p>`:`<p class="${a.field_sources?.company_name?'lookupVal':''}">${esc(s.company_name||raw||'企业抬头未确认')}</p>${sourceNote(a,'company_name')}`}</div>
   <div id="firm" class="editFirm stack">
    ${raw?`<p class="muted">通话原称“${esc(raw)}”${!s.company_name?'，请核对本次申请单位的登记全称。':''}</p>`:''}
    <input id="f-company_name" data-patch="company_name" aria-label="企业全称" value="${esc(s.company_name)}" placeholder="填写已确认的登记全称">
    ${c.candidates?.length?`<details class="fold candidates"><summary>查看 ${c.candidates.length} 个候选企业</summary><p class="tiny">核实归属后点击填入</p>${c.candidates.map(x=>`<button class="choice" data-candidate="${esc(x)}">${esc(x)}${icon('right')}</button>`).join('')}</details>`:''}
   </div>
   ${['industry','mendian','shejishi'].some(k=>a.field_sources?.[k])?`<div class="miniSources readClass">${['industry','mendian','shejishi'].filter(k=>a.field_sources?.[k]).map(k=>`<div><span class="sub">${titles[k]}</span> <b class="lookupVal">${esc(s[k])}</b> ${sourceNote(a,k)}</div>`).join('')}</div>`:''}
   ${proofCompany}</section>`;
  const intent=`<section id="intentBox" class="reviewBlock ${issues.intent_level||issues.role?'attention':''}">
   <div class="bar"><h2>${esc(issues.intent_level||issues.role||'意向依据')}</h2></div>
   <div class="readIntent">
    ${isEdited||!sample.length?`<p>${esc(s.intent_reason||'尚未取得明确的客户表态')}</p>`:
       sample.map(v=>`<button class="quoteRow" data-cite="${esc(v.turn)}"><span>${signalLabel[v.kind]||'客户原话'}</span><span class="quoteTxt">${esc(v.quote)}</span><span class="jump">${icon(d.audio?'play':'doc')}${d.audio?tm(a.turns.find(t=>t.id===v.turn)?.start||0):'原文'}</span></button>`).join('')}
   </div>
   <div class="editIntent stack">
    <div class="segmented" id="grade">${Object.entries(names).map(([k,v])=>`<button class="${s.intent_level===k?'active':''}" data-level="${k}">${v}</button>`).join('')}</div>
    ${inputs('intent_reason','判断依据')}
   </div>
   <details class="fold"><summary>评分明细与原话</summary>
   <div class="evidenceBody">
    <b>AI 评分　${a.score.intent_score==null?'待核实':a.score.intent_score+' / 100'}</b>
    ${sample[0]?.kind==='decline'?'<p>客户明确拒绝本次机会，最终计 0 分。下方保留原始分项。</p>':''}
    <div class="meters">${Object.entries(a.score.breakdown).map(([k,v])=>`<div>${labels[k]}<b>${v}</b></div>`).join('')}</div>
    ${signals.map(v=>`<p>${evidence([v.turn])} ${esc(v.quote)}</p>`).join('')}
    <p>当前证据分　${Object.entries(a.confidence).map(([k,v])=>titles[k]+' '+v).join('　')}</p>
    <p>AI 初始意向　${esc(val(d.original.intent_level))}　·　初始综合证据分 ${d.original.confidence_score}</p>
   </div></details></section>`;
  const summary=`<section class="reviewBlock summaryBlock">
   ${['demand_summary','next_action'].map(k=>`<div class="readSummary"><div class="bar"><h2>${titles[k]}</h2>${jumpTo(a,a.proof[k]?.[0])}</div>
     <p>${esc(s[k]||'未提及')}</p></div><div class="editSummary">${inputs(k)}</div>`).join('')}
    <details class="editSummary more"><summary>联系人和业务信息</summary><div class="moreGrid">${['industry','area','contact_name','contact_title','phone','mendian','shejishi','call_time'].map(k=>inputs(k)).join('')}</div></details></section>`;
  const blocks=problem?[company,summary,intent]:issues.intent_level||issues.role?[intent,summary,company]:[summary,intent,company];
  const log=d.history.map(h=>`<div class="box"><div class="bar"><b>${esc(h.reviewer)}</b>${h.undone?tag('已撤销'):''}<small>${when(h.stamp)}</small></div><p>${esc(h.note)||'已核对原值'}</p>
    ${Object.entries(h.delta).map(([k,[v,w]])=>`<div class="sub">${esc(titles[k]||k)}　${esc(val(v))} → ${esc(val(w))}</div>`).join('')}</div>`).join('');
  const editParts=[issues.company_name?'firm':'',issues.business||issues.client?'class':'',issues.intent_level||issues.role?'intent':'',issues.conflict?'summary':''].filter(Boolean);
  return `<div class="tabs" id="detailTabs"><button class="active" data-tab="verify">${pending?'审核与订正':'分析结果'}</button><button data-tab="fields">SQL 线索</button><button data-tab="history">修改记录${d.history.length?' · '+d.history.length:''}</button>
   ${d.archived?'':`<button id="editMode" class="link sm">${icon('edit')}${pending?'编辑全部':'编辑结果'}</button>`}</div>
   <div class="scrollEdit"><div id="verify" data-parts="${d.archived?'':editParts.join(' ')}">
   ${issues.conflict||issues.draft||issues.role?`<div class="alert">${esc(a.conflicts.join('、')||issues.draft&&last?.note||issues.role||'请核对相关原话')} ${evidence(a.uncertain)}</div>`:''}
   ${blocks.join('')}</div>
   <div id="fields" hidden>${fieldGroups(d,focus)}</div>
   <div id="history" hidden class="stack">${last&&!d.archived?`<button id="undo">${icon('undo')}撤销上次订正（含同批次）</button>`:''}${log||'<p class="sub">尚无人工修改。</p>'}
   <details><summary>首次 AI 结果</summary><pre>${esc(JSON.stringify(d.original,null,2))}</pre></details></div>
   </div>
   ${d.archived?'':`<div class="save" ${pending?'':'hidden'}><div id="editError" class="error"></div>
    <textarea id="note" rows="2" aria-label="审核说明" placeholder="填写审核依据，证据不足可暂存待追问内容"></textarea>
    <div class="bar"><button class="bare sm" id="retry" ${last?'disabled':''}>重新分析</button><div class="actions"><button id="draft" class="sm">暂存</button><button class="main" id="save">${icon('check')}确认并下一条</button></div></div></div>`}`
}

function buildMedia(d) {
  return `<div class="transHead"><div class="bar"><h2>通话证据</h2><small>${d.analysis.turns.length} 段发言 · ${d.audio?'百炼转写':'文本导入'}</small></div>
 ${d.audio?`<audio id="player" preload="metadata" src="/api/calls/${d.id}/audio"></audio>
 <div class="deck"><div class="row"><button class="main" id="play" aria-label="播放或暂停">${icon('play')}</button><div class="grow track"><canvas id="wave"></canvas><div id="progress"></div><input id="seek" type="range" min="0" max="${d.duration}" step=".05" value="0" aria-label="录音位置"></div><button class="sm" id="speed">1×</button></div><div class="bar"><small id="elapsed" class="num">00:00 / ${tm(d.duration)}</small><div class="row"><button class="link sm" id="repeat">重听片段</button><button class="link sm" id="extend">前后 10 秒</button><button class="link sm" id="whole">连续播放</button></div></div></div>`:''}
 <div class="bar"><span class="tiny">${d.audio?'点击原话回放 · ':''}点击角色可修正</span><button id="jump" class="link sm">定位关键句</button></div></div>
 <div id="transcript">${d.analysis.turns.map(t=>`<div class="turn" id="turn-${t.id}"><div class="row"><button data-role="${t.id}" class="role ${t.speaker==='客户'?'customer':''}" ${d.archived?'disabled':''}>${t.speaker}</button><small class="num">${t.id}${t.start!=null?'　'+tm(t.start):''}</small>${d.analysis.uncertain.includes(t.id)?tag('归属待核','amber'):''}</div>
 <button class="speech" data-speech="${t.id}">${esc(t.text)}</button></div>`).join('')}</div>`
}


function focusTurn(id, play = false, expand = 0) {
  const t = active.analysis.turns.find(t => t.id === id);
  if (!t) return;
  currentTurn = t;
  $$('.turn.active').forEach(e => e.classList.remove('active'));
  const row = $('#turn-' + id);
  row.classList.add('active');
  const sc = $('#transcript');
  sc.scrollTop += row.getBoundingClientRect().top - sc.getBoundingClientRect().top - sc.clientHeight * .31;
  if (player && t.start != null) {
    player.pause();
    stopAt = Math.min(t.end + expand + .12, active.duration);
    player.currentTime = Math.max(0, t.start - expand - .1);
    if (play) player.play().catch(() => toast('浏览器未能播放该文件，请检查音频'))
  }
}

function bindPlayer() {
  player = $('#player');
  if (!player) return;
  const el = player;
  const seek = $('#seek');
  const d = active;
  $('#play').onclick = () => {
    if (el.paused) {
      if (stopAt && el.currentTime >= stopAt - .03) el.currentTime = Math.max(0, currentTurn.start - .1);
      el.play()
    } else el.pause()
  };
  el.onplay = () => $('#play').innerHTML = icon('pause');
  el.onpause = () => {
    if ($('#play')) $('#play').innerHTML = icon('play')
  };
  seek.oninput = () => {
    stopAt = null;
    el.currentTime = Number(seek.value)
  };
  el.ontimeupdate = () => {
    if (player !== el) return;
    if (stopAt && el.currentTime >= stopAt) el.pause();
    seek.value = el.currentTime;
    $('#elapsed').textContent = tm(el.currentTime) + ' / ' + tm(d.duration);
    $('#progress').style.width = Math.min(100, el.currentTime / d.duration * 100) + '%';
    if (!stopAt && !el.paused) {
      const t = d.analysis.turns.find(t => t.start <= el.currentTime && el.currentTime < t.end);
      if (t && t !== currentTurn) {
        currentTurn = t;
        $$('.turn.active').forEach(r => r.classList.remove('active'));
        $('#turn-' + t.id).classList.add('active')
      }
    }
  };
  $('#speed').onclick = () => {
    const rates = [1, 1.25, 1.5, 2, .75];
    el.playbackRate = rates[(rates.indexOf(el.playbackRate) + 1) % rates.length];
    $('#speed').textContent = el.playbackRate + '×'
  };
  $('#repeat').onclick = () => focusTurn(currentTurn.id, true);
  $('#extend').onclick = () => focusTurn(currentTurn.id, true, 10);
  $('#whole').onclick = () => {
    stopAt = null;
    el.play()
  };
  const canvas = $('#wave');
  (async () => {
    const response = await fetch(el.src);
    if (!response.ok) return;
    const blob = await response.arrayBuffer();
    if (player !== el) return;
    const ctx = new OfflineAudioContext(1, 1, 8000);
    const data = (await ctx.decodeAudioData(blob)).getChannelData(0);
    const w = canvas.width = 1200,
      h = canvas.height = 110,
      pen = canvas.getContext('2d');
    pen.fillStyle = '#8997da';
    const size = Math.ceil(data.length / (w / 7));
    for (let i = 0; i * size < data.length; i++) {
      let max = 0;
      for (let j = i * size; j < (i + 1) * size && j < data.length; j += 3) max = Math.max(max, Math.abs(data[j]));
      const amp = 4 + Math.min(1, Math.sqrt(max) * 1.45) * (h - 8);
      pen.fillRect(i * 7, (h - amp) / 2, 4.5, amp)
    }
  })().catch(() => canvas.hidden = true)
}

function wire(d) {
  const a = d.analysis,
    business = $('#f-business'),
    client = $('#f-client');
  const primary = (a.proof.company_raw_name || []).find(id => a.facts.company_raw_name && a.turns.find(t => t.id === id).text.includes(a.facts.company_raw_name));
  const intentRef = ['medium','low'].includes(a.sql.intent_level) && $('#intentBox .quoteRow')?.dataset.cite;
  const key = (a.issues.role && a.uncertain[0]) || (a.issues.company_name && (primary || a.proof.company_raw_name[0])) || intentRef || a.proof.intent_level[0] || a.turns[0]?.id;
  $('#jump').onclick = () => focusTurn(key);
  bindPlayer();
  focusTurn(key);
  $$('[data-speech],[data-cite]').forEach(b => b.onclick = () => focusTurn(b.dataset.speech || b.dataset.cite, true));
  $$('[data-role]').forEach(b => b.onclick = () => {
    focusReview();
    const id = b.dataset.role,
      roles = ['客户', '销售', '未知'],
      who = roles[(roles.indexOf(b.textContent) + 1) % 3];
    b.textContent = who;
    b.classList.toggle('customer', who === '客户');
    if (a.turns.find(t => t.id === id).speaker === who) delete draftRoles[id];
    else draftRoles[id] = who;
  });

  const verify=$('#verify'),edit=$('#editMode'),saveBar=$('.save'),pending=Object.keys(a.issues).length>0;
  let editing=false;
  function showTab(tab){
    $$('[data-tab]').forEach(x=>{
      x.classList.toggle('active',x.dataset.tab===tab);
      $('#'+x.dataset.tab).hidden=x.dataset.tab!==tab
    });
    if(edit)edit.hidden=tab!=='verify';
    if(saveBar)saveBar.hidden=tab!=='verify'||(!pending&&!editing);
    $('.scrollEdit').scrollTop=0
  }
  function enterEdit(){
    editing=true;
    verify.classList.add('editing');
    edit.innerHTML=icon('close')+'取消编辑';
    showTab('verify')
  }
  function focusReview(){
    if(!editing&&!pending)enterEdit();
    else if(verify.hidden)showTab('verify')
  }
  if(edit){
    edit.onclick=()=>{
      if(!editing)return enterEdit();
      // Revert field and speaker edits. Keep the recording at the same turn.

      draftRoles={};
      for(const t of a.turns){
        const r=$('[data-role="'+t.id+'"]');
        r.textContent=t.speaker;
        r.classList.toggle('customer',t.speaker==='客户')
      }
      $$('.editor [data-patch]').forEach(el=>{
        if(el.tagName==='SELECT'){
          const original=el.id==='f-client'?a.client:a.business.find(b=>b!==biz[2])||biz[2];
          el.value=original
        }else el.value=el.defaultValue
      });
      $('#mixed').checked=a.business.includes(biz[2]);
      $$('[data-level]').forEach(x=>x.classList.toggle('active',x.dataset.level===a.sql.intent_level));
      $('#note').value='';
      $('#editError').textContent='';
      editing=false;
      verify.classList.remove('editing');
      edit.innerHTML=icon('edit')+(pending?'编辑全部':'编辑结果');
      toggle();showTab('verify')
    }
  }
  if($('#supplement'))$('#supplement').onclick=async e=>{
    const button=e.currentTarget;
    if(editing){toast('请先保存或取消当前编辑');return}
    button.disabled=true;
    const label=button.textContent;
    button.textContent='正在查询企业资料…';
    try{
      const result=await api('calls/'+d.id+'/supplement',{version:d.version});
      toast(result.message);
      if(result.fields.length&&active===d&&!editing){
        const show=!$('#fields').hidden;
        await route();
        if(show)$('[data-tab=fields]').click()
      }
    }finally{button.disabled=false;button.textContent=label}
  };
  if($('#useHint'))$('#useHint').onclick=()=>{
    const hint=industryHint(a);
    enterEdit();$('.more').open=true;
    $('#f-industry').value=hint.label;
    $('#f-industry').focus()
  };
  $$('[data-tab]').forEach(b=>b.onclick=()=>showTab(b.dataset.tab));

  const toggle = () => {
    verify.classList.toggle('clientChanged',client.value!==a.client || business.value!==a.business[0]);
    $('#firm').hidden = client.value === '个人' || business.value === biz[2];
    $('#intentBox').hidden = business.value === biz[2];
    $('#mixedLabel').hidden = business.value === biz[2] || business.value === biz[3]
  };
  toggle();
  business.onchange = client.onchange = toggle;
  if (d.archived) {
    $$('.editor input,.editor select,.editor textarea,[data-level],[data-candidate]').forEach(x => x.disabled = true);
    return
  }
  $$('[data-candidate]').forEach(b => b.onclick = () => {
    $('#f-company_name').value = b.dataset.candidate;
    if (b.closest('details')) b.closest('details').open=false;
    $('#f-company_name').focus()
  });
  $$('[data-level]').forEach(b => b.onclick = () => {
    $$('[data-level]').forEach(x => x.classList.toggle('active', x === b));
    $('#f-intent_reason').value = a.sql.intent_level === b.dataset.level ? a.sql.intent_reason : '';
    $('#f-intent_reason').placeholder = '填写与新等级相符的依据，或使用下方审核说明'
  });
  $('#retry').onclick = () => pop('重新分析', '<p>重新请求语音识别、模型和相关工具。保留首次分析用于对照。</p>', '重新分析', async () => {
    await api('calls/' + d.id + '/retry', {});
    modal.close();
    location.hash = 'home'
  });
  if ($('#undo')) $('#undo').onclick = () => pop('撤销订正', '<p>将恢复本次操作前的结果。如果属于批量操作，同一批记录会一起恢复。</p>', '撤销', async () => {
    await api('undo', {
      batch: d.history.find(h => !h.undone).batch
    });
    modal.close();
    toast('已恢复上次操作前的结果');
    await route()
  });
  async function save(draft) {
    const patch = {};
    $('#editError').textContent = '';
    for (const el of $$('[data-patch]')) {
      const k = el.dataset.patch;
      if (k === 'company_name' && $('#firm').hidden) continue;
      if (k === 'business') {
        const tags = [el.value];
        if (!$('#mixedLabel').hidden && $('#mixed').checked) tags.push(biz[2]);
        if (tags.join() !== a.business.join()) patch.business = tags
      } else if (el.value.trim() !== String((k === 'client' ? a.client : a.sql[k]) || '').trim()) patch[k] = el.value.trim()
    }
    const grade = business.value===biz[2]?null:$('[data-level].active')?.dataset.level;
    if (grade && (grade !== a.sql.intent_level || a.issues.intent_level)) patch.intent_level = grade;
    if (!draft && a.issues.company_name && !$('#firm').hidden && $('#f-company_name').value.trim()) patch.company_name = $('#f-company_name').value.trim();
    if (!draft && a.issues.client && client.value !== '待确认') patch.client = client.value;
    const note = $('#note').value.trim();
    const item = {
      id: d.id,
      version: d.version,
      note,
      patch,
      roles: draftRoles
    };
    const button = draft ? $('#draft') : $('#save');
    button.disabled = true;
    try {
      await api('review', {
        items: [item],
        draft,
        reviewer: localStorage.reviewer
      });
      if (draft) {
        toast('已暂存，仍保留在审核队列');
        await route();
        return
      }
      toast('已校验并保存');
      const pending = (await api('calls')).find(r => r.status === states[2] && r.id !== d.id);
      location.hash = pending ? 'call/' + pending.id : section
    } finally {
      button.disabled = false
    }
  }
  $('#save').onclick = () => save(false);
  $('#draft').onclick = () => save(true);
}
async function detail(id, g) {
  const d = await api('calls/' + id);
  if (g !== generation) return;
  if (!d.analysis || d.status === states[0]) {
    location.hash = section;
    return
  }
  active = d;
  draftRoles = {};
  stopAt = null;
  currentTurn = null;
  const ids = matching().filter(r => r.intent || r.status === states[2] || r.business[0] === biz[2]).map(r => r.id),
    i = ids.indexOf(id);
  root.innerHTML = `<div class="bar detailTitle wrap"><div class="row grow"><button class="bare" id="back">${icon('back')}返回列表</button><h2 class="cut">${esc(d.title)}</h2>${badge(d.status)}${level(d)}${d.cached?tag('历史分析','blue'):''}</div>
 <div class="actions"><small>${d.call_time?"通话时间　"+esc(showDate(d.call_time)):when(d.created)+" 导入"}</small><button class="smallSquare" aria-label="上一条" id="earlier" ${i<=0?'disabled':''}>${icon('left')}</button><button class="smallSquare" aria-label="下一条" id="later" ${i<0||i===ids.length-1?'disabled':''}>${icon('right')}</button></div></div>
 <div class="workspace"><section class="panel recording">${buildMedia(d)}</section><section class="panel editor">${buildReview(d)}</section></div>`;
  $('#back').onclick = () => location.hash = section;
  $('#earlier').onclick = () => location.hash = 'call/' + ids[i - 1];
  $('#later').onclick = () => location.hash = 'call/' + ids[i + 1];
  wire(d)
}
async function route() {
  const g = ++generation;
  clearTimeout(poll);
  if (player) {
    player.pause();
    player = null
  }
  active = null;
  modal.close();
  window.scrollTo(0, 0);
  const [view, i] = location.hash.slice(1).split('/');
  if (view !== 'call') {
    const next = ['archive', 'review'].includes(view) ? view : 'home';
    if (section !== next) {
      selection.clear();
      filter = {};
      page = 0
    }
    section = next;
  }
  $$('#nav a').forEach(a => a.classList.toggle('active', a.hash === '#' + section));
  root.classList.toggle('detail', view === 'call');
  if (view === 'call') {
    await detail(i, g);
    return
  }
  rows = await api('calls' + (section === 'archive' ? '?archived=1' : ''));
  if (g !== generation) return;
  if (section === 'archive') $('#navcount').textContent = (await api('calls')).filter(r => r.status === states[2]).length;
  selection.clear();
  layout();
  if (rows.some(r => r.status === states[0])) poll = setTimeout(refresh, 1400)
}
window.addEventListener('hashchange', route);
config();
route();
