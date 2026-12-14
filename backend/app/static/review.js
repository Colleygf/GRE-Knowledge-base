import { api, jsonOptions } from './auth.js';
import { renderVocabularyReview } from './vocabulary-review.js';
import { renderKnowledgeReview } from './knowledge-review.js';

function add(parent, tag, text = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}

export async function loadReview(generate = false) {
  const root = document.getElementById('review-content');
  const generation = document.getElementById('generate-review');
  const status = document.getElementById('review-status');
  generation.disabled = true;
  status.textContent = '正在读取复习计划…';
  try {
    const data = await (generate ? api('/review/plans/generate', { method: 'POST' }) : api('/review/today'));
    root.replaceChildren();
    status.textContent = `${data.date} · 已完成 ${data.completed_count}/${data.assigned_count} · 每日上限 ${data.daily_limit}`;
    if (data.paused) add(root, 'p', '计划已暂停，今天已分配的任务仍可完成。');
    if (!data.tasks.length) add(root, 'p', '今日暂无已分配任务。新收藏的学习中词汇从次日起安排；已生成的今日计划不会追加任务。');
    for (const task of data.tasks) renderTask(root, task);
    generation.disabled = data.paused;
  } catch (error) {
    root.replaceChildren();
    status.textContent = error.message;
    generation.disabled = false;
  }
}

function renderTask(root, task) {
  if (task.status === 'paused') {
    const box = add(root, 'article');
    box.className = 'panel';
    add(box, 'h3', '复习任务已暂停');
    add(box, 'p', `到期 ${task.due_date} · ${task.reason}`);
    return;
  }
  if (task.kind === 'knowledge') { renderKnowledgeReview(root, task); return; }
  if (task.kind === 'vocabulary') {
    renderVocabularyReview(root, task);
    return;
  }
  const box = add(root, 'article');
  box.className = 'panel';
  add(box, 'h3', task.question?.title || (task.result ? '已完成的复习' : '复习题不可用'));
  add(box, 'p', `到期 ${task.due_date} · ${task.reason}`);
  if (task.result) {
    add(box, 'p', `${task.result.success ? '回答正确' : '本次未答对'} · 下次复习 ${task.result.next_due}`);
    return;
  }
  if (!task.question) return;
  const {type, stem, options} = task.question;
  add(box, 'p', stem).lang = 'en';
  const form = add(box, 'form');
  const fields = options.map((group, groupIndex) => {
    const fieldset = add(form, 'fieldset');
    add(fieldset, 'legend', type === 'TC' ? `第 ${groupIndex + 1} 空` : '选择两个选项');
    return group.map((option, index) => {
      const label = add(fieldset, 'label');
      label.className = 'check-label';
      const input = add(label, 'input');
      input.type = type === 'TC' ? 'radio' : 'checkbox';
      input.name = `group-${groupIndex}`;
      input.value = index;
      input.required = type === 'TC';
      label.append(option);
      return input;
    });
  });
  const status = add(form, 'p');
  status.setAttribute('role', 'status');
  const button = add(form, 'button', '提交复习');
  let scored = null;
  let submission = null;
  form.onsubmit = async event => {
    event.preventDefault();
    const selected = fields.flat().filter(input => input.checked).map(input => Number(input.value));
    if (!scored && type === 'SE' && selected.length !== 2) {
      status.textContent = '请选择两个选项。';
      return;
    }
    button.disabled = true;
    try {
      if (!scored) {
        if (!submission || submission.selected_answers.join(',') !== selected.join(',')) {
          submission = {question_version_id: task.question_version_id, selected_answers: selected,
            submission_key: crypto.randomUUID()};
        }
        scored = await api(`/review/tasks/${task.id}/attempts`, jsonOptions('POST', submission));
        fields.flat().forEach(input => { input.disabled = true; });
      }
      const result = await api(`/review/tasks/${task.id}/complete`, jsonOptions('POST', {attempt_id: scored.id}));
      form.replaceChildren();
      add(form, 'p', `${result.success ? '回答正确' : '本次未答对'} · 下次复习 ${result.next_due}`);
      add(form, 'p', scored.explanation);
      const progress = document.getElementById('review-status');
      const current = await api('/review/today');
      progress.textContent = `${current.date} · 已完成 ${current.completed_count}/${current.assigned_count} · 每日上限 ${current.daily_limit}`;
    } catch (error) {
      if (button.isConnected) {
        status.textContent = error.message;
        button.textContent = scored ? '重试记录结果' : '提交复习';
        button.disabled = false;
      }
    }
  };
}
