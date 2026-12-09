@echo off
rem Start the mock platform on this computer: the same server and web app as the real platform, with a stand-in
rem in place of the AI model. No key is needed and nothing is spent. Opens http://localhost:8791
cd /d "%~dp0.."
if not exist app\web\dist\index.html (
  echo Building the web app, first time only...
  pushd app\web && call npm install && call npm run build && popd
)
python -m pip install --quiet -r app\server\requirements.txt
if not exist mock\data\app.db (
  echo Writing the sample documents and running them, first time only...
  python mock\build\make_samples.py && python mock\build\seed.py
)
set CT_PROVIDER=mock
set CT_DATA=%cd%\mock\data
set CT_PORT=8791
set CT_SECRET=mock
set CT_STANDIN_DELAY=0.12
set CT_STANDIN_READINGS=%cd%\mock\samples\readings.json
set CT_TESSDATA=%cd%\mock\tessdata
start "" http://localhost:8791
python -m app.server
