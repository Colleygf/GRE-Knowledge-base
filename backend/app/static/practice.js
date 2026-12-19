import { api, jsonOptions } from './auth.js';
import { mountAnalysis } from './analysis.js';

const $ = id => document.getElementById(id);
const confidenceNames = { high: '有把握', medium: '有点犹豫', low: '不确定' };
let notify;
let current = null;
let selected = [];
let catalog = [];
let questionPage = 1;
let historyPage = 1;
let startedAt = 0;
let pendingSubmission = null;
let loading = false;
let knowledgePage = 0;
let knowledgeLoaded = false;

function text(parent, tag, content) {
  const node = document.createElement(tag);
  node.textContent = content;
  parent.append(node);
  return node;
}

async function run(fn) {
  if (loading) return;
  loading = true;
  const controls = [...document.querySelectorAll('#practice-view button, #practice-view input, #practice-view textarea, #practice-view select, #history-view button, #history-view input')];
  const previous = controls.map(control => control.disabled);
  controls.forEach(control => control.disabled = true);
  try { await fn(); }
  catch (error) { notify(error.message, true); }
  finally {
    controls.forEach((control, index) => control.disabled = previous[index]);
    loading = false;
  }
}

function changedAnswer() {
  if (pendingSubmission) {
    pendingSubmission = null;
    notify('作答已修改，下次提交会记录为一次新练习。');
  }
}

function renderBookmark(question) {
  $('bookmark-current').textContent = question.bookmarked ? '取消收藏' : '收藏题目';
  $('bookmark-reviewed').hidden = !question.bookmarked || Boolean(question.reviewed_at);
  $('bookmark-review-date').textContent = question.reviewed_at
    ? '已复习 · ' + new Intl.DateTimeFormat('zh-CN', {dateStyle: 'medium', timeZone: 'Asia/Shanghai'})
      .format(new Date(question.reviewed_at))
    : '';
}

function startQuestion(question) {
  current = question;
  pendingSubmission = null;
  selected = question.type === 'TC' ? Array(question.options.length).fill(null) : [];
  startedAt = performance.now();
  $('question-empty').hidden = true;
  $('question-workspace').hidden = false;
  $('question-title').textContent = question.title;
  $('question-source').textContent = question.source_ref ? `题目来源：${question.source_ref}` : '';
  $('question-badge').textContent = `${question.type} · V${question.version} · 难度${question.difficulty ?? '未标注'}`;
  $('question-stem').textContent = question.stem;
  $('selection-hint').textContent = question.type === 'TC'
    ? `共${question.options.length}空，每空选择一项；全部正确才算答对。`
    : '选择两个不同选项，使两个完整句子的含义相近。';
  renderBookmark(question);
  $('attempt-reasoning').value = '';
  $('attempt-confidence').value = 'medium';
  $('answer-form').hidden = false;
  $('practice-result').replaceChildren();
  $('answer-options').replaceChildren();
  question.options.forEach((options, groupIndex) => {
    const group = document.createElement('fieldset');
    group.className = 'answer-group';
    text(group, 'legend', question.type === 'TC' ? `第${groupIndex + 1}空` : '选择两项');
    options.forEach((option, index) => {
      const label = document.createElement('label');
      label.className = 'answer-choice';
      const input = document.createElement('input');
      input.type = question.type === 'TC' ? 'radio' : 'checkbox';
      input.name = `blank-${groupIndex}`;
      input.value = index;
      input.dataset.group = groupIndex;
      input.onchange = () => {
        if (question.type === 'TC') selected[groupIndex] = index;
        else if (input.checked) {
          if (selected.length >= 2) {
            input.checked = false;
            notify('SE最多同时选择两项，请先取消一个已选答案。', true);
            return;
          }
          selected.push(index);
        } else selected = selected.filter(value => value !== index);
        changedAnswer();
      };
      label.append(input);
      text(label, 'span', `${String.fromCharCode(65 + index)}. ${option}`);
      group.append(label);
    });
    $('answer-options').append(group);
  });
  renderCatalog();
}

