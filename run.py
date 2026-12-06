import os
import sys
import traceback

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

# Create and expose the Flask app
try:
    print("📦 Importing Flask app...")
    from app import create_app

    print("🚀 Creating app instance...")
    app = create_app()  # ✅ Vercel looks for this

except ImportError as e:
    print(f"❌ ImportError: {e}")
    print("➡️ Run: pip install -r requirements.txt")
    sys.exit(1)

except Exception as e:
    print(f"❌ Unexpected error: {e}")
    traceback.print_exc()
    sys.exit(1)


if __name__ == "__main__":
    # Local development server (Vercel imports `app` instead and never runs this block).
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", 5000)), threaded=True)
