"""
YouTube video link -> full English captions (CC) text. (yt-dlp version)

Install:
    pip install -U yt-dlp

Optional (only needed if a video has no English captions at all,
so the script can translate another language into English):
    pip install deep-translator
"""

import html
import json
import os
import re
import time
import webbrowser

import yt_dlp


def pick_json3(formats):
    """Pick the json3 caption URL from a list of caption formats."""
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


def english_keys(captions):
    """All English language keys (en, en-US, en-GB, en-orig ...), plain 'en' first."""
    keys = [k for k in captions if k == "en" or k.startswith("en-")]
    keys.sort(key=lambda k: (k != "en", k))
    return keys


def build_candidates(info):
    """Order: English (uploaded) -> English (auto) -> other language (to be translated).
    Each item: (description, url, is_english)"""
    subs = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    cands = []

    for lang in english_keys(subs):
        url = pick_json3(subs[lang])
        if url:
            cands.append((f"English captions ({lang}, uploaded by owner)", url, True))

    for lang in english_keys(auto):
        url = pick_json3(auto[lang])
        if url:
            cands.append((f"English auto-captions ({lang})", url, True))

    # Fallback: any other language, will be translated to English
    for lang, formats in subs.items():
        if lang not in english_keys(subs) and pick_json3(formats):
            cands.append((f"Original captions ({lang}) -> translate", pick_json3(formats), False))
            break

    orig_lang = info.get("language")
    ordered = [k for k in auto if k.endswith("-orig") and not k.startswith("en")]
    if orig_lang and orig_lang in auto and not orig_lang.startswith("en"):
        ordered.append(orig_lang)
    for lang in ordered[:2]:
        url = pick_json3(auto[lang])
        if url:
            cands.append((f"Original auto-captions ({lang}) -> translate", url, False))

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
            print(f"   Translation problem ({e.__class__.__name__}), retrying in {wait}s...")
            time.sleep(wait)


def translate_to_english(text: str) -> str:
    try:
        from deep_translator import GoogleTranslator
    except ImportError:
        raise RuntimeError(
            "No English captions found. To translate, run: pip install deep-translator"
        )
    translator = GoogleTranslator(source="auto", target="en")
    chunks = split_by_words(text)
    results = []
    for i, chunk in enumerate(chunks, 1):
        print(f"   Translating: {i}/{len(chunks)}")
        results.append(translate_with_retry(translator, chunk))
        time.sleep(1.5)
    return " ".join(results)


def get_english_captions(url: str) -> str:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,  # only this video even if the link has list=...
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        print(f"[Video] {info.get('title')}")

        candidates = build_candidates(info)
        if not candidates:
            raise RuntimeError("This video has no captions at all.")

        for label, cap_url, is_english in candidates:
            try:
                print(f"[Info] Trying: {label}")
                raw = ydl.urlopen(cap_url).read().decode("utf-8")
                text = parse_json3(raw)
                if not text:
                    continue
                return text if is_english else translate_to_english(text)
            except Exception as e:
                print(f"   Didn't work ({e.__class__.__name__}: {e}), trying next...")

    raise RuntimeError("Could not fetch any captions.")


def save_as_html(text: str, filename: str = "english_captions.html"):
    """Save the text into a readable HTML file and open it in the browser."""
    words = text.split()
    paragraphs = [" ".join(words[i:i + 60]) for i in range(0, len(words), 60)]
    body = "\n".join(f"<p>{html.escape(p)}</p>" for p in paragraphs)

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>English Captions</title>
<style>
  body {{
    font-family: Georgia, 'Times New Roman', serif;
    font-size: 19px;
    line-height: 1.8;
    max-width: 800px;
    margin: 40px auto;
    padding: 0 20px;
  }}
</style>
</head>
<body>
{body}
</body>
</html>"""

    with open(filename, "w", encoding="utf-8") as f:
        f.write(page)
    webbrowser.open("file://" + os.path.abspath(filename))
    print(f"[Saved and opened: {filename}]")


def main():
    url = input("Paste the YouTube video link: ").strip()
    try:
        print("Fetching captions, please wait...")
        result = get_english_captions(url)
    except Exception as e:
        print(f"Something went wrong: {e}")
        return

    print("\n===== English text =====\n")
    print(result)

    save_as_html(result)


if __name__ == "__main__":
    main()