import { api, jsonOptions } from './auth.js';
import { mountAIAnalysis } from './ai-analysis.js';
import { mountKnowledgeLinks, renderKnowledgeLinks } from './knowledge-links.js';
import { mountSimilarErrors } from './similar-errors.js';

function append(parent, tag, content = '') {
  const element = document.createElement(tag);
  element.textContent = content;
  parent.append(element);
  return element;
}

export function mountAnalysis(parent, attemptId) {
  const path = `/attempts/${attemptId}/analyses`;
  const panel = append(parent, 'details');
  append(panel, 'summary', '确认错因与查看修订');
  const status = append(panel, 'p');
  status.setAttribute('role', 'status');
  const body = append(panel, 'div');
  const refresh = append(panel, 'button', '重新加载');
  refresh.type = 'button';
  refresh.className = 'secondary';
  refresh.hidden = true;
  let loaded = false;

  async function load() {
    refresh.hidden = true;
    body.replaceChildren();
    status.textContent = '正在加载错因…';
    try {
      const [tags, data] = await Promise.all([api('/error-tags'), api(path)]);
      render(tags, data);
      status.textContent = '';
    } catch (error) {
      status.textContent = error.message;
      refresh.hidden = false;
    }
  }

  function render(tags, data) {
    const names = new Map(tags.map(tag => [tag.code, tag.name]));
    const ai = append(body, 'section');
    const form = append(body, 'form');
    const primary = append(append(form, 'label', '主要错因'), 'select');
    primary.required = true;
    const placeholder = append(primary, 'option', '请选择');
    placeholder.value = '';
    for (const tag of tags) append(primary, 'option', tag.name).value = tag.code;
    primary.value = names.has(data.current?.primary_tag_code) ? data.current.primary_tag_code : '';
    const secondary = ['次要错因一（可选）', '次要错因二（可选）'].map((title, index) => {
      const select = append(append(form, 'label', title), 'select');
      append(select, 'option', '不选择').value = '';
      for (const tag of tags) append(select, 'option', tag.name).value = tag.code;
      const code = data.current?.secondary_tag_codes[index];
      select.value = names.has(code) ? code : '';
      return select;
    });
    const comment = append(append(form, 'label', '说明（可选）'), 'textarea');
    comment.rows = 3;
    comment.style.minHeight = '5rem';
    comment.value = data.current?.comment || '';
    const knowledge = mountKnowledgeLinks(form, data.current?.knowledge_links || []);
    const submit = append(form, 'button', data.current ? '保存修订' : '确认错因');
    submit.disabled = tags.length === 0;
    if (tags.length === 0) append(form, 'p', '暂无可选择的错因标签。');

    append(body, 'h4', '修订历史');
    const emptyHistory = append(body, 'p', '暂无错因记录。');
    const history = append(body, 'ul');
    function renderHistory() {
      history.replaceChildren();
      emptyHistory.hidden = data.history.length > 0;
      for (const version of data.history) {
        const primaryCode = version.primary_tag_code || version.candidate_labels?.[0];
        const secondaryCodes = version.status !== 'confirmed'
          ? (version.candidate_labels || []).slice(1) : version.secondary_tag_codes;
        const primaryName = names.get(primaryCode) || primaryCode || '无';
        const secondaryNames = secondaryCodes.map(code => names.get(code) || code);
        const state = version.status === 'pending' ? 'AI候选，未确认'
          : version.status === 'rejected' ? '已拒绝' : version.is_current ? '当前确认' : '历史确认';
        const details = [`第 ${version.version} 版（${state}）`, `主因 ${primaryName}`];
        if (secondaryNames.length) details.push(`次因 ${secondaryNames.join('、')}`);
        const item = append(history, 'li', details.join(' · '));
        if (version.content_available === false) append(item, 'p', '关联资料已不可访问。');
        if (version.comment) append(item, 'p', version.comment);
        if (version.disposition_reason) append(item, 'p', `拒绝理由：${version.disposition_reason}`);
        renderKnowledgeLinks(item, version.knowledge_links);
        const operation = version.is_current ? 'revoke'
          : version.status === 'pending' && version.source === 'ai' ? 'reject' : null;
        if (operation) {
          const label = operation === 'revoke' ? '撤销当前确认' : '拒绝候选';
          const button = append(item, 'button', label);
          button.type = 'button';
          button.className = 'secondary';
          button.onclick = async () => {
            const reason = operation === 'reject' ? window.prompt('拒绝理由（可选）') : null;
            if (operation === 'reject' ? reason === null : !window.confirm('撤销当前确认并保留历史记录？')) return;
            button.disabled = true;
            try {
              await api(`${path}/${version.id}/${operation}`, operation === 'reject'
                ? jsonOptions('POST', { reason }) : { method: 'POST' });
              await load();
            } catch (error) {
              status.textContent = error.message;
              refresh.hidden = error.status !== 409;
              button.disabled = error.status === 409;
            }
          };
        }
      }
    }
    renderHistory();
    if (data.current) mountSimilarErrors(body, data.current.id);
    mountAIAnalysis(ai, { path, tags, data,
      onUse: candidate => {
        primary.value = candidate.candidate_labels[0];
        secondary.forEach((select, index) => { select.value = candidate.candidate_labels[index + 1] || ''; });
        comment.value = candidate.comment || '';
        primary.focus();
      },
      onStored: candidate => {
        if (!data.history.some(version => version.id === candidate.id)) data.history.unshift(candidate);
        renderHistory();
      },
      onConflict: () => { refresh.hidden = false; submit.disabled = true; },
    });

    form.onsubmit = async event => {
      event.preventDefault();
      const codes = secondary.map(select => select.value).filter(Boolean);
      if (new Set([primary.value, ...codes]).size !== 1 + codes.length) {
        status.textContent = '主因和次因不能重复。';
        return;
      }
      submit.disabled = true;
      status.textContent = '正在保存…';
      try {
        const current = await api(path + '/manual', jsonOptions('POST', {
          primary_tag_code: primary.value,
          secondary_tag_codes: codes,
          comment: comment.value.trim() || null,
          expected_current_id: data.current?.id || null,
          knowledge_links: knowledge.payload(),
        }));
        body.replaceChildren();
        render(tags, { current, history: [current, ...data.history.map(version =>
          ({ ...version, is_current: false }))] });
        status.textContent = '错因已保存。';
      } catch (error) {
        status.textContent = error.message;
        refresh.hidden = error.status !== 409;
        submit.disabled = error.status === 409;
      }
    };
  }

  refresh.onclick = load;
  panel.ontoggle = () => {
    if (panel.open && !loaded) {
      loaded = true;
      void load();
    }
  };
}
