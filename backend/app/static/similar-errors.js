import { api } from './auth.js';

export function mountSimilarErrors(parent, analysisId, { onOpen } = {}) {
  const panel = document.createElement('details');
  const summary = document.createElement('summary'); summary.textContent = '查看相似错因学习线索';
  const content = document.createElement('div'); content.setAttribute('aria-live', 'polite');
  const filters = document.createElement('form');
  panel.append(summary, filters, content); parent.append(panel);
  let page = 1; let loaded = false;
  function text(root, tag, value) {
    const item = document.createElement(tag); item.textContent = value; root.append(item); return item;
  }
  const start = text(text(filters, 'label', '作答开始日期'), 'input', '');
  const end = text(text(filters, 'label', '作答结束日期'), 'input', '');
  start.type = end.type = 'date';
  text(filters, 'button', '筛选');
  let dates = {};
  filters.onsubmit = event => {
    event.preventDefault();
    dates = {};
    if (start.value) dates.start_date = start.value;
    if (end.value) dates.end_date = end.value;
    page = 1;
    void load();
  };
  async function load() {
    content.textContent = '正在查找本人已确认的关联错因…';
    try {
      const query = new URLSearchParams({ page, size: 10, ...dates });
      const data = await api(`/error-analyses/${encodeURIComponent(analysisId)}/similar?${query}`);
      content.replaceChildren(); text(content, 'p', data.notice);
      if (!data.items.length) text(content, 'p', '暂无共同确认标签的其他作答。题目词面相似不会单独产生推荐。');
      for (const item of data.items) {
        const card = text(content, 'article', ''); card.style.cssText = 'overflow-wrap:anywhere;margin:16px 0';
        text(card, 'p', `错因第${item.version}版 · ${item.confirmed_at?.slice(0, 10) || ''}`);
        text(card, 'p', item.reasons.join('；'));
        text(card, 'p', `共同标签：${item.shared_tags.map(tag => tag.name).join('、')}`);
        if (item.shared_knowledge_points.length) text(card, 'p', `共同知识点：${item.shared_knowledge_points.map(point => point.name).join('、')}`);
        if (onOpen) {
          const button = text(card, 'button', '查看该作答'); button.type = 'button';
          button.addEventListener('click', () => onOpen(item.attempt_id));
        }
      }
      text(content, 'p', `第${page}页，共${data.total}条`);
      for (const [label, next, disabled] of [['上一页', page - 1, page <= 1], ['下一页', page + 1, page * 10 >= data.total]]) {
        const button = text(content, 'button', label); button.type = 'button'; button.disabled = disabled;
        button.addEventListener('click', () => { page = next; load(); });
      }
    } catch (error) {
      content.textContent = error.message;
      const retry = text(content, 'button', '重新加载'); retry.type = 'button'; retry.addEventListener('click', load);
    }
  }
  panel.addEventListener('toggle', () => { if (panel.open && !loaded) { loaded = true; load(); } });
  return panel;
}
