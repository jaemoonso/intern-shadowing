#!/usr/bin/env python3
"""
3개 국어(en/ja/zh) 오리지널 드라마·브이로그 씬 JSON을 읽어 언어별·화자별 96kbps HQ Neural TTS MP3와
0.001초 정밀 WordBoundary 소리블록을 생성합니다.

음성 매핑 (대화형 자연스러운 HQ 보이스):
  - en: 남 en-US-GuyNeural    / 여 en-US-JennyNeural
  - ja: 남 ja-JP-KeitaNeural  / 여 ja-JP-NanamiNeural
  - zh: 남 zh-CN-YunyangNeural / 여 zh-CN-XiaoxiaoNeural
"""
import argparse
import asyncio
import json
import re
from pathlib import Path
from typing import List, Dict, Any, Tuple
import aiohttp
import edge_tts

# Upgrade Edge Neural TTS stream from 48kbps to 96kbps HQ (audio-24khz-96kbitrate-mono-mp3)
_orig_ws_send_str = aiohttp.ClientWebSocketResponse.send_str
async def _hq_ws_send_str(self, data: str, compress=None):
    if "audio-24khz-48kbitrate-mono-mp3" in data:
        data = data.replace("audio-24khz-48kbitrate-mono-mp3", "audio-24khz-96kbitrate-mono-mp3")
    return await _orig_ws_send_str(self, data, compress=compress)
aiohttp.ClientWebSocketResponse.send_str = _hq_ws_send_str

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
AUDIO_DIR = ROOT / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

VOICES = {
    "en": {"m": "en-US-GuyNeural",     "f": "en-US-JennyNeural"},
    "ja": {"m": "ja-JP-KeitaNeural",   "f": "ja-JP-NanamiNeural"},
    "zh": {"m": "zh-CN-YunyangNeural", "f": "zh-CN-XiaoxiaoNeural"},
}
VOICE_RATES = {
    "en": "-4%",
    "ja": "-3%",
    "zh": "-4%",
}

SPLIT_WORDS_EN = {
    "and", "but", "or", "so", "because", "when", "while", "if", "that", "which", "who",
    "where", "to", "for", "with", "in", "on", "at", "about", "from", "into", "through",
    "like", "as", "than", "before", "after", "until"
}
NO_END_EN = {
    "a", "an", "the", "my", "your", "his", "her", "its", "our", "their", "this", "that",
    "these", "those", "some", "any", "no", "to", "of", "in", "on", "at", "for", "with",
    "by", "from", "and", "but", "or", "so", "if", "as", "just", "very", "really",
    "i", "you", "he", "she", "we", "they", "is", "are", "was", "were", "be", "been",
    "have", "has", "had", "can", "could", "will", "would", "may", "might", "must",
    "there's", "i'm", "i've", "i'd", "i'll", "don't", "didn't", "can't", "what"
}


def count_mp3_duration(buf: bytes) -> float:
    i, frames, n = 0, 0, len(buf)
    brs = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0]
    srs = [22050, 24000, 16000, 0]
    while i + 4 <= n:
        if buf[i] == 0xFF and (buf[i + 1] & 0xE0) == 0xE0:
            b2 = buf[i + 2]
            br = brs[(b2 >> 4) & 15] * 1000
            sr = srs[(b2 >> 2) & 3]
            pad = (b2 >> 1) & 1
            if br > 0 and sr > 0:
                fl = int(72 * br / sr) + pad
                if fl > 0 and i + fl <= n:
                    i += fl
                    frames += 1
                    continue
        i += 1
    return frames * 576 / 24000.0


async def synth_with_words(text: str, voice: str, rate: str, sem: asyncio.Semaphore) -> Tuple[bytes, List[Dict[str, Any]], float]:
    clean = text.replace("—", ", ").strip() or "Okay."
    last_err = None
    for attempt in range(4):
        try:
            async with sem:
                comm = edge_tts.Communicate(clean, voice, rate=rate, boundary="WordBoundary")
                audio = bytearray()
                words = []
                async for ch in comm.stream():
                    if ch["type"] == "audio":
                        audio.extend(ch["data"])
                    elif ch["type"] == "WordBoundary":
                        words.append({
                            "s": ch["offset"] / 1e7,
                            "e": (ch["offset"] + ch["duration"]) / 1e7,
                            "w": ch["text"]
                        })
                raw = bytes(audio)
                dur = count_mp3_duration(raw)
                if raw and dur > 0.05:
                    return raw, words, dur
        except Exception as e:
            last_err = e
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"TTS failed ({voice}): {clean[:40]!r}: {last_err}")


