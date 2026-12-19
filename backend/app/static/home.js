import { api, clearSession, jsonOptions, requireUser, readSession } from './auth.js';
import { initializePractice, enterPracticeView } from './practice.js';
import { loadReview } from './review.js';
import { loadStats } from './stats.js';
import { locatorText, showImportStatus } from './document-import.js';
import { initializeQA, enterQA } from './qa.js';
import { initializeVocabulary, enterVocabulary } from './vocabulary.js';
import { initializeKnowledgePoints, enterKnowledgePoints, mountPointCreate } from './knowledge-points.js';
import { loadLearningSettings } from './learning-settings.js';
import { loadLearningReports } from './learning-reports.js';
import { mountDataManagement } from './data-management.js';
import { mountLabels } from './document-labels.js';
import { mountFeedback, loadFeedback } from './feedback.js';
import { loadReviewReminder } from './review-reminder.js';

const $ = id => document.getElementById(id);
let selected = null;
let selectedText = '';
let documents = [];
let page = 1;
let selectedFormat = 'txt';
let selectedVersion = null;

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
    history: '作答记录', review: '今日复习', qa: '知识问答', vocabulary: '词汇学习',
    settings: '学习设置', reports: '学习报告' };
  const [section, query = ''] = location.hash.slice(1).split('?');
  const view = Object.hasOwn(names, section) ? section : 'overview';
  for (const name of Object.keys(names)) $(name + '-view').hidden = name !== view;
  $('breadcrumb').textContent = names[view];
  document.title = `${names[view]} · 知因 GRE 学习助手`;
  document.querySelectorAll('[data-view]').forEach(link => {
    const active = link.dataset.view === view;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  enterPracticeView(view, new URLSearchParams(query).get('attempt'));
  if (view === 'review') void loadReview();
  if (view === 'overview') {
    void loadStats();
    void loadReviewReminder();
  }
  if (view === 'qa') void enterQA();
  if (view === 'vocabulary') void enterVocabulary();
  if (view === 'knowledge') void enterKnowledgePoints();
  if (view === 'settings') {
    void loadLearningSettings();
    void loadFeedback();
  }
  if (view === 'reports') void loadLearningReports();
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
  if (selected === id && selectedVersion !== doc.version) $('results').replaceChildren();
  selected = id;
  selectedVersion = doc.version;
  selectedFormat = doc.format || 'txt';
  location.hash = 'knowledge';
  showView();
  $('detail').replaceChildren();
  $('detail').className = '';
  text($('detail'), 'p', `${doc.version ? '当前 V' + doc.version : '暂无可检索版本'} · ${doc.chunks.length}个片段`).className = 'detail-summary';
  showImportStatus($('detail'), doc, () => openDoc(id), message);
  if (doc.metadata_history?.length > 1) {
    const changes = text($('detail'), 'details', '');
    text(changes, 'summary', '标题与来源修订');
    const history = text(changes, 'ul', '');
    for (const revision of doc.metadata_history.toReversed()) {
      text(history, 'li', `第 ${revision.revision} 版 · ${revision.title} · ${revision.source_ref}`);
    }
  }
  let labels = {};
  try { labels = await api(`/documents/${id}/labels`); }
  catch (error) { text($('detail'), 'p', `标签读取失败：${error.message}`); }
  mountLabels($('detail'), id, null, labels.document || []);
  const rebuild = text($('detail'), 'button', '重建检索索引');
  rebuild.type = 'button'; rebuild.className = 'secondary';
  const indexStatus = text($('detail'), 'p', `词面向量索引：${{ready:'已就绪',pending:'等待首次检索或手动构建',failed:'构建失败，可重试'}[doc.vector_index_status] || doc.vector_index_status}`);
  indexStatus.setAttribute('role', 'status');
  rebuild.onclick = async () => {
    rebuild.disabled = true; indexStatus.textContent = '正在重建检索索引…';
    try { await api(`/documents/${id}/index/rebuild`, {method:'POST'}); indexStatus.textContent = '检索索引已重建，采用当前生效版本。'; }
    catch (error) { indexStatus.textContent = error.message; }
    finally { rebuild.disabled = false; }
  };
  for (const chunk of doc.chunks) {
    const article = document.createElement('article');
    text(article, 'small', `${locatorText(chunk.locator)} · 字符${chunk.locator.start}—${chunk.locator.end}`);
    text(article, 'p', chunk.content);
    if (doc.visibility === 'private' && ['draft', 'published'].includes(doc.status)) mountPointCreate(article, chunk.id);
    mountLabels(article, id, chunk.id, labels[chunk.id] || []);
    $('detail').append(article);
  }
  $('edit').hidden = false;
  $('edit-title').value = doc.title;
  $('edit-source').value = doc.source_ref;
  $('edit-content').required = Boolean(doc.version);
  $('edit-content').readOnly = !doc.version;
  $('upload-version').hidden = false;
  const paragraphs = new Map();
  for (const chunk of doc.chunks) {
    const key = `${chunk.locator.page || 0}:${chunk.locator.paragraph}`;
    paragraphs.set(key, (paragraphs.get(key) || '') + chunk.content);
  }
  selectedText = [...paragraphs.values()].join('\n');
  $('edit-content').value = selectedText;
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
  let doc;
  try { doc = await api('/documents', { method: 'POST', body: form }); }
  catch (error) {
    if (error.code !== 'DUPLICATE_DOCUMENT') throw error;
    if (!confirm(error.message)) { message('已取消重复导入。'); return; }
    form.set('confirm_duplicate', 'true');
    doc = await api('/documents', {method:'POST', body:form});
  }
  await refresh();
  await openDoc(doc.id);
  message(doc.latest_parse_status === 'ready' ? '上传成功，原文和段落已保存。' : '原文件已保存，已进入后台解析队列。');
});

