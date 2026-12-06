/* AutoFleet Pro - Service Worker
 * index.html 등을 수정해 배포했다면 아래 CACHE 버전 숫자를 올리세요 (v1 -> v2).
 * data.json 은 항상 네트워크 우선(오프라인일 때만 마지막 사본 사용).
 */
const CACHE = 'autofleet-v2';
const SHELL = ['./', 'index.html', 'manifest.webmanifest', 'icon.svg'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.hostname === 'api.github.com') return;                 // GitHub API 는 캐시하지 않음

  // data.json: 네트워크 우선
  if (url.origin === location.origin && url.pathname.endsWith('/data.json')) {
    const key = new Request(url.origin + url.pathname);
    e.respondWith(
      fetch(req).then(res => { if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(key, copy)); } return res; })
                .catch(() => caches.match(key).then(r => r || new Response('{}', { status: 503 })))
    );
    return;
  }

  // 그 외: 캐시 우선 + 백그라운드 갱신
  e.respondWith(
    caches.match(req, { ignoreSearch: req.mode === 'navigate' }).then(cached => {
      const net = fetch(req).then(res => {
        if (res && (res.ok || res.type === 'opaque')) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)); }
        return res;
      }).catch(() => cached);
      return cached || net;
    })
  );
});
