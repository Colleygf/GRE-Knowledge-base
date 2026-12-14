import { api, jsonOptions } from './auth.js';
import { pointText as add, showPoint } from './knowledge-points.js';

export function renderKnowledgeReview(root, task) {
  const box = add(root, 'article'); box.className = 'panel';
  add(box, 'h3', task.knowledge ? `知识点回忆 · ${task.knowledge.name}` : '知识点复习（来源不可用）');
  add(box, 'p', `到期 ${task.due_date} · ${task.reason}`);
  if (task.result) { add(box, 'p', `已完成自评 · 下次复习 ${task.result.next_due}`); return; }
  if (!task.knowledge?.available) { add(box, 'p', '知识点已停用、关联已取消或来源不可访问，本次无法执行。'); return; }
  add(box, 'p', '先回忆知识点，再核对原文。自评只用于安排复习间隔。');
  const status = add(box, 'p'); status.setAttribute('role', 'status');
  const reveal = add(box, 'button', '显示知识点并自评'); reveal.type = 'button';
  const content = add(box, 'div'); let busy = false; let pending = null;
  const request = (path, options = {}) => api(path, {...options, signal: AbortSignal.timeout(15000)});
  reveal.onclick = async () => {
    if (busy) return; busy = true; reveal.disabled = true; status.textContent = '正在读取固定版本…';
    try {
      const point = await request(`/review/tasks/${task.id}/knowledge`);
      content.replaceChildren(); showPoint(content, point); reveal.hidden = true;
      status.textContent = '核对后选择本次回忆情况。';
      const actions = add(content, 'div'); actions.className = 'actions';
      for (const [rating, label] of Object.entries({remember:'记得', vague:'模糊', forgot:'忘记'})) {
        const button = add(actions, 'button', label); button.type = 'button';
        button.onclick = async () => {
          if (busy || (pending && pending !== rating)) return;
          busy = true; pending = rating; actions.querySelectorAll('button').forEach(node => node.disabled = true);
          try {
            const result = await request(`/review/tasks/${task.id}/knowledge/complete`, jsonOptions('POST', {self_rating:rating}));
            actions.replaceChildren(); status.textContent = `自评：${label} · 下次复习 ${result.next_due}`;
            try {
              const today = await request('/review/today');
              document.getElementById('review-status').textContent = `${today.date} · 已完成 ${today.completed_count}/${today.assigned_count} · 每日上限 ${today.daily_limit}`;
            } catch { status.textContent += '；进度刷新失败，请重新进入今日复习。'; }
          } catch (error) {
            status.textContent = error.message;
            if ([404,409,422].includes(error.status)) content.replaceChildren();
            else { status.textContent += '；可重试相同自评。'; button.disabled = false; }
          } finally { busy = false; }
        };
      }
    } catch (error) { status.textContent = error.message; reveal.disabled = false; }
    finally { busy = false; }
  };
}
