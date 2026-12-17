#!/usr/bin/env python3
"""CI-only: static ad-ID presence record, then Google test units in the
throwaway checkout only (production units no-fill on emulator, golf
run 50065458702). Nothing is committed back."""
import json, os, re, glob
HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json")))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
TEST = {"banner": "ca-app-pub-3940256099942544/6300978111",
        "interstitial": "ca-app-pub-3940256099942544/1033173712",
        "rewarded": "ca-app-pub-3940256099942544/5224354917"}
TEST_APP = "ca-app-pub-3940256099942544~3347511713"
counts = {}
for f in glob.glob(os.path.join(ROOT, "www", "**", "*.html"), recursive=True) + glob.glob(os.path.join(ROOT, "www", "*.js")):
    if "/vendor/" in f: continue
    src = open(f, encoding="utf-8", errors="ignore").read(); orig = src
    def sub(m):
        ctx = src[max(0, m.start()-350):m.start()].lower()
        # nearest keyword wins
        kind = "banner"; best = -1
        for k, words in (("rewarded", ("reward",)), ("interstitial", ("interstitial",)), ("banner", ("banner",))):
            for w in words:
                i = ctx.rfind(w)
                if i > best: best = i; kind = k
        state = "TEST-ID-IN-SOURCE" if "3940256099942544" in m.group(0) else "production"
        counts.setdefault(kind, []).append(state)
        return TEST[kind]
    src = re.sub(r"ca-app-pub-\d+/\d+", sub, src)
    if src != orig: open(f, "w", encoding="utf-8").write(src)
print("static ad check (units found in source):", {k: v for k, v in counts.items()} or "NONE")
if not counts.get("banner"): print("static ad check: WARNING no banner unit found")
manifest = os.path.join(ROOT, "android/app/src/main/AndroidManifest.xml")
m = open(manifest, encoding="utf-8").read()
had = bool(re.search(r"ca-app-pub-\d+~\d+", m))
print("static ad check: GAD app id present =", had, "(test id in source)" if "3940256099942544" in m else "")
m, n = re.subn(r"ca-app-pub-\d+~\d+", TEST_APP, m, count=1)
open(manifest, "w", encoding="utf-8").write(m)
print(f"CI patch: test units + test app id ({n}), throwaway only")
