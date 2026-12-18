#!/usr/bin/env node
/**
 * Embed static PNG fallbacks for every Plotly figure in a built dashboard.
 *
 * Some preview surfaces (sandboxed iframes, script-blocked HTML viewers,
 * size-capped document previewers) never execute the inlined Plotly bundle, so
 * the figure containers stay empty and the dashboard looks like it has no
 * charts. This script renders the page in headless Chrome, screenshots each
 * `.figure-container` that Plotly drew, and embeds the PNG as a data URI inside
 * the container. When JavaScript runs normally the fallbacks are removed and
 * the live, interactive Plotly charts are used instead.
 *
 * Usage:
 *   node scripts/embed_figure_fallbacks.mjs <dashboard.html> [--scale 1.5]
 *
 * Chrome discovery: CHROME_PATH env var, else the bundled Chromium under
 * ~/.hermes/tools. If Chrome cannot be found the script exits 0 and leaves the
 * dashboard unchanged, so builds never depend on a browser being installed.
 */

import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';

const args = process.argv.slice(2);
if (!args.length) {
  console.error('usage: node embed_figure_fallbacks.mjs <dashboard.html> [--scale N]');
  process.exit(2);
}
const htmlPath = path.resolve(args[0]);
const scaleFlag = args.indexOf('--scale');
const SCALE = scaleFlag >= 0 ? Number(args[scaleFlag + 1]) || 1.5 : 1.5;
const PORT = 9400 + Math.floor(Math.random() * 400);
const LIBS = '/tmp/opencode/libs/usr/lib/x86_64-linux-gnu';

function findChrome() {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  const candidates = [
    '/home/coder/.hermes/tools/chromium-1208/chrome-linux64/chrome',
    '/home/coder/.hermes/tools/chromium/chrome-linux64/chrome',
  ];
  return candidates.find(p => fs.existsSync(p));
}

const chromePath = findChrome();
if (!chromePath) {
  console.warn('embed_figure_fallbacks: no Chrome found, skipping (dashboard unchanged)');
  process.exit(0);
}
if (!fs.existsSync(htmlPath)) {
  console.error(`embed_figure_fallbacks: missing ${htmlPath}`);
  process.exit(2);
}

const sleep = ms => new Promise(r => setTimeout(r, ms));
const url = 'file://' + htmlPath.split(path.sep).map(encodeURIComponent).join('/');
const userDataDir = fs.mkdtempSync('/tmp/roc-fig-');
const env = {
  ...process.env,
  LD_LIBRARY_PATH: [LIBS, process.env.LD_LIBRARY_PATH].filter(Boolean).join(':'),
};
const chrome = spawn(chromePath, [
  '--headless', '--no-sandbox', '--disable-gpu', '--hide-scrollbars',
  '--disable-dev-shm-usage', '--no-first-run', '--no-default-browser-check',
  `--remote-debugging-port=${PORT}`,
  `--user-data-dir=${userDataDir}`,
  '--window-size=1280,2000',
  'about:blank',
], { env, stdio: 'ignore' });

function cleanup(code) {
  try { chrome.kill('SIGKILL'); } catch {}
  try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch {}
  process.exit(code);
}

