import { api } from './auth.js';
import { pointText as add, showPoint } from './knowledge-points.js';

export function renderKnowledgeLinks(parent, links = []) {
  for (const link of links) {
    if (!link.content_available) { add(parent, 'p', '关联知识来源已不可访问，内容与关联依据已隐藏。'); continue; }
    const details = add(parent, 'details');
    add(details, 'summary', `关联知识：${link.point.name} · V${link.point.version}${link.point.selectable ? '' : '（旧版或已停用）'}`);
    add(details, 'p', `关联依据：${link.reason}`);
    showPoint(details, link.point);
  }
}

export function mountKnowledgeLinks(parent, initial = []) {
  const root = add(parent, 'fieldset');
  root.className = 'answer-group knowledge-link-picker';
  add(root, 'legend', '关联知识点（可选，最多5个）');
  add(root, 'p', '先在知识库资料片段中整理知识点，再搜索关联。保存修订会记录本次选择，旧版关联保留。');
  const input = add(add(root, 'label', '搜索知识点'), 'input'); input.maxLength = 150;
  const search = add(root, 'button', '查找知识点'); search.type = 'button'; search.className = 'secondary';
  const status = add(root, 'p'); status.setAttribute('role','status');
  const results = add(root, 'div');
  const more = add(root, 'button', '加载更多知识点'); more.type = 'button'; more.className = 'secondary'; more.hidden = true;
  const selected = add(root, 'div');
  const choices = new Map();
  let page = 0, query = '', busy = false;

  function choose(point, reason = '', selectable = true) {
    if (choices.has(point.id)) return;
    if (choices.size >= 5) { status.textContent = '最多关联5个知识点，请先移除一个。'; return; }
    const box = add(selected, 'section');
    add(box, 'strong', point.name || '来源已不可访问的旧关联');
    if (!selectable) add(box, 'p', '该关联已不可用于新修订，请移除；原历史仍保留。');
    const text = add(add(box, 'label', '为什么与本次错因相关'), 'textarea');
    text.maxLength = 1000; text.rows = 2; text.style.minHeight = '4rem'; text.value = reason;
    const remove = add(box, 'button', '移除关联'); remove.type = 'button'; remove.className = 'secondary';
    choices.set(point.id, {text, selectable});
    remove.onclick = () => { choices.delete(point.id); box.remove(); };
  }
  for (const link of initial) choose(link.point || {id:link.knowledge_point_id}, link.reason || '', link.point?.selectable === true);

  async function find(append = false) {
    if (busy) return;
    busy = true; search.disabled = true; more.disabled = true;
    if (!append) { query = input.value.trim(); results.replaceChildren(); more.hidden = true; }
    const next = append ? page+1 : 1;
    status.textContent = '正在查找知识点…';
    try {
      const rows = await api(`/knowledge-points?q=${encodeURIComponent(query)}&page=${next}&size=20`, {signal:AbortSignal.timeout(15000)});
      for (const point of rows) {
        const details = add(results, 'details');
        add(details, 'summary', `${point.name} · ${point.source_title} V${point.version}`);
        showPoint(details, point);
        const button = add(details, 'button', '关联此知识点'); button.type = 'button'; button.className = 'secondary';
        button.onclick = () => choose(point);
      }
      page = next; more.hidden = rows.length < 20;
      status.textContent = results.children.length ? '展开知识点核对来源后，再点击关联。' : '没有匹配知识点，请先到知识库整理资料片段。';
    } catch (error) { results.replaceChildren(); status.textContent = error.message; }
    finally { busy = false; search.disabled = false; more.disabled = false; }
  }
  search.onclick = () => find(); more.onclick = () => find(true);
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter') { event.preventDefault(); void find(); }
  });
  return {payload() {
    return [...choices].map(([id, choice]) => {
      if (!choice.selectable) throw new Error('请移除已更新、停用或不可访问的旧关联，再保存新修订。');
      if (!choice.text.value.trim()) throw new Error('请为每个关联知识点填写关联依据。');
      return {knowledge_point_id:id, reason:choice.text.value.trim()};
    });
  }};
}
