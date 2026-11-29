#!/usr/bin/env python3
"""
data/intern_*.json의 모든 문장을 Microsoft Edge Neural TTS(en-US-AndrewNeural / en-US-AvaNeural)로
자연스러운 통문장 호흡 그대로 생성하고, WordBoundary(0.001초 정밀) 타임스탬프를 이용해
소리튠 스타일의 소리블록(blocks) 경계를 오차 없이 매핑합니다.

출력:
  - audio/<scene_id>.mp3 (장면당 단일 경량 MP3, 약 180~260KB)
  - data/<scene_id>.json 업데이트: scene.audio, 각 문장의 as/ae, 각 소리블록의 as/ae
    (기존 유튜브 원음용 vid, s, e는 그대로 보존!)
"""
import asyncio
import json
import re
from pathlib import Path
from typing import List, Dict, Any, Tuple
import edge_tts

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
AUDIO_DIR = ROOT / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

VOICE_MALE = "en-US-AndrewNeural"
VOICE_FEMALE = "en-US-AvaNeural"

FEMALE_SPEAKERS = {"패티", "줄스", "여성", "케리아", "사만다"}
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
    """MPEG-2 Layer 3 (24kHz, 48kbps) CBR 프레임 수를 세어 정확한 길이(초) 반환"""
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


def pick_voices_for_line(sp: str, en: str) -> List[Tuple[str, str]]:
    """화자와 대사(— 구분 시 대화)를 분석해 (voice, text) 리스트 반환"""
    sp = (sp or "").strip()
    if "—" in en and "&" in sp:
        sp_parts = [x.strip() for x in sp.split("&")]
        tx_parts = [x.strip() for x in en.split("—") if x.strip()]
        turns = []
        for idx, tx in enumerate(tx_parts):
            who = sp_parts[idx] if idx < len(sp_parts) else sp_parts[-1]
            v = VOICE_FEMALE if who in FEMALE_SPEAKERS else VOICE_MALE
            turns.append((v, tx))
        return turns
    v = VOICE_FEMALE if sp in FEMALE_SPEAKERS else VOICE_MALE
    return [(v, en)]


async def synth_with_words(text: str, voice: str) -> Tuple[bytes, List[Dict[str, Any]], float]:
    """문장을 TTS로 생성하고 MP3 바이트, 단어별 WordBoundary, 정확한 전체 길이를 반환"""
    clean_text = text.replace("—", ", ").strip()
    comm = edge_tts.Communicate(clean_text, voice, boundary="WordBoundary")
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
    return raw, words, dur


def make_sound_blocks(en: str, words: List[Dict[str, Any]], base_offset: float, sent_start: float, sent_end: float) -> List[Dict[str, Any]]:
    """
    소리튠 스타일 소리블록(2~5단어 호흡 단위) 분할 + WordBoundary 0.001초 정밀 매핑.
    """
    if not words:
        return [{"as": round(sent_start, 3), "ae": round(sent_end, 3), "en": en}]

    # 1) 원문을 의미·호흡 단위 덩어리로 분할 (대시/마침표/쉼표 우선, 긴 구절은 전치사·접속사 기준)
    # 원문 토큰과 WordBoundary 매칭을 위해 원문에서 덩어리 텍스트 목록을 생성
    # 먼저 —, 문장부호(.?!), 쉼표(,) 기준으로 1차 쪼개기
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
            # 6단어 이상 구절은 의미 덩어리(3~5단어)로 나누되, 관사/전치사/소유격 등으로 끝나지 않게 분할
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

    # 너무 짧은(1~2단어) 조각이 앞/뒤와 합쳐도 6단어 이하이면 병합 (단, 독립 문장은 유지)
    merged: List[str] = []
    for ch in chunks:
        if merged and len(ch.split()) <= 2 and not re.search(r"[.!?]$", merged[-1]) and len(merged[-1].split()) + len(ch.split()) <= 6:
            merged[-1] = merged[-1] + " " + ch
        else:
            merged.append(ch)
    if len(merged) > 1 and len(merged[0].split()) == 1 and len(merged[0]) <= 5 and not re.search(r"[.!?]$", merged[0]):
        merged[1] = merged[0] + " " + merged[1]
        merged.pop(0)

    # 2) 각 청크의 단어 개수를 WordBoundary 리스트에 정확히 매핑
    def norm_toks(s: str) -> List[str]:
        # edge-tts WordBoundary는 아포스트로피 단어를 1토큰, 하이픈/숫자 등을 분리할 수 있음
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
            # ch_toks 개수만큼 전진하되, 다음 청크 첫 단어와 일치 여부로 미세 보정
            target_count = max(1, len(ch_toks))
            end_wb = min(n_wb - 1, start_wb + target_count - 1)
            # 다음 청크 첫 단어 매칭 탐색 (±2 범위)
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
        # 자연스러운 자음 어택/여운 패딩 (인접 단어와 겹치지 않는 선에서)
        pad_l = 0.04 if start_wb == 0 else min(0.03, max(0.0, (words[start_wb]["s"] - words[start_wb - 1]["e"]) * 0.45))
        pad_r = 0.08 if end_wb == n_wb - 1 else min(0.05, max(0.0, (words[end_wb + 1]["s"] - words[end_wb]["e"]) * 0.45))
        blocks.append({
            "as": round(max(sent_start, b_s - pad_l), 3),
            "ae": round(min(sent_end, b_e + pad_r), 3),
            "en": ch
        })
        wb_idx = end_wb + 1

    return blocks if blocks else [{"as": round(sent_start, 3), "ae": round(sent_end, 3), "en": en}]


