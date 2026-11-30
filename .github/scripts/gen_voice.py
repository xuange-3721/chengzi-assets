#!/usr/bin/env python3
"""Asset repo voice generator: reads assets/manifest.json, incrementally generates
edge-tts mp3 for every english word / english-level word / hanzi into assets/voice/
plus index.json with sha fingerprints.

Env:
    VOICE  en-US-JennyNeural (default) or en-US-GuyNeural
    RATE   edge-tts rate, default -5%
    FORCE  1/true/yes to regenerate all files
"""
import asyncio
import hashlib
import json
import os
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
MANIFEST = ROOT / "assets" / "manifest.json"
VOICE = ROOT / "assets" / "voice"
EN_VOICE = os.environ.get("VOICE", "en-US-JennyNeural")
RATE = os.environ.get("RATE", "-5%")
FORCE = os.environ.get("FORCE", "").lower() in ("1", "true", "yes")


def file_for(word, lang):
    if lang == "zh-CN":
        return "zh_" + "_".join(f"{ord(c):04x}" for c in word) + ".mp3"
    slug = re.sub(r"[^a-z0-9]+", "_", word.lower()).strip("_") or "word"
    return "en_" + slug + ".mp3"


async def main():
    import edge_tts

    VOICE.mkdir(parents=True, exist_ok=True)
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    mapping, jobs, seen = {}, [], set()

    def add(word, lang, voice):
        fn = file_for(word, lang)
        if fn in seen:
            return
        seen.add(fn)
        mapping[word] = {"file": fn, "lang": lang}
        p = VOICE / fn
        if FORCE or not (p.exists() and p.stat().st_size > 1000):
            jobs.append((word, voice, p))

    add("Try again", "en-US", EN_VOICE)
    mapping["__tryagain__"] = mapping.pop("Try again")
    for w in man.get("words", []):
        wd = str(w.get("word", "")).strip()
        if wd:
            add(wd, "en-US", EN_VOICE)  # 图片词库
    for w in man.get("enwords", []):
        wd = str(w.get("word", "")).strip()
        if wd:
            add(wd, "en-US", EN_VOICE)  # 英文关卡词库（v1.17+）
    for h in man.get("hanzi", []):
        hd = str(h.get("word", "")).strip()
        if hd:
            add(hd, "zh-CN", "zh-CN-XiaoxiaoNeural")

    keep = {v["file"] for v in mapping.values()}
    for f in VOICE.glob("*.mp3"):
        if f.name not in keep:
            f.unlink()
    print(
        f"MANIFEST words={len(man.get('words', []))} "
        f"enwords={len(man.get('enwords', []))} "
        f"hanzi={len(man.get('hanzi', []))} need={len(jobs)}",
        flush=True,
    )

    for i, (text, voice, path) in enumerate(jobs, 1):
        for attempt in range(4):
            try:
                await edge_tts.Communicate(text, voice, rate=RATE).save(str(path))
                if path.stat().st_size < 500:
                    raise RuntimeError("too small")
                print(f"[{i}/{len(jobs)}] {path.name} {path.stat().st_size}B", flush=True)
                break
            except Exception as e:
                if attempt == 3:
                    raise
                await asyncio.sleep(2)

    for meta in mapping.values():
        p = VOICE / meta["file"]
        meta["sha"] = hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else ""

    (VOICE / "index.json").write_text(
        json.dumps(mapping, ensure_ascii=False, sort_keys=True), encoding="utf-8"
    )
    print(f"DONE entries={len(mapping)} voice={EN_VOICE} rate={RATE}", flush=True)


asyncio.run(main())
