import { api, jsonOptions } from './auth.js';

export async function loadLearningSettings() {
  const root = document.getElementById('learning-settings-content');
  root.textContent = '正在加载学习设置…';
  try {
    const settings = await api('/learning-settings');
    root.replaceChildren();
    const form = document.createElement('form');
    const fields = {};
    function field(name, label, type, value) {
      const row = document.createElement('label');
      row.style.cssText = 'display:grid;gap:6px;margin:14px 0;max-width:520px';
      row.append(document.createTextNode(label));
      const input = document.createElement(type === 'textarea' ? 'textarea' : 'input');
      if (type !== 'textarea') input.type = type;
      input.name = name;
      input.value = value ?? '';
      input.style.cssText = 'width:100%;min-height:42px;box-sizing:border-box';
      fields[name] = input;
      row.append(input);
      form.append(row);
      return input;
    }
    const display = field('display_name', '昵称', 'text', settings.display_name);
    display.required = true; display.maxLength = 20;
    field('target_date', '目标考试日期（可留空清除）', 'date', settings.target_date);
    const score = field('target_score', '目标总分（260–340，可留空；仅记录目标）', 'number', settings.target_score);
    score.min = '260'; score.max = '340'; score.step = '1';
    const limit = field('daily_limit', '每日复习上限（1–100，已生成计划保持原快照）', 'number', settings.daily_limit);
    limit.min = '1'; limit.max = '100'; limit.step = '1'; limit.required = true;
    const weak = field('weak_points', '薄弱点自评', 'textarea', settings.weak_points);
    weak.maxLength = 1000; weak.rows = 4;
    const paused = field('paused', '暂停复习（恢复后可继续已有任务）', 'checkbox', '');
    paused.checked = settings.paused;
    paused.style.width = '24px';
    const message = document.createElement('p'); message.setAttribute('role', 'status');
    const save = document.createElement('button'); save.type = 'submit'; save.textContent = '保存设置';
    form.append(save, message); root.append(form);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      save.disabled = true; message.textContent = '正在保存…';
      try {
        const updated = await api('/learning-settings', jsonOptions('PATCH', {
          display_name: display.value.trim(), target_date: fields.target_date.value || null,
          target_score: score.value === '' ? null : Number(score.value),
          daily_limit: Number(limit.value), weak_points: weak.value, paused: paused.checked,
        }));
        document.dispatchEvent(new CustomEvent('learning-settings-saved', { detail: updated }));
        message.textContent = '设置已保存。已生成的每日计划额度不变。';
      } catch (error) { message.textContent = error.message; }
      finally { save.disabled = false; }
    });
  } catch (error) {
    root.textContent = error.message;
    const retry = document.createElement('button'); retry.textContent = '重新加载';
    retry.addEventListener('click', loadLearningSettings); root.append(retry);
  }
}
