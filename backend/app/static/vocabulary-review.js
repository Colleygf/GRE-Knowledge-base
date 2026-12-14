import { api, jsonOptions } from './auth.js';

const ratings = {remember: '记得', vague: '模糊', forgot: '忘记'};

function add(parent, tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  node.style.overflowWrap = 'anywhere';
  parent.append(node);
  return node;
}

function resultText(result) {
  return `自评：${ratings[result.self_rating]} · 下次复习 ${result.next_due}`;
}

export function renderVocabularyReview(root, task) {
  const box = add(root, 'article', '');
  box.className = 'panel vocabulary-review';
  box.dataset.taskId = task.id;
  add(box, 'h3', task.vocabulary ? `词汇回忆 · ${task.vocabulary.lemma} (${task.vocabulary.part_of_speech})` : '词汇复习（来源已不可访问）');
  add(box, 'p', `到期 ${task.due_date} · ${task.reason}`);
  if (task.result) {
    add(box, 'p', resultText(task.result));
    return;
  }
  if (!task.vocabulary?.available) {
    add(box, 'p', '该义项已不可访问、已取消收藏或已标记掌握。历史分配保留，本次无法执行。');
    return;
  }
  add(box, 'small', `${task.vocabulary.source_title} · V${task.vocabulary.version}`);
  add(box, 'p', '先回忆这个词的含义，再显示本次义项核对。自评用于安排间隔，不代表客观判分，也不会自动改变掌握标记。');
  const status = add(box, 'p', '');
  status.setAttribute('role', 'status');
  const reveal = add(box, 'button', '显示释义并自评');
  reveal.type = 'button';
  reveal.className = 'secondary';
  const content = add(box, 'div', '');
  let busy = false;
  let pendingRating = null;
  const request = (path, options = {}) => api(path, {...options, signal: AbortSignal.timeout(15000)});
  reveal.onclick = async () => {
    if (busy) return;
    busy = true;
    reveal.disabled = true;
    status.textContent = '正在读取固定义项…';
    try {
      const entry = await request(`/review/tasks/${task.id}/vocabulary`);
      content.replaceChildren();
      add(content, 'p', entry.definition);
      if (entry.explanation) add(content, 'p', entry.explanation);
      if (entry.example) add(content, 'blockquote', entry.example);
      reveal.hidden = true;
      status.textContent = '核对释义后，选择本次回忆情况。';
      const actions = add(content, 'div', '');
      actions.className = 'actions';
      for (const [rating, name] of Object.entries(ratings)) {
        const button = add(actions, 'button', name);
        button.type = 'button';
        button.onclick = async () => {
          if (busy || (pendingRating && pendingRating !== rating)) return;
          busy = true;
          pendingRating = rating;
          actions.querySelectorAll('button').forEach(node => node.disabled = true);
          status.textContent = '正在保存自评…';
          try {
            const result = await request(`/review/tasks/${task.id}/vocabulary/complete`, jsonOptions('POST', {self_rating: rating}));
            actions.replaceChildren();
            status.textContent = resultText(result);
            try {
              const today = await request('/review/today');
              document.getElementById('review-status').textContent = `${today.date} · 已完成 ${today.completed_count}/${today.assigned_count} · 每日上限 ${today.daily_limit}`;
            } catch { status.textContent += '；进度刷新失败，请重新进入今日复习。'; }
          } catch (error) {
            if ([404, 409, 422].includes(error.status)) {
              content.replaceChildren();
              status.textContent = `${error.message}；请重新进入今日复习查看最新状态。`;
              return;
            }
            // Retry only the same rating after an uncertain network outcome; never silently rewrite history.
            status.textContent = `${error.message}；可重试相同自评，或刷新查看已保存的结果。`;
            button.disabled = false;
          } finally { busy = false; }
        };
      }
    } catch (error) {
      content.replaceChildren();
      status.textContent = error.message;
      reveal.disabled = false;
    } finally { busy = false; }
  };
}
