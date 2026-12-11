"""
ইউটিউব ভিডিওর লিঙ্ক দিলে CC (ক্যাপশন) এনে পুরো লেখাটা বাংলায় দেয়। (yt-dlp সংস্করণ)

ইনস্টল করতে:
    pip install -U yt-dlp deep-translator
"""

import json
import re
import time

import yt_dlp
from deep_translator import GoogleTranslator


def pick_json3(formats):
    """ক্যাপশনের ফরম্যাটগুলো থেকে json3 লিঙ্কটা বেছে নেয়।"""
    for f in formats or []:
        if f.get("ext") == "json3":
            return f["url"]
    return None


def parse_json3(raw: str) -> str:
    data = json.loads(raw)
    parts = []
    for event in data.get("events", []):
        for seg in event.get("segs", []) or []:
            piece = seg.get("utf8", "")
            if piece.strip():
                parts.append(piece.replace("\n", " ").strip())
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def build_candidates(info):
    """চেষ্টার ক্রম: বাংলা (নিজে দেওয়া) → বাংলা (ইউটিউবের অনুবাদ) → মূল ভাষা।
    প্রতিটি আইটেম: (বর্ণনা, লিঙ্ক, বাংলা কি না)"""
    subs = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    cands = []

    for lang in ("bn", "bn-orig"):
        if lang in subs and pick_json3(subs[lang]):
            cands.append(("বাংলা ক্যাপশন (ভিডিওর মালিকের দেওয়া)", pick_json3(subs[lang]), True))
        if lang in auto and pick_json3(auto[lang]):
            cands.append(("বাংলা অটো-ক্যাপশন", pick_json3(auto[lang]), True))

    # মূল ভাষার ক্যাপশন
    for lang, formats in subs.items():
        if lang != "bn" and pick_json3(formats):
            cands.append((f"মূল ক্যাপশন ({lang})", pick_json3(formats), False))
            break

    orig_lang = info.get("language")
    ordered = [k for k in auto if k.endswith("-orig")]
    if orig_lang and orig_lang in auto:
        ordered.append(orig_lang)
    ordered += [k for k in auto if k not in ordered and k != "bn"]
    for lang in ordered[:3]:
        url = pick_json3(auto[lang])
        if url:
            cands.append((f"মূল অটো-ক্যাপশন ({lang})", url, False))

    return cands


def split_by_words(text: str, max_chars: int = 3000):
    chunks, current, length = [], [], 0
    for word in text.split():
        if length + len(word) + 1 > max_chars and current:
            chunks.append(" ".join(current))
            current, length = [], 0
        current.append(word)
        length += len(word) + 1
    if current:
        chunks.append(" ".join(current))
    return chunks


def translate_with_retry(translator, chunk: str, tries: int = 4) -> str:
    for attempt in range(1, tries + 1):
        try:
            return translator.translate(chunk)
        except Exception as e:
            if attempt == tries:
                raise
            wait = 5 * attempt
            print(f"   অনুবাদে সমস্যা ({e.__class__.__name__}), {wait} সেকেন্ড পরে আবার চেষ্টা...")
            time.sleep(wait)


def translate_to_bangla(text: str) -> str:
    translator = GoogleTranslator(source="auto", target="bn")
    chunks = split_by_words(text)
    results = []
    for i, chunk in enumerate(chunks, 1):
        print(f"   অনুবাদ হচ্ছে: {i}/{len(chunks)}")
        results.append(translate_with_retry(translator, chunk))
        time.sleep(1.5)
    return " ".join(results)


def get_bangla_captions(url: str) -> str:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,  # লিঙ্কে list=... থাকলেও শুধু ওই ভিডিও
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        print(f"[ভিডিও] {info.get('title')}")

        candidates = build_candidates(info)
        if not candidates:
            raise RuntimeError("এই ভিডিওতে কোনো ক্যাপশন পাওয়া যায়নি।")

        for label, cap_url, is_bangla in candidates:
            try:
                print(f"[তথ্য] চেষ্টা হচ্ছে: {label}")
                raw = ydl.urlopen(cap_url).read().decode("utf-8")
                text = parse_json3(raw)
                if not text:
                    continue
                return text if is_bangla else translate_to_bangla(text)
            except Exception as e:
                print(f"   এটা কাজ করেনি ({e.__class__.__name__}), পরেরটা চেষ্টা হচ্ছে...")

    raise RuntimeError("কোনো ক্যাপশনই আনা সম্ভব হয়নি।")


def main():
    url = input("ইউটিউব ভিডিওর লিঙ্ক দিন: ").strip()
    try:
        print("ক্যাপশন আনা হচ্ছে, একটু অপেক্ষা করুন...")
        result = get_bangla_captions(url)
    except Exception as e:
        print(f"কিছু একটা সমস্যা হয়েছে: {e}")
        return

    print("\n===== বাংলা লেখা =====\n")
    print(result)

    with open("bangla_captions.txt", "w", encoding="utf-8") as f:
        f.write(result)
    print("\n[ফাইলও সেভ হয়েছে: bangla_captions.txt]")


if __name__ == "__main__":
    main()