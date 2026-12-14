import { api, jsonOptions, readSession } from './auth.js';
import { locatorText } from './document-import.js';

const $ = id => document.getElementById(id);
let sourcePage = 0;
let historyPage = 0;
let currentId = null;
let pending = null;
let busy = false;
let notify;

function add(parent, tag, text = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.style.overflowWrap = 'anywhere';
  parent.append(node);
  return node;
}

async function sources(more = false) {
  const selected = new Set([...$('qa-sources').selectedOptions].map(option => option.value));
  const next = more ? sourcePage+1 : 1;
  const rows = await api(`/qa/sources?page=${next}&size=100`);
  if (!more) $('qa-sources').replaceChildren();
  for (const doc of rows) {
    const option = add($('qa-sources'), 'option', `${doc.visibility === 'public' ? '公共' : '本人'} · ${doc.title} · V${doc.version}`);
    option.value = doc.id;
    option.selected = selected.has(doc.id);
  }
  sourcePage = next;
  $('qa-more-sources').hidden = rows.length < 100;
  $('qa-empty-sources').hidden = $('qa-sources').options.length > 0;
}

async function download(recordId, citation, button) {
  button.disabled = true;
  try {
    const response = await fetch(`/api/v1/qa/${recordId}/citations/${citation.ordinal}/download`, {
      headers: {Authorization: `Bearer ${readSession()}`}, cache: 'no-store',
    });
    if (!response.ok) throw new Error('引用来源已不可访问，请刷新问答记录。');
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = `${citation.title}-V${citation.version}.${citation.format}`.replace(/[\\/:*?"<>|]/g, '_');
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) { notify(error.message, true); }
  finally { button.disabled = false; }
}

function show(record) {
  currentId = record.id;
  const root = $('qa-result');
  root.replaceChildren();
  add(root, 'h3', record.question);
  if (!record.content_available) {
    add(root, 'p', '所选来源已删除、撤回或不可访问，回答和引用已隐藏。');
    return;
  }
  const states = {completed: '回答已生成，请结合引用核对', insufficient: '资料依据不足', failed: '本次问答未完成'};
  add(root, 'strong', states[record.status] || '正在处理');
  const answer = add(root, 'p', record.answer || '');
  answer.style.whiteSpace = 'pre-wrap';
  answer.style.overflowWrap = 'anywhere';
  for (const citation of record.citations) {
    const box = add(root, 'article');
    add(box, 'h4', `[${citation.ordinal}] ${citation.title} · V${citation.version}`);
    if (citation.source_ref) add(box, 'p', citation.source_ref);
    add(box, 'small', locatorText(citation.locator));
    const quote = add(box, 'blockquote', citation.quote);
    quote.style.overflowWrap = 'anywhere';
    const button = add(box, 'button', '下载引用版本');
    button.className = 'secondary';
    button.type = 'button';
    button.onclick = () => download(record.id, citation, button);
  }
  if (record.model_version) add(root, 'small', `模型：${record.model_version} · ${record.prompt_version}`);
}

async function history(more = false) {
  const next = more ? historyPage+1 : 1;
  const records = await api(`/qa?page=${next}&size=20`);
  if (!more) $('qa-history').replaceChildren();
  if (!records.length && !more) add($('qa-history'), 'p', '还没有问答记录。');
  for (const record of records) {
    const row = add($('qa-history'), 'article');
    add(row, 'p', record.question);
    const button = add(row, 'button', '查看问答');
    button.className = 'secondary';
    button.type = 'button';
    button.onclick = async () => {
      button.disabled = true;
      try { show(await api(`/qa/${record.id}`)); }
      catch (error) { notify(error.message, true); }
      finally { button.disabled = false; }
    };
  }
  historyPage = next;
  $('qa-more-history').hidden = records.length < 20;
}

export async function enterQA() {
  if (busy) return;
  $('qa-status').textContent = '正在读取资料和问答记录…';
  $('qa-result').replaceChildren();
  try {
    await Promise.all([sources(), history()]);
    if (currentId) show(await api(`/qa/${currentId}`));
    $('qa-status').textContent = '';
  } catch (error) { $('qa-status').textContent = error.message; }
}

export function initializeQA(message) {
  notify = message;
  $('qa-more-sources').onclick = () => sources(true).catch(error => notify(error.message, true));
  $('qa-more-history').onclick = () => history(true).catch(error => notify(error.message, true));
  $('qa-refresh').onclick = enterQA;
  $('qa-form').onsubmit = async event => {
    event.preventDefault();
    if (busy) return;
    const question = $('qa-question').value.trim();
    const document_ids = [...$('qa-sources').selectedOptions].map(option => option.value).sort();
    if (!question || !document_ids.length || document_ids.length > 10) {
      $('qa-status').textContent = '请填写问题，并选择1至10份已解析成功的资料。';
      return;
    }
    const signature = JSON.stringify({question, document_ids});
    if (!pending || pending.signature !== signature) pending = {signature, payload: {question, document_ids, request_key: crypto.randomUUID()}};
    busy = true;
    $('qa-submit').disabled = true;
    $('qa-status').textContent = '正在检索原文并请求AI回答，请稍候…';
    try {
      const record = await api('/qa', {...jsonOptions('POST', pending.payload), signal: AbortSignal.timeout(30000)});
      show(record);
      if (record.status === 'failed') pending = null;
      await history();
      $('qa-status').textContent = record.status === 'completed' ? '回答已保存，请核对原文引用。' : record.status === 'insufficient' ? '未找到足够依据，已记录本次提问。' : '本次AI调用失败，可稍后重新提问。';
    } catch (error) {
      $('qa-status').textContent = error.name === 'TimeoutError' ? '请求尚未完成，可查看历史记录或重试同一问题，避免重复生成。' : error.message;
    } finally {
      busy = false;
      $('qa-submit').disabled = false;
    }
  };
}
