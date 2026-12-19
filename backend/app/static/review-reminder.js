import { api } from './auth.js';

let pending = false;

export async function loadReviewReminder() {
  const root = document.getElementById('review-reminder');
  if (pending || !root.hidden) return;
  pending = true;
  try {
    const data = await api('/review/reminders/claim', {method:'POST'});
    if (!data) return;
    root.querySelector('span').textContent = '有 ' + data.due_count + ' 项复习到期。';
    root.hidden = false;
  } catch {
    // The overview remains usable if the optional reminder request fails.
  } finally {
    pending = false;
  }
}
