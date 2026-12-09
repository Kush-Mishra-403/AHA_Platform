"""Start the live version:  python -m app.server   (from the repository root)"""
from waitress import serve

from . import config
from .app import create_app

app = create_app()
print(f"Common Thread, live version: http://localhost:{config.PORT}")
print(f"  data folder: {config.DATA}")
print(f"  model key:   {f'set, from {config.KEY_SOURCE}' if config.has_key() else 'MISSING - put ANTHROPIC_API_KEY in real/.env to run documents'}")
serve(app, host="0.0.0.0", port=config.PORT, threads=8)
