# Product demo video

Records the real app going from a new pull request to a Jira ticket, then builds a narrated 1080p film from it. Everything runs on this computer.

**Real:** the app, risk rules, Manager, test runs, evidence, coverage gaps and all three gates.
**Sample:** the company (Fernway), GitHub's answers, the AI text and the Jira server. The film says so on its last screen.

Once: build the frontend, `npm ci` in `tests/e2e`, then `pip install imageio-ffmpeg numpy soundfile kokoro-onnx` in a separate environment. Put `kokoro-v1.0.onnx` and `voices-v1.0.bin` (kokoro-onnx releases, Apache 2.0) in `demo/tools/`.

Run from `demo/`, in Git Bash:

| Step | Command | Makes |
|---|---|---|
| 1 | `bash up.sh` (leave running) | the demo app on port 8050 |
| 2 | `node capture.cjs` | screens, about 6 minutes. Restart step 1 before each take |
| 3 | `python voice.py` | narration from `script.json` |
| 4 | `bash mk.sh` then `python mix.py` | scene times, music, subtitles |
| 5 | `node render.cjs 40 90` | check stills at those seconds |
| 6 | `node render.cjs` then `bash encode.sh` | `Verixa-Product-Demo.mp4` |

Scenes, captions and zooms are in `scenes.js`.

The film's captions (51 tests, 7 failures) match the store as filmed. Fernway has had more tests since 2026-12-21, so update `scenes.js` and `script.json` before filming again.
