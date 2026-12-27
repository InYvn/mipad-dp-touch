'use strict';

const statusBox = document.getElementById('status');
const actions = {
  split: document.getElementById('split'),
  compat: document.getElementById('compat'),
  status: document.getElementById('status-button'),
};
// A cached page may not have the ink button yet.
const inkButton = document.getElementById('ink');
if (inkButton) actions.ink = inkButton;
for (const mode of ['mic-off', 'mic-on', 'mic', 'inkmic']) {
  const button = document.getElementById(mode);
  if (button) actions[mode] = button;
}
const mod = '/data/adb/modules/mipad_dptouch_fullsplit_local';
// Never call the older action.sh from a cached page after a downgrade:
// old actions ignored the status argument and made changes instead.
const entry = 'test -r ' + mod + '/activation.sh && /data/adb/ksu/bin/busybox sh -o standalone ' + mod + '/action.sh ';
// The test1 page used its plain touch buttons to explicitly remove UAC2.
const verbs = Object.freeze({
  split: actions.mic ? 'split' : 'touch', ink: actions.mic ? 'ink' : 'pen',
  'mic-off': 'mic-off', 'mic-on': 'mic-on', mic: 'mic', inkmic: 'inkmic',
  compat: 'compat', status: 'status',
});
let busy = false;
let request = 0;
let waiting = false;
let readyPolls = 0;

function run(mode) {
  if (busy || !Object.hasOwn(verbs, mode)) return;
  busy = true;
  const id = ++request;
  const refresh = mode === 'status' && waiting;
  waiting = false;
  for (const button of Object.values(actions)) button.disabled = true;
  if (!refresh) statusBox.textContent = mode === 'status' ? '正在检查模块状态…' : '正在切换，请先不要接线…';
  // KernelSU 3.3.1 uses libsu fastCmd, which returns only the last line.
  // Encode stdout and the exit status in one line; avoid javascript: callbacks.
  setTimeout(() => {
    try {
      const result = String(window.ksu.exec('out=$(' + entry + verbs[mode] +
        ' 2>&1); rc=$?; printf "__MIPAD__%s:" "$rc"; printf %s "$out" | /data/adb/ksu/bin/busybox base64 -w 0; printf "\\n"'));
      const match = result.match(/^__MIPAD__(\d+):([A-Za-z0-9+/=]*)\s*$/);
      if (!match) throw new Error('missing exit status');
      const output = new TextDecoder().decode(Uint8Array.from(atob(match[2]), c => c.charCodeAt(0))).trim();
      const message = output.replace(/^Mipad DP Touch：/, '') ||
        (match[1] === '0' ? '操作完成。' : '操作未完成，请确认 KernelSU 授权和模块状态。');
      if (statusBox.textContent !== message) statusBox.textContent = message;
      // Observe a waiting install and the first reconnect. Only ever repeat
      // read-only status, never a mode change or a failed transaction.
      const preparing = message.includes('正在自动启用');
      if (!refresh || preparing) readyPolls = 0;
      if (match[1] === '0' && (preparing || (message.includes('已准备') && readyPolls++ < 30))) {
        waiting = true;
        setTimeout(() => {
          if (id === request && !document.hidden) run('status');
        }, 2000);
      }
    } catch {
      statusBox.textContent = '未能确认结果。请不要整机重启，可稍后刷新状态。';
    } finally {
      busy = false;
      for (const button of Object.values(actions)) button.disabled = false;
    }
  }, 60);
}

if (!window.ksu || typeof window.ksu.exec !== 'function') {
  statusBox.textContent = '请从 KernelSU 的模块页面打开此界面。';
} else {
  for (const [mode, button] of Object.entries(actions)) button.addEventListener('click', () => run(mode));
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && waiting) run('status');
  });
  run('status');
}
