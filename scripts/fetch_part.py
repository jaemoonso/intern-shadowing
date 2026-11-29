#!/usr/bin/env python3
"""
1) 인턴 100LS 재생목록 전체(1~1001편)의 videoId, 제목, length(초)를 수집해
   scripts/playlist_index.json에 저장합니다.
2) 지정한 편 구간(--from-ep ~ --to-ep)의 영어 자막을 체크포인트 캐시(scripts/cache_transcripts.json)에 안전하게 저장합니다.
"""
import argparse
import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX_PATH = ROOT / "scripts" / "playlist_index.json"
CACHE_PATH = ROOT / "scripts" / "cache_transcripts.json"
PLAYLIST_ID = "PL9eK2ngLbwNu7ArOjkCbkZsk_flZBYNuv"
START_VID = "RTjAUhnJLJU"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"
}


def dur_to_sec(text: str) -> int:
    parts = [int(x) for x in re.findall(r"\d+", text or "")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] if parts else 0


def fetch_panel(vid: str, playlist_id: str, index: int = 1):
    url = f"https://www.youtube.com/watch?v={vid}&list={playlist_id}&index={index}"
    req = urllib.request.Request(url, headers=HEADERS)
    html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="ignore")
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html)
    if not m:
        return [], None
    data = json.loads(m.group(1))
    found = []
    seen = set()
    next_cont = []

    def walk(obj):
        if isinstance(obj, dict):
            if "playlistPanelVideoRenderer" in obj:
                r = obj["playlistPanelVideoRenderer"]
                v = r.get("videoId")
                if v and v not in seen:
                    seen.add(v)
                    t = r.get("title", {})
                    title = t.get("simpleText") or "".join(x.get("text", "") for x in t.get("runs", []))
                    dur = r.get("lengthText", {}).get("simpleText", "")
                    found.append({"vid": v, "title": title, "dur": dur, "length": dur_to_sec(dur)})
            if "continuationCommand" in obj:
                tok = obj["continuationCommand"].get("token")
                if tok:
                    next_cont.append(tok)
            for val in obj.values():
                walk(val)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)

    walk(data)
    # Also grab innertube key & clientVersion from html for continuation if needed
    km = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', html)
    vm = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html)
    meta = {
        "key": km.group(1) if km else None,
        "ver": vm.group(1) if vm else "2.20250101.00.00",
        "tokens": next_cont
    }
    return found, meta


def fetch_browse_all(api_key: str, client_ver: str):
    """Live INNERTUBE_API_KEY + CLIENT_VERSION으로 playlist browse 전체 수집"""
    ctx = {"client": {"clientName": "WEB", "clientVersion": client_ver, "hl": "ko", "gl": "KR"}}
    url = f"https://www.youtube.com/youtubei/v1/browse?key={api_key}&prettyPrint=false"

    def post(payload):
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={**HEADERS, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))

    all_items = []
    seen = set()
    data = post({"context": ctx, "browseId": "VL" + PLAYLIST_ID})
    for page in range(1, 25):
        vids = []
        tokens = []

        def walk(obj):
            if isinstance(obj, dict):
                if "playlistVideoRenderer" in obj:
                    r = obj["playlistVideoRenderer"]
                    v = r.get("videoId")
                    if v:
                        t = r.get("title", {})
                        title = t.get("simpleText") or "".join(x.get("text", "") for x in t.get("runs", []))
                        length = int(r.get("lengthSeconds") or 0)
                        vids.append({"vid": v, "title": title, "length": length})
                if "continuationCommand" in obj:
                    tok = obj["continuationCommand"].get("token")
                    if tok:
                        tokens.append(tok)
                for val in obj.values():
                    walk(val)
            elif isinstance(obj, list):
                for x in obj:
                    walk(x)

        walk(data)
        added = 0
        for it in vids:
            if it["vid"] not in seen:
                seen.add(it["vid"])
                all_items.append(it)
                added += 1
        print(f"[browse p{page}] fetched={len(vids)}, added={added}, total={len(all_items)}")
        if not tokens or added == 0:
            break
        time.sleep(0.35)
        data = post({"context": ctx, "continuation": tokens[-1]})
    return all_items


