// 앱 쉘·대본 JSON은 네트워크 우선(오프라인 시 캐시 폴백), 구버전 캐시 자동 정리
const SHELL = 'lb-shell-v5';
const FILES = [
  './',
  'index.html',
  'app.js',
  'manifest.json',
  'icon.svg',
  'data/lessons.json',
  'data/intern_01.json',
  'data/intern_02.json',
  'data/intern_03.json',
  'data/intern_04.json',
  'data/intern_05.json',
  'data/intern_06.json'
];

self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(SHELL)
      .then(c => c.addAll(FILES.map(f => new Request(f, { cache: 'reload' }))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k.startsWith('lb-shell-') && k !== SHELL).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin || e.request.method !== 'GET') return;
  e.respondWith(
    fetch(e.request.url, { cache: 'no-cache' })
      .then(r => {
        if (r.ok) {
          const copy = r.clone();
          caches.open(SHELL).then(c => c.put(e.request, copy));
        }
        return r;
      })
      .catch(() => caches.match(e.request, { ignoreSearch: true }))
  );
});
