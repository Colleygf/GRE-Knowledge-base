import { api, jsonOptions, readSession, clearSession } from './auth.js';

// The settings page owns the surrounding layout and calls mountDataManagement.
export function mountDataManagement(container) {
  container.replaceChildren();
  const title = document.createElement('h3'); title.textContent = '个人数据管理';
  const note = document.createElement('p');
  note.textContent = '导出本人 JSON 数据（不含密码和令牌），生成后15分钟内可下载。删除需再次验证密码：立即退出登录，24小时内清理在线正文、附件和索引；备份最长保留7天，恢复时重放删除清单。';
  const password = document.createElement('input'); password.type = 'password'; password.autocomplete = 'current-password'; password.placeholder = '再次输入当前密码'; password.setAttribute('aria-label', '再次输入当前密码');
  const confirmation = document.createElement('input'); confirmation.placeholder = '删除前输入 DELETE MY DATA'; confirmation.setAttribute('aria-label', '删除确认短语');
  const exportButton = document.createElement('button'); exportButton.textContent = '生成本人 JSON'; exportButton.type = 'button';
  const refresh = document.createElement('button'); refresh.textContent = '刷新导出记录'; refresh.type = 'button';
  const deleteButton = document.createElement('button'); deleteButton.textContent = '永久删除本人数据'; deleteButton.type = 'button';
  const status = document.createElement('p'); status.setAttribute('role', 'status');
  const list = document.createElement('div');
  container.append(title, note, password, exportButton, refresh, list, confirmation, deleteButton, status);
  let busy = false;
  async function action(work) {
    if (busy) return;
    busy = true; exportButton.disabled = deleteButton.disabled = refresh.disabled = true;
    status.textContent = '处理中，请稍候…';
    try { await work(); } catch (error) { status.textContent = error.message || '操作失败，请重试'; }
    finally { busy = false; exportButton.disabled = deleteButton.disabled = refresh.disabled = false; password.value = ''; }
  }
  async function load() {
    const jobs = await api('/data/jobs'); list.replaceChildren();
    const exports = jobs.filter(job => job.kind === 'export');
    if (!exports.length) { list.textContent = '暂无导出记录'; return; }
    for (const job of exports) {
      const row = document.createElement('p');
      row.textContent = `导出：${new Date(job.created_at).toLocaleString()} · ${job.download_available ? '可下载（15分钟内）' : '已过期或清理'}`;
      if (job.download_available) {
        const button = document.createElement('button'); button.textContent = '下载 JSON'; button.type = 'button';
        button.onclick = () => action(async () => {
          const response = await fetch(`/api/v1/data/jobs/${encodeURIComponent(job.id)}/download`, {headers: {Authorization: `Bearer ${readSession()}`}, cache: 'no-store'});
          if (!response.ok) { const error = await response.json().catch(() => ({})); throw new Error(error.message || '下载失败，请重新生成'); }
          const url = URL.createObjectURL(await response.blob());
          const link = document.createElement('a'); link.href = url; link.download = 'gre-personal-data.json'; link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000); status.textContent = '已下载';
        }); row.append(' ', button);
      }
      list.append(row);
    }
  }
  exportButton.onclick = () => action(async () => {
    if (!password.value) throw new Error('请再次输入当前密码');
    await api('/data/exports', jsonOptions('POST', {password: password.value})); await load(); status.textContent = '导出已生成，请在15分钟内下载';
  });
  refresh.onclick = () => action(async () => { await load(); status.textContent = '记录已刷新'; });
  deleteButton.onclick = () => action(async () => {
    if (!password.value || confirmation.value !== 'DELETE MY DATA') throw new Error('请填写密码和完整删除确认短语');
    await api('/data/delete', jsonOptions('POST', {password: password.value, confirmation: confirmation.value}));
    clearSession(); location.replace('/login?deleted=1');
  });
  action(async () => { await load(); status.textContent = ''; });
}
