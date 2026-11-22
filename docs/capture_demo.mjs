import { spawn } from 'node:child_process';
import { writeFileSync } from 'node:fs';

const edgePath = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const profilePath = 'C:\\AI-translate\\koboldchat\\koboldchat_ai_web\\docs\\edge-profile';
const suggestionPath = 'C:\\AI-translate\\koboldchat\\koboldchat_ai_web\\docs\\demo-kobold-suggestion.png';
const acceptedPath = 'C:\\AI-translate\\koboldchat\\koboldchat_ai_web\\docs\\demo-kobold-accepted.png';
const edge = spawn(edgePath, [
  '--headless',
  '--disable-gpu',
  '--no-first-run',
  '--remote-debugging-port=9223',
  '--remote-allow-origins=*',
  `--user-data-dir=${profilePath}`,
  'about:blank'
], { windowsHide: true, stdio: 'ignore' });

const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
let version;
for (let i = 0; i < 20; i++) {
  try {
    version = await fetch('http://127.0.0.1:9223/json/version').then(r => r.json());
    break;
  } catch {
    await pause(500);
  }
}
if (!version) throw new Error('Edge DevTools did not start');

const tabs = await fetch('http://127.0.0.1:9223/json/list').then(r => r.json());
const page = tabs.find(tab => tab.type === 'page');
if (!page) throw new Error('No Edge page available');

const socket = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, { once: true });
  socket.addEventListener('error', reject, { once: true });
});

let nextId = 0;
const pending = new Map();
socket.addEventListener('message', event => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    pending.get(message.id)(message);
    pending.delete(message.id);
  }
});
function cdp(method, params = {}) {
  const id = ++nextId;
  socket.send(JSON.stringify({ id, method, params }));
  return new Promise(resolve => pending.set(id, resolve));
}

await cdp('Page.enable');
await cdp('Runtime.enable');
await cdp('Page.navigate', { url: 'http://127.0.0.1:5000' });
await pause(1200);

const text = 'Карова паслась на лугу.';
await cdp('Runtime.evaluate', {
  expression: `document.getElementById('text-input').value = ${JSON.stringify(text)}; document.getElementById('check-btn').click();`
});
let status = '';
for (let i = 0; i < 80; i++) {
  await pause(500);
  const result = await cdp('Runtime.evaluate', {
    expression: `document.getElementById('check-status')?.textContent || ''`,
    returnByValue: true
  });
  status = result.result?.result?.value || '';
  if (status.startsWith('Найдено ошибок:') || status.startsWith('Ошибка:')) break;
}
if (!status.startsWith('Найдено ошибок:')) throw new Error(`Demo did not finish: ${status}`);
await pause(300);
const suggestion = await cdp('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true });
writeFileSync(suggestionPath, Buffer.from(suggestion.result.data, 'base64'));

await cdp('Runtime.evaluate', {
  expression: `document.querySelector('.apply-btn')?.click()`
});
await pause(300);
const accepted = await cdp('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true });
writeFileSync(acceptedPath, Buffer.from(accepted.result.data, 'base64'));

socket.close();
edge.kill();
process.stdout.write(`Saved both demo screenshots; ${status}`);