function renderCatalog() {
  $('question-list').replaceChildren();
  if (!catalog.length) text($('question-list'), 'p', '暂无符合条件的已发布题目。').className = 'empty';
  for (const question of catalog) {
    const button = text($('question-list'), 'button', `${question.type} · ${question.title}${question.bookmarked ? ' ★' : ''}`);
    button.classList.toggle('active', current?.question_version_id === question.question_version_id);
    button.onclick = () => {
      if (loading) return;
      if (current && !$('answer-form').hidden && (selected.some(value => value !== null) || $('attempt-reasoning').value)) {
        if (!confirm('切换题目会清空当前尚未提交的作答，是否继续？')) return;
      }
      startQuestion(question);
    };
  }
}

async function loadQuestions(append = false) {
  const nextPage = append ? questionPage + 1 : 1;
  const size = Number($('question-size')?.value || 20);
  const params = new URLSearchParams({ page: nextPage, size });
  if ($('question-type').value) params.set('type', $('question-type').value);
  if ($('only-bookmarks').checked) params.set('bookmarked', 'true');
  if ($('question-knowledge')?.value) params.set('knowledge_point_id', $('question-knowledge').value);
  if ($('question-difficulty')?.value) params.set('difficulty', $('question-difficulty').value);
  const rows = await api('/questions?' + params);
  catalog = append ? [...catalog, ...rows] : rows;
  questionPage = nextPage;
  $('more-questions').hidden = rows.length < size;
  renderCatalog();
}

async function loadQuestionKnowledge(append = false) {
  const select = $('question-knowledge');
  if (!select) return;
  const status = $('question-knowledge-status');
  if (status) status.textContent = '正在加载可用知识点…';
  try {
    const nextPage = append ? knowledgePage + 1 : 1;
    const points = await api(`/knowledge-points?page=${nextPage}&size=100`);
    if (!append) {
      select.replaceChildren();
      text(select, 'option', '全部知识点').value = '';
    }
    const existing = new Set([...select.options].map(option => option.value));
    for (const point of points) {
      if (!existing.has(point.id)) text(select, 'option', point.name).value = point.id;
    }
    knowledgePage = nextPage; knowledgeLoaded = true;
    if ($('question-knowledge-more')) $('question-knowledge-more').hidden = points.length < 100;
    if (status) status.textContent = select.options.length === 1 ? '暂无可用于筛选的知识点；可先练习全部题目。' : '仅筛选关联所选知识点的当前已发布题目。';
  } catch (error) {
    if (status) status.textContent = `${error.message}，请刷新知识点重试。`;
    throw error;
  }
}

function renderResult(target, result, showQuestion = true) {
  target.replaceChildren();
  target.className = '';
  const box = document.createElement('div');
  box.className = 'attempt-result' + (result.is_correct ? '' : ' incorrect');
  text(box, 'h3', result.is_correct ? '回答正确' : '这次没有全部答对');
  if (showQuestion) {
    text(box, 'p', `${result.title} · ${result.type} · V${result.version}`);
    text(box, 'p', result.stem).className = 'english-stem';
  }
  const choices = result.type === 'TC'
    ? result.selected_answers.map((index, group) => `第${group + 1}空：${result.options[group][index]}`).join('；')
    : result.selected_answers.map(index => result.options[0][index]).join(' / ');
  text(box, 'p', '你的选择：' + choices);
  text(box, 'p', '标准答案：' + result.correct_answers.map((words, group) =>
    (result.type === 'TC' ? `第${group + 1}空：` : '') + words.join(' / ')).join('；'));
  text(box, 'p', '解析：' + result.explanation);
  text(box, 'p', '当时的理由：' + (result.reasoning || '未填写'));
  text(box, 'p', '信心程度：' + confidenceNames[result.confidence]);
  text(box, 'small', new Intl.DateTimeFormat('zh-CN', {
    dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Shanghai',
  }).format(new Date(result.created_at)));
  if (!result.is_correct || result.confidence === 'low') mountAnalysis(box, result.id);
  target.append(box);
}

