"""Music made here with numpy (no samples, no licences), mixed under the voice. Writes build/audio.wav and the subtitles."""
import json, re
import numpy as np, soundfile as sf
SR = 48000; T = json.load(open("build/timeline.json")); total = T["total"]; N = int(total * SR); rng = np.random.default_rng(7)
music = np.zeros((N, 2)); fx = np.zeros((N, 2)); voice = np.zeros(N)
hz = lambda m: 440 * 2 ** ((m - 69) / 12)
def env(n, a, r): e = np.ones(n); a, r = int(a * SR), int(r * SR); e[:a] = np.sin(np.linspace(0, np.pi / 2, a)) ** 2; e[-r:] *= np.cos(np.linspace(0, np.pi / 2, r)) ** 2; return e
def add(buf, s, at, pan=0.0, g=1.0):
    i = int(at * SR)
    if i >= len(buf): return
    s = s[: len(buf) - i]; buf[i:i + len(s), 0] += s * g * np.sqrt((1 - pan) / 2); buf[i:i + len(s), 1] += s * g * np.sqrt((1 + pan) / 2)
def lowpass(x, fc):
    f = np.fft.rfft(x, axis=0); w = np.fft.rfftfreq(len(x), 1 / SR); h = 1 / np.sqrt(1 + (w / fc) ** 6); return np.fft.irfft(f * (h[:, None] if x.ndim > 1 else h), len(x), axis=0)
BEAT = 60 / 92; BAR = 4 * BEAT
CH = [(45, [57, 60, 64, 71]), (41, [57, 60, 65, 72]), (48, [55, 60, 64, 71]), (43, [55, 59, 62, 69])]   # Am9 F C G
first_product = next(s["start"] for s in T["scenes"] if s.get("shots")); end = T["scenes"][-1]["start"]
bars = int(total / BAR) + 1
for b in range(bars):
    t0 = b * BAR; bass, notes = CH[(b // 2) % 4]
    if b % 2 == 0:                                   # pad, two bars, overlapping the next one
        n = int((2 * BAR + 1.6) * SR); t = np.arange(n) / SR; e = env(n, 1.2, 1.6)
        for k, m in enumerate(notes):
            for d, p in ((-.06, -.6), (.06, .6)):
                w = sum(np.sin(2 * np.pi * hz(m + d) * h * t + k) / h ** 1.7 for h in (1, 2, 3, 4)); add(music, w * e, t0, p, .030)
        add(music, np.sin(2 * np.pi * hz(bass) * t) * e, t0, 0, .075)
    if first_product - 1 < t0 < end:                # a quiet pluck pattern and a soft pulse while the product is on screen
        for i, j in enumerate([0, 2, 1, 3, 2, 1, 3, 2]):
            n = int(.9 * SR); t = np.arange(n) / SR; f = hz(notes[j] + 12)
            s = (np.sin(2 * np.pi * f * t) + .35 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 6) * np.minimum(1, t / .004); add(music, s, t0 + i * BEAT / 2, .5 * (-1) ** i, .030); add(music, s, t0 + i * BEAT / 2 + BEAT * .75, -.5 * (-1) ** i, .012)
        for i in range(4):
            n = int(.35 * SR); t = np.arange(n) / SR; add(music, np.sin(2 * np.pi * (46 * t + 5 * (1 - np.exp(-t * 30)))) * np.exp(-t * 13), t0 + i * BEAT, 0, .11)
            h = rng.standard_normal(int(.05 * SR)); h -= np.convolve(h, np.ones(6) / 6, "same"); add(music, h * np.exp(-np.arange(len(h)) / SR * 90), t0 + (i + .5) * BEAT, .25, .012)
music = lowpass(music, 5200)
for s in T["scenes"]:
    for mv in (s.get("move") or []):
        if len(mv) > 3:                              # mouse clicks, where the cursor clicks
            n = int(.03 * SR); c = rng.standard_normal(n) * np.exp(-np.arange(n) / SR * 260); add(fx, c, s["start"] + mv[0], 0, .06)
            add(fx, np.sin(2 * np.pi * 1900 * np.arange(n) / SR) * np.exp(-np.arange(n) / SR * 200), s["start"] + mv[0], 0, .03)
    if s["id"] in ("meet", "connect", "close"):     # an airy swell into the big moments
        n = int(1.5 * SR); w = lowpass(rng.standard_normal(n), 1500) * np.linspace(0, 1, n) ** 3 * env(n, .1, .12); add(fx, w, max(0, s["start"] - 1.35), 0, .10)
    a, sr = sf.read(f"audio/{s['id']}.wav"); m = int(len(a) * SR / sr)
    f = np.fft.rfft(a); pad = np.zeros(m // 2 + 1, complex); k = min(len(f), len(pad)); pad[:k] = f[:k]; a = np.fft.irfft(pad, m) * m / len(a)   # band-limited resample
    i = int(s["voiceAt"] * SR); a = a[: N - i]; voice[i:i + len(a)] += a
voice = voice - lowpass(voice, 70); voice *= .5 / np.sqrt(np.mean(voice[np.abs(voice) > .02] ** 2)) * .34
voice = np.tanh(voice * 1.25) / 1.25
lvl = np.convolve(np.abs(voice[::480]), np.ones(45) / 45, "same"); duck = 1 - .52 * np.clip(lvl / .035, 0, 1); duck = np.convolve(np.pad(duck, 20, "edge"), np.ones(41) / 41, "valid")
duck = np.interp(np.arange(N), np.arange(len(duck)) * 480, duck)
fade = np.ones(N); fade[: SR] = np.linspace(0, 1, SR); k = int(2.6 * SR); fade[-k:] = np.cos(np.linspace(0, np.pi / 2, k)) ** 2
mix = (music * .8 * duck[:, None] + fx) * fade[:, None] + voice[:, None]
mix *= .89 / np.abs(mix).max(); sf.write("build/audio.wav", mix, SR, subtype="PCM_16")
print("peak voice", np.abs(voice).max().round(3), "music rms", np.sqrt((music ** 2).mean()).round(4), "voice rms", np.sqrt((voice ** 2).mean()).round(4))
# subtitles: the spoken words, split into sentences over each scene's voice time
ts = lambda x: f"{int(x // 3600):02}:{int(x % 3600 // 60):02}:{int(x % 60):02},{int(x % 1 * 1000):03}"
text, dur, out, n = dict(json.load(open("script.json", encoding="utf-8"))), json.load(open("audio/durations.json")), [], 1
for s in T["scenes"]:
    parts = re.split(r"(?<=[.?:]) (?=[A-Z])", text[s["id"]]); chars = sum(map(len, parts)); t = s["voiceAt"]
    for p in parts:
        d = dur[s["id"]] * len(p) / chars; out.append(f"{n}\n{ts(t)} --> {ts(t + d)}\n{p}\n"); t += d; n += 1
open("build/subtitles.srt", "w", encoding="utf-8").write("\n".join(out))
v = np.abs(voice) > .03; on = np.convolve(v[::480], np.ones(20), "same") > 3; on = np.repeat(on, 480)[:N]; on = np.pad(on, (0, N - len(on)))
m = (music * .8 * duck[:, None]).mean(1); db = lambda x: 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9)
print("while speaking: voice %.1f dB, music %.1f dB; between lines: music %.1f dB" % (db(voice[on]), db(m[on]), db(m[~on])))
