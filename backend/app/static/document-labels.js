import { api, jsonOptions } from './auth.js';

export function mountLabels(parent, documentId, chunkId, tags = []) {
  const details = document.createElement('details'); parent.append(details);
  const summary = document.createElement('summary'); summary.textContent = chunkId ? '片段标签' : '资料标签'; details.append(summary);
  const form = document.createElement('form'); details.append(form);
  const label = document.createElement('label'); label.textContent = '标签（用逗号分隔，最多10个）';
  const input = document.createElement('input'); input.value = tags.join('，'); input.maxLength = 309; label.append(input); form.append(label);
  const save = document.createElement('button'); save.textContent = '保存标签'; save.type = 'submit'; form.append(save);
  const status = document.createElement('p'); status.setAttribute('role', 'status'); form.append(status);
  form.onsubmit = async event => {
    event.preventDefault(); save.disabled = true; status.textContent = '正在保存…';
    try {
      const tags = input.value.split(/[,，]/).map(value => value.trim()).filter(Boolean);
      await api(`/documents/${documentId}/labels`, jsonOptions('PATCH', {chunk_id:chunkId, tags}));
      status.textContent = '标签已保存；正文及历史引用保持原版本。';
    } catch (error) { status.textContent = error.message; }
    finally { save.disabled = false; }
  };
}