def fetch_full_index(force: bool = False):
    if INDEX_PATH.exists() and not force:
        existing = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        if len(existing) >= 200:
            print(f"[index] 캐시 사용: {len(existing)}개 영상")
            return existing

    # 1) 먼저 watch panel에서 첫 200개 + live API key/version 확보
    first_batch, meta = fetch_panel(START_VID, PLAYLIST_ID, 1)
    print(f"[panel 1] fetched={len(first_batch)}, api_key={'OK' if meta and meta['key'] else 'NO'}")

    all_items = []
    if meta and meta["key"]:
        try:
            all_items = fetch_browse_all(meta["key"], meta["ver"])
        except Exception as e:
            print(f"[browse err] {e}")

    # browse가 실패했거나 적으면 watch panel index 호핑 폴백
    if len(all_items) < len(first_batch):
        all_items = list(first_batch)
        seen = {x["vid"] for x in all_items}
        cur_vid = all_items[-1]["vid"] if all_items else START_VID
        cur_idx = len(all_items)
        for hop in range(2, 15):
            batch, _ = fetch_panel(cur_vid, PLAYLIST_ID, cur_idx)
            added = 0
            for it in batch:
                if it["vid"] not in seen:
                    seen.add(it["vid"])
                    all_items.append(it)
                    added += 1
            print(f"[panel hop {hop} idx={cur_idx}] fetched={len(batch)}, added={added}, total={len(all_items)}")
            if added == 0:
                break
            cur_vid = batch[-1]["vid"]
            cur_idx = len(all_items)
            time.sleep(0.5)

    for idx, it in enumerate(all_items, 1):
        m = re.search(r"#\s*0*(\d+)", it["title"])
        it["ep"] = int(m.group(1)) if m else idx
        it["idx"] = idx

    INDEX_PATH.write_text(json.dumps(all_items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[index] 전체 {len(all_items)}개 저장 완료 -> {INDEX_PATH}")
    return all_items


def extract_cycle_from_transcript(vid: str, length: int):
    est_period = round(max(3.0, (length - 16) / 100.0), 2) if length > 200 else 6.0
    from youtube_transcript_api import YouTubeTranscriptApi
    try:
        tr = YouTubeTranscriptApi().fetch(vid, languages=["en", "en-US", "en-GB"])
    except Exception as e:
        return {
            "has_caption": False,
            "err": type(e).__name__,
            "s": 2.8,
            "e": round(2.8 + est_period - 0.15, 2),
            "period": est_period,
            "raw_en": ""
        }

    samples = []
    best_segs = None
    best_len = -1
    for k in range(1, 5):
        st = 2.8 + est_period * k
        segs = [seg for seg in tr if st - 1.1 <= seg.start < st + est_period - 0.35]
        if segs:
            txt = " ".join(re.sub(r"\[[^\]]*\]", "", x.text).strip() for x in segs)
            txt = re.sub(r"\s+", " ", txt).strip()
            samples.append(txt)
            if len(txt) > best_len:
                best_len = len(txt)
                best_segs = segs

    if best_segs:
        s = round(max(0.0, best_segs[0].start - 0.2), 2)
        e = round(s + est_period - 0.15, 2)
    else:
        s = 2.8
        e = round(2.8 + est_period - 0.15, 2)

    return {
        "has_caption": True,
        "s": s,
        "e": e,
        "period": est_period,
        "raw_en": samples[0] if not best_segs else max(samples, key=len),
        "samples": samples[:3]
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--force-index", action="store_true")
    p.add_argument("--from-ep", type=int, default=1)
    p.add_argument("--to-ep", type=int, default=100)
    p.add_argument("--delay", type=float, default=0.35)
    args = p.parse_args()

    items = fetch_full_index(force=args.force_index)
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}

    targets = [it for it in items if args.from_ep <= it["ep"] <= args.to_ep]
    targets.sort(key=lambda x: x["ep"])
    print(f"[transcripts] 대상: #{args.from_ep:03d}~#{args.to_ep:03d} ({len(targets)}개)")

    done_now = 0
    no_cap = 0
    for i, it in enumerate(targets, 1):
        key = str(it["ep"])
        if key in cache and cache[key].get("vid") == it["vid"]:
            if not cache[key].get("has_caption"):
                no_cap += 1
            continue
        res = extract_cycle_from_transcript(it["vid"], it["length"])
        res["ep"] = it["ep"]
        res["vid"] = it["vid"]
        res["title"] = it["title"]
        res["length"] = it["length"]
        cache[key] = res
        done_now += 1
        if not res["has_caption"]:
            no_cap += 1
        if done_now % 10 == 0 or i == len(targets):
            CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"  진행 {i}/{len(targets)} (최근 #{it['ep']:03d}: {'OK' if res['has_caption'] else 'NO_CAP'} | {res['raw_en'][:50]})")
        time.sleep(args.delay)

    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[완료] 신규 수집={done_now}, 자막없음={no_cap}/{len(targets)}")


if __name__ == "__main__":
    main()
