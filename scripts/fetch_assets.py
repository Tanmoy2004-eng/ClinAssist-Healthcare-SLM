"""RUN ONCE ON AN INTERNET-CONNECTED MACHINE, before moving to the air-gapped computer.
Downloads Noto fonts (and optionally prints model download commands). The app itself never downloads anything."""
import pathlib, urllib.request
FONTS = {
    "NotoSansBengali-Regular.ttf": "https://github.com/notofonts/notofonts.github.io/raw/main/fonts/NotoSansBengali/hinted/ttf/NotoSansBengali-Regular.ttf",
    "NotoSansDevanagari-Regular.ttf": "https://github.com/notofonts/notofonts.github.io/raw/main/fonts/NotoSansDevanagari/hinted/ttf/NotoSansDevanagari-Regular.ttf",
}
dest = pathlib.Path(__file__).resolve().parent.parent / "static" / "fonts"
dest.mkdir(parents=True, exist_ok=True)
for name, url in FONTS.items():
    print("downloading", name); urllib.request.urlretrieve(url, dest / name)
print("\nOptional local LLM polish (online machine, once):\n  ollama pull qwen2.5:7b-instruct-q4_K_M\n  (copy ~/.ollama to the offline machine)")
print("Optional offline NER:\n  pip download spacy en_core_web_sm  (install wheels offline)")
