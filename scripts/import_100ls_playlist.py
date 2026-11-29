#!/usr/bin/env python3
"""
100LS 유튜브 재생목록(예: 인턴 #01~#1001)을 한 장면(Scene) 단위 리스닝 블록 JSON으로 자동 변환·등록

사용 예:
  python scripts/import_100ls_playlist.py \
      --playlist PL9eK2ngLbwNu7ArOjkCbkZsk_flZBYNuv \
      --start-video RTjAUhnJLJU \
      --from-ep 11 --to-ep 20 \
      --id intern_02 \
      --title "Scene 2 · 매일의 루틴 (#11~#20)"
"""
import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import List, Dict, Any, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LESSONS_PATH = DATA_DIR / "lessons.json"
SW_PATH = ROOT / "sw.js"

SPLIT_WORDS = {
    "and", "but", "or", "so", "because", "when", "while", "if", "that", "which", "who",
    "where", "to", "for", "with", "in", "on", "at", "about", "from", "into", "through"
}


def fetch_playlist_panel(playlist_id: str, start_video: str) -> List[Tuple[str, str]]:
    """watch?v=...&list=... 페이지에서 재생목록 영상 ID와 제목 목록을 가져옵니다(최대 200개씩)."""
    url = f"https://www.youtube.com/watch?v={start_video}&list={playlist_id}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"
    })
    html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="ignore")
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html)
    if not m:
        raise RuntimeError("ytInitialData를 찾지 못했습니다.")
    data = json.loads(m.group(1))
    found: List[Tuple[str, str]] = []
    seen = set()

    def walk(obj):
        if isinstance(obj, dict):
            if "playlistPanelVideoRenderer" in obj:
                r = obj["playlistPanelVideoRenderer"]
                vid = r.get("videoId")
                if vid and vid not in seen:
                    seen.add(vid)
                    t = r.get("title", {})
                    title = t.get("simpleText") or "".join(x.get("text", "") for x in t.get("runs", []))
                    found.append((vid, title))
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)

    walk(data)
    return found


def get_video_length(vid: str) -> int:
    url = f"https://www.youtube.com/watch?v={vid}"
    html = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=15).read().decode("utf-8", errors="ignore")
    m = re.search(r"ytInitialPlayerResponse\s*=\s*(\{.*?\});\s*(?:var|const|let|<)", html)
    if m:
        pr = json.loads(m.group(1))
        return int(pr.get("videoDetails", {}).get("lengthSeconds") or 0)
    return 0


def extract_clean_single_cycle(vid: str) -> Dict[str, Any]:
    """100회 반복 영상에서 깔끔한 1회 대사와 시작·종료 초를 추출합니다."""
    length = get_video_length(vid)
    # 100LS 영상 패턴: 앞뒤 약 16초 + 100회 동일 주기 반복
    est_period = round(max(3.0, (length - 16) / 100.0), 2) if length > 200 else 6.0

    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        tr = YouTubeTranscriptApi().fetch(vid, languages=["en", "en-US", "en-GB"])
    except Exception:
        return {"s": 2.8, "e": round(2.8 + est_period - 0.2, 2), "en": "(자막 미제공 — 대사 입력 필요)"}

    # 3~4번째 반복 구간(약 20초~45초)에서 가장 완성도 높은 1회 대사를 추출
    target_start = 2.8 + est_period * 2
    cycle_segs = [seg for seg in tr if target_start - 1.5 <= seg.start < target_start + est_period - 0.5]
    if not cycle_segs:
        cycle_segs = [seg for seg in tr if 2.0 <= seg.start < 2.0 + est_period]

    if not cycle_segs:
        return {"s": 2.8, "e": round(2.8 + est_period - 0.2, 2), "en": ""}

    s = round(max(0.0, cycle_segs[0].start - 0.25), 2)
    raw_end = cycle_segs[-1].start + min(cycle_segs[-1].duration, est_period)
    e = round(min(s + est_period - 0.15, raw_end), 2)
    if e - s < 1.5:
        e = round(s + est_period - 0.2, 2)

    text = " ".join(re.sub(r"\[[^\]]*\]", "", seg.text).strip() for seg in cycle_segs)
    text = re.sub(r"\s+", " ", text).strip()
    return {"s": s, "e": e, "en": text}


