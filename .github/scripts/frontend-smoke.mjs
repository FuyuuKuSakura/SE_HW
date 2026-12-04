#!/usr/bin/env node
/**
 * 前端 + offline-seed.js smoke。
 *
 * 静态检查：index.html 品牌/标题/脚本引用、内联脚本语法、离线种子结构。
 * API 检查（设置 CC_SMOKE_API 时）：
 *   - /app 可访问，且引用同源的 offline-seed.js
 *   - offline-seed.js 由后端同源返回
 *   - /api/v1/bootstrap 与离线种子的用户/商品/订单/评论/评价 id 集合一致
 */
import { existsSync, readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import vm from 'node:vm';

const LEGACY_BRAND = '\u4e13\u4e13';
const NEW_BRAND = '\u4f20\u4f20';
const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(process.env.CC_SMOKE_ROOT || resolve(SCRIPT_DIR, '../..'));
const API_BASE = (process.env.CC_SMOKE_API || '').replace(/\/+$/, '');
const BRAND_ONLY = process.argv.includes('--brand-check');

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

function fail(message) {
  throw new Error(message);
}

function assert(condition, message) {
  if (!condition) fail(message);
}

function ok(message) {
  console.log(`  OK   ${message}`);
}

function brandCheck() {
  // 测试代码会用旧品牌做“不得出现”的反向断言，因此从品牌扫描中排除测试文件；
  // 用户可见文件（index.html、offline-seed.js、文档等）仍必须全部改为新品牌。
  const result = spawnSync(
    'git',
    [
      'grep', '-n', '-I', '--untracked', '--exclude-standard',
      LEGACY_BRAND, '--', '.',
      ':(exclude)server/test_api.py',
      ':(exclude)**/test_*.py',
      ':(exclude)**/*_test.py',
    ],
    { cwd: REPO_ROOT, encoding: 'utf8' },
  );
  if (result.error) fail(`无法执行 git grep：${result.error.message}`);
  if (result.status === 0) {
    const hits = result.stdout.trim().split('\n').filter(Boolean);
    console.error(hits.slice(0, 80).join('\n'));
    fail(`仓库中仍有旧品牌 ${hits.length} 处，应统一为“${NEW_BRAND}”`);
  }
  if (result.status !== 1) {
    fail(`git grep 异常退出（${result.status}）：${(result.stderr || '').trim()}`);
  }
  ok(`仓库内无旧品牌，项目名为“${NEW_BRAND}”`);
}

function checkIndexHtml() {
  const indexPath = resolve(REPO_ROOT, 'index.html');
  assert(existsSync(indexPath), `缺少 ${indexPath}`);
  const html = readFileSync(indexPath, 'utf8');
  assert(/<!doctype html>/i.test(html), 'index.html 缺少 DOCTYPE');
  assert(!html.includes(LEGACY_BRAND), 'index.html 仍含旧品牌');
  assert(html.includes(NEW_BRAND), `index.html 未出现品牌“${NEW_BRAND}”`);
  assert(
    new RegExp(`<title[^>]*>[\\s\\S]*?${NEW_BRAND}[\\s\\S]*?</title>`, 'i').test(html),
    `index.html 的 <title> 不是“${NEW_BRAND}”`,
  );

  const tag = html.match(
    /<script\b[^>]*\bsrc\s*=\s*["']([^"']*offline-seed\.js[^"']*)["'][^>]*>/i,
  );
  assert(tag, 'index.html 未通过 <script src="...offline-seed.js"> 引入离线种子');
  assert(html.includes('CC_OFFLINE_SEED'), 'index.html 未使用 window.CC_OFFLINE_SEED');
  assert(html.includes('assets/images.js'), 'index.html 未引入外部商品图片脚本');
  assert(html.includes('assets/avatars.js'), 'index.html 未引入外部头像脚本');

  for (const [asset, marker] of [['assets/images.js', 'window.IMG'], ['assets/avatars.js', 'window.AVATAR']]) {
    const assetPath = resolve(REPO_ROOT, asset);
    assert(existsSync(assetPath), `缺少静态资源 ${asset}`);
    assert(readFileSync(assetPath, 'utf8').includes(marker), `${asset} 未定义 ${marker}`);
  }
  assert(existsSync(resolve(REPO_ROOT, 'assets/img/i1.jpg')), '缺少 assets/img/i1.jpg');
  assert(existsSync(resolve(REPO_ROOT, 'assets/avatar/naiwa.png')), '缺少 assets/avatar/naiwa.png');

  let blocks = 0;
  const re = /<script\b([^>]*)>([\s\S]*?)<\/script>/gi;
  let match;
  while ((match = re.exec(html))) {
    blocks += 1;
    const attrs = match[1] || '';
    if (/\bsrc\s*=/.test(attrs)) continue;
    if (/\btype\s*=\s*["']module["']/i.test(attrs)) continue;
    const code = match[2];
    if (!code.trim()) continue;
    try {
      new vm.Script(code, { filename: `index.html#inline-${blocks}` });
    } catch (error) {
      fail(`index.html 内联脚本 #${blocks} 语法错误：${error.message}`);
    }
  }

  ok(`index.html 品牌、标题、offline-seed.js 引用通过（扫描 ${blocks} 个 script 块）`);
  return { html, scriptSrc: tag[1] };
}

function evaluateOfflineSeed(code, filename) {
  const sandbox = { console };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  new vm.Script(code, { filename }).runInContext(sandbox);
  const seed = sandbox.window.CC_OFFLINE_SEED || sandbox.CC_OFFLINE_SEED;
  assert(seed && typeof seed === 'object', `${filename} 未定义 window.CC_OFFLINE_SEED`);
  return seed;
}

function idMap(rows, label) {
  assert(Array.isArray(rows), `离线种子缺少数组 ${label}`);
  const map = new Map();
  for (const row of rows) {
    assert(row && typeof row === 'object', `${label} 中存在非对象行`);
    assert(typeof row.id === 'string' && row.id, `${label} 中存在缺少 id 的行`);
    assert(!map.has(row.id), `${label} 中 id 重复：${row.id}`);
    map.set(row.id, row);
  }
  return map;
}

function validateSeed(seed, source) {
  assert(seed.user && typeof seed.user === 'object', `${source} 缺少 user`);
  for (const key of ['users', 'items', 'orders', 'comments', 'reviews']) {
    assert(Array.isArray(seed[key]) && seed[key].length > 0, `${source} 缺少非空数组 ${key}`);
  }
  assert(!JSON.stringify(seed).includes(LEGACY_BRAND), `${source} 数据中仍含旧品牌`);

  const users = idMap(seed.users, 'users');
  const items = idMap(seed.items, 'items');
  const orders = idMap(seed.orders, 'orders');
  const comments = idMap(seed.comments, 'comments');
  idMap(seed.reviews, 'reviews');

  assert(users.size === seed.users.length, 'users 存在重复 id');
  assert(items.size === seed.items.length, 'items 存在重复 id');
  assert(orders.size === seed.orders.length, 'orders 存在重复 id');
  assert(comments.size === seed.comments.length, 'comments 存在重复 id');
  assert(users.has(seed.user.id), 'user.id 不在 users 中');

  for (const item of seed.items) {
    assert(users.has(item.sellerId), `商品 ${item.id} 的 sellerId 不存在`);
    assert(typeof item.status === 'string', `商品 ${item.id} 缺少 status`);
  }
  for (const order of seed.orders) {
    assert(users.has(order.buyerId), `订单 ${order.id} 的 buyerId 不存在`);
    assert(users.has(order.sellerId), `订单 ${order.id} 的 sellerId 不存在`);
    assert(items.has(order.itemId), `订单 ${order.id} 的 itemId 不存在`);
  }
  for (const comment of seed.comments) {
    assert(users.has(comment.userId), `评论 ${comment.id} 的 userId 不存在`);
    assert(items.has(comment.itemId), `评论 ${comment.id} 的 itemId 不存在`);
    if (comment.parentId) {
      assert(comments.has(comment.parentId), `评论 ${comment.id} 的 parentId 不存在`);
    }
  }
  for (const review of seed.reviews) {
    if (review.buyer && review.buyer.id) {
      assert(users.has(review.buyer.id), `评价 ${review.id} 的 buyer.id 不存在`);
    }
    if (review.item && review.item.id) {
      assert(items.has(review.item.id), `评价 ${review.id} 的 item.id 不存在`);
    }
  }
  for (const key of ['categories', 'conditions', 'modes']) {
    if (seed[key] !== undefined) {
      assert(Array.isArray(seed[key]) && seed[key].length > 0, `${source} 的 ${key} 不是非空数组`);
    }
  }

  ok(
    `${source}: user/items/orders/comments/reviews 结构通过` +
      `（${seed.users.length}/${seed.items.length}/${seed.orders.length}/${seed.comments.length}/${seed.reviews.length}）`,
  );
}

function checkOfflineSeedFile() {
  const path = resolve(REPO_ROOT, 'offline-seed.js');
  assert(existsSync(path), `缺少 ${path}（根目录离线种子）`);
  const code = readFileSync(path, 'utf8');
  assert(!code.includes(LEGACY_BRAND), 'offline-seed.js 仍含旧品牌');
  const seed = evaluateOfflineSeed(code, 'offline-seed.js');
  validateSeed(seed, 'offline-seed.js');
  return { code, seed };
}

async function waitForServer() {
  let lastError = 'unknown';
  for (let attempt = 0; attempt < 80; attempt += 1) {
    try {
      const response = await fetch(`${API_BASE}/api/v1/categories`, {
        signal: AbortSignal.timeout(3000),
      });
      if (response.ok) return;
      lastError = `HTTP ${response.status}`;
    } catch (error) {
      lastError = error.message;
    }
    await sleep(250);
  }
  fail(`后端未在 20 秒内就绪：${lastError}`);
}

async function fetchText(url, options = {}) {
  const response = await fetch(url, { signal: AbortSignal.timeout(10000), ...options });
  const text = await response.text();
  assert(response.ok, `GET ${url} 返回 HTTP ${response.status}：${text.slice(0, 200)}`);
  return { response, text };
}

async function fetchJson(url, options = {}) {
  const { response, text } = await fetchText(url, options);
  let body;
  try {
    body = JSON.parse(text);
  } catch {
    fail(`GET ${url} 未返回 JSON：${text.slice(0, 200)}`);
  }
  if (body.code !== 0) {
    fail(`${url} 业务失败：HTTP ${response.status} code ${body.code} ${body.message || ''}`);
  }
  return body.data;
}

function compareIdSets(localRows, apiRows, label) {
  assert(
    localRows.length === apiRows.length,
    `${label} 数量不一致：offline=${localRows.length} api=${apiRows.length}`,
  );
  const localIds = localRows.map((row) => row.id).sort();
  const apiIds = apiRows.map((row) => row.id).sort();
  assert(
    JSON.stringify(localIds) === JSON.stringify(apiIds),
    `${label} id 集合不一致：offline-only=${localIds.filter((id) => !apiIds.includes(id)).slice(0, 5)} ` +
      `api-only=${apiIds.filter((id) => !localIds.includes(id)).slice(0, 5)}`,
  );
  ok(`${label} 与 /api/v1/bootstrap 一致（${apiRows.length} 条）`);
}

async function checkApi(indexInfo, localSeed) {
  await waitForServer();
  ok(`后端已就绪：${API_BASE}`);

  const appUrl = new URL('/app', `${API_BASE}/`);
  const { response: appResponse, text: servedHtml } = await fetchText(appUrl.href);
  assert(
    (appResponse.headers.get('content-type') || '').includes('text/html'),
    `/app content-type 不是 HTML：${appResponse.headers.get('content-type')}`,
  );
  assert(servedHtml.includes('CC_OFFLINE_SEED'), '/app 返回的 index.html 未使用 CC_OFFLINE_SEED');
  assert(!servedHtml.includes(LEGACY_BRAND), '/app 返回的 index.html 仍含旧品牌');
  ok('/app 同源返回前端页面');

  const imageScriptUrl = new URL('assets/images.js', appUrl);
  const { response: imageScriptResponse, text: imageScriptCode } = await fetchText(imageScriptUrl.href);
  assert(
    /javascript|ecmascript/i.test(imageScriptResponse.headers.get('content-type') || ''),
    `assets/images.js content-type 不是 JS：${imageScriptResponse.headers.get('content-type')}`,
  );
  assert(imageScriptCode.includes('window.IMG'), 'assets/images.js 未定义 window.IMG');

  const avatarScriptUrl = new URL('assets/avatars.js', appUrl);
  const { text: avatarScriptCode } = await fetchText(avatarScriptUrl.href);
  assert(avatarScriptCode.includes('window.AVATAR'), 'assets/avatars.js 未定义 window.AVATAR');

  const imageUrl = new URL('assets/img/i1.jpg', appUrl);
  const imageResponse = await fetch(imageUrl.href, { signal: AbortSignal.timeout(10000) });
  assert(imageResponse.ok, `GET ${imageUrl.pathname} 返回 HTTP ${imageResponse.status}`);
  assert(
    (imageResponse.headers.get('content-type') || '').startsWith('image/'),
    `图片 content-type 异常：${imageResponse.headers.get('content-type')}`,
  );

  const aliasUrl = new URL('/app/assets/images.js', `${API_BASE}/`);
  const { text: aliasCode } = await fetchText(aliasUrl.href);
  assert(aliasCode.includes('window.IMG'), '/app/assets 别名未返回图片脚本');

  ok('/app 与 /app/assets 外部资源可用');

  const scriptUrl = new URL(indexInfo.scriptSrc, appUrl);
  assert(
    scriptUrl.origin === appUrl.origin,
    `offline-seed.js 必须同源：${scriptUrl.origin} != ${appUrl.origin}`,
  );
  const { response: seedResponse, text: servedSeedCode } = await fetchText(scriptUrl.href);
  const seedContentType = seedResponse.headers.get('content-type') || '';
  assert(
    /javascript|ecmascript/i.test(seedContentType),
    `offline-seed.js content-type 不是 JS：${seedContentType}`,
  );
  assert(
    servedSeedCode.includes('CC_OFFLINE_SEED'),
    `${scriptUrl.pathname} 未定义 window.CC_OFFLINE_SEED`,
  );
  const servedSeed = evaluateOfflineSeed(servedSeedCode, scriptUrl.pathname);
  validateSeed(servedSeed, 'served offline-seed.js');
  for (const key of ['users', 'items', 'orders', 'comments', 'reviews']) {
    compareIdSets(localSeed[key], servedSeed[key], `offline-seed ${key}`);
  }
  ok('后端同源提供 offline-seed.js');

  const login = await fetchJson(`${API_BASE}/api/v1/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ account: 'naiwa', password: 'x' }),
  });
  assert(login.token, '登录响应缺少 token');
  const bootstrap = await fetchJson(`${API_BASE}/api/v1/bootstrap`, {
    headers: { Authorization: `Bearer ${login.token}` },
  });

  assert(
    localSeed.user.id === bootstrap.user.id,
    `离线种子 user.id=${localSeed.user.id} 与 bootstrap user.id=${bootstrap.user.id} 不一致`,
  );
  for (const key of ['users', 'items', 'orders', 'comments', 'reviews']) {
    compareIdSets(localSeed[key], bootstrap[key], `bootstrap ${key}`);
  }
  for (const key of ['categories', 'conditions', 'modes']) {
    if (localSeed[key] !== undefined) {
      assert(
        JSON.stringify(localSeed[key]) === JSON.stringify(bootstrap[key]),
        `离线种子 ${key} 与 /api/v1/bootstrap 不一致`,
      );
    }
  }
  ok('离线种子与在线 /api/v1/bootstrap 数据统一');
}

async function main() {
  if (BRAND_ONLY) {
    brandCheck();
    console.log('brand check: PASS');
    return;
  }

  console.log(`frontend smoke: ${REPO_ROOT}`);
  const indexInfo = checkIndexHtml();
  const { seed: localSeed } = checkOfflineSeedFile();

  if (!API_BASE) {
    console.log('frontend smoke: PASS（静态检查；未设置 CC_SMOKE_API）');
    return;
  }

  await checkApi(indexInfo, localSeed);
  console.log('frontend smoke: PASS');
}

main().catch((error) => {
  console.error(`  FAIL ${error.message}`);
  process.exitCode = 1;
});