def make_blocks_en(text: str, words: List[Dict[str, Any]], base_offset: float, sent_s: float, sent_e: float):
    if not words:
        return [{"as": round(sent_s, 3), "ae": round(sent_e, 3), "en": text}]
    raw_segs = re.split(r"(?:\s*—\s*|(?<=[.!?])\s+|(?<=,)\s+)", text.strip())
    chunks = []
    for seg in raw_segs:
        seg = seg.strip()
        if not seg:
            continue
        toks = seg.split()
        if len(toks) <= 5:
            chunks.append(seg)
        else:
            cur = []
            for idx, tok in enumerate(toks):
                lw = re.sub(r"[^a-zA-Z']", "", tok).lower()
                prev_lw = re.sub(r"[^a-zA-Z']", "", cur[-1]).lower() if cur else ""
                if len(cur) >= 3 and (len(toks) - idx) >= 2 and prev_lw not in NO_END_EN and (lw in SPLIT_WORDS_EN or len(cur) >= 5):
                    chunks.append(" ".join(cur))
                    cur = []
                cur.append(tok)
            if cur:
                chunks.append(" ".join(cur))
    merged = []
    for ch in chunks:
        if merged and len(ch.split()) <= 2 and not re.search(r"[.!?]$", merged[-1]) and len(merged[-1].split()) + len(ch.split()) <= 6:
            merged[-1] = merged[-1] + " " + ch
        else:
            merged.append(ch)
    if len(merged) > 1 and len(merged[0].split()) == 1 and len(merged[0]) <= 5 and not re.search(r"[.!?]$", merged[0]):
        merged[1] = merged[0] + " " + merged[1]
        merged.pop(0)

    def norm_toks(s: str):
        return [t for t in re.findall(r"[A-Za-z0-9']+", s.lower()) if t]

    wb_idx, n_wb = 0, len(words)
    blocks = []
    for ci, ch in enumerate(merged):
        if wb_idx >= n_wb:
            break
        start_wb = wb_idx
        if ci == len(merged) - 1:
            end_wb = n_wb - 1
        else:
            end_wb = min(n_wb - 1, start_wb + max(1, len(norm_toks(ch))) - 1)
            nxt_toks = norm_toks(merged[ci + 1])
            if nxt_toks:
                nf = nxt_toks[0]
                for cand in range(max(start_wb, end_wb - 2), min(n_wb - 1, end_wb + 3)):
                    if cand + 1 < n_wb:
                        cw = re.sub(r"[^a-z0-9']", "", words[cand + 1]["w"].lower())
                        if cw == nf or cw.startswith(nf[:3]):
                            end_wb = cand
                            break
        b_s = base_offset + words[start_wb]["s"]
        b_e = base_offset + words[end_wb]["e"]
        pad_l = 0.04 if start_wb == 0 else min(0.03, max(0.0, (words[start_wb]["s"] - words[start_wb - 1]["e"]) * 0.45))
        pad_r = 0.08 if end_wb == n_wb - 1 else min(0.05, max(0.0, (words[end_wb + 1]["s"] - words[end_wb]["e"]) * 0.45))
        blocks.append({"as": round(max(sent_s, b_s - pad_l), 3), "ae": round(min(sent_e, b_e + pad_r), 3), "en": ch})
        wb_idx = end_wb + 1
    return blocks or [{"as": round(sent_s, 3), "ae": round(sent_e, 3), "en": text}]


