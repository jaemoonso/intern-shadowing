#!/usr/bin/env python3
"""모든 카탈로그 씬 JSON과 오디오 MP3 파일 무결성 검증."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
cat = json.loads((ROOT / "data/lessons.json").read_text(encoding="utf-8"))

errs = []
tr_count = 0
legacy_count = 0
mp3_count = 0
line_count = 0

for l in cat["lessons"]:
    p = ROOT / f"data/{l['id']}.json"
    if not p.exists():
        errs.append(f"missing json: {p}")
        continue
    sc = json.loads(p.read_text(encoding="utf-8"))
    if sc.get("langs"):
        tr_count += 1
        for k in ("en", "ja", "zh"):
            tk = sc["langs"].get(k)
            if not tk:
                errs.append(f"{l['id']} missing lang {k}")
                continue
            mp3 = ROOT / tk["audio"]
            if not mp3.exists() or mp3.stat().st_size < 5000:
                errs.append(f"bad mp3: {tk['audio']}")
            else:
                mp3_count += 1
            for ln in tk.get("lines", []):
                line_count += 1
                for f in ("text", "ipa", "pr", "ko", "tip"):
                    if not ln.get(f):
                        errs.append(f"{l['id']} {k} {ln.get('ep')} missing {f}")
                if not ln.get("blocks"):
                    errs.append(f"{l['id']} {k} {ln.get('ep')} missing blocks")
                if ln.get("ae", 0) <= ln.get("as", 0):
                    errs.append(f"{l['id']} {k} {ln.get('ep')} bad time range")
    else:
        legacy_count += 1
        mp3 = ROOT / sc["audio"]
        if not mp3.exists() or mp3.stat().st_size < 5000:
            errs.append(f"bad mp3: {sc['audio']}")
        else:
            mp3_count += 1
        line_count += len(sc.get("lines", []))

print(
    f"VALIDATED: series={len(cat['movies'])}, parts={len(cat['groups'])}, "
    f"trilingual_scenes={tr_count}, legacy_scenes={legacy_count}, "
    f"mp3s={mp3_count}, total_spoken_lines={line_count}, errors={len(errs)}"
)
if errs:
    for e in errs[:30]:
        print("  ERR:", e)
    raise SystemExit(1)
