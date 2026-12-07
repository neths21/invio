import os
import sys

# Windows consoles default to cp1252 and choke on the emoji below; force UTF-8 output.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Load environment variables
try:
    from dotenv import load_dotenv
    load_dotenv()
    print("✅ Environment variables loaded")
except ImportError:
    print("⚠️ python-dotenv not found — skipping .env loading")

# Create and expose the Flask app. Vercel finds the app by looking for a plain top-level
# `app = ...` assignment, so this must NOT be nested inside try/if/function blocks.
# If startup fails, the exception (with its traceback) propagates and shows in the logs.
from app import create_app

app = create_app()


if __name__ == "__main__":
    # Local development server (Vercel imports `app` instead and never runs this block).
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", 5000)), threaded=True)