def make_blocks_cjk(text: str, words: List[Dict[str, Any]], base_offset: float, sent_s: float, sent_e: float, lang: str = "ja"):
    """일본어/중국어용 WordBoundary 기반 의미·어절 경계 소리블록 분할 (단어 중간 절단 방지)"""
    if not words:
        return [{"as": round(sent_s, 3), "ae": round(sent_e, 3), "en": text}]

    # 1) 각 WordBoundary 토큰이 원문 text의 어느 문자 구간 [c_start, c_end)에 해당하는지 정렬
    n_text = len(text)
    tok_spans = []  # list of (c_start, c_end, wb_idx)
    cursor = 0
    for wi, w in enumerate(words):
        wt = (w.get("w") or "").strip()
        if not wt:
            continue
        pos = text.find(wt, cursor)
        if pos == -1:
            # 공백/기호 차이 보정
            wt_clean = re.sub(r"\s+", "", wt)
            pos = text.find(wt_clean, cursor) if wt_clean else -1
            if pos != -1:
                wt = wt_clean
        if pos != -1:
            tok_spans.append((pos, pos + len(wt), wi))
            cursor = pos + len(wt)

    if not tok_spans:
        return [{"as": round(sent_s, 3), "ae": round(sent_e, 3), "en": text}]

    # 2) 원문을 구두점(。！？!?、，,)으로 먼저 큰 절로 분할 (문자 인덱스 보존)
    clause_ranges = []
    start = 0
    for m in re.finditer(r"[。！？!?、，,]+", text):
        end = m.end()
        if text[start:end].strip():
            clause_ranges.append((start, end))
        start = end
    if start < n_text and text[start:].strip():
        clause_ranges.append((start, n_text))

    # 3) 각 절에 속한 WordBoundary 토큰 인덱스 묶기
    JA_ATTACH_PREV = {"は", "が", "を", "に", "で", "の", "へ", "と", "も", "から", "まで", "より", "ね", "よ", "か", "な", "て", "た", "だ", "です", "ます", "ので", "けど", "けれど", "ながら"}
    ZH_ATTACH_PREV = {"的", "了", "着", "过", "吗", "呢", "吧", "啊", "呀", "啦", "嘛", "们", "得", "地"}
    attach_prev = JA_ATTACH_PREV if lang == "ja" else ZH_ATTACH_PREV
    max_chars = 16 if lang == "ja" else 13

    raw_groups = []  # list of (c_start, c_end, wb_start, wb_end)
    for cs, ce in clause_ranges:
        # 이 절에 걸친 토큰들
        in_clause = [sp for sp in tok_spans if sp[0] >= cs and sp[1] <= ce]
        if not in_clause:
            in_clause = [sp for sp in tok_spans if sp[1] > cs and sp[0] < ce]
        if not in_clause:
            continue

        seg_text = text[cs:ce].strip()
        clean_len = len(re.sub(r"[。！？!?、，,\s]", "", seg_text))
        if clean_len <= max_chars or len(in_clause) <= 2:
            raw_groups.append((cs, ce, in_clause[0][2], in_clause[-1][2]))
        else:
            # 절 내부에서 단어 경계 중 중앙에 가장 가깝고 조사를 끊지 않는 최적 분할점 찾기
            mid_char = (cs + ce) / 2.0
            best_k = None
            best_score = 1e9
            for k in range(1, len(in_clause)):
                left_end_char = in_clause[k - 1][1]
                right_start_char = in_clause[k][0]
                left_len = len(re.sub(r"[。！？!?、，,\s]", "", text[cs:left_end_char]))
                right_len = len(re.sub(r"[。！？!?、，,\s]", "", text[right_start_char:ce]))
                if left_len < 4 or right_len < 4:
                    continue
                next_tok = text[in_clause[k][0]:in_clause[k][1]]
                prev_tok = text[in_clause[k - 1][0]:in_clause[k - 1][1]]
                score = abs(left_end_char - mid_char)
                # 조사/어미 직전에서 끊는 것 강력 패널티
                if next_tok in attach_prev:
                    score += 8.0
                # 일본어 조사 직후에서 끊으면 보너스!
                if lang == "ja" and prev_tok in {"は", "が", "を", "に", "で", "から", "て", "けど", "ので"}:
                    score -= 3.5
                if score < best_score:
                    best_score = score
                    best_k = k
            if best_k is None:
                raw_groups.append((cs, ce, in_clause[0][2], in_clause[-1][2]))
            else:
                split_char = in_clause[best_k][0]
                raw_groups.append((cs, split_char, in_clause[0][2], in_clause[best_k - 1][2]))
                raw_groups.append((split_char, ce, in_clause[best_k][2], in_clause[-1][2]))

    # 4) 너무 짧은 블록(<=3자)은 인접 블록과 병합
    merged = []
    for cs, ce, ws, we in raw_groups:
        chunk_txt = text[cs:ce].strip()
        clen = len(re.sub(r"[。！？!?、，,\s]", "", chunk_txt))
        if merged and clen <= 3 and len(text[merged[-1][0]:ce].strip()) <= max_chars + 4:
            p_cs, p_ce, p_ws, p_we = merged[-1]
            merged[-1] = (p_cs, ce, p_ws, we)
        else:
            merged.append((cs, ce, ws, we))
    if len(merged) > 1:
        first_txt = text[merged[0][0]:merged[0][1]].strip()
        if len(re.sub(r"[。！？!?、，,\s]", "", first_txt)) <= 3:
            merged[1] = (merged[0][0], merged[1][1], merged[0][2], merged[1][3])
            merged.pop(0)

    if len(merged) <= 1:
        return [{"as": round(sent_s, 3), "ae": round(sent_e, 3), "en": text}]

    # 5) 최종 블록 리스트 생성 (WordBoundary 타임스탬프 정확 매핑)
    n_wb = len(words)
    blocks = []
    for cs, ce, start_wb, end_wb in merged:
        ch = text[cs:ce].strip()
        if not ch:
            continue
        b_s = base_offset + words[start_wb]["s"]
        b_e = base_offset + words[end_wb]["e"]
        pad_l = 0.04 if start_wb == 0 else min(0.03, max(0.0, (words[start_wb]["s"] - words[start_wb - 1]["e"]) * 0.45))
        pad_r = 0.08 if end_wb == n_wb - 1 else min(0.05, max(0.0, (words[end_wb + 1]["s"] - words[end_wb]["e"]) * 0.45))
        blocks.append({"as": round(max(sent_s, b_s - pad_l), 3), "ae": round(min(sent_e, b_e + pad_r), 3), "en": ch})

    return blocks or [{"as": round(sent_s, 3), "ae": round(sent_e, 3), "en": text}]


