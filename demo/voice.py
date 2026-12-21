"""Voice-over, made offline with Kokoro (Apache 2.0). Writes audio/<id>.wav and audio/durations.json."""
import json
import os
import re
import sys

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro
k = Kokoro("tools/kokoro-v1.0.onnx", "tools/voices-v1.0.bin")
voice = sys.argv[1] if len(sys.argv) > 1 else "af_heart"
only = sys.argv[2:]
os.makedirs("audio", exist_ok=True)
out = json.load(open("audio/durations.json")) if only else {}
print(ascii(k.tokenizer.phonemize("Vereexa. Verixa.", "en-us")))
for key, text in json.load(open("script.json", encoding="utf-8")):
    if only and key not in only: continue
    say = re.sub(r"\bVerixa\b", "Vereexa", text)
    a, sr = k.create(say, voice=voice, speed=0.98, lang="en-us")
    i = np.where(np.abs(a) > 0.01)[0]; a = a[max(0, i[0] - 800): i[-1] + 2400]
    sf.write(f"audio/{key}.wav", a, sr); out[key] = round(len(a) / sr, 2)
json.dump(out, open("audio/durations.json", "w"), indent=1); print(out, round(sum(out.values()), 1))
