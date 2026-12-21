#!/bin/bash
# The film's data: scene times from the voice lengths, the live frame times, and the brand files.
cd "$(dirname "$0")"; mkdir -p build; cp -r ../frontend/public/assets/fonts build/; cp ../frontend/public/assets/verixa-logo.png build/
sed -E "s#url\(['\"]?[^)'\"]*/([^/)'\"]+)['\"]?\)#url('\1')#g" -i build/fonts/fonts.css
node -e "const {build}=require('./scenes.js');const t=build(require('./audio/durations.json'));const m=require('./capture/meta.json');require('fs').writeFileSync('build/timeline.json',JSON.stringify(t));require('fs').writeFileSync('build/data.js','window.DATA='+JSON.stringify({t,live:m.seqs['pr-live']}))"