$('upload-version').onsubmit = action(async () => {
  if (!selected) return;
  const form = new FormData();
  form.set('file', $('version-file').files[0]);
  await api(`/documents/${selected}/versions`, {method: 'POST', body: form});
  $('results').replaceChildren();
  await refresh();
  await openDoc(selected);
  $('version-file').value = '';
  message('新版本已保存，解析成功后自动用于检索。');
});

$('refresh').onclick = action(() => refresh());
$('load-more').onclick = action(() => refresh(true));
$('search').onsubmit = action(async () => {
  const result = await api('/knowledge/retrieval?q=' + encodeURIComponent($('query').value) + '&mode=' + $('retrieval-mode').value);
  const hits = result.items;
  $('results').replaceChildren();
  if (!hits.length) text($('results'), 'p', '现有资料中没有找到匹配原文，试试其他关键词。').className = 'empty';
  for (const hit of hits) {
    const article = document.createElement('article');
    const button = text(article, hit.visibility === 'private' ? 'button' : 'strong', `${hit.source_title} · V${hit.version} · ${locatorText(hit.locator)}`);
    button.className = 'secondary';
    if (hit.visibility === 'private') button.onclick = action(() => openDoc(hit.document_id));
    text(article, 'p', hit.content);
    $('results').append(article);
  }
  message(`找到${hits.length}个原文片段。${result.scope_truncated ? '资料范围较大，本次仅检索部分资料。' : ''}${result.failed_document_ids.length ? '部分向量索引失败，可切换关键词检索。' : ''}`);
});

$('edit').onsubmit = action(async () => {
  const content = $('edit-content').value;
  const changedText = content !== selectedText;
  await api(`/documents/${selected}`, jsonOptions('PATCH', {
    title: $('edit-title').value, source_ref: $('edit-source').value,
    ...(changedText ? {content} : {}),
  }));
  await refresh();
  await openDoc(selected);
  $('results').replaceChildren();
  message(changedText ? '正文新版本已保存。' : '标题和来源已保存。');
});

$('delete').onclick = action(async () => {
  if (!confirm('确认删除这份资料及其原文？')) return;
  await api(`/documents/${selected}`, { method: 'DELETE' });
  selected = null;
  $('edit').hidden = true;
  $('upload-version').hidden = true;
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
  link.download = `${$('edit-title').value || 'knowledge'}.${selectedFormat}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

window.addEventListener('hashchange', showView);
$('generate-review').onclick = () => loadReview(true);
initializePractice(message);
initializeQA(message);
initializeVocabulary();
initializeKnowledgePoints();
mountDataManagement($('data-management-container'));
document.addEventListener('learning-settings-saved', event => {
  const user = event.detail;
  $('who').textContent = user.display_name;
  $('avatar').textContent = user.display_name[0];
  $('greeting').textContent = `${user.display_name}，欢迎回来`;
  $('daily-limit').textContent = user.daily_limit;
  $('plan-status').textContent = user.paused ? '已暂停' : '未暂停';
  if (user.paused) $('review-reminder').hidden = true;
});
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
    $('admin-link').hidden = !['admin', 'reviewer', 'editor'].includes(user.role);
    mountFeedback();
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
