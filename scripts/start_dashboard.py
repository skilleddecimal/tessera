#!/usr/bin/env python3
"""
Start the Shape Recognition Dashboard

Usage:
    python start_dashboard.py [--port 8000] [--host 0.0.0.0]
"""

import argparse
import os
import sys
import webbrowser
from pathlib import Path
from threading import Timer

def main():
    parser = argparse.ArgumentParser(description="Start Shape Recognition Dashboard")
    parser.add_argument("--port", type=int, default=8000, help="Port to run on")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind to")
    parser.add_argument("--no-browser", action="store_true", help="Don't open browser")
    args = parser.parse_args()

    # Ensure database exists
    db_path = Path(__file__).parent.parent / "data" / "shapes.db"
    if not db_path.exists():
        print("Database not found. Initializing...")
        import subprocess
        subprocess.run([sys.executable, "init_db.py"], cwd=Path(__file__).parent)

    # Open browser after server starts
    if not args.no_browser:
        url = f"http://{args.host}:{args.port}"
        Timer(1.5, lambda: webbrowser.open(url)).start()
        print(f"\n[INFO] Opening browser at {url}")

    # Start server
    print(f"\n[INFO] Starting dashboard on http://{args.host}:{args.port}")
    print("[INFO] Press Ctrl+C to stop\n")

    try:
        import uvicorn
        uvicorn.run(
            "api:app",
            host=args.host,
            port=args.port,
            reload=True,
            log_level="info"
        )
    except ImportError:
        print("[ERROR] uvicorn not installed. Run: pip install uvicorn[standard]")
        sys.exit(1)

if __name__ == "__main__":
    main()
