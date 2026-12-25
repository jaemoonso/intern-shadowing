#!/usr/bin/env python3
"""
data/intern_*.json의 모든 문장을 Microsoft Edge Neural TTS(en-US-AndrewNeural / en-US-AvaNeural)로
자연스러운 통문장 호흡 그대로 병렬 생성하고, WordBoundary(0.001초 정밀) 타임스탬프를 이용해
소리튠 스타일의 소리블록(blocks) 경계를 오차 없이 매핑합니다.

- 이미 audio/<id>.mp3와 문장별 as/ae가 생성된 장면은 기본적으로 건너뜁니다(--force로 재생성 가능).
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

VOICE_MALE = "en-US-GuyNeural"
VOICE_FEMALE = "en-US-JennyNeural"
VOICE_RATE = "-4%"

FEMALE_SPEAKERS = {
    "패티", "줄스", "여성", "케리아", "사만다", "피오나", "베키", "페이지",
    "도리스", "엄마", "아내", "딸", "여자", "리셉션", "안내원", "점원", "미아", "줄스 엄마"
}
SPLIT_WORDS = {
    "and", "but", "or", "so", "because", "when", "while", "if", "that", "which", "who",
    "where", "to", "for", "with", "in", "on", "at", "about", "from", "into", "through",
    "like", "as", "than", "before", "after", "until"
}
NO_END_WORDS = {
    "a", "an", "the", "my", "your", "his", "her", "its", "our", "their", "this", "that",
    "these", "those", "some", "any", "no", "to", "of", "in", "on", "at", "for", "with",
    "by", "from", "and", "but", "or", "so", "if", "as", "just", "very", "really",
    "i", "you", "he", "she", "we", "they", "is", "are", "was", "were", "be", "been",
    "have", "has", "had", "can", "could", "will", "would", "may", "might", "must",
    "there's", "i'm", "i've", "i'd", "i'll", "don't", "didn't", "can't", "what"
}


def count_mp3_duration(buf: bytes) -> float:
    i = 0
    frames = 0
    n = len(buf)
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


def is_female(sp: str) -> bool:
    s = (sp or "").strip()
    if s in FEMALE_SPEAKERS:
        return True
    return any(k in s for k in ("줄스", "패티", "피오나", "베키", "페이지", "엄마", "여"))


def pick_voices_for_line(sp: str, en: str) -> List[Tuple[str, str]]:
    sp = (sp or "").strip()
    if "—" in en and "&" in sp:
        sp_parts = [x.strip() for x in sp.split("&")]
        tx_parts = [x.strip() for x in en.split("—") if x.strip()]
        turns = []
        for idx, tx in enumerate(tx_parts):
            who = sp_parts[idx] if idx < len(sp_parts) else sp_parts[-1]
            v = VOICE_FEMALE if is_female(who) else VOICE_MALE
            turns.append((v, tx))
        return turns
    v = VOICE_FEMALE if is_female(sp) else VOICE_MALE
    return [(v, en)]


async def synth_with_words(text: str, voice: str, sem: asyncio.Semaphore) -> Tuple[bytes, List[Dict[str, Any]], float]:
    clean_text = text.replace("—", ", ").strip()
    if not clean_text:
        clean_text = "Okay."
    last_err = None
    for attempt in range(4):
        try:
            async with sem:
                comm = edge_tts.Communicate(clean_text, voice, rate=VOICE_RATE, boundary="WordBoundary")
                audio = bytearray()
                words = []
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        audio.extend(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        st = chunk["offset"] / 1e7
                        en = (chunk["offset"] + chunk["duration"]) / 1e7
                        words.append({"s": st, "e": en, "w": chunk["text"]})
                raw = bytes(audio)
                dur = count_mp3_duration(raw)
                if raw and dur > 0.05:
                    return raw, words, dur
        except Exception as e:
            last_err = e
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"TTS failed for {clean_text[:40]!r}: {last_err}")


def make_sound_blocks(en: str, words: List[Dict[str, Any]], base_offset: float, sent_start: float, sent_end: float) -> List[Dict[str, Any]]:
    if not words:
        return [{"as": round(sent_start, 3), "ae": round(sent_end, 3), "en": en}]

    raw_segs = re.split(r"(?:\s*—\s*|(?<=[.!?])\s+|(?<=,)\s+)", en.strip())
    chunks: List[str] = []
    for seg in raw_segs:
        seg = seg.strip()
        if not seg:
            continue
        toks = seg.split()
        if len(toks) <= 5:
            chunks.append(seg)
        else:
            cur: List[str] = []
            for idx, tok in enumerate(toks):
                lw = re.sub(r"[^a-zA-Z']", "", tok).lower()
                prev_lw = re.sub(r"[^a-zA-Z']", "", cur[-1]).lower() if cur else ""
                rem = len(toks) - idx
                can_end_prev = prev_lw not in NO_END_WORDS
                if len(cur) >= 3 and rem >= 2 and can_end_prev and (lw in SPLIT_WORDS or len(cur) >= 5):
                    chunks.append(" ".join(cur))
                    cur = []
                cur.append(tok)
            if cur:
                chunks.append(" ".join(cur))

    merged: List[str] = []
    for ch in chunks:
        if merged and len(ch.split()) <= 2 and not re.search(r"[.!?]$", merged[-1]) and len(merged[-1].split()) + len(ch.split()) <= 6:
            merged[-1] = merged[-1] + " " + ch
        else:
            merged.append(ch)
    if len(merged) > 1 and len(merged[0].split()) == 1 and len(merged[0]) <= 5 and not re.search(r"[.!?]$", merged[0]):
        merged[1] = merged[0] + " " + merged[1]
        merged.pop(0)

    def norm_toks(s: str) -> List[str]:
        return [t for t in re.findall(r"[A-Za-z0-9']+", s.lower()) if t]

    wb_idx = 0
    n_wb = len(words)
    blocks: List[Dict[str, Any]] = []

    for ci, ch in enumerate(merged):
        ch_toks = norm_toks(ch)
        if wb_idx >= n_wb:
            break
        start_wb = wb_idx
        if ci == len(merged) - 1:
            end_wb = n_wb - 1
        else:
            target_count = max(1, len(ch_toks))
            end_wb = min(n_wb - 1, start_wb + target_count - 1)
            nxt_toks = norm_toks(merged[ci + 1])
            if nxt_toks:
                nxt_first = nxt_toks[0]
                best = end_wb
                for cand in range(max(start_wb, end_wb - 2), min(n_wb - 1, end_wb + 3)):
                    if cand + 1 < n_wb:
                        cand_w = re.sub(r"[^a-z0-9']", "", words[cand + 1]["w"].lower())
                        if cand_w == nxt_first or cand_w.startswith(nxt_first[:3]):
                            best = cand
                            break
                end_wb = best

        b_s = base_offset + words[start_wb]["s"]
        b_e = base_offset + words[end_wb]["e"]
        pad_l = 0.04 if start_wb == 0 else min(0.03, max(0.0, (words[start_wb]["s"] - words[start_wb - 1]["e"]) * 0.45))
        pad_r = 0.08 if end_wb == n_wb - 1 else min(0.05, max(0.0, (words[end_wb + 1]["s"] - words[end_wb]["e"]) * 0.45))
        blocks.append({
            "as": round(max(sent_start, b_s - pad_l), 3),
            "ae": round(min(sent_end, b_e + pad_r), 3),
            "en": ch
        })
        wb_idx = end_wb + 1

    return blocks if blocks else [{"as": round(sent_start, 3), "ae": round(sent_end, 3), "en": en}]


async def build_scene(json_path: Path, sem: asyncio.Semaphore, force: bool = False):
    scene = json.loads(json_path.read_text(encoding="utf-8"))
    scene_id = scene["id"]
    mp3_path = AUDIO_DIR / f"{scene_id}.mp3"
    lines = scene.get("lines", [])

    if not force and mp3_path.exists() and mp3_path.stat().st_size > 1000 and scene.get("audio") and all("as" in ln for ln in lines):
        return f"SKIP {scene_id}"

    # Synthesize all turns for this scene concurrently, preserving order
    async def synth_line(ln):
        turns = pick_voices_for_line(ln.get("sp", ""), ln["en"])
        line_mp3 = bytearray()
        all_words: List[Dict[str, Any]] = []
        turn_offset = 0.0
        for voice, tx in turns:
            raw, words, dur = await synth_with_words(tx, voice, sem)
            line_mp3.extend(raw)
            for w in words:
                all_words.append({"s": w["s"] + turn_offset, "e": w["e"] + turn_offset, "w": w["w"]})
            turn_offset += dur
        return bytes(line_mp3), all_words

    results = await asyncio.gather(*(synth_line(ln) for ln in lines))

    full_mp3 = bytearray()
    cur_offset = 0.0
    for ln, (line_bytes, all_words) in zip(lines, results):
        line_dur = count_mp3_duration(line_bytes)
        if all_words:
            sent_s = cur_offset + max(0.0, all_words[0]["s"] - 0.05)
            sent_e = cur_offset + min(line_dur, all_words[-1]["e"] + 0.12)
        else:
            sent_s = cur_offset
            sent_e = cur_offset + line_dur

        ln["as"] = round(sent_s, 3)
        ln["ae"] = round(sent_e, 3)

        new_blocks = make_sound_blocks(ln["en"], all_words, cur_offset, sent_s, sent_e)
        old_map = {b.get("en", "").strip(): b for b in ln.get("blocks", [])}
        for nb in new_blocks:
            ob = old_map.get(nb["en"].strip())
            if ob:
                for k in ("ipa", "pr", "ko"):
                    if ob.get(k):
                        nb[k] = ob[k]
        ln["blocks"] = new_blocks

        full_mp3.extend(line_bytes)
        cur_offset += line_dur

    mp3_path.write_bytes(bytes(full_mp3))
    scene["audio"] = f"audio/{scene_id}.mp3"
    scene["audioDuration"] = round(cur_offset, 2)
    json_path.write_text(json.dumps(scene, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return f"OK {scene_id} ({len(lines)} lines, {len(full_mp3)//1024}KB, {round(cur_offset, 1)}s)"


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--force", action="store_true")
    p.add_argument("--concurrency", type=int, default=6)
    p.add_argument("--from-scene", type=int, default=1)
    p.add_argument("--to-scene", type=int, default=999)
    args = p.parse_args()

    sem = asyncio.Semaphore(args.concurrency)
    files = sorted(DATA_DIR.glob("intern_*.json"), key=lambda x: int(re.search(r"(\d+)", x.stem).group(1)))
    targets = []
    for f in files:
        num = int(re.search(r"(\d+)", f.stem).group(1))
        if args.from_scene <= num <= args.to_scene:
            targets.append(f)

    print(f"Target scenes: {len(targets)} (concurrency={args.concurrency})", flush=True)
    for idx, f in enumerate(targets, 1):
        msg = await build_scene(f, sem, force=args.force)
        print(f"  [{idx}/{len(targets)}] {msg}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
