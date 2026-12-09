#!/bin/sh
# Start the mock platform: the stand-in in place of the AI model. Opens on http://localhost:8791
cd "$(dirname "$0")/.." || exit 1
[ -f app/web/dist/index.html ] || (cd app/web && npm install && npm run build)
python -m pip install --quiet -r app/server/requirements.txt
[ -f mock/data/app.db ] || (python mock/build/make_samples.py && python mock/build/seed.py)
CT_PROVIDER=mock CT_DATA="$PWD/mock/data" CT_PORT=8791 CT_SECRET=mock CT_STANDIN_DELAY=0.12 \
  CT_STANDIN_READINGS="$PWD/mock/samples/readings.json" CT_TESSDATA="$PWD/mock/tessdata" python -m app.server
