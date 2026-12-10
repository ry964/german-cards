// 外壳缓存优先、数据网络优先。改了 index.html 等外壳文件要把版本号 +1。
const CACHE = 'gc-shell-v6';
const SHELL = ['./', 'index.html', 'words.html', 'manifest.webmanifest', 'icon.svg', 'icon-192.png', 'icon-512.png'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))); self.clients.claim(); });
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;   // GitHub API 不经过缓存
  const isShell = SHELL.some(p => u.pathname.endsWith('/' + p.replace('./', ''))) && !u.pathname.includes('/data/');
  if (isShell) {
    // 外壳：先网络（拿到新版），断网再用缓存
    e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); return r; }).catch(() => caches.match(e.request)));
  } else {
    e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); return r; }).catch(() => caches.match(e.request)));
  }
});
