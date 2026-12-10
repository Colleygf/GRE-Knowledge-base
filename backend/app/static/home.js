import { api, clearSession, jsonOptions, requireUser, readSession } from './auth.js';
import { initializePractice, enterPracticeView } from './practice.js';
import { loadReview } from './review.js';
import { loadStats } from './stats.js';

const $ = id => document.getElementById(id);
let selected = null;
let documents = [];
let page = 1;

function message(value, error = false) {
  $('message').hidden = false;
  $('message').textContent = value;
  $('message').classList.toggle('error', error);
}

function text(parent, tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  parent.append(node);
  return node;
}

function action(fn) {
  return async event => {
    event?.preventDefault();
    const controls = [...document.querySelectorAll('button, input, textarea')];
    const previous = controls.map(control => control.disabled);
    controls.forEach(control => control.disabled = true);
    try { await fn(event); }
    catch (error) { message(error.message, true); }
    finally { controls.forEach((control, index) => control.disabled = previous[index]); }
  };
}

function showView() {
  const names = { overview: '学习概览', knowledge: '我的知识库', practice: '专项练习',
    history: '作答记录', review: '今日复习' };
  const view = Object.hasOwn(names, location.hash.slice(1)) ? location.hash.slice(1) : 'overview';
  for (const name of Object.keys(names)) $(name + '-view').hidden = name !== view;
  $('breadcrumb').textContent = names[view];
  document.title = `${names[view]} · 知因 GRE 学习助手`;
  document.querySelectorAll('[data-view]').forEach(link => {
    const active = link.dataset.view === view;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  enterPracticeView(view);
  if (view === 'review') void loadReview();
  if (view === 'overview') void loadStats();
}

function renderDocuments() {
  for (const [id, rows] of [['list', documents], ['recent', documents.slice(0, 3)]]) {
    $(id).replaceChildren();
    if (!rows.length) text($(id), 'p', '还没有资料，先导入一份学习笔记吧。').className = 'empty';
    for (const doc of rows) {
      const article = document.createElement('article');
      text(article, 'strong', doc.title);
      text(article, 'p', doc.source_ref).className = 'muted';
      const button = text(article, 'button', '查看资料 →');
      button.className = 'secondary';
      button.onclick = action(() => openDoc(doc.id));
      $(id).append(article);
    }
  }
  $('document-count').textContent = documents.length;
}

async function refresh(append = false) {
  const targetPage = append ? page + 1 : 1;
  const rows = await api(`/documents?page=${targetPage}&size=20`);
  documents = append ? [...documents, ...rows] : rows;
  page = targetPage;
  $('load-more').hidden = rows.length < 20;
  renderDocuments();
}

async function openDoc(id) {
  const doc = await api(`/documents/${id}`);
  selected = id;
  location.hash = 'knowledge';
  showView();
  $('detail').replaceChildren();
  $('detail').className = '';
  text($('detail'), 'p', `V${doc.version} · ${doc.chunks.length}个片段 · ${doc.parse_status === 'ready' ? '已解析' : '等待解析'}`).className = 'detail-summary';
  text($('detail'), 'small', '版本记录：' + doc.versions.map(version => `V${version.version}`).join('、'));
  for (const chunk of doc.chunks) {
    const article = document.createElement('article');
    text(article, 'small', `第${chunk.locator.paragraph}段 · 字符${chunk.locator.start}—${chunk.locator.end}`);
    text(article, 'p', chunk.content);
    $('detail').append(article);
  }
  $('edit').hidden = false;
  $('edit-title').value = doc.title;
  $('edit-source').value = doc.source_ref;
  const paragraphs = new Map();
  for (const chunk of doc.chunks) {
    paragraphs.set(chunk.locator.paragraph, (paragraphs.get(chunk.locator.paragraph) || '') + chunk.content);
  }
  $('edit-content').value = [...paragraphs.values()].join('\n');
}

$('logout').onclick = action(async () => {
  // Only clear the local token after the server has revoked the session.
  await api('/auth/logout', { method: 'POST' });
  clearSession();
  location.replace('/login');
});

$('upload').onsubmit = action(async () => {
  const form = new FormData();
  form.set('title', $('title').value);
  form.set('source_ref', $('source').value);
  form.set('file', $('file').files[0]);
  const doc = await api('/documents', { method: 'POST', body: form });
  await refresh();
  await openDoc(doc.id);
  message('上传成功，原文和段落已保存。');
});

$('refresh').onclick = action(() => refresh());
$('load-more').onclick = action(() => refresh(true));
$('search').onsubmit = action(async () => {
  const hits = await api('/knowledge/search?q=' + encodeURIComponent($('query').value));
  $('results').replaceChildren();
  if (!hits.length) text($('results'), 'p', '现有资料中没有找到匹配原文，试试其他关键词。').className = 'empty';
  for (const hit of hits) {
    const article = document.createElement('article');
    const button = text(article, 'button', `${hit.title} · V${hit.version} · 第${hit.locator.paragraph}段`);
    button.className = 'secondary';
    button.onclick = action(() => openDoc(hit.document_id));
    text(article, 'p', hit.content);
    $('results').append(article);
  }
  message(`找到${hits.length}个原文片段。`);
});

$('edit').onsubmit = action(async () => {
  await api(`/documents/${selected}`, jsonOptions('PATCH', {
    title: $('edit-title').value, source_ref: $('edit-source').value, content: $('edit-content').value,
  }));
  await refresh();
  await openDoc(selected);
  $('results').replaceChildren();
  message('新版本已保存，后续检索使用最新解析成功版本。');
});

$('delete').onclick = action(async () => {
  if (!confirm('确认删除这份资料及其原文？')) return;
  await api(`/documents/${selected}`, { method: 'DELETE' });
  selected = null;
  $('edit').hidden = true;
  $('edit-content').value = '';
  $('detail').textContent = '资料已删除。';
  $('results').replaceChildren();
  await refresh();
  message('资料已删除，无法继续访问或检索。');
});

$('download').onclick = action(async () => {
  const response = await fetch(`/api/v1/documents/${selected}/download`, {
    headers: { Authorization: `Bearer ${readSession()}` }, cache: 'no-store',
  });
  if (response.status === 401) {
    clearSession(); location.replace('/login?expired=1'); return;
  }
  if (!response.ok) throw new Error('下载失败，请刷新资料状态。');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = `${$('edit-title').value || 'knowledge'}.txt`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

window.addEventListener('hashchange', showView);
$('generate-review').onclick = () => loadReview(true);
initializePractice(message);
window.addEventListener('pageshow', event => {
  // Re-check a page restored from the browser back/forward cache.
  if (event.persisted) location.reload();
});

try {
  const user = await requireUser();
  if (user) {
    $('who').textContent = user.display_name;
    $('avatar').textContent = user.display_name[0];
    $('greeting').textContent = `${user.display_name}，欢迎回来`;
    $('today').textContent = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'long', timeZone: 'Asia/Shanghai' }).format(new Date());
    $('daily-limit').textContent = user.daily_limit;
    $('plan-status').textContent = user.paused ? '已暂停' : '未暂停';
    showView();
    $('loading').hidden = true;
    $('app').hidden = false;
    await refresh();
  }
} catch (error) {
  if ($('app').hidden) {
    $('loading').replaceChildren();
    text($('loading'), 'p', '暂时无法验证登录状态，请检查网络后重试。');
    const retry = text($('loading'), 'button', '重新加载');
    retry.onclick = () => location.reload();
  } else message(error.message, true);
}
