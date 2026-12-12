import { api } from './auth.js';

const states = { pending: '等待解析', running: '正在解析', ready: '解析完成', failed: '解析失败' };

function add(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}

export function locatorText(locator) {
  const location = [];
  if (locator.page) location.push(`第${locator.page}页`);
  if (locator.table) location.push(`表${locator.table} 第${locator.row}行第${locator.cell}格`);
  if (locator.paragraph) location.push(`第${locator.paragraph}段`);
  return location.join(' · ');
}

export function showImportStatus(root, doc, reload, notify) {
  const latest = doc.versions[0];
  if (!latest) return;
  add(root, 'p', `最新上传 V${latest.version} · ${latest.format.toUpperCase()} · ${states[latest.parse_status] || latest.parse_status}`);
  if (['pending', 'running'].includes(latest.parse_status)) {
    add(root, 'p', '后台正在处理，成功后才用于检索。可稍后点击“刷新解析状态”。');
  }
  if (doc.version && latest.version !== doc.version) add(root, 'p', `当前仍使用已成功解析的 V${doc.version}，新版本不会覆盖旧版原文。`);
  if (latest.error_message) add(root, 'p', latest.error_message);
  const refresh = add(root, 'button', '刷新解析状态');
  refresh.type = 'button';
  refresh.className = 'secondary';
  refresh.onclick = async () => {
    refresh.disabled = true;
    try { await reload(); }
    catch (error) { notify(error.message, true); refresh.disabled = false; }
  };
  const versions = add(root, 'ul', '');
  for (const version of doc.versions) {
    const row = add(versions, 'li', `V${version.version} · ${version.format.toUpperCase()} · ${states[version.parse_status] || version.parse_status}`);
    if (version.error_message) add(row, 'p', version.error_message);
    if (version.parse_status === 'failed') {
      const retry = add(row, 'button', '重试解析');
      retry.type = 'button';
      retry.className = 'secondary';
      retry.onclick = async () => {
        retry.disabled = true;
        try {
          await api(`/documents/${doc.id}/versions/${version.id}/retry`, {method: 'POST'});
          await reload();
          notify('已重新加入解析队列。');
        } catch (error) { notify(error.message, true); retry.disabled = false; }
      };
    }
  }
}
