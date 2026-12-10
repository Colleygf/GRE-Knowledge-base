import { api } from './auth.js';

const percent = new Intl.NumberFormat('zh-CN', { style: 'percent', maximumFractionDigits: 1 });

function line(root, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  root.append(node);
}

export async function loadStats() {
  const root = document.getElementById('study-stats');
  root.textContent = '正在加载近期学习数据…';
  try {
    const data = await api('/stats/overview');
    root.replaceChildren();
    line(root, 'p', `${data.start_date} 至 ${data.end_date}`);
    line(root, 'p', data.first_accuracy === null ? '首次作答正确率暂无数据' :
      `首次作答正确率 ${percent.format(data.first_accuracy)}（${data.first_correct_count}/${data.first_attempt_count}）`);
    line(root, 'p', `重复作答 ${data.repeat_attempt_count} 次`);
    line(root, 'p', data.review_completion_rate === null ? '复习完成率暂无数据' :
      `复习完成率 ${percent.format(data.review_completion_rate)}（${data.review_completed_count}/${data.review_assigned_count}）`);
    line(root, 'h3', '当前确认错因');
    if (data.error_tags.length) {
      const tags = document.createElement('ul');
      root.append(tags);
      for (const tag of data.error_tags) line(tags, 'li',
        `${tag.name} · 主因 ${tag.primary_count} · 次因 ${tag.secondary_count}`);
    } else {
      line(root, 'p', '暂无已确认错因。');
    }
  } catch (error) {
    root.textContent = error.message;
  }
}
