(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const au = $('au');
  const get = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
  const put = (k, v) => { try { localStorage.setItem(k, String(v)); } catch {} };
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const clock = s => {
    if (!isFinite(s) || s < 0) return '0:00';
    return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
  };

  const CODE = { en: 'en-US', ja: 'ja-JP', zh: 'zh-CN' };
  const SHORT = { en: '영', ja: '일', zh: '중' };
  const IPA_LABEL = { en: 'IPA', ja: '읽기', zh: '병음' };
  const LANG_NAME = { en: '영어', ja: '일본어', zh: '중국어' };

  // App state
  let catalog = { categories: [], movies: [], groups: [], lessons: [] };
  let category = null;
  let movie = null;
  let group = null;
  let lesson = null;
  let scene = null;
  let tracks = {};
  let availLangs = [];
  let activeTrack = null;
  let lines = [];

  // Preferences
  let lang = get('lb_lang', 'en');
  if (!['en', 'ja', 'zh'].includes(lang)) lang = 'en';
  let mode = get('lb_mode', 'block'); // 'scene' | 'block' | 'shadow'
  let view = get('lb_view', 'both');  // 'both' | 'en' | 'ko' | 'hide'
  let showIpa = get('lb_ipa', 'on') === 'on';
  let showPr = get('lb_pr', 'on') === 'on';
  let showTip = get('lb_tip', 'on') === 'on';
  let showBlks = get('lb_blks', 'on') === 'on';
  let showDict = get('lb_dict', 'off') === 'on';
  let loopMode = get('lb_loop', 'off'); // 'off' | 'all' | 'one'
  if (!['off', 'all', 'one'].includes(loopMode)) loopMode = 'off';
  let sec = +get('lb_sec', 3) || 3;
  let sceneGap = get('lb_cgap', get('lb_sauto', 'off') === 'on' ? 'auto' : 'off');
  if (!['off', '0.5', '1', '1.5', '3', 'auto'].includes(sceneGap)) sceneGap = 'off';
  let sceneAuto = sceneGap === 'auto';
  let contPlay = get('lb_cont', 'off') === 'on';
  let preset = get('lb_preset', 'std'); // 'std' | 'fast' | 'blk'
  let slowConfirm = get('lb_slow', 'on') === 'on';
  let blockGap = get('lb_bgap', '1.5');
  if (!['0.5', '1', '1.5', '3', 'auto'].includes(blockGap)) blockGap = '1.5';
  let shadowGap = get('lb_sgap', '1.5');
  if (!['0.5', '1', '1.5', '3', 'auto'].includes(shadowGap)) shadowGap = '1.5';
  let shadowReps = +get('lb_sreps', 1) || 1;
  let baseRate = +get('lb_rate', '1') || 1;

  // Audio playback & drill state
  let ready = false;
  let pollId = null;
  let pauseTimer = null;
  let pauseAnimId = null;
  let drag = false;
  let now = -1;
  let ab = [];
  let drillSteps = [];
  let stepIdx = 0;
  let held = false;
  let sceneHeld = false;
  let singleBlockTarget = null;
  let activeStepEnd = 0;

  const lineText = ln => (ln && (ln.text || ln.en)) || '';
  const wordCount = s => (s || '').trim().split(/\s+/).filter(Boolean).length;
  const cjkLen = s => (s || '').replace(/[。！？!?、，,.\s「」『』“”"'—…・]/g, '').length;
  const isShortBlock = s => (lang === 'en' ? wordCount(s) <= 2 : cjkLen(s) <= 4);

  function buildDrillGroups(blks) {
    const joiner = lang === 'en' ? ' ' : '';
    const groups = blks.map((b, bi) => ({
      indices: [bi],
      as: b.as,
      ae: b.ae,
      en: b.text || b.en || '',
      ko: b.ko || ''
    }));

    let changed = true;
    while (changed && groups.length > 1) {
      changed = false;
      for (let i = 0; i < groups.length; i++) {
        if (isShortBlock(groups[i].en)) {
          const isLast = i === groups.length - 1;
          const prevOpen = i > 0 && !/[.!?。！？]["'」』]?$/.test(groups[i - 1].en.trim());
          const endsSentence = /[.!?。！？]["'」』]?$/.test(groups[i].en.trim());
          const mergeWithPrev = isLast || (i > 0 && prevOpen && endsSentence);

          if (mergeWithPrev) {
            const prev = groups[i - 1];
            prev.indices = prev.indices.concat(groups[i].indices);
            prev.ae = groups[i].ae;
            prev.en = prev.en + joiner + groups[i].en;
            if (groups[i].ko) prev.ko = prev.ko ? (prev.ko + ' ' + groups[i].ko) : groups[i].ko;
            groups.splice(i, 1);
          } else {
            const next = groups[i + 1];
            groups[i].indices = groups[i].indices.concat(next.indices);
            groups[i].ae = next.ae;
            groups[i].en = groups[i].en + joiner + next.en;
            if (next.ko) groups[i].ko = groups[i].ko ? (groups[i].ko + ' ' + next.ko) : next.ko;
            groups.splice(i + 1, 1);
          }
          changed = true;
          break;
        }
      }
    }
    return groups;
  }

  const isDone = id => get(`lb_done_${id}`, '0') === '1';
  const setDone = (id, v) => put(`lb_done_${id}`, v ? '1' : '0');

  const PRESETS = {
    std:  { full1: 3, block: 4, full2: 1 },
    fast: { full1: 1, block: 2, full2: 1 },
    blk:  { full1: 0, block: 4, full2: 1 }
  };

  // --- Audio Helpers (0.01s precision, 0 ads, iOS Lock Screen safe) ---
  let inRestGap = false;
  let restEndAt = 0;
  let restDoneFn = null;
  let restFrozenTime = 0;

  // --- Zero-Stutter Spaced WAV Engine (inserts true digital 0-silence blanks between sentences like original app!) ---
  const SPACED_HZ = 24000;
  const pcmCache = new Map(); // url -> Float32Array (24kHz mono)
  let spacedBuildSeq = 0;
  let spacedActive = false;
  let spacedBlobUrl = '';
  let spacedCues = []; // [{ as, ae }]

  const wantSpacedScene = () =>
    mode === 'scene' && !singleBlockTarget && sceneGap !== 'off' && sceneGap !== 'auto' && loopMode !== 'one';

  const lineStart = k => (spacedActive && spacedCues[k]) ? spacedCues[k].as : (lines[k] ? lines[k].as : 0);
  const lineEnd = k => (spacedActive && spacedCues[k]) ? spacedCues[k].ae : (lines[k] ? lines[k].ae : 0);

  function buildSpacedWavBlob(parts, totalSamples) {
    const buf = new ArrayBuffer(44 + totalSamples * 2);
    const v = new DataView(buf);
    const str = (off, s) => { for (let i = 0; i < s.length; i++) v.setUint8(off + i, s.charCodeAt(i)); };
    str(0, 'RIFF');
    v.setUint32(4, 36 + totalSamples * 2, true);
    str(8, 'WAVEfmt ');
    v.setUint32(16, 16, true);
    v.setUint16(20, 1, true);
    v.setUint16(22, 1, true);
    v.setUint32(24, SPACED_HZ, true);
    v.setUint32(28, SPACED_HZ * 2, true);
    v.setUint16(32, 2, true);
    v.setUint16(34, 16, true);
    str(36, 'data');
    v.setUint32(40, totalSamples * 2, true);
    const i16 = new Int16Array(buf, 44, totalSamples);
    const fadeLen = Math.min(120, Math.floor(SPACED_HZ * 0.005)); // 5ms micro-fade -> 0 click!
    for (let p = 0; p < parts.length; p++) {
      const at = parts[p][0];
      const a = parts[p][1];
      const len = a.length;
      for (let i = 0; i < len; i++) {
        let s = a[i];
        if (i < fadeLen) s *= (i / fadeLen);
        else if (i > len - fadeLen) s *= ((len - i) / fadeLen);
        i16[at + i] = s <= -1 ? -32768 : (s >= 1 ? 32767 : (s * 32767) | 0);
      }
    }
    return new Blob([buf], { type: 'audio/wav' });
  }

  async function decodeTrackPcm(url) {
    if (pcmCache.has(url)) return pcmCache.get(url);
    let res = null;
    if ('caches' in window) {
      try { res = await (await caches.open('audio-kokoro-v1')).match(url); } catch {}
    }
    if (!res) res = await fetch(url);
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const arr = await res.arrayBuffer();
    const OfflineCtx = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    const ctx = new OfflineCtx(1, 1, SPACED_HZ);
    const audioBuf = await new Promise((ok, no) => ctx.decodeAudioData(arr, ok, no));
    const pcm = new Float32Array(audioBuf.getChannelData(0));
    if (pcmCache.size >= 4) {
      const oldest = pcmCache.keys().next().value;
      pcmCache.delete(oldest);
    }
    pcmCache.set(url, pcm);
    return pcm;
  }

  function clearSpacedTrack(restoreOriginalSrc = true) {
    spacedBuildSeq++;
    const wasSpaced = spacedActive;
    spacedActive = false;
    spacedCues = [];
    if (spacedBlobUrl) {
      URL.revokeObjectURL(spacedBlobUrl);
      spacedBlobUrl = '';
    }
    if (wasSpaced && restoreOriginalSrc && activeTrack && activeTrack.audio) {
      ready = false;
      au.src = activeTrack.audio;
      au.playbackRate = au.defaultPlaybackRate = baseRate;
    }
  }

  async function ensureSpacedSceneTrack(targetLineIdx = 0, autoPlayAfter = false) {
    if (!wantSpacedScene() || !activeTrack || !activeTrack.audio || !lines.length) {
      if (spacedActive) clearSpacedTrack(true);
      return false;
    }
    const mySeq = ++spacedBuildSeq;
    const url = activeTrack.audio;
    const gapSec = +sceneGap || 1;
    try {
      const pcm = await decodeTrackPcm(url);
      if (mySeq !== spacedBuildSeq || !wantSpacedScene()) return false;
      // Scale silence samples by baseRate so real wall-clock pause is always exact gapSec!
      const quietSamples = Math.max(240, Math.round(gapSec * (baseRate || 1) * SPACED_HZ));
      const leadPad = Math.round(0.025 * SPACED_HZ);
      const parts = [];
      const cues = [];
      let at = leadPad;
      for (let k = 0; k < lines.length; k++) {
        const rawFrom = Math.max(0, Math.round((lines[k].as - 0.02) * SPACED_HZ));
        const maxNext = (k + 1 < lines.length) ? Math.round(lines[k + 1].as * SPACED_HZ) : pcm.length;
        const rawTo = Math.min(pcm.length, Math.min(maxNext, Math.round((lines[k].ae + 0.05) * SPACED_HZ)));
        const slice = pcm.subarray(rawFrom, Math.max(rawFrom, rawTo));
        const sTime = at / SPACED_HZ;
        const eTime = (at + slice.length) / SPACED_HZ;
        parts.push([at, slice]);
        cues.push({ as: sTime, ae: eTime });
        at += slice.length + quietSamples;
      }
      if (spacedBlobUrl) URL.revokeObjectURL(spacedBlobUrl);
      spacedBlobUrl = URL.createObjectURL(buildSpacedWavBlob(parts, at));
      spacedCues = cues;
      spacedActive = true;
      ready = false;
      au.src = spacedBlobUrl;
      au.playbackRate = au.defaultPlaybackRate = baseRate;
      syncNativeLoop();
      const idx = Math.max(0, Math.min(cues.length - 1, targetLineIdx));
      highlightActive(idx, -1, false);
      au.currentTime = Math.max(0, cues[idx].as);
      if (autoPlayAfter) {
        au.play().then(() => { setPlayUI(true); startPoll(); }).catch(() => {});
      }
      return true;
    } catch {
      spacedActive = false;
      spacedCues = [];
      return false;
    }
  }

  function setPlayUI(on) {
    $('play').classList.toggle('on', on);
    $('play').setAttribute('aria-label', on ? '일시정지' : '재생');
    if ('mediaSession' in navigator) {
      try { navigator.mediaSession.playbackState = on ? 'playing' : 'paused'; } catch {}
    }
  }

  function syncNativeLoop() {
    au.loop = !inRestGap && mode === 'scene' && !singleBlockTarget && (sceneGap === 'off' || spacedActive) && loopMode === 'all' && ab.length < 2;
  }

  function startPoll() {
    if (pollId) return;
    pollId = setInterval(onAudioTick, 30);
  }

  function stopPoll() {
    if (pollId) { clearInterval(pollId); pollId = null; }
  }

  const isSceneGapMode = () => mode === 'scene' && sceneGap === 'off' && (loopMode === 'one' || ab.length === 2);

  function sceneLineEndTarget(idx) {
    if (spacedActive) {
      if (ab.length === 2 && spacedCues[ab[1]]) {
        return ab[1] + 1 < spacedCues.length ? spacedCues[ab[1] + 1].as - 0.04 : (au.duration || 9999);
      }
      return au.duration || 9999;
    }
    if (sceneGap !== 'off' && lines[idx]) return lineEnd(idx);
    if (ab.length === 2 && lines[ab[1]]) return lineEnd(ab[1]);
    return au.duration || 9999;
  }

  function syncSceneSecUI() {
    const gapMode = isSceneGapMode();
    if ($('sceneBarLbl')) $('sceneBarLbl').textContent = gapMode ? '쉬는 시간' : '뒤로 감기';
    if ($('rew')) $('rew').textContent = gapMode ? `⏱ ${sec}초` : `↺ ${sec}초`;
    document.querySelectorAll('[data-s]').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.s === sec)));
    syncNativeLoop();
  }

  function clearPauseWait(keepMuted = false) {
    inRestGap = false;
    restDoneFn = null;
    if (pauseTimer) { clearTimeout(pauseTimer); pauseTimer = null; }
    if (pauseAnimId) { cancelAnimationFrame(pauseAnimId); pauseAnimId = null; }
    if (!keepMuted && au.muted) au.muted = false;
    $('dbFill').style.width = '0%';
    syncSceneSecUI();
  }

  function finishRestGap() {
    if (!inRestGap) return;
    const fn = restDoneFn;
    inRestGap = false;
    restDoneFn = null;
    if (pauseTimer) { clearTimeout(pauseTimer); pauseTimer = null; }
    if (pauseAnimId) { cancelAnimationFrame(pauseAnimId); pauseAnimId = null; }
    $('dbFill').style.width = '0%';
    syncSceneSecUI();
    // Leave au.muted = true until fn() pauses & seeks to target startSec, so zero residual buffer bleeds out!
    if (fn) fn();
    else if (au.muted) au.muted = false;
  }

  function beginRestGap(waitMs, onTickUI, onDone) {
    stopPoll();
    clearPauseWait();
    restFrozenTime = au.currentTime || 0;
    inRestGap = true;
    restEndAt = performance.now() + waitMs;
    restDoneFn = onDone;
    setPlayUI(true);
    // Keep <audio> actively playing while muted so iOS Lock Screen NEVER revokes audio session!
    au.muted = true;
    au.loop = true;
    if (au.paused) {
      au.currentTime = 0;
      au.play().catch(() => {});
    }
    const started = performance.now();
    const anim = ts => {
      if (!inRestGap) return;
      if (ts >= restEndAt) { finishRestGap(); return; }
      if (onTickUI) onTickUI(ts - started, waitMs);
      pauseAnimId = requestAnimationFrame(anim);
    };
    pauseTimer = setTimeout(finishRestGap, waitMs);
    pauseAnimId = requestAnimationFrame(anim);
  }

  function scheduleSceneRepeat(startSec, endSec, highlightIdx) {
    const gapSec = (sceneGap !== 'off' && sceneGap !== 'auto') ? (+sceneGap || 1) : (sec || 3);
    const waitMs = Math.max(200, gapSec * 1000);
    beginRestGap(
      waitMs,
      (elapsed, total) => {
        const rem = ((total - elapsed) / 1000);
        $('rew').textContent = rem < 1 ? `⏱ ${Math.max(0.1, rem).toFixed(1)}초…` : `⏱ ${Math.ceil(rem)}초…`;
      },
      () => {
        if (highlightIdx >= 0) highlightActive(highlightIdx, -1, true);
        playAudioSegment(startSec, endSec, baseRate);
      }
    );
  }

  function scheduleSceneNextGap(finishedIdx) {
    const waitMs = Math.max(200, (+sceneGap || 1) * 1000);
    beginRestGap(
      waitMs,
      (elapsed, total) => {
        const rem = ((total - elapsed) / 1000);
        $('rew').textContent = rem < 1 ? `⏱ ${Math.max(0.1, rem).toFixed(1)}초…` : `⏱ ${Math.ceil(rem)}초…`;
      },
      () => {
        if (!lines.length) return;
        if (loopMode === 'one' && ab.length < 2) {
          const idx = Math.max(0, Math.min(lines.length - 1, finishedIdx));
          highlightActive(idx, -1, true);
          playAudioSegment(lines[idx].as, lines[idx].ae, baseRate);
          return;
        }
        if (ab.length === 2) {
          const nextIdx = (finishedIdx + 1 > ab[1] || finishedIdx < ab[0]) ? ab[0] : (finishedIdx + 1);
          highlightActive(nextIdx, -1, true);
          playAudioSegment(lines[nextIdx].as, lines[nextIdx].ae, baseRate);
          return;
        }
        if (finishedIdx + 1 < lines.length) {
          const nextIdx = finishedIdx + 1;
          highlightActive(nextIdx, -1, true);
          playAudioSegment(lines[nextIdx].as, lines[nextIdx].ae, baseRate);
          return;
        }
        if (loopMode === 'all') {
          highlightActive(0, -1, true);
          playAudioSegment(lines[0].as, lines[0].ae, baseRate);
        } else if (contPlay && advanceToNextLesson(1)) {
          return;
        } else {
          au.pause();
          setPlayUI(false);
          put(`lb_pos_${scene.id}_${lang}`, 0);
        }
      }
    );
  }

  function stopAllTimers() {
    stopPoll();
    clearPauseWait();
  }

  function playAudioSegment(startSec, endSec, playbackRate) {
    closeYouTube(false);
    const wasMutedKeeper = au.muted || inRestGap;
    clearPauseWait(true);
    held = false;
    sceneHeld = false;
    activeStepEnd = endSec;
    syncNativeLoop();
    const spd = playbackRate != null ? playbackRate : baseRate;
    au.playbackRate = au.defaultPlaybackRate = spd;
    // Pause while still muted BEFORE seeking so MP3 decoder flushes old buffer with zero stutter ("아아아이")!
    if (wasMutedKeeper && !au.paused) {
      au.pause();
    }
    au.currentTime = Math.max(0, startSec);
    au.muted = false;
    if (!au.paused) {
      setPlayUI(true);
      startPoll();
      return;
    }
    au.play().then(() => {
      setPlayUI(true);
      startPoll();
    }).catch(() => {});
  }

  // --- Offline Audio Cache (caches all available language tracks for this scene) ---
  function allTrackAudioUrls() {
    return Object.values(tracks).map(t => t && t.audio).filter(Boolean);
  }

  async function updateSaveBtn() {
    const urls = allTrackAudioUrls();
    if (!('caches' in window) || !scene || !urls.length) {
      $('save').hidden = true;
      return;
    }
    $('save').hidden = false;
    try {
      const c = await caches.open('audio-kokoro-v1');
      const hits = await Promise.all(urls.map(u => c.match(u)));
      $('save').textContent = hits.every(Boolean) ? '저장 ✓' : '저장';
    } catch {
      $('save').textContent = '저장';
    }
  }

  $('save').onclick = async () => {
    const urls = allTrackAudioUrls();
    if (!scene || !urls.length) return;
    $('save').textContent = '저장 중…';
    try {
      const c = await caches.open('audio-kokoro-v1');
      await Promise.all(urls.map(u => c.add(u)));
      updateSaveBtn();
    } catch {
      $('save').textContent = '저장 실패';
    }
  };

  // --- Build 소리튠 Listening Block Steps ---
  function getRange() {
    if (ab.length === 2) return [ab[0], ab[1]];
    return [0, lines.length - 1];
  }

  function buildDrillSteps(startLineIdx) {
    const steps = [];
    const [rStart, rEnd] = getRange();
    const from = Math.max(rStart, Math.min(rEnd, startLineIdx));
    const to = (loopMode === 'one' && ab.length < 2) ? from : rEnd;
    const slowSpd = Math.min(0.75, baseRate);

    if (singleBlockTarget) {
      const { lineIdx, blockIdx } = singleBlockTarget;
      const ln = lines[lineIdx];
      const blks = (ln && Array.isArray(ln.blocks) && ln.blocks.length) ? ln.blocks : [];
      const groups = buildDrillGroups(blks);
      const grp = groups.find(g => g.indices.includes(blockIdx)) || groups[0];
      if (grp) {
        for (let r = 1; r <= 4; r++) {
          const isSlow = slowConfirm && r <= 2;
          const spd = isSlow ? slowSpd : baseRate;
          steps.push({
            lineIdx, blockIndices: grp.indices,
            phase: `${ln.ep || ''} · 소리블록 집중`,
            label: `${r}/4 · ${isSlow ? spd + '× 확인' : spd + '× 원속도'}`,
            s: grp.as, e: grp.ae, rate: spd,
            en: grp.en, ipa: '', pr: '', ko: grp.ko || ln.ko || ''
          });
        }
      }
      return steps;
    }

    if (mode === 'block') {
      const cfg = PRESETS[preset] || PRESETS.std;
      for (let i = from; i <= to; i++) {
        const ln = lines[i];
        const txt = lineText(ln);
        const tag = ln.ep ? `${ln.ep} (${i + 1}/${lines.length})` : `문장 ${i + 1}/${lines.length}`;
        const rawBlks = (Array.isArray(ln.blocks) && ln.blocks.length) ? ln.blocks : [{ as: ln.as, ae: ln.ae, en: txt }];
        const groups = buildDrillGroups(rawBlks);

        if (groups.length === 1) {
          // 아주 짧은 1그룹 문장: 원속도 → 저속 확인 → 원속도 체화
          const seq = preset === 'fast'
            ? (slowConfirm ? [baseRate, slowSpd, baseRate] : [baseRate, baseRate])
            : (slowConfirm ? [baseRate, baseRate, slowSpd, slowSpd, baseRate, baseRate] : [baseRate, baseRate, baseRate]);
          seq.forEach((spd, idx) => {
            const isSlow = spd < baseRate - 0.01;
            steps.push({
              lineIdx: i, blockIndices: groups[0].indices,
              phase: `${tag} · 짧은 통문장 (${isSlow ? '저속 확인' : '원속도'})`,
              label: `${idx + 1}/${seq.length} · ${spd}×`,
              s: ln.as, e: ln.ae, rate: spd,
              en: txt, ipa: ln.ipa || '', pr: ln.pr || '', ko: ln.ko || ''
            });
          });
          continue;
        }

        // 1단계: 문장 전체 듣기 (3회 / 1회 / 0회)
        for (let r = 1; r <= cfg.full1; r++) {
          steps.push({
            lineIdx: i, blockIndices: [],
            phase: `${tag} · 1단계 문장 전체`,
            label: `${r}/${cfg.full1} · ${baseRate}×`,
            s: ln.as, e: ln.ae, rate: baseRate,
            en: txt, ipa: ln.ipa || '', pr: ln.pr || '', ko: ln.ko || ''
          });
        }

        // 2단계: 소리블록별 쪼개기 (짧은 블록은 앞/뒤와 합쳐 자연스럽게 재생)
        groups.forEach((g, gi) => {
          const half = Math.ceil(cfg.block / 2);
          for (let r = 1; r <= cfg.block; r++) {
            const isSlow = slowConfirm && cfg.block >= 2 && r <= half;
            const spd = isSlow ? slowSpd : baseRate;
            steps.push({
              lineIdx: i, blockIndices: g.indices,
              phase: `${tag} · 2단계 소리블록 ${gi + 1}/${groups.length}`,
              label: `${r}/${cfg.block} · ${isSlow ? spd + '× 확인' : spd + '× 원속도'}`,
              s: g.as, e: g.ae, rate: spd,
              en: g.en, ipa: '', pr: '', ko: g.ko || ln.ko || ''
            });
          }
        });

        // 3단계: 문장 전체 재조립 마무리 (1회)
        for (let r = 1; r <= cfg.full2; r++) {
          steps.push({
            lineIdx: i, blockIndices: [],
            phase: `${tag} · 3단계 문장 조립`,
            label: `마무리 · ${baseRate}×`,
            s: ln.as, e: ln.ae, rate: baseRate,
            en: txt, ipa: ln.ipa || '', pr: ln.pr || '', ko: ln.ko || ''
          });
        }
      }
      return steps;
    }

    if (mode === 'shadow') {
      for (let i = from; i <= to; i++) {
        const ln = lines[i];
        const txt = lineText(ln);
        const tag = ln.ep ? `${ln.ep} (${i + 1}/${lines.length})` : `문장 ${i + 1}/${lines.length}`;
        for (let r = 1; r <= shadowReps; r++) {
          steps.push({
            lineIdx: i, blockIndices: [],
            phase: `쉐도잉 · ${tag}`,
            label: shadowReps > 1 ? `${r}/${shadowReps} · ${baseRate}×` : `${baseRate}×`,
            s: ln.as, e: ln.ae, rate: baseRate,
            en: txt, ipa: ln.ipa || '', pr: ln.pr || '', ko: ln.ko || ''
          });
        }
      }
      return steps;
    }

    return steps;
  }

  function renderDrillBanner(st, statusText) {
    if (mode === 'scene' && !singleBlockTarget) {
      $('drillBar').hidden = true;
      return;
    }
    $('drillBar').hidden = false;
    if (!st) {
      $('dbPhase').textContent = mode === 'block' ? '소리블록 훈련 준비' : '문장 쉐도잉 준비';
      $('dbStep').textContent = '';
      $('dbEn').textContent = '재생(▶)을 누르거나 아래 문장·소리블록을 탭하세요.';
      $('dbIpa').textContent = '';
      $('dbSub').textContent = mode === 'block'
        ? '문장 전체(3회) → 소리블록(0.75× 2회 → 1.0× 2회) → 문장 조립(1회)'
        : '문장을 듣고 쉬는 시간 동안 따라 말해 보세요.';
      $('dbKo').textContent = '';
      return;
    }
    $('dbPhase').textContent = statusText || st.phase;
    $('dbStep').textContent = st.label;
    $('dbEn').textContent = view === 'ko' ? st.ko : (view === 'hide' ? '••• (듣고 따라 말해 보세요)' : st.en);
    $('dbIpa').textContent = (showIpa && view !== 'ko' && view !== 'hide' && st.ipa) ? st.ipa : '';
    $('dbSub').textContent = (showPr && view !== 'ko' && view !== 'hide' && st.pr) ? st.pr : '';
    $('dbKo').textContent = (view === 'both' && st.ko) ? st.ko : '';
  }

  function highlightActive(lineIdx, activeIndices, scroll) {
    const activeSet = new Set(Array.isArray(activeIndices) ? activeIndices : (activeIndices >= 0 ? [activeIndices] : []));
    const cards = [...$('sc').children];
    if (lineIdx !== now) {
      now = lineIdx;
      cards.forEach((c, idx) => c.classList.toggle('now', idx === lineIdx));
      if (scroll && lineIdx >= 0 && cards[lineIdx]) {
        cards[lineIdx].scrollIntoView({ block: 'center', behavior: 'smooth' });
      }
    }
    cards.forEach((c, idx) => {
      c.querySelectorAll('.blk').forEach((b, bi) => {
        b.classList.toggle('active', idx === lineIdx && activeSet.has(bi));
      });
    });
  }

  function startDrillStep(idx, autoPlay = true) {
    if (!drillSteps.length) return;
    if (idx >= drillSteps.length) {
      if (loopMode !== 'off' || ab.length === 2 || singleBlockTarget) {
        idx = 0;
      } else if (contPlay && (mode === 'shadow' ? shadowGap : blockGap) !== 'auto' && advanceToNextLesson()) {
        return;
      } else {
        stopAllTimers();
        au.pause();
        setPlayUI(false);
        renderDrillBanner(drillSteps[drillSteps.length - 1], '훈련 완료! 상단 ✓ 버튼으로 완료 표시할 수 있어요.');
        stepIdx = 0;
        return;
      }
    }
    stepIdx = idx;
    const st = drillSteps[stepIdx];
    highlightActive(st.lineIdx, st.blockIndices, true);
    renderDrillBanner(st);
    if (autoPlay) playAudioSegment(st.s, st.e, st.rate);
  }

  function handleStepComplete() {
    const st = drillSteps[stepIdx];
    const gapSetting = mode === 'shadow' ? shadowGap : blockGap;

    if (gapSetting === 'auto') {
      au.pause();
      stopPoll();
      held = true;
      setPlayUI(false);
      renderDrillBanner(st, 'Auto stop · 따라 말한 뒤 ▶ 재생을 누르세요');
      $('dbFill').style.width = '100%';
      return;
    }

    const waitMs = Math.max(200, (+gapSetting || 1.5) * 1000);
    renderDrillBanner(st, `따라 말해 보세요 (${gapSetting}초)`);
    beginRestGap(
      waitMs,
      (elapsed, total) => {
        $('dbFill').style.width = Math.min(100, (elapsed / total) * 100) + '%';
      },
      () => {
        startDrillStep(stepIdx + 1, true);
      }
    );
  }

  // --- 30ms Audio Monitor (+ iOS background ontimeupdate driver) ---
  function onAudioTick() {
    if (!scene) return;
    if (inRestGap) {
      if (performance.now() >= restEndAt) finishRestGap();
      return;
    }
    if (au.paused) return;
    const t = au.currentTime;
    updateSeekBar();

    if (mode !== 'scene' || singleBlockTarget) {
      if (t >= activeStepEnd - 0.015) {
        handleStepComplete();
      }
      return;
    }

    // 'scene' mode: Auto stop (1 sentence at a time, then pause & wait for ▶)
    if (sceneAuto) {
      if (now < 0) highlightActive(Math.max(0, findLineAt(t)), -1, false);
      const curLn = lines[now];
      const endTarget = curLn ? curLn.ae : activeStepEnd;
      if (curLn && t >= endTarget - 0.02) {
        au.pause();
        stopPoll();
        sceneHeld = true;
        setPlayUI(false);
        put(`lb_pos_${scene.id}_${lang}`, curLn.as.toFixed(1));
      }
      return;
    }

    // 'scene' mode: Timed sentence gap (0.5s / 1s / 1.5s / 3s)
    // When spacedActive is true, digital silence blanks are already baked into the WAV stream -> 0 stutter, 0 seek!
    if (sceneGap !== 'off') {
      if (spacedActive) {
        const idx = findLineAt(t);
        highlightActive(idx, -1, true);
        if (ab.length === 2 && spacedCues[ab[1]]) {
          const abWrapAt = (ab[1] + 1 < spacedCues.length) ? (spacedCues[ab[1] + 1].as - 0.04) : ((au.duration || 9999) - 0.04);
          if (t >= abWrapAt) {
            highlightActive(ab[0], -1, true);
            au.currentTime = Math.max(0, spacedCues[ab[0]].as);
          }
        }
        return;
      }
      if (now < 0) highlightActive(Math.max(0, findLineAt(t)), -1, false);
      const curLn = lines[now];
      if (curLn && t >= curLn.ae - 0.02) {
        scheduleSceneNextGap(now);
      }
      return;
    }

    // Standard 'scene' mode: 1-sentence repeat with rest gap (sec)
    if (loopMode === 'one' && ab.length < 2) {
      if (now < 0) highlightActive(Math.max(0, findLineAt(t)), -1, false);
      if (now >= 0 && lines[now] && t >= lines[now].ae - 0.02) {
        scheduleSceneRepeat(lines[now].as, lines[now].ae, now);
      }
      return;
    }

    const idx = findLineAt(t);
    highlightActive(idx, -1, true);
    put(`lb_pos_${scene.id}_${lang}`, t.toFixed(1));

    if (ab.length === 2 && t >= lines[ab[1]].ae - 0.02) {
      scheduleSceneRepeat(lines[ab[0]].as, lines[ab[1]].ae, ab[0]);
    }
  }

  function findLineAt(t) {
    const srcCues = (spacedActive && spacedCues.length === lines.length) ? spacedCues : lines;
    let k = -1;
    for (let i = 0; i < srcCues.length; i++) {
      if (srcCues[i].as <= t + 0.08) k = i;
      else break;
    }
    return k;
  }

  function updateSeekBar() {
    const dur = isFinite(au.duration) ? au.duration : ((activeTrack && activeTrack.audioDuration) || (scene && scene.audioDuration) || 0);
    const cur = inRestGap ? restFrozenTime : (ready ? au.currentTime : 0);
    $('seek').max = dur.toFixed(2);
    $('dur').textContent = clock(dur);
    if (!drag) {
      $('seek').value = cur.toFixed(2);
      $('cur').textContent = clock(cur);
    }
    if ('mediaSession' in navigator && navigator.mediaSession.setPositionState && dur > 0 && isFinite(cur)) {
      try {
        navigator.mediaSession.setPositionState({
          duration: dur,
          playbackRate: au.playbackRate || 1,
          position: Math.max(0, Math.min(dur, cur))
        });
      } catch {}
    }
  }

  au.onloadedmetadata = () => {
    ready = true;
    au.playbackRate = au.defaultPlaybackRate = baseRate;
    syncNativeLoop();
    updateSeekBar();
  };
  au.onplay = () => { setPlayUI(true); if (!inRestGap) startPoll(); };
  au.onpause = () => {
    stopPoll();
    if (!pauseTimer && !inRestGap && !held) setPlayUI(false);
  };
  au.onended = () => {
    if (inRestGap) {
      au.currentTime = 0;
      au.play().catch(() => {});
      return;
    }
    stopPoll();
    if (mode !== 'scene' || singleBlockTarget) {
      handleStepComplete();
      return;
    }
    if (sceneAuto) {
      sceneHeld = true;
      setPlayUI(false);
      return;
    }
    if (sceneGap !== 'off' && !spacedActive) {
      scheduleSceneNextGap(Math.max(0, now >= 0 ? now : lines.length - 1));
      return;
    }
    if (spacedActive && ab.length === 2 && spacedCues[ab[0]]) {
      highlightActive(ab[0], -1, true);
      au.currentTime = Math.max(0, spacedCues[ab[0]].as);
      au.play().catch(() => {});
      return;
    }
    if (ab.length === 2) {
      scheduleSceneRepeat(lines[ab[0]].as, lines[ab[1]].ae, ab[0]);
    } else if (loopMode === 'one' && now >= 0 && lines[now]) {
      scheduleSceneRepeat(lines[now].as, lines[now].ae, now);
    } else if (loopMode === 'all') {
      playAudioSegment(0, au.duration || 9999, baseRate);
    } else if (contPlay && advanceToNextLesson()) {
      return;
    } else {
      setPlayUI(false);
      put(`lb_pos_${scene.id}_${lang}`, 0);
    }
  };
  au.ontimeupdate = () => {
    if (inRestGap) {
      if (performance.now() >= restEndAt) finishRestGap();
      return;
    }
    onAudioTick();
    updateSeekBar();
  };

  // --- Optional On-Demand YouTube Original Clip Drawer (fresh iframe per click!) ---
  function braveUrlFor(vid, startSec) {
    const webUrl = `https://m.youtube.com/watch?v=${encodeURIComponent(vid)}&t=${startSec}s`;
    const ua = navigator.userAgent || '';
    if (/Android/i.test(ua)) {
      return `intent://m.youtube.com/watch?v=${encodeURIComponent(vid)}&t=${startSec}s#Intent;scheme=https;package=com.brave.browser;S.browser_fallback_url=${encodeURIComponent(webUrl)};end`;
    }
    if (/iPhone|iPad|iPod/i.test(ua)) {
      return `brave://open-url?url=${encodeURIComponent(webUrl)}`;
    }
    return `https://www.youtube.com/watch?v=${encodeURIComponent(vid)}&t=${startSec}s`;
  }

  function openYouTubeClip(ln) {
    if (!ln || !ln.vid) return;
    stopAllTimers();
    au.pause();
    setPlayUI(false);
    const startSec = Math.max(0, Math.floor(ln.s || 0));
    const endSec = Math.max(startSec + 2, Math.ceil(ln.e || startSec + 6));
    $('ytLabel').textContent = `🎬 영화 원음 · ${ln.ep || ''} (${ln.sp || '원어민'})`;
    $('ytLink').href = `https://youtu.be/${ln.vid}?t=${startSec}`;
    const bl = $('braveLink');
    bl.href = braveUrlFor(ln.vid, startSec);
    if (!/Android|iPhone|iPad|iPod/i.test(navigator.userAgent || '')) bl.target = '_blank';
    else bl.removeAttribute('target');
    $('ytDrawer').hidden = false;
    const slot = $('ytSlot');
    slot.innerHTML = '';
    const ifr = document.createElement('iframe');
    ifr.src = `https://www.youtube.com/embed/${encodeURIComponent(ln.vid)}?start=${startSec}&end=${endSec}&autoplay=1&playsinline=1&rel=0&modestbranding=1`;
    ifr.title = `영화 원음 ${ln.ep || ''}`;
    ifr.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
    ifr.allowFullscreen = true;
    slot.appendChild(ifr);
  }

  function closeYouTube(hide = true) {
    const slot = $('ytSlot');
    if (slot) slot.innerHTML = '';
    if (hide) $('ytDrawer').hidden = true;
  }

  $('ytClose').onclick = () => closeYouTube(true);

  // --- Offline Word Dictionary + SpeechSynthesis + Free Gemini AI Paraphrasing ---
  const dictCache = {};
  const segmenters = {};
  let activeWordSpan = null;
  let activeWordCtx = null;
  let pendingAiAction = null;

  function speakTTS(text, langCode, rate = 0.95) {
    if (!('speechSynthesis' in window) || !text) return;
    if (!au.paused) { au.pause(); setPlayUI(false); }
    try {
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = langCode || CODE[lang] || 'en-US';
      u.rate = rate;
      const voices = speechSynthesis.getVoices ? speechSynthesis.getVoices() : [];
      const prefix = u.lang.split('-')[0].toLowerCase();
      const match = voices.find(v => v.lang === u.lang && /Natural|Neural|Google|Siri|Premium/i.test(v.name))
        || voices.find(v => v.lang === u.lang)
        || voices.find(v => v.lang && v.lang.toLowerCase().startsWith(prefix));
      if (match) u.voice = match;
      speechSynthesis.speak(u);
    } catch {}
  }

  async function ensureDict(langKey) {
    if (dictCache[langKey]) return dictCache[langKey];
    try {
      const r = await fetch(`data/dict_${langKey}.json`);
      dictCache[langKey] = r.ok ? await r.json() : {};
    } catch {
      dictCache[langKey] = {};
    }
    return dictCache[langKey];
  }

  function lookupInDict(d, rawWord, langKey) {
    if (!d || !rawWord) return null;
    if (langKey !== 'en') return d[rawWord] || null;
    const w = rawWord.toLowerCase();
    if (d[w]) return d[w];
    const clean = w.replace(/'s$|'d$|'ll$|'re$|'ve$|'m$/, '');
    if (clean && d[clean]) return d[clean];
    const stems = [
      w.replace(/ies$/, 'y'),
      w.replace(/es$/, ''),
      w.replace(/s$/, ''),
      w.replace(/ied$/, 'y'),
      w.replace(/ed$/, ''),
      w.replace(/ed$/, 'e'),
      w.replace(/ing$/, ''),
      w.replace(/ing$/, 'e'),
      w.replace(/er$/, ''),
      w.replace(/est$/, ''),
      w.replace(/ly$/, '')
    ];
    for (const st of stems) {
      if (st && st.length >= 2 && d[st]) return d[st];
    }
    return null;
  }

  function closeWordPop() {
    $('wordPop').hidden = true;
    if (activeWordSpan) { activeWordSpan.classList.remove('sel'); activeWordSpan = null; }
    activeWordCtx = null;
  }

  async function openWordPopup(word, ln, spanEl) {
    if (activeWordSpan) activeWordSpan.classList.remove('sel');
    activeWordSpan = spanEl;
    if (spanEl) spanEl.classList.add('sel');
    activeWordCtx = { word, lang, sentence: lineText(ln), ko: ln.ko || '' };

    $('wpWord').textContent = word;
    $('wpIpa').textContent = '';
    $('wpPr').textContent = '';
    $('wpKo').textContent = '사전 찾는 중…';
    $('wpAiOut').hidden = true;
    $('wpAiOut').textContent = '';
    $('wordPop').hidden = false;

    speakTTS(word, CODE[lang], 0.95);

    const d = await ensureDict(lang);
    const hit = lookupInDict(d, word, lang);
    if (hit) {
      $('wpIpa').textContent = hit[0] || '';
      $('wpPr').textContent = hit[1] ? `[${hit[1]}]` : '';
      $('wpKo').textContent = hit[2] || '';
    } else if (getGeminiKey()) {
      $('wpKo').textContent = '✨ 무료 AI로 희귀 어휘 뜻을 확인하는 중…';
      try {
        const lName = LANG_NAME[lang] || '영어';
        const res = await callGeminiJSON(
          `${lName} 문장 "${lineText(ln)}" 안의 어휘 "${word}"에 대해 발음기호(ipa), 한글발음(pr), 한국어 뜻(ko, 25자 이내)을 JSON {"ipa":"...","pr":"...","ko":"..."} 으로 알려줘.`
        );
        if (res && res.ko) {
          const entry = [res.ipa || '', res.pr || '', res.ko];
          d[lang === 'en' ? word.toLowerCase() : word] = entry;
          $('wpIpa').textContent = entry[0];
          $('wpPr').textContent = entry[1] ? `[${entry[1]}]` : '';
          $('wpKo').textContent = entry[2];
        } else {
          $('wpKo').textContent = '아래 ✨ 버튼을 눌러 문맥 속 뜻을 확인해 보세요.';
        }
      } catch {
        $('wpKo').textContent = '아래 ✨ 버튼을 눌러 문맥 속 뜻을 확인해 보세요.';
      }
    } else {
      $('wpKo').textContent = '희귀 어휘/고유명사입니다. 🔑 AI 키를 등록하면 문맥 속 뜻까지 자동 조회됩니다.';
    }
  }

  $('wpSpeak').onclick = () => { if (activeWordCtx) speakTTS(activeWordCtx.word, CODE[activeWordCtx.lang], 0.95); };
  $('wpSlow').onclick = () => { if (activeWordCtx) speakTTS(activeWordCtx.word, CODE[activeWordCtx.lang], 0.65); };
  $('wpClose').onclick = closeWordPop;

  function segmentWordsInto(txEl, text, ln) {
    txEl.innerHTML = '';
    if (!text) return;
    if (typeof Intl !== 'undefined' && Intl.Segmenter) {
      if (!segmenters[lang]) segmenters[lang] = new Intl.Segmenter(lang, { granularity: 'word' });
      for (const s of segmenters[lang].segment(text)) {
        if (s.isWordLike && !/^\d+$/.test(s.segment)) {
          const sp = el('span', 'wd', s.segment);
          sp.onclick = e => {
            if (!showDict) return;
            e.stopPropagation();
            openWordPopup(s.segment, ln, sp);
          };
          txEl.appendChild(sp);
        } else {
          txEl.appendChild(document.createTextNode(s.segment));
        }
      }
      return;
    }
    // Fallback for older browsers without Intl.Segmenter
    text.split(/(\s+)/).forEach(tok => {
      if (!tok || /^\s+$/.test(tok)) { txEl.appendChild(document.createTextNode(tok)); return; }
      const sp = el('span', 'wd', tok);
      sp.onclick = e => {
        if (!showDict) return;
        e.stopPropagation();
        openWordPopup(tok.replace(/^[^A-Za-z0-9\u3040-\u9FFF]+|[^A-Za-z0-9\u3040-\u9FFF']+$/g, '') || tok, ln, sp);
      };
      txEl.appendChild(sp);
    });
  }

  // --- Free Gemini API (Client-only localStorage key, 0 auto-billing) ---
  let cachedModels = null;

  function cleanApiKey(raw) {
    const s = (raw || '').trim();
    const mAiza = s.match(/AIza[0-9A-Za-z_-]{30,}/);
    if (mAiza) return mAiza[0];
    const mAq = s.match(/AQ\.[0-9A-Za-z._-]{25,}/);
    if (mAq) return mAq[0];
    return s.replace(/^(?:GEMINI_API_KEY|GOOGLE_API_KEY)\s*=\s*/i, '').replace(/^["'\s]+|["'\s]+$/g, '');
  }

  function getGeminiKey() { return cleanApiKey(get('lb_gemini_key', '')); }

  function updateAiBadges() {
    const has = !!getGeminiKey();
    if ($('aiBtn')) $('aiBtn').textContent = has ? '🔑 AI ✓' : '🔑 AI';
    if ($('aiBtnHome')) $('aiBtnHome').textContent = has ? '🔑 AI 설정 ✓' : '🔑 AI 설정';
  }

  function openAiModal(onSaved) {
    pendingAiAction = onSaved || null;
    $('aiKeyInput').value = getGeminiKey();
    $('aiKeyInput').type = 'password';
    $('aiToggleVis').textContent = '키 보기';
    $('aiModalMsg').textContent = '';
    $('aiModal').hidden = false;
  }

  $('aiBtn').onclick = () => openAiModal(null);
  $('aiBtnHome').onclick = () => openAiModal(null);
  $('aiCancelBtn').onclick = () => { $('aiModal').hidden = true; pendingAiAction = null; };
  $('aiModal').onclick = e => { if (e.target === $('aiModal')) { $('aiModal').hidden = true; pendingAiAction = null; } };
  $('aiToggleVis').onclick = () => {
    const inp = $('aiKeyInput');
    inp.type = inp.type === 'password' ? 'text' : 'password';
    $('aiToggleVis').textContent = inp.type === 'password' ? '키 보기' : '숨기기';
  };
  $('aiClearBtn').onclick = () => {
    put('lb_gemini_key', '');
    cachedModels = null;
    $('aiKeyInput').value = '';
    updateAiBadges();
    $('aiModalMsg').style.color = 'var(--mut)';
    $('aiModalMsg').textContent = '저장된 API 키를 삭제했습니다.';
  };

  async function discoverGeminiModels(key) {
    const res = await fetch(`https://generativelanguage.googleapis.com/v1beta/models?key=${encodeURIComponent(key)}`);
    if (!res.ok) {
      let detail = '';
      try {
        const ej = await res.json();
        detail = (ej && ej.error && ej.error.message) || '';
      } catch {}
      const err = new Error(res.status === 429 ? 'QUOTA_LIMIT' : `KEY_ERR_${res.status}`);
      err.detail = detail;
      throw err;
    }
    const data = await res.json();
    const all = (data.models || [])
      .filter(m => (m.supportedGenerationMethods || []).includes('generateContent'))
      .map(m => (m.name || '').replace(/^models\//, ''))
      .filter(n => n && /gemini/i.test(n) && !/tts|image|imagen|embedding|vision|audio|robotics|computer-use|learnlm|aqa|veo/i.test(n));

    const flash = all.filter(n => /flash/i.test(n)).sort((a, b) => {
      const score = x => (x.includes('flash-lite') ? 1 : 0) + (x.includes('exp') ? 2 : 0) - (x.includes('latest') ? 1 : 0);
      return score(a) - score(b);
    });
    const rest = all.filter(n => !/flash/i.test(n));
    const list = [...flash, ...rest];
    return list.length ? list.slice(0, 5) : ['gemini-flash-latest', 'gemini-2.5-flash', 'gemini-pro-latest'];
  }

  async function callGeminiJSON(promptText, customKey) {
    const key = cleanApiKey(customKey != null ? customKey : getGeminiKey());
    if (!key) throw new Error('NO_KEY');

    const isAq = /^AQ\./i.test(key);
    let endpoints = [];
    if (isAq) {
      const aqModels = ['gemini-2.5-flash', 'gemini-2.5-flash-lite', 'gemini-3-flash-preview', 'gemini-2.0-flash-001'];
      endpoints = [
        ...aqModels.map(m => `https://aiplatform.googleapis.com/v1/publishers/google/models/${m}:generateContent?key=${encodeURIComponent(key)}`),
        ...aqModels.map(m => `https://generativelanguage.googleapis.com/v1beta/models/${m}:generateContent?key=${encodeURIComponent(key)}`)
      ];
    } else {
      const models = (!customKey && cachedModels && cachedModels.length)
        ? cachedModels
        : await discoverGeminiModels(key);
      if (!customKey) cachedModels = models;
      endpoints = models.map(m => `https://generativelanguage.googleapis.com/v1beta/models/${m}:generateContent?key=${encodeURIComponent(key)}`);
    }

    let lastStatus = 0;
    let lastDetail = '';
    for (const url of endpoints) {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          contents: [{ parts: [{ text: promptText }] }],
          generationConfig: { temperature: 0.35 }
        })
      });
      lastStatus = res.status;
      if (res.status === 404 || res.status === 429 || res.status === 503 || (isAq && (res.status === 401 || res.status === 403))) {
        try { const ej = await res.json(); lastDetail = (ej && ej.error && ej.error.message) || lastDetail; } catch {}
        continue;
      }
      if (!res.ok) {
        try { const ej = await res.json(); lastDetail = (ej && ej.error && ej.error.message) || ''; } catch {}
        const err = new Error(`HTTP_${res.status}`);
        err.detail = lastDetail;
        throw err;
      }
      const data = await res.json();
      const parts = (((data.candidates || [])[0] || {}).content || {}).parts || [];
      const raw = parts.map(p => p.text || '').join('\n').trim();
      const jsonMatch = raw.match(/\{[\s\S]*\}/);
      return JSON.parse(jsonMatch ? jsonMatch[0] : raw);
    }
    if (lastStatus === 429) throw new Error('QUOTA_LIMIT');
    const err = new Error(`HTTP_${lastStatus}`);
    err.detail = lastDetail;
    throw err;
  }

  $('aiSaveBtn').onclick = async () => {
    const rawVal = $('aiKeyInput').value;
    const k = cleanApiKey(rawVal);
    if (!k || k.length < 20 || k.startsWith('...')) {
      $('aiModalMsg').style.color = '#d9534f';
      $('aiModalMsg').textContent = `'키 보기'를 눌러 전체 API 키가 복사되었는지 확인해 주세요. (현재 ${k.length}자)`;
      return;
    }
    $('aiKeyInput').value = k;
    $('aiModalMsg').style.color = 'var(--ac)';
    $('aiModalMsg').textContent = '연결 확인 중…';
    try {
      if (/^AQ\./i.test(k)) {
        await callGeminiJSON('Return JSON {"ok":true}', k);
      } else {
        const models = await discoverGeminiModels(k);
        cachedModels = models;
      }
      put('lb_gemini_key', k);
      updateAiBadges();
      $('aiModalMsg').style.color = 'var(--ok)';
      $('aiModalMsg').textContent = '✓ 무료 Gemini API 연결 성공!';
      const cb = pendingAiAction;
      pendingAiAction = null;
      setTimeout(() => {
        $('aiModal').hidden = true;
        if (cb) cb();
      }, 600);
    } catch (err) {
      $('aiModalMsg').style.color = '#d9534f';
      if (err.message === 'QUOTA_LIMIT') {
        put('lb_gemini_key', k);
        updateAiBadges();
        $('aiModalMsg').textContent = '키는 유효하지만 현재 분당 무료 한도가 찼습니다. 키는 정상 저장되었습니다!';
      } else {
        $('aiModalMsg').textContent = `연결 실패: ${err.detail || err.message} ('키 보기'로 앞뒤 오타나 Google AI Studio의 키 활성 상태를 확인해 주세요)`;
      }
    }
  };
  updateAiBadges();

  $('wpAiBtn').onclick = async () => {
    if (!activeWordCtx) return;
    const run = async () => {
      const ctx = activeWordCtx;
      const cacheKey = `lb_wctx_${ctx.lang}_${ctx.word}_${ctx.sentence.slice(0, 40)}`;
      const cached = get(cacheKey, '');
      const out = $('wpAiOut');
      out.hidden = false;
      if (cached) { out.textContent = cached; return; }
      out.textContent = '✨ 문맥 속 의미를 분석하는 중…';
      try {
        const lName = LANG_NAME[ctx.lang] || '영어';
        const res = await callGeminiJSON(
          `${lName} 문장 "${ctx.sentence}" (뜻: "${ctx.ko}") 안에서 어휘/표현 "${ctx.word}"의 문맥상 정확한 뜻, 발음 팁, 짧은 응용 예문 1개를 한국어로 간결하게 JSON {"note":"..."} 형식으로 알려줘 (120자 이내).`
        );
        const note = res.note || '해설을 불러오지 못했습니다.';
        put(cacheKey, note);
        out.textContent = note;
      } catch (err) {
        out.textContent = err.message === 'QUOTA_LIMIT'
          ? '오늘(또는 분당) 무료 AI 한도에 도달했습니다. 과금은 절대 되지 않으며 잠시 후/내일 자동 초기화됩니다.'
          : 'AI 설정(🔑)에서 무료 API 키를 먼저 확인해 주세요.';
      }
    };
    if (!getGeminiKey()) { openAiModal(run); return; }
    run();
  };

  function renderAltItems(box, items, lnLang) {
    box.innerHTML = '';
    const head = el('div', 'alt-head');
    head.appendChild(el('span', '', '🔄 비슷한 다른 표현 3가지'));
    const clsBtn = el('button', 'yt-btn', '닫기 ✕');
    clsBtn.onclick = e => { e.stopPropagation(); box.hidden = true; };
    head.appendChild(clsBtn);
    box.appendChild(head);

    (items || []).forEach(it => {
      const row = el('div', 'alt-item');
      const top = el('div', 'alt-top');
      top.appendChild(el('span', 'alt-tag', it.tag || '유사 표현'));
      const spk = el('button', 'yt-btn', '🔊 듣기');
      spk.onclick = e => { e.stopPropagation(); speakTTS(it.text, CODE[lnLang], 0.95); };
      top.appendChild(spk);
      row.appendChild(top);
      row.appendChild(el('span', 'alt-tx', it.text || ''));
      if (it.ipa || it.pr) {
        row.appendChild(el('span', 'alt-pr', [it.ipa, it.pr].filter(Boolean).join(' · ')));
      }
      if (it.ko) row.appendChild(el('span', 'alt-ko', it.ko));
      box.appendChild(row);
    });
  }

  async function toggleAltExpressions(card, ln, forceOpen = false) {
    let box = card.querySelector('.alt-box');
    if (box && !forceOpen) {
      box.hidden = !box.hidden;
      return;
    }
    if (!getGeminiKey()) {
      openAiModal(() => toggleAltExpressions(card, ln, true));
      return;
    }
    if (!box) {
      box = el('div', 'alt-box');
      box.onclick = e => e.stopPropagation();
      card.appendChild(box);
    }
    box.hidden = false;
    const txt = lineText(ln);
    const lnLang = lang;
    const cacheKey = `lb_alt1_${lnLang}_${txt.slice(0, 75)}`;
    const cached = get(cacheKey, '');
    if (cached) {
      try { renderAltItems(box, JSON.parse(cached), lnLang); return; } catch {}
    }
    box.textContent = '✨ 무료 AI가 비슷한 다른 표현 3가지를 만드는 중…';
    try {
      const lSpec = lnLang === 'ja'
        ? '일본어(ja), ipa에는 띄어쓰기 히라가나 읽기, pr에는 자연스러운 한글 발음'
        : (lnLang === 'zh'
          ? '중국어 간체(zh), ipa에는 성조 부호 병음(Pinyin), pr에는 자연스러운 한글 발음'
          : '미국식 영어(en), ipa에는 미국식 IPA(/.../), pr에는 연음을 살린 자연스러운 한글 발음');
      const res = await callGeminiJSON(
        `원문: "${txt}" (한국어 뜻: "${ln.ko || ''}")\n` +
        `위 문장과 같은 뜻을 가진 자연스러운 ${lSpec} 대체 표현 3가지를 JSON으로 작성해줘.\n` +
        `형식: {"alts":[{"tag":"쉬운 초보 표현","text":"...","ipa":"...","pr":"...","ko":"한국어 뜻·뉘앙스"},` +
        `{"tag":"원어민 단골 구어","text":"...","ipa":"...","pr":"...","ko":"..."},` +
        `{"tag":"정중한 표현","text":"...","ipa":"...","pr":"...","ko":"..."}]}`
      );
      if (Array.isArray(res.alts) && res.alts.length) {
        put(cacheKey, JSON.stringify(res.alts));
        renderAltItems(box, res.alts, lnLang);
      } else {
        box.textContent = '표현을 생성하지 못했습니다. 다시 눌러주세요.';
      }
    } catch (err) {
      box.textContent = err.message === 'QUOTA_LIMIT'
        ? '⚠️ 오늘(또는 분당) 무료 AI 한도에 도달했습니다. 과금은 0원이며, 잠시 후 또는 내일 다시 시도해 주세요.'
        : '⚠️ AI 호출에 실패했습니다. 상단 🔑 AI 버튼에서 무료 API 키를 확인해 주세요.';
    }
  }

  // --- Render Transcript Cards ---
  function renderLines() {
    const sc = $('sc');
    sc.innerHTML = '';
    lines.forEach((ln, k) => {
      const card = el('div', 'ln');
      const st = el('button', 'star', '☆');
      st.setAttribute('aria-label', '구간 반복 별표');
      st.setAttribute('aria-pressed', 'false');
      st.onclick = e => { e.stopPropagation(); toggleStar(k); };
      card.appendChild(st);

      const meta = el('div', 'ln-meta');
      const ml = el('span', 'ln-meta-l');
      if (ln.sp) ml.appendChild(el('span', 'sp', ln.sp));
      ml.appendChild(el('span', '', ln.ep || `#${k + 1}`));
      meta.appendChild(ml);

      const acts = el('span', 'ln-acts');
      const altb = el('button', 'yt-btn', '🔄 표현');
      altb.title = '이 문장을 비슷한 다른 표현 3가지로 보기';
      altb.onclick = e => { e.stopPropagation(); toggleAltExpressions(card, ln); };
      acts.appendChild(altb);

      if (ln.vid) {
        const ytb = el('button', 'yt-btn', '🎬 원음');
        ytb.title = '실제 영화 유튜브 클립으로 원음 확인';
        ytb.onclick = e => { e.stopPropagation(); openYouTubeClip(ln); };
        acts.appendChild(ytb);
      }
      meta.appendChild(acts);
      card.appendChild(meta);

      const tx = el('span', 'tx');
      tx.lang = CODE[lang] || 'en-US';
      segmentWordsInto(tx, lineText(ln), ln);
      card.appendChild(tx);
      if (ln.ipa) card.appendChild(el('span', 'ipa', ln.ipa));
      if (ln.pr) card.appendChild(el('span', 'pr', ln.pr));
      if (ln.ko) card.appendChild(el('span', 'ko', ln.ko));
      if (ln.tip) card.appendChild(el('div', 'tip', '💡 ' + ln.tip));

      if (Array.isArray(ln.blocks) && ln.blocks.length >= 2) {
        const bw = el('div', 'blks');
        ln.blocks.forEach((b, bi) => {
          const btn = el('button', 'blk');
          btn.append(el('b', '', b.text || b.en || ''));
          if (b.ko) btn.append(el('em', '', b.ko));
          btn.onclick = e => {
            e.stopPropagation();
            if (view === 'hide') card.classList.toggle('reveal');
            if (spacedActive) clearSpacedTrack(true);
            singleBlockTarget = { lineIdx: k, blockIdx: bi };
            drillSteps = buildDrillSteps(k);
            startDrillStep(0, true);
          };
          bw.appendChild(btn);
        });
        card.appendChild(bw);
      }

      card.onclick = () => {
        if (view === 'hide') card.classList.toggle('reveal');
        singleBlockTarget = null;
        if (ab.length === 2 && (k < ab[0] || k > ab[1])) clearAB();
        if (mode === 'scene') {
          renderDrillBanner(null);
          highlightActive(k, -1, false);
          if (wantSpacedScene() && !spacedActive) {
            ensureSpacedSceneTrack(k, true);
          } else {
            playAudioSegment(lineStart(k), sceneLineEndTarget(k), baseRate);
          }
        } else {
          drillSteps = buildDrillSteps(k);
          startDrillStep(0, true);
        }
      };

      sc.appendChild(card);
    });
    showAB();
  }

  // --- A-B Star Loop ---
  function toggleStar(k) {
    if (ab.includes(k)) ab = ab.filter(x => x !== k);
    else if (ab.length === 1) {
      ab = [ab[0], k].sort((a, b) => a - b);
      singleBlockTarget = null;
      if (mode === 'scene') {
        highlightActive(ab[0], -1, true);
        if (wantSpacedScene() && !spacedActive) {
          ensureSpacedSceneTrack(ab[0], true);
        } else {
          playAudioSegment(lineStart(ab[0]), sceneLineEndTarget(ab[0]), baseRate);
        }
      } else {
        drillSteps = buildDrillSteps(ab[0]);
        startDrillStep(0, true);
      }
    } else ab = [k];
    showAB();
  }

  function showAB() {
    [...$('sc').children].forEach((d, k) => {
      const s = d.querySelector('.star');
      if (s) {
        const on = ab.includes(k);
        s.textContent = on ? '★' : '☆';
        s.setAttribute('aria-pressed', String(on));
      }
      d.classList.toggle('inab', ab.length === 2 && k >= ab[0] && k <= ab[1]);
    });
    $('ab').hidden = !ab.length;
    $('abt').textContent = ab.length === 2
      ? `★ 문장 ${ab[0] + 1}~${ab[1] + 1} 구간 반복 중`
      : '★ 반복할 끝 문장의 별을 누르세요';
    syncSceneSecUI();
  }

  function clearAB() {
    ab = [];
    showAB();
    if (mode !== 'scene' && !singleBlockTarget && lines.length) {
      drillSteps = buildDrillSteps(Math.max(0, now));
      stepIdx = 0;
    }
  }

  // --- Mode & Option Sync ---
  function applyOpts() {
    const sc = $('sc');
    sc.dataset.view = view;
    sc.dataset.ipa = showIpa ? 'on' : 'off';
    sc.dataset.pr = showPr ? 'on' : 'off';
    sc.dataset.tip = showTip ? 'on' : 'off';
    sc.dataset.blks = showBlks ? 'on' : 'off';
    sc.dataset.dict = showDict ? 'on' : 'off';

    document.querySelectorAll('[data-m]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.m === mode)));
    document.querySelectorAll('[data-v]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === view)));
    $('dictb').setAttribute('aria-pressed', String(showDict));
    $('ipab').setAttribute('aria-pressed', String(showIpa));
    $('prb').setAttribute('aria-pressed', String(showPr));
    $('tipb').setAttribute('aria-pressed', String(showTip));
    $('blkb').setAttribute('aria-pressed', String(showBlks));

    $('barScene').hidden = mode !== 'scene';
    if ($('barSceneGap')) $('barSceneGap').hidden = mode !== 'scene';
    $('barBlock').hidden = mode !== 'block';
    $('barShadow').hidden = mode !== 'shadow';

    sceneAuto = sceneGap === 'auto';
    document.querySelectorAll('[data-cg]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.cg === sceneGap)));
    if ($('contBtn')) $('contBtn').setAttribute('aria-pressed', String(contPlay));
    if ($('contBtnScene')) $('contBtnScene').setAttribute('aria-pressed', String(contPlay));
    syncSceneSecUI();
    document.querySelectorAll('[data-p]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.p === preset)));
    $('slowToggle').setAttribute('aria-pressed', String(slowConfirm));
    document.querySelectorAll('[data-bg]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.bg === blockGap)));
    document.querySelectorAll('[data-sg]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.sg === shadowGap)));
    document.querySelectorAll('[data-sr]').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.sr === shadowReps)));

    put('lb_mode', mode);
    put('lb_view', view);
    put('lb_ipa', showIpa ? 'on' : 'off');
    put('lb_pr', showPr ? 'on' : 'off');
    put('lb_tip', showTip ? 'on' : 'off');
    put('lb_blks', showBlks ? 'on' : 'off');
    put('lb_dict', showDict ? 'on' : 'off');
    put('lb_sauto', sceneAuto ? 'on' : 'off');
    put('lb_cgap', sceneGap);
    put('lb_cont', contPlay ? 'on' : 'off');
    put('lb_preset', preset);
    put('lb_slow', slowConfirm ? 'on' : 'off');
    put('lb_bgap', blockGap);
    put('lb_sgap', shadowGap);
    put('lb_sreps', shadowReps);

    if (mode === 'scene' && !singleBlockTarget) $('drillBar').hidden = true;
    else if (scene) renderDrillBanner(drillSteps[stepIdx]);
  }

  function resetDrillForCurrentLine(autoPlay = false) {
    stopAllTimers();
    held = false;
    sceneHeld = false;
    singleBlockTarget = null;
    const startLn = Math.max(0, now);
    if (mode === 'scene') {
      renderDrillBanner(null);
      highlightActive(startLn, -1, false);
      if (wantSpacedScene()) {
        ensureSpacedSceneTrack(startLn, autoPlay);
      } else {
        if (spacedActive) clearSpacedTrack(true);
        if (autoPlay && lines[startLn]) {
          playAudioSegment(lineStart(startLn), sceneLineEndTarget(startLn), baseRate);
        }
      }
    } else {
      if (spacedActive) clearSpacedTrack(true);
      drillSteps = buildDrillSteps(startLn);
      stepIdx = 0;
      renderDrillBanner(drillSteps[0]);
      if (autoPlay) startDrillStep(0, true);
    }
  }

  // --- Activate Language Track & Open Scene ---
  function updateLangLabels() {
    $('vboth').textContent = `한/${SHORT[lang] || '영'}`;
    $('vtl').textContent = SHORT[lang] || '영';
    $('ipab').textContent = IPA_LABEL[lang] || 'IPA';
    document.querySelectorAll('[data-l]').forEach(b => {
      const k = b.dataset.l;
      b.hidden = !tracks[k];
      b.setAttribute('aria-pressed', String(k === lang));
    });
  }

  function activateLang(nextLang, preserveLine = false, keepAudioSession = false) {
    const prevIdx = preserveLine ? Math.max(0, now) : 0;
    lang = tracks[nextLang] ? nextLang : (availLangs[0] || 'en');
    if (availLangs.length > 1) put('lb_lang', lang);

    stopAllTimers();
    closeYouTube(true);
    closeWordPop();
    if (!keepAudioSession) {
      au.pause();
      setPlayUI(false);
    }
    ready = false;
    held = false;
    sceneHeld = false;
    ab = [];
    now = -1;
    singleBlockTarget = null;

    activeTrack = tracks[lang] || { audio: '', audioDuration: 0, lines: [] };
    lines = activeTrack.lines || [];

    clearSpacedTrack(false);
    au.src = activeTrack.audio || '';
    au.playbackRate = au.defaultPlaybackRate = baseRate;

    updateLangLabels();
    renderLines();
    applyOpts();
    updateSeekBar();

    const startIdx = Math.min(prevIdx, Math.max(0, lines.length - 1));
    highlightActive(startIdx, -1, preserveLine);
    if (mode !== 'scene') {
      drillSteps = buildDrillSteps(startIdx);
      stepIdx = 0;
      renderDrillBanner(drillSteps[0]);
    } else {
      renderDrillBanner(null);
      if (wantSpacedScene() && !keepAudioSession) {
        ensureSpacedSceneTrack(startIdx, false);
      }
    }

    if ('mediaSession' in navigator && scene) {
      const grpObj = lesson && (catalog.groups || []).find(g => g.id === lesson.group);
      const mvObj = (grpObj && (catalog.movies || []).find(m => m.id === grpObj.movie)) || null;
      const albumText = [mvObj && mvObj.name, grpObj && grpObj.name].filter(Boolean).join(' · ') || '한 장면, 세 언어 · 리스닝 블록';
      navigator.mediaSession.metadata = new MediaMetadata({
        title: `${scene.title} (${LANG_NAME[lang] || lang})`,
        artist: '리스닝 블록 · 3개국어 쉐도잉',
        album: albumText,
        artwork: [
          { src: new URL('icon-192.png', location.href).href, sizes: '192x192', type: 'image/png' },
          { src: new URL('icon-512.png', location.href).href, sizes: '512x512', type: 'image/png' }
        ]
      });
      setupMediaSession();
    }
    preloadNextLesson();
  }

  // --- Continuous Playback (연속듣기: cross-scene & cross-Part auto-advance, iOS Lock Screen safe) ---
  let preloadedNext = null;
  let preloadedAudio = null;

  function getOrderedPlaylist() {
    if (!lesson || !catalog.lessons || !catalog.lessons.length) return [];
    const curGrp = (catalog.groups || []).find(g => g.id === lesson.group);
    const curMvId = (curGrp && curGrp.movie) || lesson.movie || movie;
    const curMv = (catalog.movies || []).find(m => m.id === curMvId);
    const curCatId = (curMv && curMv.category) || category;

    // 1. Order all groups within the current Series (Part 1 → Part 2 → Part 3 → ...)
    //    and if part of a multi-series Category (e.g. 생활영어 / 캘리쌤 브이로그), continue across themes in order!
    let targetGroupIds = [];
    if (curMvId) {
      const sameMovieGroups = (catalog.groups || []).filter(g => g.movie === curMvId).map(g => g.id);
      if (curCatId) {
        const catMovies = (catalog.movies || []).filter(m => m.category === curCatId);
        const mvIdx = catMovies.findIndex(m => m.id === curMvId);
        if (mvIdx >= 0) {
          const orderedMovies = catMovies.slice(mvIdx).concat(catMovies.slice(0, mvIdx));
          const mvOrderIds = orderedMovies.map(m => m.id);
          targetGroupIds = [];
          mvOrderIds.forEach(mId => {
            (catalog.groups || []).filter(g => g.movie === mId).forEach(g => targetGroupIds.push(g.id));
          });
        } else {
          targetGroupIds = sameMovieGroups;
        }
      } else {
        targetGroupIds = sameMovieGroups;
      }
    }

    if (!targetGroupIds.length) return catalog.lessons.slice();
    const list = [];
    targetGroupIds.forEach(gId => {
      catalog.lessons.filter(l => l.group === gId).forEach(l => list.push(l));
    });
    return list.length ? list : catalog.lessons.slice();
  }

  function getAdjacentLesson(step = 1) {
    const list = getOrderedPlaylist();
    if (!list.length || !lesson) return null;
    const idx = list.findIndex(l => l.id === lesson.id);
    if (idx < 0) return null;
    const nextIdx = idx + step;
    if (nextIdx >= 0 && nextIdx < list.length) return list[nextIdx];
    // Wrap around from the very last Part/episode back to the beginning ("처음부터 끝까지")
    if (step > 0 && list.length > 1) return list[0];
    if (step < 0 && list.length > 1) return list[list.length - 1];
    return null;
  }

  function preloadNextLesson() {
    const nextL = getAdjacentLesson(1);
    if (!nextL || (preloadedNext && preloadedNext.lesson.id === nextL.id)) return;
    fetch(`data/${nextL.id}.json`)
      .then(r => r.json())
      .then(sc => {
        preloadedNext = { lesson: nextL, scene: sc };
        const trks = (sc.langs && typeof sc.langs === 'object') ? sc.langs : { en: { audio: sc.audio || '' } };
        const pick = (trks[lang] && trks[lang].audio) ? lang : (Object.keys(trks)[0] || 'en');
        const nextUrl = trks[pick] && trks[pick].audio;
        if (nextUrl) {
          if (!preloadedAudio) {
            preloadedAudio = new Audio();
            preloadedAudio.preload = 'metadata';
          }
          preloadedAudio.src = nextUrl;
        }
      })
      .catch(() => {});
  }

  function applyLoadedScene(l, scData, autoStart = false) {
    lesson = l;
    if (l.group) {
      group = l.group;
      const grpObj = (catalog.groups || []).find(g => g.id === group);
      if (grpObj && grpObj.movie) {
        movie = grpObj.movie;
        const mvObj = (catalog.movies || []).find(m => m.id === movie);
        if (mvObj && mvObj.category) category = mvObj.category;
      }
    }
    put('lb_last_lesson', l.id);
    stopAllTimers();
    closeYouTube(true);
    closeWordPop();
    if (!autoStart) {
      au.pause();
      setPlayUI(false);
    }

    scene = scData;
    if (scene.langs && typeof scene.langs === 'object') {
      tracks = scene.langs;
    } else {
      tracks = {
        en: {
          audio: scene.audio || '',
          audioDuration: scene.audioDuration || 0,
          lines: scene.lines || []
        }
      };
    }
    availLangs = ['en', 'ja', 'zh'].filter(k => tracks[k] && Array.isArray(tracks[k].lines) && tracks[k].lines.length);
    $('langs').hidden = availLangs.length <= 1;

    $('title').textContent = scene.title;
    $('doneBtn').setAttribute('aria-pressed', String(isDone(l.id)));
    $('home').hidden = true;
    $('player').hidden = false;
    scrollTo(0, 0);

    const savedLang = get('lb_lang', lang || 'en');
    const pick = availLangs.includes(savedLang) ? savedLang : (availLangs[0] || 'en');
    activateLang(pick, false, autoStart);
    updateSaveBtn();

    if (autoStart) {
      if (mode === 'scene' && !singleBlockTarget) {
        if (wantSpacedScene() && lines.length) {
          ensureSpacedSceneTrack(0, true);
        } else if (sceneGap !== 'off' && !sceneAuto && lines.length) {
          highlightActive(0, -1, false);
          playAudioSegment(lineStart(0), lineEnd(0), baseRate);
        } else {
          syncNativeLoop();
          au.playbackRate = au.defaultPlaybackRate = baseRate;
          au.currentTime = 0;
          au.play().then(() => {
            setPlayUI(true);
            startPoll();
          }).catch(() => {});
        }
      } else {
        drillSteps = buildDrillSteps(0);
        startDrillStep(0, true);
      }
    }
  }

  function advanceToNextLesson(step = 1) {
    const nextL = getAdjacentLesson(step);
    if (!nextL) return false;
    if (step > 0 && lesson) {
      setDone(lesson.id, true);
      put(`lb_pos_${lesson.id}_${lang}`, 0);
    }
    // Synchronous swap when preloaded -> preserves iOS Lock Screen Background Audio Session 100%!
    if (preloadedNext && preloadedNext.lesson.id === nextL.id) {
      const cached = preloadedNext;
      preloadedNext = null;
      applyLoadedScene(cached.lesson, cached.scene, true);
      return true;
    }
    // Fallback if network hasn't preloaded next JSON yet: keep <audio> session alive while fetching
    setPlayUI(true);
    au.muted = true;
    au.loop = true;
    au.currentTime = 0;
    au.play().catch(() => {});
    fetch(`data/${nextL.id}.json`)
      .then(r => r.json())
      .then(sc => {
        au.muted = false;
        au.loop = false;
        applyLoadedScene(nextL, sc, true);
      })
      .catch(() => {
        au.muted = false;
        au.loop = false;
        au.pause();
        setPlayUI(false);
      });
    return true;
  }

  async function openLesson(l) {
    stopAllTimers();
    closeYouTube(true);
    closeWordPop();
    au.pause();
    setPlayUI(false);
    const scData = (preloadedNext && preloadedNext.lesson.id === l.id)
      ? preloadedNext.scene
      : await (await fetch(`data/${l.id}.json`)).json();
    applyLoadedScene(l, scData, false);
  }

  // --- Controls ---
  $('back').onclick = () => {
    stopAllTimers();
    closeYouTube(true);
    closeWordPop();
    au.pause();
    held = false;
    sceneHeld = false;
    setPlayUI(false);
    $('player').hidden = true;
    $('home').hidden = false;
    renderHome(category, movie, group);
  };

  $('doneBtn').onclick = () => {
    if (!lesson) return;
    const next = !isDone(lesson.id);
    setDone(lesson.id, next);
    $('doneBtn').setAttribute('aria-pressed', String(next));
  };

  function setupMediaSession() {
    if (!('mediaSession' in navigator)) return;
    const safe = (action, fn) => { try { navigator.mediaSession.setActionHandler(action, fn); } catch {} };
    safe('play', () => {
      if (au.paused && !inRestGap) $('play').click();
    });
    safe('pause', () => {
      if (!au.paused || inRestGap || pauseTimer) $('play').click();
    });
    safe('stop', () => {
      stopAllTimers();
      au.pause();
      setPlayUI(false);
    });
    safe('previoustrack', () => {
      if (contPlay && now <= 0 && au.currentTime < 3 && advanceToNextLesson(-1)) return;
      $('prevLn').click();
    });
    safe('nexttrack', () => {
      if (contPlay && now >= lines.length - 1 && advanceToNextLesson(1)) return;
      $('nextLn').click();
    });
    safe('seekbackward', () => { $('rew').click(); });
    safe('seekforward', () => {
      if (!scene || inRestGap) return;
      if (mode === 'scene' && !singleBlockTarget && !sceneAuto) {
        au.currentTime = Math.min(au.duration || 9999, au.currentTime + sec);
      } else {
        $('dbSkip').click();
      }
    });
    safe('seekto', d => {
      if (d && isFinite(d.seekTime) && !inRestGap && mode === 'scene') {
        au.currentTime = d.seekTime;
        updateSeekBar();
      }
    });
  }
  setupMediaSession();

  $('play').onclick = () => {
    if (!scene) return;
    if (pauseTimer || inRestGap) { clearPauseWait(); au.pause(); setPlayUI(false); return; }
    if (held) { held = false; startDrillStep(stepIdx + 1, true); return; }
    if (!au.paused) { au.pause(); setPlayUI(false); return; }
    if (mode === 'scene' && !singleBlockTarget) {
      closeYouTube(false);
      syncNativeLoop();
      if (sceneAuto && lines.length) {
        if (sceneHeld) {
          sceneHeld = false;
          let targetIdx = Math.max(0, now);
          if (loopMode === 'off' || (ab.length === 2 && loopMode === 'all')) {
            if (ab.length === 2) {
              targetIdx = (now + 1 > ab[1] || now < ab[0]) ? ab[0] : now + 1;
            } else {
              targetIdx = (now + 1 < lines.length) ? (now + 1) : 0;
            }
          }
          highlightActive(targetIdx, -1, true);
          playAudioSegment(lines[targetIdx].as, lines[targetIdx].ae, baseRate);
        } else {
          const curIdx = Math.max(0, now >= 0 ? now : findLineAt(au.currentTime));
          const curLn = lines[curIdx];
          highlightActive(curIdx, -1, true);
          const resumeMid = au.currentTime > curLn.as + 0.05 && au.currentTime < curLn.ae - 0.08;
          playAudioSegment(resumeMid ? au.currentTime : curLn.as, curLn.ae, baseRate);
        }
        return;
      }
      if (wantSpacedScene() && lines.length) {
        if (!spacedActive) {
          const curIdx = Math.max(0, now >= 0 ? now : findLineAt(au.currentTime));
          ensureSpacedSceneTrack(curIdx, true);
          return;
        }
        au.playbackRate = au.defaultPlaybackRate = baseRate;
        au.play().catch(() => {});
        return;
      }
      if ((sceneGap !== 'off' || (loopMode === 'one' && ab.length < 2)) && lines.length) {
        const curIdx = Math.max(0, now >= 0 ? now : findLineAt(au.currentTime));
        highlightActive(curIdx, -1, true);
        const s0 = lineStart(curIdx);
        const e0 = lineEnd(curIdx);
        const resumeMid = au.currentTime > s0 + 0.05 && au.currentTime < e0 - 0.08;
        playAudioSegment(resumeMid ? au.currentTime : s0, e0, baseRate);
        return;
      }
      au.playbackRate = au.defaultPlaybackRate = baseRate;
      au.play().catch(() => {});
    } else {
      if (!drillSteps.length) drillSteps = buildDrillSteps(Math.max(0, now));
      startDrillStep(stepIdx, true);
    }
  };

  $('dbSkip').onclick = () => {
    if (!drillSteps.length) return;
    clearPauseWait();
    held = false;
    startDrillStep(stepIdx + 1, true);
  };

  $('prevLn').onclick = () => {
    if (!lines.length) return;
    singleBlockTarget = null;
    if (contPlay && now <= 0 && au.currentTime < 3 && advanceToNextLesson(-1)) return;
    const target = Math.max(0, now <= 0 ? 0 : now - 1);
    if (mode === 'scene') {
      highlightActive(target, -1, true);
      if (wantSpacedScene() && !spacedActive) {
        ensureSpacedSceneTrack(target, true);
      } else {
        playAudioSegment(lineStart(target), sceneLineEndTarget(target), baseRate);
      }
    } else {
      drillSteps = buildDrillSteps(target);
      startDrillStep(0, true);
    }
  };

  $('nextLn').onclick = () => {
    if (!lines.length) return;
    singleBlockTarget = null;
    if (contPlay && now >= lines.length - 1 && advanceToNextLesson(1)) return;
    const target = Math.min(lines.length - 1, now + 1);
    if (mode === 'scene') {
      highlightActive(target, -1, true);
      if (wantSpacedScene() && !spacedActive) {
        ensureSpacedSceneTrack(target, true);
      } else {
        playAudioSegment(lineStart(target), sceneLineEndTarget(target), baseRate);
      }
    } else {
      drillSteps = buildDrillSteps(target);
      startDrillStep(0, true);
    }
  };

  $('rew').onclick = () => {
    if (!scene) return;
    if (mode !== 'scene' || singleBlockTarget) { startDrillStep(stepIdx, true); return; }
    if ((sceneGap !== 'off' || isSceneGapMode()) && lines.length) {
      const idx = Math.max(0, now);
      highlightActive(idx, -1, true);
      if (wantSpacedScene() && !spacedActive) {
        ensureSpacedSceneTrack(idx, true);
        return;
      }
      const endSec = (!spacedActive && (sceneGap !== 'off' || (loopMode === 'one' && ab.length < 2)))
        ? lineEnd(idx)
        : sceneLineEndTarget(idx);
      playAudioSegment(lineStart(idx), endSec, baseRate);
      return;
    }
    au.currentTime = Math.max(0, au.currentTime - sec);
    highlightActive(findLineAt(au.currentTime), -1, true);
  };

  function renderLoopBtn() {
    const b = $('loop');
    b.textContent = loopMode === 'all' ? '전체 ↻' : (loopMode === 'one' ? '1문장 ↻' : '반복');
    b.setAttribute('aria-pressed', String(loopMode !== 'off'));
    put('lb_loop', loopMode);
    syncSceneSecUI();
  }
  $('loop').onclick = () => {
    const wasPlaying = !au.paused || !!pauseTimer || inRestGap;
    loopMode = loopMode === 'off' ? 'all' : (loopMode === 'all' ? 'one' : 'off');
    renderLoopBtn();
    if (mode === 'scene') {
      if (loopMode === 'one' && spacedActive) {
        const curIdx = Math.max(0, now);
        clearSpacedTrack(true);
        if (wasPlaying && lines[curIdx]) playAudioSegment(lines[curIdx].as, lines[curIdx].ae, baseRate);
      } else if (wantSpacedScene() && !spacedActive) {
        ensureSpacedSceneTrack(Math.max(0, now), wasPlaying);
      } else if (pauseTimer && loopMode === 'off') {
        clearPauseWait();
        setPlayUI(false);
      }
    } else if (!singleBlockTarget && lines.length) {
      resetDrillForCurrentLine(wasPlaying);
    }
  };
  renderLoopBtn();

  $('rate').value = String(baseRate);
  $('rate').onchange = () => {
    const wasPlaying = !au.paused || !!pauseTimer || inRestGap;
    baseRate = +$('rate').value || 1;
    put('lb_rate', baseRate);
    au.playbackRate = au.defaultPlaybackRate = baseRate;
    if (mode === 'scene' && wantSpacedScene()) {
      ensureSpacedSceneTrack(Math.max(0, now), wasPlaying);
    } else if (mode !== 'scene') {
      resetDrillForCurrentLine(wasPlaying);
    }
  };

  $('seek').oninput = () => {
    drag = true;
    $('cur').textContent = clock(+$('seek').value);
  };
  $('seek').onchange = () => {
    drag = false;
    if (!scene) return;
    const t = +$('seek').value;
    const idx = Math.max(0, findLineAt(t));
    singleBlockTarget = null;
    sceneHeld = false;
    if (mode === 'scene') {
      au.currentTime = t;
      highlightActive(idx, -1, true);
      if (sceneGap !== 'off' && !spacedActive && lines[idx]) activeStepEnd = lineEnd(idx);
    } else {
      drillSteps = buildDrillSteps(idx);
      startDrillStep(0, true);
    }
  };

  document.querySelectorAll('[data-l]').forEach(b => b.onclick = () => {
    const next = b.dataset.l;
    if (!scene || !tracks[next] || next === lang) return;
    activateLang(next, true);
  });

  document.querySelectorAll('[data-m]').forEach(b => b.onclick = () => {
    if (mode === b.dataset.m) return;
    mode = b.dataset.m;
    au.pause();
    setPlayUI(false);
    applyOpts();
    resetDrillForCurrentLine(false);
  });

  document.querySelectorAll('[data-v]').forEach(b => b.onclick = () => {
    view = b.dataset.v;
    document.querySelectorAll('.ln.reveal').forEach(x => x.classList.remove('reveal'));
    applyOpts();
  });

  $('dictb').onclick = () => {
    showDict = !showDict;
    if (!showDict) closeWordPop();
    else ensureDict(lang);
    applyOpts();
  };
  $('ipab').onclick = () => { showIpa = !showIpa; applyOpts(); };
  $('prb').onclick = () => { showPr = !showPr; applyOpts(); };
  $('tipb').onclick = () => { showTip = !showTip; applyOpts(); };
  $('blkb').onclick = () => { showBlks = !showBlks; applyOpts(); };
  $('abx').onclick = clearAB;

  function pickSec(v) {
    sec = v;
    put('lb_sec', v);
    syncSceneSecUI();
  }
  document.querySelectorAll('[data-s]').forEach(b => b.onclick = () => pickSec(+b.dataset.s));
  pickSec(sec);

  document.querySelectorAll('[data-cg]').forEach(b => b.onclick = () => {
    const nextGap = b.dataset.cg;
    if (sceneGap === nextGap) return;
    const wasPlaying = !au.paused || !!pauseTimer || inRestGap;
    const curIdx = Math.max(0, now >= 0 ? now : findLineAt(au.currentTime));
    clearPauseWait();
    sceneGap = nextGap;
    sceneAuto = sceneGap === 'auto';
    if (sceneAuto && contPlay) contPlay = false;
    sceneHeld = false;
    applyOpts();
    if (mode === 'scene' && !singleBlockTarget && lines.length) {
      if (wantSpacedScene()) {
        ensureSpacedSceneTrack(curIdx, wasPlaying);
      } else {
        if (spacedActive) clearSpacedTrack(true);
        if (sceneAuto) {
          if (wasPlaying) {
            highlightActive(curIdx, -1, true);
            playAudioSegment(lines[curIdx].as, lines[curIdx].ae, baseRate);
          } else {
            au.pause();
            setPlayUI(false);
          }
        } else if (wasPlaying && lines[curIdx]) {
          highlightActive(curIdx, -1, true);
          playAudioSegment(lines[curIdx].as, sceneLineEndTarget(curIdx), baseRate);
        }
      }
    }
  });

  function toggleContPlay() {
    contPlay = !contPlay;
    if (contPlay) {
      // 연속듣기를 켜면 막힘 없이 다음 장면·다음 Part로 넘어가도록 반복/Auto stop 해제 (시간 간격 0.5~3초는 유지 가능!)
      if (loopMode !== 'off') {
        loopMode = 'off';
        renderLoopBtn();
      }
      if (ab.length) clearAB();
      if (sceneAuto) {
        sceneGap = 'off';
        sceneAuto = false;
        sceneHeld = false;
        if (!au.paused && mode === 'scene' && !singleBlockTarget) {
          activeStepEnd = au.duration || 9999;
        }
      }
      preloadNextLesson();
    }
    applyOpts();
  }
  if ($('contBtn')) $('contBtn').onclick = toggleContPlay;
  if ($('contBtnScene')) $('contBtnScene').onclick = toggleContPlay;

  document.querySelectorAll('[data-p]').forEach(b => b.onclick = () => {
    preset = b.dataset.p;
    applyOpts();
    resetDrillForCurrentLine(!au.paused || !!pauseTimer);
  });
  $('slowToggle').onclick = () => {
    slowConfirm = !slowConfirm;
    applyOpts();
    resetDrillForCurrentLine(!au.paused || !!pauseTimer);
  };
  document.querySelectorAll('[data-bg]').forEach(b => b.onclick = () => { blockGap = b.dataset.bg; applyOpts(); });
  document.querySelectorAll('[data-sg]').forEach(b => b.onclick = () => { shadowGap = b.dataset.sg; applyOpts(); });
  document.querySelectorAll('[data-sr]').forEach(b => b.onclick = () => {
    shadowReps = +b.dataset.sr;
    applyOpts();
    resetDrillForCurrentLine(!au.paused || !!pauseTimer);
  });

  const SIZES = [0.8, 0.9, 1, 1.15, 1.3];
  let size = Math.min(4, Math.max(0, +get('lb_size', 2) || 2));
  function zoom(step) {
    size = Math.min(4, Math.max(0, size + step));
    put('lb_size', size);
    $('sc').style.setProperty('--z', SIZES[size]);
    $('fsm').disabled = size === 0;
    $('fsp').disabled = size === 4;
  }
  $('fsm').onclick = () => zoom(-1);
  $('fsp').onclick = () => zoom(1);
  zoom(0);

  // Home navigation
  function card(icon, title, desc, meta, doneText, go) {
    const b = el('button');
    if (icon) {
      const m = el('span', 'mono', icon);
      m.setAttribute('aria-hidden', 'true');
      b.appendChild(m);
    }
    const t = el('span');
    t.append(el('b', '', title), el('small', '', desc));
    if (meta || doneText) {
      const mr = el('span', 'meta-row');
      if (meta) mr.appendChild(el('span', 'meta', meta));
      if (doneText) mr.appendChild(el('span', 'done-tag', doneText));
      t.appendChild(mr);
    }
    b.appendChild(t);
    b.onclick = go;
    $('list').appendChild(b);
  }

  function updateResumeBanner() {
    const lastId = get('lb_last_lesson', '');
    const found = catalog.lessons.find(l => l.id === lastId);
    if (!found) { $('resumeWrap').hidden = true; return; }
    $('resumeWrap').hidden = false;
    $('resumeTitle').textContent = found.title;
    $('resumeBtn').onclick = () => openLesson(found);
  }

  function renderHome(c, m, g) {
    category = c || null;
    movie = m || null;
    group = g || null;
    updateResumeBanner();
    $('list').innerHTML = '';
    $('list').dataset.level = (category || movie || group) ? 'in' : 'top';
    $('crumb').hidden = !(category || movie || group);
    scrollTo(0, 0);

    // Level 4: Part 안의 Scene 목록
    if (group) {
      const grp = catalog.groups.find(x => x.id === group);
      const mv = (catalog.movies || []).find(x => x.id === movie);
      const mvGroups = catalog.groups.filter(x => x.movie === movie);
      $('gname').textContent = (mvGroups.length === 1 && mv) ? mv.name : (grp ? grp.name : group);
      catalog.lessons.filter(l => l.group === group).forEach(l =>
        card('', l.title, l.desc, l.durationText, isDone(l.id) ? '✓ 완료' : '', () => openLesson(l))
      );
      return;
    }

    // Level 3: 시리즈(영화/브이로그) 안의 Part 목록
    if (movie) {
      const mv = (catalog.movies || []).find(x => x.id === movie);
      $('gname').textContent = mv ? mv.name : movie;
      catalog.groups.filter(x => !x.movie || x.movie === movie).forEach(grp => {
        const items = catalog.lessons.filter(l => l.group === grp.id);
        if (items.length) {
          const doneCount = items.filter(l => isDone(l.id)).length;
          const doneLabel = doneCount ? `✓ ${doneCount}/${items.length} 완료` : '';
          card(grp.icon, grp.name, grp.desc, `${items.length}개 장면`, doneLabel, () => renderHome(category, movie, grp.id));
        }
      });
      return;
    }

    // Level 2: 대분류(생활영어 / 캘리쌤 브이로그 / 영화 쉐도잉) 안의 시리즈 목록
    if (category) {
      const catObj = (catalog.categories || []).find(x => x.id === category);
      $('gname').textContent = catObj ? catObj.name : category;
      (catalog.movies || []).filter(mv => mv.category === category).forEach(mv => {
        const mvGrps = catalog.groups.filter(x => x.movie === mv.id);
        const grpIds = new Set(mvGrps.map(x => x.id));
        const items = catalog.lessons.filter(l => grpIds.has(l.group));
        if (items.length) {
          const doneCount = items.filter(l => isDone(l.id)).length;
          const doneLabel = doneCount ? `✓ ${doneCount}/${items.length} 완료` : '';
          const metaParts = [];
          if (mv.badge) metaParts.push(mv.badge);
          if (mvGrps.length > 1) metaParts.push(`${mvGrps.length}개 Part`);
          metaParts.push(`${items.length}개 장면`);
          const openTarget = mvGrps.length === 1
            ? () => renderHome(category, mv.id, mvGrps[0].id)
            : () => renderHome(category, mv.id, null);
          card(mv.icon || '映', mv.name, mv.desc, metaParts.join(' · '), doneLabel, openTarget);
        }
      });
      return;
    }

    // Level 1: 최상위 대분류 (1. 생활영어 / 2. 캘리쌤 브이로그 / 3. 영화 쉐도잉)
    const cats = catalog.categories || [];
    if (cats.length) {
      cats.forEach(catObj => {
        const catMovies = (catalog.movies || []).filter(mv => mv.category === catObj.id);
        const mvIds = new Set(catMovies.map(mv => mv.id));
        const grpIds = new Set(catalog.groups.filter(x => mvIds.has(x.movie)).map(x => x.id));
        const items = catalog.lessons.filter(l => grpIds.has(l.group));
        if (items.length) {
          const doneCount = items.filter(l => isDone(l.id)).length;
          const doneLabel = doneCount ? `✓ ${doneCount}/${items.length} 완료` : '';
          const metaParts = [];
          if (catObj.badge) metaParts.push(catObj.badge);
          metaParts.push(`${catMovies.length}개 시리즈`);
          metaParts.push(`${items.length}개 장면`);
          card(catObj.icon || '話', catObj.name, catObj.desc, metaParts.join(' · '), doneLabel, () => renderHome(catObj.id, null, null));
        }
      });
      return;
    }

    // Fallback (legacy catalog without categories)
    const movies = (catalog.movies && catalog.movies.length)
      ? catalog.movies
      : [{ id: 'intern', icon: '映', name: '인턴 (The Intern)', desc: '영화 쉐도잉' }];
    movies.forEach(mv => {
      const grpIds = new Set(catalog.groups.filter(x => !x.movie || x.movie === mv.id).map(x => x.id));
      const items = catalog.lessons.filter(l => grpIds.has(l.group));
      if (items.length) {
        const doneCount = items.filter(l => isDone(l.id)).length;
        const doneLabel = doneCount ? `✓ ${doneCount}/${items.length} 완료` : '';
        const metaParts = [];
        if (mv.badge) metaParts.push(mv.badge);
        if (grpIds.size > 1) metaParts.push(`${grpIds.size}개 Part`);
        metaParts.push(`${items.length}개 장면`);
        card(mv.icon || '映', mv.name, mv.desc, metaParts.join(' · '), doneLabel, () => renderHome(null, mv.id, null));
      }
    });
  }

  $('up').onclick = () => {
    if (group) {
      const mvGroups = catalog.groups.filter(x => x.movie === movie);
      if (mvGroups.length === 1) renderHome(category, null, null);
      else renderHome(category, movie, null);
    } else if (movie) {
      renderHome(category, null, null);
    } else {
      renderHome(null, null, null);
    }
  };

  $('reload').onclick = async () => {
    $('reload').textContent = '불러오는 중';
    try { await (await navigator.serviceWorker.getRegistration()).update(); } catch {}
    location.reload();
  };

  let deferredPrompt = null;
  const installed = navigator.standalone || matchMedia('(display-mode: standalone)').matches;
  $('install').hidden = !!installed;
  addEventListener('beforeinstallprompt', e => { e.preventDefault(); deferredPrompt = e; });
  $('install').onclick = () => {
    if (deferredPrompt) { deferredPrompt.prompt(); deferredPrompt = null; }
    else $('howto').hidden = !$('howto').hidden;
  };
  if (/Android/.test(navigator.userAgent)) {
    $('howto').innerHTML = /SamsungBrowser/.test(navigator.userAgent)
      ? '<li>화면 아래 <b>메뉴(≡)</b>를 누릅니다.</li><li><b>"현재 페이지 추가"</b>를 누릅니다.</li><li><b>"홈 화면"</b>을 고릅니다.</li>'
      : '<li>Chrome으로 이 주소를 엽니다.</li><li>오른쪽 위 <b>메뉴(⋮)</b>를 누릅니다.</li><li><b>"홈 화면에 추가"</b> 또는 <b>"앱 설치"</b>를 누릅니다.</li>';
  }

  fetch('data/lessons.json')
    .then(r => r.json())
    .then(data => { catalog = data; renderHome(null, null, null); })
    .catch(() => { $('list').textContent = '레슨 목록을 불러오지 못했습니다.'; });

  if ('serviceWorker' in navigator && location.protocol !== 'file:') {
    navigator.serviceWorker.register('sw.js').catch(() => {});
  }
})();
