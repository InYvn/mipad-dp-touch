'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const ids = ['status', 'split', 'compat', 'status-button'];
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
  document: { getElementById: id => nodes[id] },
  window: { ksu: { exec(cmd) { calls.push(cmd); return response; } } },
  setTimeout: fn => pending.push(fn), atob, TextDecoder,
};
const source = fs.readFileSync(path.join(__dirname, 'module_svid/webroot/ui.js'), 'utf8');
reply(0, '兼容模块已加载');
vm.runInNewContext(source, context);
assert(nodes.split.disabled);
pending.shift()();
assert.match(calls[0], /action\.sh status /);
assert.match(calls[0], /test -r [^ ]+\/activation\.sh && /);
assert.equal(nodes.status.textContent, '兼容模块已加载');
assert(!nodes.split.disabled);
reply(0, '已准备，请接回 Mac。');
nodes.split.click();
nodes.compat.click();
assert.equal(pending.length, 1);
pending.shift()();
assert.match(calls[1], /action\.sh split /);
assert.equal(nodes.status.textContent, '已准备，请接回 Mac。');
reply(1, '切换失败，回退未确认。');
nodes.compat.click();
pending.shift()();
assert.match(calls[2], /action\.sh compat /);
assert.equal(nodes.status.textContent, '切换失败，回退未确认。');
response = 'unrecognized response';
nodes['status-button'].click();
pending.shift()();
assert.match(nodes.status.textContent, /未能确认/);
vm.runInNewContext(source, { ...context, window: {} });
assert.match(nodes.status.textContent, /从 KernelSU/);
console.log('PASS: status, explicit activation and fallback, duplicate click, bridge failures');