(async () => {
  let version = null;
  for (let i = 0; i < 120 && !version; i++) {
    try {
      version = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json();
    } catch {
      await sleep(150);
    }
  }
  if (!version) {
    console.warn('embed_figure_fallbacks: Chrome did not start, skipping');
    cleanup(0);
  }

  const ws = new WebSocket(version.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = reject;
  });

  let seq = 0;
  const pending = new Map();
  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      pending.get(msg.id)(msg);
      pending.delete(msg.id);
    }
  };
  const send = (method, params = {}, sessionId) => new Promise(resolve => {
    const id = ++seq;
    pending.set(id, resolve);
    ws.send(JSON.stringify({ id, method, params, sessionId }));
  });

  const created = await send('Target.createTarget', { url });
  const attached = await send('Target.attachToTarget', {
    targetId: created.result.targetId,
    flatten: true,
  });
  const sid = attached.result.sessionId;
  await send('Page.enable', {}, sid);
  await send('Runtime.enable', {}, sid);
  await sleep(1200);

  const evalJs = async expression => {
    const res = await send('Runtime.evaluate', {
      expression, returnByValue: true, awaitPromise: true,
    }, sid);
    return res.result?.result?.value;
  };

  // Wait for the last figure to finish drawing (Plotly renders asynchronously).
  let drawn = 0;
  for (let i = 0; i < 100; i++) {
    drawn = await evalJs(`document.querySelectorAll('.figure-container.js-plotly-plot, .figure-container .js-plotly-plot').length`) || 0;
    const expected = await evalJs(`document.querySelectorAll('.figure-container').length`) || 0;
    if (drawn > 0 && (i > 25 || drawn >= expected)) break;
    await sleep(200);
  }
  const plotlyType = await evalJs('typeof Plotly');
  console.log(`embed_figure_fallbacks: Plotly=${plotlyType}, figures drawn=${drawn}`);
  if (!drawn) {
    console.warn('embed_figure_fallbacks: no figures rendered, leaving dashboard unchanged');
    cleanup(0);
  }

  // Open any closed <details> so appendix figures are measurable, then wait a beat.
  await evalJs(`document.querySelectorAll('details:not([open])').forEach(d => { d.open = true; }); true`);
  await sleep(600);

  const boxes = await evalJs(`JSON.stringify(
    Array.from(document.querySelectorAll('.figure-container'))
      .filter(el => el.classList.contains('js-plotly-plot') ||
        el.querySelector('.js-plotly-plot') || el.querySelector('svg'))
      .map(el => {
        const r = el.getBoundingClientRect();
        return {
          id: el.id,
          x: r.left + window.scrollX,
          y: r.top + window.scrollY,
          w: r.width,
          h: r.height,
        };
      })
      .filter(b => b.id && b.w > 20 && b.h > 20)
  )`);
  const targets = JSON.parse(boxes || '[]');
  if (!targets.length) {
    console.warn('embed_figure_fallbacks: no measurable figures, leaving dashboard unchanged');
    cleanup(0);
  }

  let html = fs.readFileSync(htmlPath, 'utf8');
  let injected = 0;
  let totalBytes = 0;

  for (const box of targets) {
    // The satellite-backed field map is photographic; JPEG keeps its static
    // preview an order of magnitude smaller than PNG.
    const useJpeg = box.id === 'fig-map';
    const shot = await send('Page.captureScreenshot', {
      format: useJpeg ? 'jpeg' : 'png',
      ...(useJpeg ? { quality: 82 } : {}),
      captureBeyondViewport: true,
      optimizeForSpeed: true,
      clip: { x: box.x, y: box.y, width: box.w, height: box.h, scale: SCALE },
    }, sid);
    const png = Buffer.from(shot.result.data, 'base64');
    const dataUri = (useJpeg ? 'data:image/jpeg;base64,' : 'data:image/png;base64,') +
      png.toString('base64');

    // The built template leaves each container empty: <div id="..." ...></div>
    const re = new RegExp(`(<div id="${box.id}"[^>]*>)(\\s*)(</div>)`);
    if (!re.test(html)) {
      console.warn(`  skip ${box.id}: container not empty or not found`);
      continue;
    }
    const img = `<img class="figure-fallback-img" alt="Static preview of the ${box.id} chart" ` +
      `style="display:block;width:100%;height:auto;" src="${dataUri}">`;
    html = html.replace(re, `$1${img}$3`);
    injected += 1;
    totalBytes += png.length;
  }

  // Remove fallbacks whenever the live Plotly render succeeds.
  if (!html.includes('Static fallbacks are only for script-blocked previews')) {
    const marker = '        renderFigure(';
    const snippet = [
      "        // Static fallbacks are only for script-blocked previews; drop them",
      "        // once we know Plotly is available and the live charts can draw.",
      "        if (typeof Plotly !== 'undefined') {",
      "            document.querySelectorAll('.figure-fallback-img').forEach(el => el.remove());",
      "        }",
      '',
    ].join('\n') + marker;
    if (html.includes(marker)) {
      html = html.replace(marker, snippet);
    }
  }

  fs.writeFileSync(htmlPath, html);
  console.log(
    `embed_figure_fallbacks: embedded ${injected} figure previews ` +
    `(${(totalBytes / 1024).toFixed(0)} KB PNG) into ${path.basename(htmlPath)}`,
  );
  cleanup(0);
})().catch(err => {
  console.warn(`embed_figure_fallbacks: ${err.message}, leaving dashboard unchanged`);
  cleanup(0);
});
