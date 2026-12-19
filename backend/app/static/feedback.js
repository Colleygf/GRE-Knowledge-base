import { api, jsonOptions } from './auth.js';

const $ = id => document.getElementById(id);

export function renderFeedbackRows(root, rows) {
  root.replaceChildren();
  if (!rows.length) root.textContent = '暂无反馈记录。';
  for (const ticket of rows) {
    const item = document.createElement('article');
    const description = document.createElement('p');
    description.textContent = ticket.content;
    description.style.overflowWrap = 'anywhere';
    item.append(description);
    if (ticket.shared_excerpt !== null) {
      const excerpt = document.createElement('blockquote');
      excerpt.textContent = ticket.shared_excerpt;
      excerpt.style.overflowWrap = 'anywhere';
      item.append(excerpt);
    }
    const time = document.createElement('small');
    time.textContent = new Intl.DateTimeFormat('zh-CN', {dateStyle:'medium',timeStyle:'short'}).format(new Date(ticket.created_at));
    item.append(time);
    root.append(item);
  }
}

export async function loadFeedback() {
  try {
    renderFeedbackRows($('feedback-history'), await api('/feedback'));
  } catch (error) {
    $('feedback-history').textContent = error.message;
  }
}

export function mountFeedback() {
  const form = $('feedback-form');
  const docs = $('feedback-documents');
  const selector = $('feedback-chunks');
  const text = $('feedback-source');
  const consent = $('feedback-consent');
  const selectionButton = $('feedback-pick');
  const status = $('feedback-status');
  let attachment = null;
  let chunks = [];
  let page = 0;
  const resetSelection = () => {
    attachment = null;
    consent.checked = false;
    $('feedback-preview').textContent = '';
  };

  $('feedback-load-docs').onclick = async () => {
    const button = $('feedback-load-docs');
    button.disabled = true;
    try {
      const rows = await api('/documents?page=' + (page+1) + '&size=20');
      for (const row of rows) docs.add(new Option(row.title, row.id));
      page++;
      button.hidden = rows.length < 20;
      status.textContent = docs.options.length > 1 ? '' : '暂无可选择的资料。';
    } catch (error) { status.textContent = error.message; }
    finally { button.disabled = false; }
  };
  docs.onchange = async () => {
    const selected = docs.value;
    selector.replaceChildren(new Option('请选择片段',''));
    chunks = [];
    selector.onchange();
    if (!selected) return;
    try {
      const data = await api('/documents/' + selected);
      if (docs.value !== selected) return;
      chunks = data.chunks || [];
      for (const [index, chunk] of chunks.entries()) {
        selector.add(new Option('片段 ' + (index+1) + ' · ' + chunk.content.slice(0,35), chunk.id));
      }
      status.textContent = chunks.length ? '' : '这份资料暂无可分享的片段。';
    } catch (error) { status.textContent = error.message; }
  };
  selector.onchange = () => {
    resetSelection();
    text.value = chunks.find(item => item.id === selector.value)?.content || '';
    text.hidden = selectionButton.hidden = !text.value;
  };
  selectionButton.onclick = () => {
    resetSelection();
    const from = text.selectionStart;
    const to = text.selectionEnd;
    const excerpt = text.value.slice(from,to);
    if (!excerpt.trim() || Array.from(excerpt).length > 1000) {
      status.textContent = '请选择 1 至 1000 个字符。';
      return;
    }
    attachment = {chunk_id:selector.value, start:Array.from(text.value.slice(0,from)).length,
                  end:Array.from(text.value.slice(0,to)).length};
    $('feedback-preview').textContent = excerpt;
    status.textContent = '请核对预览并勾选共享同意。';
  };
  $('feedback-share').ontoggle = () => {
    if (!$('feedback-share').open) resetSelection();
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (!!attachment !== consent.checked) {
      status.textContent = '共享时请选中文字并勾选同意。关闭片段面板可取消共享。';
      return;
    }
    const button = $('feedback-send');
    button.disabled = true;
    try {
      await api('/feedback', jsonOptions('POST', {content:$('feedback-content').value,
                                                  excerpt:attachment, consent:consent.checked}));
      $('feedback-content').value = '';
      $('feedback-share').open = false;
      resetSelection();
      status.textContent = '反馈已提交。';
      await loadFeedback();
    } catch (error) { status.textContent = error.message; }
    finally { button.disabled = false; }
  };
}