async def build_lang_track(scene_id: str, lang: str, lang_obj: Dict[str, Any], sem: asyncio.Semaphore, force: bool):
    mp3_path = AUDIO_DIR / f"{scene_id}_{lang}.mp3"
    lines = lang_obj.get("lines", [])
    if not force and mp3_path.exists() and mp3_path.stat().st_size > 1000 and lang_obj.get("audio") and all("as" in ln for ln in lines):
        return f"SKIP {scene_id}_{lang}"

    async def synth_line(ln):
        g = "f" if str(ln.get("gender", "m")).lower().startswith("f") else "m"
        voice = VOICES[lang][g]
        rate = VOICE_RATES.get(lang, "+0%")
        tx = ln.get("text") or ln.get("en") or ""
        return await synth_with_words(tx, voice, rate, sem)

    results = await asyncio.gather(*(synth_line(ln) for ln in lines))

    full_mp3 = bytearray()
    cur_offset = 0.0
    for ln, (raw, words, line_dur) in zip(lines, results):
        old_blocks = ln.get("blocks") or []
        old_ko_by_en = {(b.get("text") or b.get("en") or "").strip(): b.get("ko") for b in old_blocks if b.get("ko")}
        if words:
            sent_s = cur_offset + max(0.0, words[0]["s"] - 0.05)
            sent_e = cur_offset + min(line_dur, words[-1]["e"] + 0.12)
        else:
            sent_s = cur_offset
            sent_e = cur_offset + line_dur
        ln["as"] = round(sent_s, 3)
        ln["ae"] = round(sent_e, 3)
        tx = ln.get("text") or ln.get("en") or ""
        if lang == "en":
            new_blocks = make_blocks_en(tx, words, cur_offset, sent_s, sent_e)
        else:
            new_blocks = make_blocks_cjk(tx, words, cur_offset, sent_s, sent_e, lang)
        for idx_b, nb in enumerate(new_blocks):
            b_txt = (nb.get("text") or nb.get("en") or "").strip()
            if b_txt in old_ko_by_en:
                nb["ko"] = old_ko_by_en[b_txt]
            elif len(new_blocks) == len(old_blocks) and old_blocks[idx_b].get("ko"):
                nb["ko"] = old_blocks[idx_b]["ko"]
        ln["blocks"] = new_blocks
        full_mp3.extend(raw)
        cur_offset += line_dur

    mp3_path.write_bytes(bytes(full_mp3))
    lang_obj["audio"] = f"audio/{scene_id}_{lang}.mp3"
    lang_obj["audioDuration"] = round(cur_offset, 2)
    return f"OK {scene_id}_{lang} ({len(lines)}L, {len(full_mp3)//1024}KB, {round(cur_offset, 1)}s)"


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--force", action="store_true")
    p.add_argument("--concurrency", type=int, default=8)
    p.add_argument("--prefix", default="", help="특정 시리즈 접두사만 처리 (예: startup)")
    p.add_argument("--langs", default="en,ja,zh", help="처리할 언어 (쉼표 구분, 예: ja,zh)")
    args = p.parse_args()
    target_langs = [x.strip() for x in args.langs.split(",") if x.strip()]

    sem = asyncio.Semaphore(args.concurrency)
    files = sorted(DATA_DIR.glob("*.json"))
    targets = []
    for f in files:
        if f.name == "lessons.json" or f.name.startswith("intern_"):
            continue
        if args.prefix and not f.name.startswith(args.prefix):
            continue
        targets.append(f)

    print(f"Trilingual scenes to build audio: {len(targets)} (langs={target_langs})", flush=True)
    for idx, f in enumerate(targets, 1):
        sc = json.loads(f.read_text(encoding="utf-8"))
        if not sc.get("langs"):
            continue
        msgs = []
        for lang in target_langs:
            if lang in sc["langs"]:
                m = await build_lang_track(sc["id"], lang, sc["langs"][lang], sem, args.force)
                msgs.append(m)
        f.write_text(json.dumps(sc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"  [{idx}/{len(targets)}] " + " | ".join(msgs), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
