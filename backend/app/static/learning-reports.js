import { api } from './auth.js';

const percent = value => value === null ? '暂无数据' : `${(value * 100).toFixed(1)}%`;
let page = 1;
let activeRange = null;
let revision = 0;

function node(root, tag, text) {
  const result = document.createElement(tag); result.textContent = text; root.append(result); return result;
}

async function renderReport() {
  const current = ++revision;
  const root = document.getElementById('learning-report-content');
  root.textContent = '正在加载学习报告…';
  try {
    const params = new URLSearchParams({ ...activeRange, page: String(page), size: '20' });
    const report = await api(`/reports?${params}`);
    if (current !== revision) return;
    root.replaceChildren();
    node(root, 'p', `${report.start_date} 至 ${report.end_date}（上海日期）`);
    node(root, 'p', `首次作答正确率：${percent(report.first_accuracy)}（${report.first_correct_count}/${report.first_attempt_count}）`);
    node(root, 'p', `全部作答正确率（含重复）：${percent(report.accuracy)}（${report.correct_count}/${report.attempt_count}）；重复作答 ${report.repeat_attempt_count} 次`);
    node(root, 'p', `分配日复习完成率：${percent(report.review_completion_rate)}（${report.review_completed_count}/${report.review_assigned_count}）；期间实际完成 ${report.completed_in_range_count} 次`);
    node(root, 'p', '首次按同一题的最早作答计算；错因分布为期间作答当前确认的标签。分配日统计与实际完成日可能不同。');
    node(root, 'h3', '每日趋势');
    const chart = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    chart.setAttribute('viewBox', '0 0 720 180'); chart.setAttribute('role', 'img');
    chart.setAttribute('aria-label', '每日作答次数趋势；下方数据明细可读取具体数值');
    chart.style.cssText = 'width:100%;max-width:900px;height:auto;background:#f5f7fb';
    const max = Math.max(1, ...report.daily.map(day => day.attempt_count));
    node(root, 'p', '每日作答次数（包含重复）；具体数值可展开下方每日数据。');
    const width = 680 / report.daily.length;
    report.daily.forEach((day, i) => {
      const rect = document.createElementNS(chart.namespaceURI, 'rect');
      rect.setAttribute('x', String(20 + i * width)); rect.setAttribute('y', String(155 - day.attempt_count / max * 130));
      rect.setAttribute('width', String(Math.max(1, width - 2))); rect.setAttribute('height', String(day.attempt_count / max * 130));
      rect.setAttribute('fill', '#355fce');
      const title = document.createElementNS(chart.namespaceURI, 'title'); title.textContent = `${day.date}：${day.attempt_count}次`; rect.append(title); chart.append(rect);
    });
    for (const [x, y, label, anchor] of [[20, 174, report.start_date, 'start'], [700, 174, report.end_date, 'end'], [20, 18, `${Math.max(0, ...report.daily.map(day => day.attempt_count))} 次`, 'start']]) {
      const tick = document.createElementNS(chart.namespaceURI, 'text');
      tick.setAttribute('x', String(x)); tick.setAttribute('y', String(y)); tick.setAttribute('text-anchor', anchor);
      tick.setAttribute('font-size', '12'); tick.setAttribute('fill', '#344454'); tick.textContent = label; chart.append(tick);
    }
    root.append(chart);
    const daily = document.createElement('details'); node(daily, 'summary', '展开每日数据'); root.append(daily);
    report.daily.forEach(day => node(daily, 'p', `${day.date} · 首次 ${day.first_correct_count}/${day.first_attempt_count} · 全部 ${day.correct_count}/${day.attempt_count} · 复习完成 ${day.review_completed_count}`));
    node(root, 'h3', '当前确认错因分布');
    if (!report.error_tags.length) node(root, 'p', '暂无已确认错因。');
    report.error_tags.forEach(tag => node(root, 'p', `${tag.name} · 主因 ${tag.primary_count} · 次因 ${tag.secondary_count}`));
    node(root, 'h3', '复习完成明细');
    if (!report.review_details.length) node(root, 'p', '期间暂无完成记录。');
    const labels = { remember: '记得', vague: '模糊', forgot: '忘记' };
    const kinds = { vocabulary: '词汇', knowledge: '知识点', question: '题目' };
    report.review_details.forEach(item => node(root, 'p', `${item.completed_date} · ${kinds[item.kind] || '复习'} · ${item.self_rating ? (labels[item.self_rating] || item.self_rating) : item.success ? '通过' : '未通过'} · 下次 ${item.next_due}`));
    const nav = node(root, 'div', `第 ${page} 页，共 ${report.detail_total} 条 `);
    for (const [label, next, disabled] of [['上一页', page - 1, page <= 1], ['下一页', page + 1, page * 20 >= report.detail_total]]) {
      const button = node(nav, 'button', label); button.disabled = disabled;
      button.addEventListener('click', () => { page = next; renderReport(); });
    }
  } catch (error) {
    if (current !== revision) return;
    root.textContent = error.message;
    const retry = node(root, 'button', '重新加载'); retry.addEventListener('click', renderReport);
  }
}

export async function loadLearningReports() {
  const form = document.getElementById('learning-report-range');
  if (!form.dataset.bound) {
    form.dataset.bound = '1';
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      activeRange = { start_date: form.elements.start_date.value, end_date: form.elements.end_date.value };
      page = 1; renderReport();
    });
    form.querySelectorAll('[data-days]').forEach(button => button.addEventListener('click', () => {
      const end = new Date(new Date().toLocaleString('en-US', { timeZone: 'Asia/Shanghai' }));
      const start = new Date(end); start.setDate(start.getDate() - Number(button.dataset.days) + 1);
      const format = date => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
      form.elements.start_date.value = format(start); form.elements.end_date.value = format(end);
      form.requestSubmit();
    }));
  }
  if (!activeRange) { form.querySelector('[data-days="30"]').click(); return; }
  await renderReport();
}
