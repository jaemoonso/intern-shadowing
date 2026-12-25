// 앱 쉘·대본 JSON은 네트워크 우선(오프라인 시 캐시 폴백), 음성은 "저장"한 것만 캐시 + HTTP 206 Range 지원
const SHELL = 'lb-shell-v31';
const AUDIO_CACHE = 'audio-kokoro-v1';
const FILES = [
  './',
  'index.html',
  'app.js',
  'manifest.json',
  'icon-192.png',
  'icon-512.png',
  'apple-touch-icon.png',
  'data/lessons.json'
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
      .then(keys => Promise.all(
        keys
          .filter(k => (k.startsWith('lb-shell-') && k !== SHELL) || k === 'audio' || k.startsWith('audio-hq96-') || (k.startsWith('audio-kokoro-') && k !== AUDIO_CACHE))
          .map(k => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

async function serveAudio(req) {
  const hit = await (await caches.open(AUDIO_CACHE)).match(req.url);
  if (!hit) return fetch(req);
  const range = /bytes=(\d+)-(\d*)/.exec(req.headers.get('range') || '');
  if (!range) return hit;
  const b = await hit.blob();
  const from = +range[1];
  const to = range[2] ? Math.min(+range[2], b.size - 1) : b.size - 1;
  return new Response(b.slice(from, to + 1), {
    status: 206,
    headers: {
      'Content-Type': 'audio/mpeg',
      'Content-Range': `bytes ${from}-${to}/${b.size}`,
      'Content-Length': String(to - from + 1),
      'Accept-Ranges': 'bytes'
    }
  });
}

self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin || e.request.method !== 'GET') return;
  if (u.pathname.endsWith('.mp3')) {
    if (e.request.destination) e.respondWith(serveAudio(e.request));
    return;
  }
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
