import { api, clearSession, jsonOptions, readSession, saveSession } from './auth.js';

const $ = id => document.getElementById(id);
let mode = 'login';

function message(value, error = false) {
  $('message').hidden = false;
  $('message').textContent = value;
  $('message').classList.toggle('error', error);
}

function switchMode(next) {
  mode = next;
  const register = mode === 'register';
  $('login-tab').setAttribute('aria-selected', String(!register));
  $('register-tab').setAttribute('aria-selected', String(register));
  $('auth-panel').setAttribute('aria-labelledby', register ? 'register-tab' : 'login-tab');
  $('auth-title').textContent = register ? '开启你的学习空间' : '欢迎回来';
  $('auth-description').textContent = register ? '创建账户，从第一份学习笔记开始。' : '登录后，继续整理你的学习资料。';
  $('display-field').hidden = !register;
  $('display-name').required = register;
  $('username').minLength = register ? 3 : 1;
  if (register) $('username').pattern = '[A-Za-z0-9_.\\-]+';
  else $('username').removeAttribute('pattern');
  $('password').minLength = register ? 8 : 1;
  $('password').autocomplete = register ? 'new-password' : 'current-password';
  $('password-hint').hidden = !register;
  $('submit').textContent = register ? '创建账户' : '登录并进入主页 →';
  $('message').hidden = true;
}

$('login-tab').onclick = () => switchMode('login');
$('register-tab').onclick = () => switchMode('register');
$('toggle-password').onclick = () => {
  const visible = $('password').type === 'password';
  $('password').type = visible ? 'text' : 'password';
  $('toggle-password').textContent = visible ? '隐藏' : '显示';
  $('toggle-password').setAttribute('aria-pressed', String(visible));
};

$('auth-form').onsubmit = async event => {
  event.preventDefault();
  const controls = [...document.querySelectorAll('button')];
  controls.forEach(button => button.disabled = true);
  const payload = { username: $('username').value.trim(), password: $('password').value };
  try {
    if (mode === 'register') {
      payload.display_name = $('display-name').value.trim();
      await api('/auth/register', jsonOptions('POST', payload), { redirectOnUnauthorized: false });
      switchMode('login');
      message('注册成功，请登录进入你的学习主页。');
      $('password').focus();
    } else {
      const result = await api('/auth/login', jsonOptions('POST', payload), { redirectOnUnauthorized: false });
      saveSession(result.token);
      $('password').value = '';
      location.replace('/home');
    }
  } catch (error) {
    message(error.message, true);
  } finally {
    controls.forEach(button => button.disabled = false);
  }
};

if (new URLSearchParams(location.search).has('expired')) message('登录已失效，请重新登录。');
if (readSession()) {
  try {
    await api('/auth/me', {}, { redirectOnUnauthorized: false });
    location.replace('/home');
  } catch {
    clearSession();
  }
}
