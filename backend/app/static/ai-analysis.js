import { api, jsonOptions } from './auth.js';

function add(parent, tag, text = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}

export function mountAIAnalysis(root, { path, tags, data, onUse, onStored, onConflict }) {
  add(root, 'h4', 'AI错因建议');
  add(root, 'p', '点击后将本题、作答理由、标准解析和最多三个可访问的关联知识片段发送给 DeepSeek。请核对候选原文后手动确认。');
  const request = add(root, 'button', '获取AI建议（DeepSeek）');
  request.type = 'button';
  request.className = 'secondary';
  const status = add(root, 'p');
  status.setAttribute('role', 'status');
  const card = add(root, 'div');
  const names = new Map(tags.map(tag => [tag.code, tag.name]));
  const sourceNames = { stem: '题干', reasoning: '作答理由', explanation: '标准解析' };
  let candidate = data.history.find(version => version.source === 'ai' && version.status === 'pending'
    && version.content_available !== false);

  function show() {
    card.replaceChildren();
    if (!candidate) return;
    add(card, 'strong', 'AI候选 · 尚未确认');
    add(card, 'p', `建议主因：${names.get(candidate.candidate_labels[0]) || candidate.candidate_labels[0]}`);
    if (candidate.candidate_labels.length > 1) add(card, 'p',
      `建议次因：${candidate.candidate_labels.slice(1).map(code => names.get(code) || code).join('、')}`);
    add(card, 'p', candidate.comment);
    for (const evidence of candidate.evidence_refs) {
      add(card, 'small', `原文依据 · ${sourceNames[evidence.source] || '关联知识片段'}`);
      const quote = add(card, 'blockquote', evidence.quote);
      quote.style.overflowWrap = 'anywhere';
    }
    add(card, 'small', `模型：${candidate.model_version} · 提示版本：${candidate.prompt_version}`);
    const use = add(card, 'button', '填入人工确认表单');
    use.type = 'button';
    use.disabled = candidate.candidate_labels.some(code => !names.has(code));
    use.onclick = () => {
      onUse(candidate);
      status.textContent = '已填入建议，请核对或修改，然后点击下方确认按钮；尚未生效。';
    };
  }

  show();
  request.onclick = async () => {
    request.disabled = true;
    status.textContent = '正在请求AI建议，请稍候…';
    try {
      candidate = await api(path + '/ai', jsonOptions('POST', {
        expected_current_id: data.current?.id || null,
      }));
      onStored(candidate);
      show();
      status.textContent = 'AI候选已保存，尚未确认；重复请求会复用有效候选。';
    } catch (error) {
      status.textContent = error.message;
      if (error.status === 409) onConflict();
    } finally {
      request.disabled = false;
    }
  };
}
