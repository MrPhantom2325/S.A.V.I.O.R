#!/usr/bin/env python
"""
live_server.py - run the S.A.V.I.O.R Flask app (Clustering/app.py) for the story
page's "Try it live" section.

Nothing in app.py is changed: this script imports it, adds a CORS header to the
JSON API (so a page served from another port, e.g. `python -m http.server 8000`
in story/, may call it), and also serves the story itself at /story/ so the page
and the API can share one origin.

    Clustering/.venv/bin/python story/live_server.py         # http://127.0.0.1:5001/story/
    PORT=5002 Clustering/.venv/bin/python story/live_server.py
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CLU = os.path.join(ROOT, "Clustering")
STORY = os.path.join(ROOT, "story")
sys.path.insert(0, CLU)
os.chdir(CLU)

import app as savior                                     # noqa: E402  (the unmodified Flask app)
from flask import send_from_directory                    # noqa: E402


@savior.app.after_request
def _cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


@savior.app.route("/story/")
@savior.app.route("/story/<path:path>")
def _story(path="index.html"):
    return send_from_directory(STORY, path)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    print(f"S.A.V.I.O.R API on http://127.0.0.1:{port}/api/flood  -  story at http://127.0.0.1:{port}/story/")
    savior.app.run(host="127.0.0.1", port=port, threaded=True, use_reloader=False)
