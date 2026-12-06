const fs = require('fs');
const path = require('path');

const dataDir = path.join(__dirname, '..', 'data');
const files = fs.readdirSync(dataDir).filter(f => f.endsWith('.json') && f !== 'lessons.json' && !f.startsWith('dict_'));

const segEn = new Intl.Segmenter('en', { granularity: 'word' });
const segJa = new Intl.Segmenter('ja', { granularity: 'word' });
const segZh = new Intl.Segmenter('zh', { granularity: 'word' });

const cnt = { en: new Map(), ja: new Map(), zh: new Map() };
const bump = (m, k) => { if (k) m.set(k, (m.get(k) || 0) + 1); };

for (const f of files) {
  const sc = JSON.parse(fs.readFileSync(path.join(dataDir, f), 'utf8'));
  if (sc.langs) {
    for (const [lang, seg] of [['en', segEn], ['ja', segJa], ['zh', segZh]]) {
      const lines = (sc.langs[lang] && sc.langs[lang].lines) || [];
      for (const ln of lines) {
        for (const s of seg.segment(ln.text || '')) {
          if (!s.isWordLike) continue;
          const w = lang === 'en' ? s.segment.toLowerCase() : s.segment;
          if (lang === 'en' && /^\d+$/.test(w)) continue;
          if (lang !== 'en' && /^[\dA-Za-z]+$/.test(w)) continue;
          bump(cnt[lang], w);
        }
      }
    }
  } else {
    for (const ln of (sc.lines || [])) {
      for (const s of segEn.segment(ln.en || '')) {
        if (!s.isWordLike) continue;
        const w = s.segment.toLowerCase();
        if (!/^\d+$/.test(w)) bump(cnt.en, w);
      }
    }
  }
}

const topList = (m, limit) => [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, limit).map(([w]) => w);

console.log('V8 Intl.Segmenter unique words -> EN:', cnt.en.size, '| JA:', cnt.ja.size, '| ZH:', cnt.zh.size);
const out = {
  en: topList(cnt.en, 20000),
  ja: topList(cnt.ja, 20000),
  zh: topList(cnt.zh, 20000),
};
fs.writeFileSync(path.join(__dirname, 'cache_v8_vocab.json'), JSON.stringify(out, null, 2));
console.log('Saved top vocab:', out.en.length, out.ja.length, out.zh.length);
