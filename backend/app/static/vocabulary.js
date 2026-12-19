import { api, jsonOptions } from './auth.js';

const $ = id => document.getElementById(id);
let busy = false;
let page = 0;
let filters = '';
let selected = null;

function add(parent, tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  node.style.overflowWrap = 'anywhere';
  parent.append(node);
  return node;
}

function button(parent, label, handler) {
  const node = add(parent, 'button', label);
  node.type = 'button';
  node.className = 'secondary';
  node.onclick = () => run(handler);
  return node;
}

async function request(path, options = {}) {
  return api(path, {...options, signal: AbortSignal.timeout(15000)});
}

async function run(fn) {
  if (busy) return;
  busy = true;
  const controls = [...$('vocabulary-view').querySelectorAll('input,select,button')];
  controls.forEach(node => node.disabled = true);
  $('vocab-status').textContent = '正在加载…';
  try { await fn(); }
  catch (error) {
    $('vocab-detail').replaceChildren();
    selected = null;
    $('vocab-status').textContent = error.name === 'TimeoutError' ? '请求超时，请刷新重试。' : error.message;
  } finally {
    busy = false;
    $('vocabulary-view').querySelectorAll('input,select,button').forEach(node => node.disabled = false);
  }
}

function readFilters() {
  const params = new URLSearchParams({q: $('vocab-query').value.trim()});
  if ($('vocab-saved').checked) params.set('bookmarked', 'true');
  if ($('vocab-mastery').value) params.set('mastery', $('vocab-mastery').value);
  return params.toString();
}

async function load(more = false) {
  if (!more) {
    filters = readFilters();
    $('vocab-list').replaceChildren();
    $('vocab-detail').textContent = '请选择一张词卡。';
    $('vocab-more').hidden = true;
    selected = null;
  }
  const next = more ? page+1 : 1;
  const rows = await request(`/vocabulary?${filters}&page=${next}&size=20`);
  for (const entry of rows) {
    button($('vocab-list'), `${entry.lemma} · ${entry.part_of_speech} · ${entry.definition} · V${entry.version}${entry.bookmarked ? ' · 已收藏' : ''}${entry.mastery === 'mastered' ? ' · 已掌握' : ''}`, () => open(entry.id));
  }
  page = next;
  $('vocab-more').hidden = rows.length < 20;
  $('vocab-status').textContent = $('vocab-list').children.length ? '选择词卡查看例句和关联义项。' : '没有匹配词卡，可调整筛选；首次演示需先导入词汇样例。';
}

async function open(id) {
  $('vocab-detail').replaceChildren();
  selected = null;
  const entry = await request('/vocabulary/' + id);
  selected = entry.id;
  const root = $('vocab-detail');
  add(root, 'h3', `${entry.lemma} · ${entry.part_of_speech}`);
  add(root, 'p', entry.definition);
  if (entry.explanation) add(root, 'p', entry.explanation);
  if (entry.example) add(root, 'blockquote', entry.example);
  add(root, 'small', `${entry.source_title} · V${entry.version} · ${entry.source_ref}`);
  if (entry.historical) add(root, 'p', '这是旧版义项，个人进度仅属于这一版，不自动转移到新版。');
  const actions = add(root, 'div', '');
  actions.className = 'actions';
  button(actions, entry.bookmarked ? '取消收藏' : '收藏义项', () => save({bookmarked: !entry.bookmarked}));
  button(actions, entry.mastery === 'mastered' ? '改为学习中' : '标记已掌握', () => save({mastery: entry.mastery === 'mastered' ? 'learning' : 'mastered'}));
  add(root, 'p', entry.mastery === 'mastered' ? '当前：已掌握' : '当前：学习中');
  if (entry.senses.length > 1) {
    add(root, 'h4', '同词其他义项');
    for (const sense of entry.senses.filter(sense => sense.id !== id)) {
      button(root, `${sense.part_of_speech} · ${sense.definition}`, () => open(sense.id));
    }
  }
  add(root, 'h4', '关联辨析');
  if (!entry.relations.length) add(root, 'p', '暂无关联义项。');
  const names = {synonym: '近义', antonym: '反义', confusable: '易混'};
  for (const relation of entry.relations) {
    button(root, `${names[relation.type]}：${relation.entry.lemma} · ${relation.entry.definition}`, () => open(relation.entry.id));
  }
  if (entry.related_attempts?.length) {
    add(root, 'h4', '我的关联错题');
    const list = add(root, 'ul', '');
    for (const attempt of entry.related_attempts) {
      const row = add(list, 'li', '');
      const link = add(row, 'a', attempt.title);
      link.href = '#history?attempt=' + encodeURIComponent(attempt.id);
      add(row, 'small', ' · ' + attempt.matched_terms.join('、'));
    }
  }
  $('vocab-status').textContent = '词卡已加载。';
}

async function save(patch) {
  const id = selected;
  await request(`/vocabulary/${id}/state`, jsonOptions('PATCH', patch));
  await load();
  await open(id);
  $('vocab-status').textContent = '个人状态已保存。';
}

export function initializeVocabulary() {
  $('vocab-filter').onsubmit = event => { event.preventDefault(); void run(() => load()); };
  $('vocab-refresh').onclick = () => run(() => load());
  $('vocab-more').onclick = () => run(() => load(true));
}

export function enterVocabulary() {
  return run(() => load());
}
