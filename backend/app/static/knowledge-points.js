import { api, jsonOptions } from './auth.js';
import { locatorText } from './document-import.js';

const $ = id => document.getElementById(id);
let page = 0;
let query = '';
let busy = false;

export function pointText(parent, tag, value = '') {
  const node = document.createElement(tag);
  node.textContent = value;
  node.style.overflowWrap = 'anywhere';
  parent.append(node);
  return node;
}

export function showPoint(root, point) {
  pointText(root, 'h4', point.name);
  pointText(root, 'p', point.description);
  pointText(root, 'small', `${point.source_title} · V${point.version} · ${locatorText(point.locator)}`);
  pointText(root, 'blockquote', point.quote);
}

async function catalog(more = false) {
  if (busy) return;
  busy = true;
  $('point-search-button').disabled = true;
  $('point-more').disabled = true;
  $('point-status').textContent = '正在加载知识点…';
  const next = more ? page+1 : 1;
  if (!more) { query = $('point-query').value.trim(); $('point-list').replaceChildren(); $('point-more').hidden = true; }
  try {
    const rows = await api(`/knowledge-points?q=${encodeURIComponent(query)}&page=${next}&size=20`, {signal:AbortSignal.timeout(15000)});
    for (const row of rows) {
      const box = pointText($('point-list'), 'article');
      const details = pointText(box, 'details');
      pointText(details, 'summary', `${row.name} · ${row.source_title} V${row.version}`);
      showPoint(details, row);
      if (row.can_retire) {
        const retire = pointText(details, 'button', '停用知识点');
        retire.type = 'button'; retire.className = 'secondary';
        retire.onclick = async () => {
          retire.disabled = true;
          try { await api(`/knowledge-points/${row.id}/retire`, {method:'POST'}); await catalog(); }
          catch (error) { $('point-status').textContent = error.message; retire.disabled = false; }
        };
      }
    }
    page = next;
    $('point-more').hidden = rows.length < 20;
    $('point-status').textContent = $('point-list').children.length ? '知识点固定引用原片段；停用不删除既有错因关联。' : '暂无匹配知识点。打开下方资料片段，可整理自己的知识点。';
  } catch (error) { $('point-list').replaceChildren(); $('point-status').textContent = error.message; }
  finally { busy = false; $('point-search-button').disabled = false; $('point-more').disabled = false; }
}

export function mountPointCreate(parent, chunkId) {
  const details = pointText(parent, 'details');
  details.className = 'point-create';
  pointText(details, 'summary', '从此片段整理知识点');
  const form = pointText(details, 'form');
  const name = pointText(pointText(form, 'label', '知识点名称'), 'input');
  name.required = true; name.maxLength = 150;
  const description = pointText(pointText(form, 'label', '自己的理解'), 'textarea');
  description.required = true; description.maxLength = 3000;
  const button = pointText(form, 'button', '保存知识点');
  const status = pointText(form, 'p'); status.setAttribute('role', 'status');
  let pending = null;
  form.onsubmit = async event => {
    event.preventDefault(); event.stopPropagation();
    const content = {chunk_id:chunkId, name:name.value.trim(), description:description.value.trim()};
    const signature = JSON.stringify(content);
    if (!pending || pending.signature !== signature) pending = {signature, key:crypto.randomUUID()};
    button.disabled = true; name.disabled = true; description.disabled = true;
    status.textContent = '正在保存…';
    try {
      const point = await api('/knowledge-points', jsonOptions('POST', {...content, request_key:pending.key}));
      status.textContent = point.selectable ? '知识点已保存，可在确认错因时关联。' : '知识点已保存为旧版或已停用，请刷新资料整理新版后再关联。';
      await catalog();
    } catch (error) { status.textContent = error.message; button.disabled = false; name.disabled = false; description.disabled = false; }
  };
}

export function initializeKnowledgePoints() {
  $('point-search').onsubmit = event => { event.preventDefault(); void catalog(); };
  $('point-more').onclick = () => catalog(true);
}

export function enterKnowledgePoints() { return catalog(); }
