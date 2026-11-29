(() => {
  'use strict';

  const $ = id => document.getElementById(id);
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

  if (location.protocol === 'file:') $('fileWarn').hidden = false;

  // App state
  let catalog = { groups: [], lessons: [] };
  let group = null;
  let lesson = null;
  let scene = null;
  let lines = [];

  // Preferences
  let mode = get('lb_mode', 'block'); // 'scene' | 'block' | 'shadow'
  let view = get('lb_view', 'both');  // 'both' | 'en' | 'ko' | 'hide'
  let showIpa = get('lb_ipa', 'on') === 'on';
  let showPr = get('lb_pr', 'on') === 'on';
  let showTip = get('lb_tip', 'on') === 'on';
  let showVid = get('lb_vid', 'on') === 'on';
  let loopAll = false;
  let sec = +get('lb_sec', 5) || 5;
  let preset = get('lb_preset', 'std'); // 'std' | 'fast' | 'blk'
  let slowConfirm = get('lb_slow', 'on') === 'on';
  let blockGap = get('lb_bgap', '1.5');
  let shadowGap = get('lb_sgap', '3');
  let shadowReps = +get('lb_sreps', 1) || 1;
  let baseRate = +get('lb_rate', '1') || 1;

  // Player & drill state
  let yt = null;
  let ytReady = false;
  let ytLoadedId = '';
  let pendingRate = null;
  let apiLoading = false;
  let pollId = null;
  let pauseTimer = null;
  let pauseAnimId = null;
  let seekGuardUntil = 0;
  let drag = false;
  let now = -1;
  let ab = [];
  let playing = false;

  // Drill queue state
  let drillSteps = [];
  let stepIdx = 0;
  let held = false;
  let singleBlockTarget = null;

  const isDone = id => get(`lb_done_${id}`, '0') === '1';
  const setDone = (id, v) => put(`lb_done_${id}`, v ? '1' : '0');
  const getLineVid = ln => (ln && ln.vid) || (scene && scene.videoId) || '';
  const isMultiVideo = () => !!(scene && (scene.multiVideo || lines.some(l => l.vid && l.vid !== scene.videoId)));

  // --- YouTube IFrame API loader ---
  function ensureYT() {
    if (yt && ytReady) return Promise.resolve(yt);
    return new Promise(resolve => {
      const create = () => {
        if (yt) return resolve(yt);
        yt = new YT.Player('yt-player', {
          playerVars: {
            playsinline: 1,
            rel: 0,
            modestbranding: 1,
            cc_load_policy: 0,
            iv_load_policy: 3,
            origin: location.origin
          },
          events: {
            onReady: () => { ytReady = true; resolve(yt); },
            onStateChange: onYTState,
            onError: onYTError
          }
        });
      };
      if (window.YT && window.YT.Player) return create();
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => {
        if (prev) prev();
        create();
      };
      if (!apiLoading) {
        apiLoading = true;
        const s = document.createElement('script');
        s.src = 'https://www.youtube.com/iframe_api';
        document.head.appendChild(s);
      }
    });
  }

  function onYTError(e) {
    stopTimers();
    setPlayUI(false);
    $('drillBar').hidden = false;
    $('dbPhase').textContent = `유튜브 재생 오류 (코드 ${e.data})`;
    $('dbEn').textContent = '이 영상은 현재 환경에서 임베드 재생할 수 없습니다.';
    $('dbIpa').textContent = '';
    $('dbSub').textContent = '로컬 파일(file://)이 아닌 http://localhost 또는 HTTPS에서 열었는지 확인해 주세요.';
    $('dbKo').textContent = '';
  }

  function onYTState(e) {
    const S = window.YT.PlayerState;
    if (e.data === S.PLAYING) {
      playing = true;
      setPlayUI(true);
      if (pendingRate != null) {
        try { yt.setPlaybackRate(pendingRate); } catch {}
        pendingRate = null;
      }
      if (seekGuardUntil > performance.now() + 260) {
        seekGuardUntil = performance.now() + 200;
      }
      startPoll();
    } else if (e.data === S.PAUSED || e.data === S.ENDED || e.data === S.CUED) {
      playing = false;
      if (!pauseTimer && !held) setPlayUI(false);
      stopPoll();
      if (e.data === S.ENDED && mode === 'scene' && loopAll && scene && !isMultiVideo()) {
        seekAndPlay(scene.clipStart, baseRate, scene.videoId);
      }
    }
  }

  function setPlayUI(on) {
    $('play').classList.toggle('on', on);
    $('play').setAttribute('aria-label', on ? '일시정지' : '재생');
  }

  function startPoll() {
    if (pollId) return;
    pollId = setInterval(onTick, 50);
  }

  function stopPoll() {
    if (pollId) { clearInterval(pollId); pollId = null; }
  }

  function clearPauseWait() {
    if (pauseTimer) { clearTimeout(pauseTimer); pauseTimer = null; }
    if (pauseAnimId) { cancelAnimationFrame(pauseAnimId); pauseAnimId = null; }
    $('dbFill').style.width = '0%';
  }

  function stopTimers() {
    stopPoll();
    clearPauseWait();
  }

  function seekAndPlay(t, playbackRate, vid) {
    if (!yt || !ytReady) return;
    clearPauseWait();
    held = false;
    const targetVid = vid || (scene && scene.videoId);
    const startSec = Math.max(0, t);
    try {
      if (targetVid && targetVid !== ytLoadedId) {
        ytLoadedId = targetVid;
        pendingRate = playbackRate != null ? playbackRate : baseRate;
        seekGuardUntil = performance.now() + 1800;
        yt.loadVideoById({ videoId: targetVid, startSeconds: startSec });
      } else {
        seekGuardUntil = performance.now() + 340;
        if (playbackRate != null) yt.setPlaybackRate(playbackRate);
        yt.seekTo(startSec, true);
        yt.playVideo();
      }
      setPlayUI(true);
    } catch {}
  }

  // --- Build Smart Drill Steps ---
  // 통문장(blocks.length <= 1): 원속도 → 0.75× 저속 확인 → 원속도 복귀 (불필요한 미세 절단 없음)
  // 긴 문장(blocks.length >= 2): 문장 전체 → 긴 블록별(0.75× → 1.0×) → 문장 조립
  function getRange() {
    if (ab.length === 2) return [ab[0], ab[1]];
    return [0, lines.length - 1];
  }

  function buildDrillSteps(startLineIdx) {
    const steps = [];
    const [rStart, rEnd] = getRange();
    const from = Math.max(rStart, Math.min(rEnd, startLineIdx));
    const slowSpd = Math.min(0.75, baseRate);

    if (singleBlockTarget) {
      const { lineIdx, blockIdx } = singleBlockTarget;
      const ln = lines[lineIdx];
      const b = ln && ln.blocks && ln.blocks[blockIdx];
      if (b) {
        for (let r = 1; r <= 4; r++) {
          const isSlow = slowConfirm && r <= 2;
          const spd = isSlow ? slowSpd : baseRate;
          steps.push({
            lineIdx, blockIdx, vid: getLineVid(ln),
            phase: '긴 문장 블록 집중',
            label: `${r}/4 · ${isSlow ? spd + '× 확인' : spd + '× 원속도'}`,
            s: b.s, e: b.e, rate: spd,
            en: b.en, ipa: b.ipa || '', pr: b.pr || '', ko: b.ko || ''
          });
        }
      }
      return steps;
    }

    if (mode === 'block') {
      for (let i = from; i <= rEnd; i++) {
        const ln = lines[i];
        const vid = getLineVid(ln);
        const tag = ln.ep ? `${ln.ep} (${i + 1}/${lines.length})` : `문장 ${i + 1}/${lines.length}`;
        const hasMultiBlocks = Array.isArray(ln.blocks) && ln.blocks.length >= 2;

        if (!hasMultiBlocks) {
          // 통문장 스마트 루프
          const seq = preset === 'fast'
            ? (slowConfirm ? [baseRate, slowSpd, baseRate] : [baseRate, baseRate])
            : preset === 'blk'
              ? (slowConfirm ? [slowSpd, slowSpd, baseRate, baseRate] : [baseRate, baseRate, baseRate])
              : (slowConfirm ? [baseRate, baseRate, slowSpd, slowSpd, baseRate, baseRate] : [baseRate, baseRate, baseRate]);

          seq.forEach((spd, idx) => {
            const isSlow = spd < baseRate - 0.01;
            const stage = isSlow ? '저속 확인' : (idx < 2 && preset === 'std' ? '원속도 듣기' : '원속도 체화');
            steps.push({
              lineIdx: i, blockIdx: -1, vid,
              phase: `${tag} · 통문장 (${stage})`,
              label: `${idx + 1}/${seq.length} · ${spd}×`,
              s: ln.s, e: ln.e, rate: spd,
              en: ln.en, ipa: ln.ipa || '', pr: ln.pr || '', ko: ln.ko || ''
            });
          });
        } else {
          // 긴 문장 리스닝 블록 루프
          const full1 = preset === 'blk' ? 0 : (preset === 'fast' ? 1 : 2);
          const blkReps = preset === 'fast' ? 2 : 4;

          for (let r = 1; r <= full1; r++) {
            steps.push({
              lineIdx: i, blockIdx: -1, vid,
              phase: `${tag} · 1단계 전체`,
              label: `${r}/${full1} · ${baseRate}×`,
              s: ln.s, e: ln.e, rate: baseRate,
              en: ln.en, ipa: ln.ipa || '', pr: ln.pr || '', ko: ln.ko || ''
            });
          }
          ln.blocks.forEach((b, bi) => {
            const half = Math.ceil(blkReps / 2);
            for (let r = 1; r <= blkReps; r++) {
              const isSlow = slowConfirm && r <= half;
              const spd = isSlow ? slowSpd : baseRate;
              steps.push({
                lineIdx: i, blockIdx: bi, vid,
                phase: `${tag} · 2단계 블록 ${bi + 1}/${ln.blocks.length}`,
                label: `${r}/${blkReps} · ${isSlow ? spd + '× 확인' : spd + '× 원속도'}`,
                s: b.s, e: b.e, rate: spd,
                en: b.en, ipa: b.ipa || '', pr: b.pr || '', ko: b.ko || ''
              });
            }
          });
          steps.push({
            lineIdx: i, blockIdx: -1, vid,
            phase: `${tag} · 3단계 문장 조립`,
            label: `마무리 · ${baseRate}×`,
            s: ln.s, e: ln.e, rate: baseRate,
            en: ln.en, ipa: ln.ipa || '', pr: ln.pr || '', ko: ln.ko || ''
          });
        }
      }
      return steps;
    }

    if (mode === 'shadow') {
      for (let i = from; i <= rEnd; i++) {
        const ln = lines[i];
        const vid = getLineVid(ln);
        const tag = ln.ep ? `${ln.ep} (${i + 1}/${lines.length})` : `문장 ${i + 1}/${lines.length}`;
        for (let r = 1; r <= shadowReps; r++) {
          steps.push({
            lineIdx: i, blockIdx: -1, vid,
            phase: `쉐도잉 · ${tag}`,
            label: shadowReps > 1 ? `${r}/${shadowReps} · ${baseRate}×` : `${baseRate}×`,
            s: ln.s, e: ln.e, rate: baseRate,
            en: ln.en, ipa: ln.ipa || '', pr: ln.pr || '', ko: ln.ko || ''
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
      $('dbPhase').textContent = mode === 'block' ? '스마트 리스닝 훈련 준비' : '문장 쉐도잉 준비';
      $('dbStep').textContent = '';
      $('dbEn').textContent = '재생 버튼을 누르거나 아래 문장을 탭하세요.';
      $('dbIpa').textContent = '';
      $('dbSub').textContent = mode === 'block'
        ? '짧은 문장은 통문장(원속도→저속→원속도), 긴 문장은 블록 단위로 자동 훈련합니다.'
        : '한 문장을 듣고 쉬는 시간 동안 소리 내어 따라 말해 보세요.';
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

  function highlightActive(lineIdx, blockIdx, scroll) {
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
        b.classList.toggle('active', idx === lineIdx && bi === blockIdx);
      });
    });
  }

  function startDrillStep(idx, autoPlay = true) {
    if (!drillSteps.length) return;
    if (idx >= drillSteps.length) {
      if (loopAll || ab.length === 2 || singleBlockTarget) {
        idx = 0;
      } else {
        stopTimers();
        if (yt && ytReady) yt.pauseVideo();
        setPlayUI(false);
        renderDrillBanner(drillSteps[drillSteps.length - 1], '훈련 완료! 상단 ✓ 버튼으로 완료 표시할 수 있어요.');
        stepIdx = 0;
        return;
      }
    }
    stepIdx = idx;
    const st = drillSteps[stepIdx];
    highlightActive(st.lineIdx, st.blockIdx, true);
    renderDrillBanner(st);
    if (autoPlay) seekAndPlay(st.s, st.rate, st.vid);
  }

  function handleStepComplete() {
    const st = drillSteps[stepIdx];
    const gapSetting = mode === 'shadow' ? shadowGap : blockGap;
    if (yt && ytReady) yt.pauseVideo();
    stopPoll();

    if (gapSetting === 'auto') {
      held = true;
      setPlayUI(false);
      renderDrillBanner(st, 'Auto stop · 따라 말한 뒤 ▶ 재생을 누르세요');
      $('dbFill').style.width = '100%';
      return;
    }

    const waitMs = Math.max(250, (+gapSetting || 1.5) * 1000);
    setPlayUI(true);
    renderDrillBanner(st, `따라 말해 보세요 (${gapSetting}초)`);
    const started = performance.now();
    const anim = ts => {
      const pct = Math.min(100, ((ts - started) / waitMs) * 100);
      $('dbFill').style.width = pct + '%';
      if (pct < 100 && pauseTimer) pauseAnimId = requestAnimationFrame(anim);
    };
    pauseTimer = setTimeout(() => {
      pauseTimer = null;
      $('dbFill').style.width = '0%';
      startDrillStep(stepIdx + 1, true);
    }, waitMs);
    pauseAnimId = requestAnimationFrame(anim);
  }

  // --- Main 50ms playback monitor ---
  function onTick() {
    if (!yt || !ytReady || !scene) return;
    const t = yt.getCurrentTime();
    updateSeekBar(t);

    if (performance.now() < seekGuardUntil) return;

    if (mode !== 'scene' || singleBlockTarget) {
      const st = drillSteps[stepIdx];
      if (!st) return;
      if (t >= st.e) handleStepComplete();
      return;
    }

    if (isMultiVideo()) {
      const idx = Math.max(0, now);
      const ln = lines[idx];
      if (!ln) return;
      if (t >= ln.e) {
        const [rStart, rEnd] = getRange();
        const nextIdx = idx + 1;
        if (nextIdx <= rEnd) {
          highlightActive(nextIdx, -1, true);
          seekAndPlay(lines[nextIdx].s, baseRate, getLineVid(lines[nextIdx]));
        } else if (loopAll || ab.length === 2) {
          highlightActive(rStart, -1, true);
          seekAndPlay(lines[rStart].s, baseRate, getLineVid(lines[rStart]));
        } else {
          yt.pauseVideo();
          setPlayUI(false);
        }
      }
      return;
    }

    const idx = findLineAt(t);
    highlightActive(idx, -1, true);
    put(`lb_pos_${scene.id}`, t.toFixed(1));

    if (ab.length === 2 && t >= lines[ab[1]].e) {
      seekAndPlay(lines[ab[0]].s, baseRate, getLineVid(lines[ab[0]]));
      return;
    }
    if (t >= scene.clipEnd) {
      if (loopAll) seekAndPlay(scene.clipStart, baseRate, scene.videoId);
      else { yt.pauseVideo(); put(`lb_pos_${scene.id}`, scene.clipStart); }
    }
  }

  function findLineAt(t) {
    let k = -1;
    for (let i = 0; i < lines.length; i++) {
      if (lines[i].s <= t + 0.15) k = i;
      else break;
    }
    return k;
  }

  function updateSeekBar(absTime) {
    if (!scene) return;
    if (isMultiVideo()) {
      const ln = lines[Math.max(0, now)];
      if (!ln) return;
      const dur = Math.max(0.1, ln.e - ln.s);
      const rel = Math.max(0, Math.min(dur, absTime - ln.s));
      $('seek').max = dur.toFixed(1);
      $('dur').textContent = clock(dur);
      if (!drag) {
        $('seek').value = rel.toFixed(1);
        $('cur').textContent = clock(rel);
      }
      return;
    }
    const dur = Math.max(0, scene.clipEnd - scene.clipStart);
    const rel = Math.max(0, Math.min(dur, absTime - scene.clipStart));
    $('seek').max = dur.toFixed(1);
    $('dur').textContent = clock(dur);
    if (!drag) {
      $('seek').value = rel.toFixed(1);
      $('cur').textContent = clock(rel);
    }
  }

  // --- Render Scene Transcript ---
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
      if (ln.sp) meta.appendChild(el('span', 'sp', ln.sp));
      meta.appendChild(el('span', '', ln.ep || clock(ln.s - (scene.clipStart || 0))));
      if (Array.isArray(ln.blocks) && ln.blocks.length >= 2) {
        meta.appendChild(el('span', '', `· 긴 문장 (${ln.blocks.length}블록)`));
      }
      card.appendChild(meta);

      const tx = el('span', 'tx', ln.en);
      tx.lang = 'en-US';
      card.appendChild(tx);
      if (ln.ipa) card.appendChild(el('span', 'ipa', ln.ipa));
      if (ln.pr) card.appendChild(el('span', 'pr', ln.pr));
      if (ln.ko) card.appendChild(el('span', 'ko', ln.ko));
      if (ln.tip) card.appendChild(el('div', 'tip', '💡 ' + ln.tip));

      // 블록 칩은 긴 문장(2개 이상 블록)일 때만 표시
      if (Array.isArray(ln.blocks) && ln.blocks.length >= 2) {
        const bw = el('div', 'blks');
        ln.blocks.forEach((b, bi) => {
          const btn = el('button', 'blk');
          btn.append(el('b', '', b.en));
          if (b.ko) btn.append(el('em', '', b.ko));
          btn.onclick = e => {
            e.stopPropagation();
            if (view === 'hide') card.classList.toggle('reveal');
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
          seekAndPlay(ln.s, baseRate, getLineVid(ln));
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
        seekAndPlay(lines[ab[0]].s, baseRate, getLineVid(lines[ab[0]]));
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
    $('vbox').classList.toggle('folded', !showVid);

    document.querySelectorAll('[data-m]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.m === mode)));
    document.querySelectorAll('[data-v]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === view)));
    $('ipab').setAttribute('aria-pressed', String(showIpa));
    $('prb').setAttribute('aria-pressed', String(showPr));
    $('tipb').setAttribute('aria-pressed', String(showTip));
    $('vidb').setAttribute('aria-pressed', String(showVid));

    $('barScene').hidden = mode !== 'scene';
    $('barBlock').hidden = mode !== 'block';
    $('barShadow').hidden = mode !== 'shadow';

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
    put('lb_vid', showVid ? 'on' : 'off');
    put('lb_preset', preset);
    put('lb_slow', slowConfirm ? 'on' : 'off');
    put('lb_bgap', blockGap);
    put('lb_sgap', shadowGap);
    put('lb_sreps', shadowReps);

    if (mode === 'scene' && !singleBlockTarget) {
      $('drillBar').hidden = true;
    } else if (scene) {
      renderDrillBanner(drillSteps[stepIdx]);
    }
  }

  function resetDrillForCurrentLine(autoPlay = false) {
    stopTimers();
    held = false;
    singleBlockTarget = null;
    const startLn = Math.max(0, now);
    if (mode === 'scene') {
      renderDrillBanner(null);
      highlightActive(startLn, -1, false);
      if (autoPlay && lines[startLn]) seekAndPlay(lines[startLn].s, baseRate, getLineVid(lines[startLn]));
    } else {
      drillSteps = buildDrillSteps(startLn);
      stepIdx = 0;
      renderDrillBanner(drillSteps[0]);
      if (autoPlay) startDrillStep(0, true);
    }
  }

  // --- Open Scene ---
  async function openLesson(l) {
    lesson = l;
    put('lb_last_lesson', l.id);
    stopTimers();
    held = false;
    ab = [];
    now = -1;
    singleBlockTarget = null;
    scene = await (await fetch(`data/${l.id}.json`)).json();
    lines = scene.lines || [];

    $('title').textContent = scene.title;
    $('doneBtn').setAttribute('aria-pressed', String(isDone(l.id)));
    $('home').hidden = true;
    $('player').hidden = false;
    scrollTo(0, 0);

    renderLines();
    applyOpts();

    const player = await ensureYT();
    const firstLn = lines[0];
    const startVid = getLineVid(firstLn);
    const startAt = isMultiVideo()
      ? (firstLn ? firstLn.s : 0)
      : (() => {
          const savedPos = +get(`lb_pos_${scene.id}`, scene.clipStart);
          return (savedPos >= scene.clipStart && savedPos < scene.clipEnd - 1) ? savedPos : scene.clipStart;
        })();

    if (startVid && ytLoadedId !== startVid) {
      ytLoadedId = startVid;
      player.cueVideoById({ videoId: startVid, startSeconds: startAt });
    } else if (startVid) {
      player.pauseVideo();
      player.seekTo(startAt, true);
    }

    const startLine = isMultiVideo() ? 0 : Math.max(0, findLineAt(startAt));
    highlightActive(startLine, -1, false);
    updateSeekBar(startAt);
    if (mode !== 'scene') {
      drillSteps = buildDrillSteps(startLine);
      stepIdx = 0;
      renderDrillBanner(drillSteps[0]);
    }
  }

  // --- Event Handlers ---
  $('back').onclick = () => {
    stopTimers();
    held = false;
    if (yt && ytReady) { try { yt.pauseVideo(); } catch {} }
    setPlayUI(false);
    $('player').hidden = true;
    $('home').hidden = false;
    renderHome(group);
  };

  $('doneBtn').onclick = () => {
    if (!lesson) return;
    const next = !isDone(lesson.id);
    setDone(lesson.id, next);
    $('doneBtn').setAttribute('aria-pressed', String(next));
  };

  $('play').onclick = () => {
    if (!yt || !ytReady || !scene) return;
    if (pauseTimer) { clearPauseWait(); setPlayUI(false); return; }
    if (held) { held = false; startDrillStep(stepIdx + 1, true); return; }
    if (playing) { yt.pauseVideo(); setPlayUI(false); return; }
    if (mode === 'scene' && !singleBlockTarget) {
      if (isMultiVideo()) {
        const idx = Math.max(0, now);
        const ln = lines[idx];
        if (!ln) return;
        const cur = yt.getCurrentTime();
        const sameVid = getLineVid(ln) === ytLoadedId;
        const t = (sameVid && cur >= ln.s && cur < ln.e - 0.2) ? cur : ln.s;
        seekAndPlay(t, baseRate, getLineVid(ln));
      } else {
        const cur = yt.getCurrentTime();
        const target = (cur < scene.clipStart - 0.5 || cur >= scene.clipEnd - 0.5) ? scene.clipStart : cur;
        seekAndPlay(target, baseRate, scene.videoId);
      }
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
    const target = Math.max(0, now <= 0 ? 0 : now - 1);
    if (mode === 'scene') {
      highlightActive(target, -1, true);
      seekAndPlay(lines[target].s, baseRate, getLineVid(lines[target]));
    } else {
      drillSteps = buildDrillSteps(target);
      startDrillStep(0, true);
    }
  };

  $('nextLn').onclick = () => {
    if (!lines.length) return;
    singleBlockTarget = null;
    const target = Math.min(lines.length - 1, now + 1);
    if (mode === 'scene') {
      highlightActive(target, -1, true);
      seekAndPlay(lines[target].s, baseRate, getLineVid(lines[target]));
    } else {
      drillSteps = buildDrillSteps(target);
      startDrillStep(0, true);
    }
  };

  $('rew').onclick = () => {
    if (!yt || !ytReady || !scene) return;
    if (mode !== 'scene' || singleBlockTarget) { startDrillStep(stepIdx, true); return; }
    if (isMultiVideo()) {
      const ln = lines[Math.max(0, now)];
      if (ln) seekAndPlay(Math.max(ln.s, yt.getCurrentTime() - sec), baseRate, getLineVid(ln));
      return;
    }
    seekAndPlay(Math.max(scene.clipStart, yt.getCurrentTime() - sec), baseRate, scene.videoId);
  };

  $('loop').onclick = () => {
    loopAll = !loopAll;
    $('loop').setAttribute('aria-pressed', String(loopAll));
  };

  $('rate').value = String(baseRate);
  $('rate').onchange = () => {
    baseRate = +$('rate').value || 1;
    put('lb_rate', baseRate);
    if (yt && ytReady) { try { yt.setPlaybackRate(baseRate); } catch {} }
    if (mode !== 'scene') resetDrillForCurrentLine(playing || !!pauseTimer);
  };

  $('seek').oninput = () => {
    drag = true;
    $('cur').textContent = clock(+$('seek').value);
  };
  $('seek').onchange = () => {
    drag = false;
    if (!yt || !ytReady || !scene) return;
    if (isMultiVideo()) {
      const ln = lines[Math.max(0, now)];
      if (ln) seekAndPlay(ln.s + (+$('seek').value), baseRate, getLineVid(ln));
      return;
    }
    const absT = scene.clipStart + (+$('seek').value);
    const idx = Math.max(0, findLineAt(absT));
    singleBlockTarget = null;
    if (mode === 'scene') seekAndPlay(absT, baseRate, scene.videoId);
    else { drillSteps = buildDrillSteps(idx); startDrillStep(0, true); }
  };

  document.querySelectorAll('[data-m]').forEach(b => b.onclick = () => {
    if (mode === b.dataset.m) return;
    mode = b.dataset.m;
    if (yt && ytReady) { try { yt.pauseVideo(); } catch {} }
    setPlayUI(false);
    applyOpts();
    resetDrillForCurrentLine(false);
  });

  document.querySelectorAll('[data-v]').forEach(b => b.onclick = () => {
    view = b.dataset.v;
    document.querySelectorAll('.ln.reveal').forEach(x => x.classList.remove('reveal'));
    applyOpts();
  });

  $('ipab').onclick = () => { showIpa = !showIpa; applyOpts(); };
  $('prb').onclick = () => { showPr = !showPr; applyOpts(); };
  $('tipb').onclick = () => { showTip = !showTip; applyOpts(); };
  $('vidb').onclick = () => { showVid = !showVid; applyOpts(); };
  $('abx').onclick = clearAB;

  function pickSec(v) {
    sec = v;
    put('lb_sec', v);
    $('rew').textContent = `↺ ${v}초`;
    document.querySelectorAll('[data-s]').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.s === v)));
  }
  document.querySelectorAll('[data-s]').forEach(b => b.onclick = () => pickSec(+b.dataset.s));
  pickSec(sec);

  document.querySelectorAll('[data-p]').forEach(b => b.onclick = () => {
    preset = b.dataset.p;
    applyOpts();
    resetDrillForCurrentLine(playing || !!pauseTimer);
  });
  $('slowToggle').onclick = () => {
    slowConfirm = !slowConfirm;
    applyOpts();
    resetDrillForCurrentLine(playing || !!pauseTimer);
  };
  document.querySelectorAll('[data-bg]').forEach(b => b.onclick = () => { blockGap = b.dataset.bg; applyOpts(); });
  document.querySelectorAll('[data-sg]').forEach(b => b.onclick = () => { shadowGap = b.dataset.sg; applyOpts(); });
  document.querySelectorAll('[data-sr]').forEach(b => b.onclick = () => {
    shadowReps = +b.dataset.sr;
    applyOpts();
    resetDrillForCurrentLine(playing || !!pauseTimer);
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

  // Home navigation (Part -> Scene)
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

  function renderHome(g) {
    group = g;
    updateResumeBanner();
    $('list').innerHTML = '';
    $('list').dataset.level = g ? 'in' : 'top';
    $('crumb').hidden = !g;
    scrollTo(0, 0);

    if (g) {
      const grp = catalog.groups.find(x => x.id === g);
      $('gname').textContent = grp ? grp.name : g;
      catalog.lessons.filter(l => l.group === g).forEach(l =>
        card('', l.title, l.desc, l.durationText, isDone(l.id) ? '✓ 완료' : '', () => openLesson(l))
      );
      return;
    }

    catalog.groups.forEach(grp => {
      const items = catalog.lessons.filter(l => l.group === grp.id);
      if (items.length) {
        const doneCount = items.filter(l => isDone(l.id)).length;
        const doneLabel = doneCount ? `✓ ${doneCount}/${items.length} 완료` : '';
        card(grp.icon, grp.name, grp.desc, `${items.length}개 장면`, doneLabel, () => renderHome(grp.id));
      }
    });
  }

  $('up').onclick = () => renderHome(null);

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
    .then(data => { catalog = data; renderHome(null); })
    .catch(() => { $('list').textContent = '레슨 목록을 불러오지 못했습니다. 웹 서버(http://localhost)로 열어 주세요.'; });

  if ('serviceWorker' in navigator && location.protocol !== 'file:') {
    navigator.serviceWorker.register('sw.js').catch(() => {});
  }
})();
