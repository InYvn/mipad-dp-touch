'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const ids = ['status', 'split', 'ink', 'mic-on', 'mic-off', 'compat', 'status-button'];
const html = fs.readFileSync(path.join(__dirname, 'module_svid/webroot/index.html'), 'utf8');
for (const id of ids) assert(html.includes('id="' + id + '"'));
assert(html.includes('自动提供 USB 麦克风'));
assert(!html.includes('普通双接口 + 麦克风'));
const nodes = Object.fromEntries(ids.map(id => [id, {
  textContent: '', disabled: true,
  addEventListener(event, fn) { this[event] = fn; },
}]));
const calls = [], pending = [];
let response;
function reply(code, text) {
  response = `__MIPAD__${code}:${Buffer.from(text, 'utf8').toString('base64')}`;
}
const context = {
  document: { getElementById: id => nodes[id], addEventListener(event, fn) { this[event] = fn; } },
  window: { ksu: { exec(cmd) { calls.push(cmd); return response; } } },
  setTimeout: fn => pending.push(fn), atob, TextDecoder,
};
const source = fs.readFileSync(path.join(__dirname, 'module_svid/webroot/ui.js'), 'utf8');
function poll(message) {
  assert.equal(pending.length, 1);
  reply(0, 'Mipad DP Touch：' + message);
  pending.shift()(); // scheduled refresh
  pending.shift()(); // bridge execution
  assert.match(calls.at(-1), /action\.sh status /);
  assert.equal(nodes.status.textContent, message);
}
function reconnect() {
  poll('当前版本的双接口模块已加载。');
  assert.equal(pending.length, 0);
}
reply(0, '正在自动启用。');
vm.runInNewContext(source, context);
assert(nodes.split.disabled);
pending.shift()();
assert.match(calls[0], /action\.sh status /);
assert.match(calls[0], /test -r [^ ]+\/activation\.sh && /);
assert.equal(nodes.status.textContent, '正在自动启用。');
poll('双接口已准备，请接回 Mac。');
reconnect();
assert(calls.every(cmd => /action\.sh status /.test(cmd)));
assert(!nodes.split.disabled);
reply(0, '已准备，请接回 Mac。');
nodes.split.click();
nodes.compat.click();
assert.equal(pending.length, 1);
pending.shift()();
assert.match(calls.at(-1), /action\.sh touch /);
assert.equal(nodes.status.textContent, '已准备，请接回 Mac。');
reconnect();
reply(1, '切换失败，回退未确认。');
nodes.compat.click();
pending.shift()();
assert.match(calls.at(-1), /action\.sh compat /);
assert.equal(nodes.status.textContent, '切换失败，回退未确认。');
response = 'unrecognized response';
nodes['status-button'].click();
pending.shift()();
assert.match(nodes.status.textContent, /未能确认/);
reply(0, '正在自动启用。请拔掉 USB-C 线。');
nodes['status-button'].click();
pending.shift()();
assert.equal(pending.length, 1);
context.document.hidden = true;
pending.shift()();
assert.equal(pending.length, 0);
context.document.hidden = false;
context.document.visibilitychange();
pending.shift()();
assert.match(calls.at(-1), /action\.sh status /);
reply(0, '双接口已准备，请接回 Mac。');
pending.shift()();
pending.shift()();
assert.match(nodes.status.textContent, /双接口已准备/);
reconnect();
reply(0, '正在自动启用。');
nodes['status-button'].click();
pending.shift()();
nodes.compat.click();
reply(0, '兼容模式已准备。');
pending.shift()();  // old refresh timer cannot supersede a manual action
pending.shift()();
assert.match(calls.at(-1), /action\.sh compat /);
reconnect();
reply(0, '笔优先双接口已准备。');
nodes.ink.click();
nodes.split.click();
assert(nodes.ink.disabled && nodes.split.disabled);
assert.equal(pending.length, 1);
pending.shift()();
assert.match(calls.at(-1), /action\.sh pen /);
assert.equal(nodes.status.textContent, '笔优先双接口已准备。');
assert(!nodes.ink.disabled);
for (let i = 0; i < 30; i++) poll('笔优先双接口已准备。');
assert.equal(pending.length, 0);
assert.equal(calls.filter(cmd => /action\.sh pen /.test(cmd)).length, 1);
for (const mode of ['mic-off','mic-on']) {
  const enabled = mode === 'mic-on';
  reply(0, enabled ? '触控和 USB 麦克风已准备。' : '双接口已准备，请接回 Mac。');
  nodes[mode].click();
  nodes[mode].click();
  assert(nodes[mode].disabled);
  pending.shift()();
  assert.match(calls.at(-1), new RegExp('action\\.sh ' + mode + ' '));
  assert.equal(calls.filter(cmd => cmd.includes('action.sh ' + mode + ' ')).length, 1);
  poll(enabled ? 'USB 麦克风接口已连接' : '双接口模块已加载。');
}
reply(0, '兼容模块已加载');
vm.runInNewContext(source, { ...context, document: { ...context.document,
  getElementById: id => ['ink','mic-on','mic-off'].includes(id) ? null : nodes[id] } });
pending.shift()();
assert.match(calls.at(-1), /action\.sh status /);
vm.runInNewContext(source, { ...context, window: {} });
assert.match(nodes.status.textContent, /从 KernelSU/);
console.log('PASS: pending status refresh, explicit mode switch, duplicate click, bridge failures');