async def build_scene(json_path: Path):
    scene = json.loads(json_path.read_text(encoding="utf-8"))
    scene_id = scene["id"]
    lines = scene.get("lines", [])
    print(f"=== Building audio for {scene_id} ({len(lines)} lines) ===")

    full_mp3 = bytearray()
    cur_offset = 0.0

    for idx, ln in enumerate(lines):
        turns = pick_voices_for_line(ln.get("sp", ""), ln["en"])
        line_mp3 = bytearray()
        all_words: List[Dict[str, Any]] = []
        turn_offset = 0.0

        for voice, tx in turns:
            raw, words, dur = await synth_with_words(tx, voice)
            line_mp3.extend(raw)
            for w in words:
                all_words.append({"s": w["s"] + turn_offset, "e": w["e"] + turn_offset, "w": w["w"]})
            turn_offset += dur

        line_dur = count_mp3_duration(bytes(line_mp3))
        if all_words:
            sent_s = cur_offset + max(0.0, all_words[0]["s"] - 0.05)
            sent_e = cur_offset + min(line_dur, all_words[-1]["e"] + 0.12)
        else:
            sent_s = cur_offset
            sent_e = cur_offset + line_dur

        ln["as"] = round(sent_s, 3)
        ln["ae"] = round(sent_e, 3)

        # 소리튠 스타일 소리블록 생성 및 WordBoundary 정밀 매핑
        new_blocks = make_sound_blocks(ln["en"], all_words, cur_offset, sent_s, sent_e)
        # 기존 블록에 해석(ko)/발음(pr)/ipa가 있었다면 텍스트 매칭으로 보존
        old_map = {b.get("en", "").strip(): b for b in ln.get("blocks", [])}
        for nb in new_blocks:
            ob = old_map.get(nb["en"].strip())
            if ob:
                for k in ("ipa", "pr", "ko"):
                    if ob.get(k):
                        nb[k] = ob[k]
        ln["blocks"] = new_blocks

        full_mp3.extend(line_mp3)
        cur_offset += line_dur
        print(f"  {ln.get('ep', idx+1)} ({round(sent_e - sent_s, 2)}s, {len(new_blocks)} blocks): {' | '.join(b['en'] for b in new_blocks)}")

    mp3_path = AUDIO_DIR / f"{scene_id}.mp3"
    mp3_path.write_bytes(bytes(full_mp3))
    scene["audio"] = f"audio/{scene_id}.mp3"
    scene["audioDuration"] = round(cur_offset, 2)
    json_path.write_text(json.dumps(scene, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"  -> Saved {mp3_path.name} ({len(full_mp3)//1024} KB, {round(cur_offset, 1)}s)\n")


async def main():
    files = sorted(DATA_DIR.glob("intern_*.json"))
    for f in files:
        await build_scene(f)


if __name__ == "__main__":
    asyncio.run(main())
