#!/bin/bash
# build/frames + build/audio.wav -> Verixa-Product-Demo.mp4
cd "$(dirname "$0")"; FF="${FFMPEG:-$(python -c 'import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())')}"
"$FF" -y -v error -framerate 30 -i build/frames/%05d.jpg -i build/audio.wav -vf "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p" -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
 -af loudnorm=I=-16:TP=-1.5:LRA=11 -ar 48000 -c:v libx264 -preset slow -crf 17 -profile:v high -c:a aac -b:a 224k -movflags +faststart -shortest Verixa-Product-Demo.mp4
cp build/subtitles.srt Verixa-Product-Demo.srt