async function loadHistory(append = false) {
  const nextPage = append ? historyPage + 1 : 1;
  const rows = await api(`/attempts?page=${nextPage}&size=20&incorrect_only=${$('only-incorrect').checked}`);
  if (!append) $('attempt-list').replaceChildren();
  if (!append && !rows.length) text($('attempt-list'), 'p', '还没有符合条件的作答记录。').className = 'empty';
  for (const record of rows) {
    const article = document.createElement('article');
    article.className = 'record-row';
    const summary = document.createElement('div');
    text(summary, 'strong', `${record.title} · ${record.type} · V${record.version}`);
    text(summary, 'p', `${record.is_correct ? '答对' : '答错'} · ${confidenceNames[record.confidence]}`).className = 'muted';
    text(summary, 'small', record.reasoning || '未填写作答理由');
    text(summary, 'p', new Intl.DateTimeFormat('zh-CN', {
      dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Shanghai',
    }).format(new Date(record.created_at))).className = 'muted';
    article.append(summary);
    const button = text(article, 'button', '查看解析');
    button.className = 'secondary';
    button.onclick = () => run(async () => renderResult($('history-detail'), await api('/attempts/' + record.id)));
    $('attempt-list').append(article);
  }
  historyPage = nextPage;
  $('more-attempts').hidden = rows.length < 20;
}

export function initializePractice(message) {
  notify = message;
  $('question-type').onchange = () => run(() => loadQuestions());
  if ($('question-difficulty')) $('question-difficulty').onchange = () => run(() => loadQuestions());
  if ($('question-size')) $('question-size').onchange = () => run(() => loadQuestions());
  if ($('question-knowledge')) $('question-knowledge').onchange = () => run(() => loadQuestions());
  if ($('question-knowledge-more')) $('question-knowledge-more').onclick = () => run(() => loadQuestionKnowledge(true));
  if ($('refresh-question-knowledge')) $('refresh-question-knowledge').onclick = () => run(async () => {
    await loadQuestionKnowledge(); await loadQuestions();
  });
  $('only-bookmarks').onchange = () => run(() => loadQuestions());
  $('more-questions').onclick = () => run(() => loadQuestions(true));
  $('attempt-reasoning').oninput = changedAnswer;
  $('attempt-confidence').onchange = changedAnswer;
  $('restart-question').onclick = () => {
    if (!loading && current) startQuestion(current);
  };
  $('bookmark-current').onclick = () => run(async () => {
    if (!current) return;
    await api(`/questions/${current.id}/bookmark`, { method: current.bookmarked ? 'DELETE' : 'POST' });
    current.bookmarked = !current.bookmarked;
    if (!current.bookmarked) current.reviewed_at = null;
    renderBookmark(current);
    await loadQuestions();
    notify(current.bookmarked ? '题目已收藏。' : '已取消收藏。');
  });
  $('bookmark-reviewed').onclick = () => run(async () => {
    if (!current?.bookmarked) return;
    const result = await api(`/questions/${current.id}/bookmark/reviewed`, { method: 'PUT' });
    current.reviewed_at = result.reviewed_at;
    renderBookmark(current);
    await loadQuestions();
    notify('已标记为复习过。');
  });
  $('answer-form').onsubmit = event => {
    event.preventDefault();
    if (!current || loading) return;
    const complete = current.type === 'TC' ? selected.every(value => value !== null) : selected.length === 2;
    if (!complete) { notify(current.type === 'TC' ? '请完成每个空的选择。' : 'SE需要选择两个答案。', true); return; }
    run(async () => {
      if (!pendingSubmission) pendingSubmission = {
        question_version_id: current.question_version_id, selected_answers: [...selected],
        reasoning: $('attempt-reasoning').value.trim() || null,
        confidence: $('attempt-confidence').value,
        elapsed_ms: Math.min(86400000, Math.max(0, Math.round(performance.now() - startedAt))),
        submission_key: crypto.randomUUID(),
      };
      const result = await api('/attempts', jsonOptions('POST', pendingSubmission));
      $('answer-form').hidden = true;
      renderResult($('practice-result'), result, false);
      notify('判分结果和作答思路已保存，可在作答记录中回看。');
    });
  };
  $('only-incorrect').onchange = () => run(() => loadHistory());
  $('refresh-history').onclick = () => run(() => loadHistory());
  $('more-attempts').onclick = () => run(() => loadHistory(true));
}

export function enterPracticeView(view, attemptId) {
  if (!notify) return;
  if (view === 'practice') run(async () => {
    if (!knowledgeLoaded) {
      try { await loadQuestionKnowledge(); } catch { /* All-question practice remains available. */ }
    }
    await loadQuestions();
  });
  if (view === 'history') run(async () => {
    await loadHistory();
    if (attemptId && /^[a-f0-9-]{36}$/i.test(attemptId)) {
      renderResult($('history-detail'), await api('/attempts/' + attemptId));
    }
  });
}