def split_into_blocks(en: str, s: float, e: float) -> List[Dict[str, Any]]:
    words = en.split()
    if len(words) <= 5 or (e - s) < 1.8:
        return [{"s": round(s, 2), "e": round(e, 2), "en": en, "pr": "", "ko": ""}]

    chunks: List[List[str]] = [[]]
    for w in words:
        clean = re.sub(r"[^a-zA-Z']", "", w).lower()
        if len(chunks[-1]) >= 4 and clean in SPLIT_WORDS and len(words) - sum(len(c) for c in chunks) >= 3:
            chunks.append([])
        chunks[-1].append(w)
        if re.search(r"[,;:.!?]$", w) and len(chunks[-1]) >= 3:
            chunks.append([])

    chunks = [c for c in chunks if c]
    if len(chunks) > 1 and len(chunks[-1]) <= 2:
        chunks[-2].extend(chunks[-1])
        chunks.pop()

    total_chars = sum(len(" ".join(c)) for c in chunks) or 1
    dur = max(0.5, e - s)
    blocks = []
    cur = s
    for idx, c in enumerate(chunks):
        text = " ".join(c)
        share = dur * (len(text) / total_chars)
        nxt = e if idx == len(chunks) - 1 else min(e, cur + share)
        blocks.append({"s": round(cur, 2), "e": round(nxt, 2), "en": text, "pr": "", "ko": ""})
        cur = nxt
    return blocks


def register_scene(scene_id: str, group_id: str, movie: str, title: str, desc: str, line_count: int, ep_range: str):
    catalog = json.loads(LESSONS_PATH.read_text(encoding="utf-8")) if LESSONS_PATH.exists() else {"groups": [], "lessons": []}
    if not any(g["id"] == group_id for g in catalog["groups"]):
        catalog["groups"].append({"id": group_id, "icon": "映", "name": movie, "desc": desc or movie})

    entry = {
        "id": scene_id,
        "group": group_id,
        "movie": movie,
        "title": title,
        "desc": desc or f"{movie} {ep_range}",
        "durationText": f"{line_count}문장 · {ep_range}"
    }
    catalog["lessons"] = [x for x in catalog["lessons"] if x["id"] != scene_id] + [entry]
    LESSONS_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if SW_PATH.exists():
        sw = SW_PATH.read_text(encoding="utf-8")
        ref = f"data/{scene_id}.json"
        if ref not in sw:
            sw = sw.replace("];", f",\n  '{ref}'\n];", 1)
        sw = re.sub(r"lb-shell-v(\d+)", lambda m: f"lb-shell-v{int(m.group(1)) + 1}", sw, count=1)
        SW_PATH.write_text(sw, encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description="100LS 재생목록에서 지정 구간을 한 장면 리스닝 블록 JSON으로 변환합니다.")
    p.add_argument("--playlist", default="PL9eK2ngLbwNu7ArOjkCbkZsk_flZBYNuv")
    p.add_argument("--start-video", default="RTjAUhnJLJU", help="재생목록 탐색 기준 영상 ID (200편 이후는 해당 구간의 videoId 지정)")
    p.add_argument("--from-ep", type=int, required=True, help="시작 편 번호 (1부터 시작)")
    p.add_argument("--to-ep", type=int, required=True, help="끝 편 번호 (포함)")
    p.add_argument("--id", required=True, help="저장할 장면 ID (예: intern_02)")
    p.add_argument("--group", default="intern_100ls")
    p.add_argument("--movie", default="인턴 (The Intern)")
    p.add_argument("--title", required=True)
    p.add_argument("--desc", default="")
    args = p.parse_args()

    print(f"[1/3] 재생목록 불러오는 중: {args.playlist}")
    items = fetch_playlist_panel(args.playlist, args.start_video)

    # 제목에서 '# 숫자' 파싱해 번호 매핑
    numbered = []
    for idx, (vid, title) in enumerate(items, 1):
        m = re.search(r"#\s*0*(\d+)", title)
        ep_num = int(m.group(1)) if m else idx
        if args.from_ep <= ep_num <= args.to_ep:
            numbered.append((ep_num, vid, title))
    numbered.sort(key=lambda x: x[0])

    if not numbered:
        sys.exit("지정한 편 번호 범위를 찾지 못했습니다. 200편 이후라면 해당 근처의 --start-video ID를 함께 넘겨 주세요.")

    print(f"[2/3] {len(numbered)}개 에피소드 대사 및 블록 추출 중...")
    lines = []
    for ep_num, vid, title in numbered:
        cyc = extract_clean_single_cycle(vid)
        print(f"  #{ep_num:02d} ({vid}) {cyc['s']}~{cyc['e']}s: {cyc['en'][:60]}")
        lines.append({
            "ep": f"#{ep_num:02d}",
            "vid": vid,
            "s": cyc["s"],
            "e": cyc["e"],
            "sp": "",
            "en": cyc["en"],
            "pr": "",
            "ko": "",
            "tip": "",
            "blocks": split_into_blocks(cyc["en"], cyc["s"], cyc["e"])
        })

    scene = {
        "id": args.id,
        "title": args.title,
        "movie": args.movie,
        "multiVideo": True,
        "playlistId": args.playlist,
        "lines": lines
    }
    out = DATA_DIR / f"{args.id}.json"
    out.write_text(json.dumps(scene, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ep_range = f"#{args.from_ep:02d}~#{args.to_ep:02d}"
    register_scene(args.id, args.group, args.movie, args.title, args.desc, len(lines), ep_range)
    print(f"[3/3] 완료: {out}")


if __name__ == "__main__":
    main()
