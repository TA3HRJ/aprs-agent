#!/usr/bin/env python3
"""Fail if a setting in config.DEFAULTS has no field in the web panel and nobody said so.

2026-11-30: the operator asked for the beacon's status field, then for the AI
gateway's, and only then heard that the gateway's weather radius had no field
either. Each gap had been found one request at a time. An audit of the whole
of DEFAULTS against the panel's Save found 13 keys it never posts
(F-2026-11-30-02).

What must hold:

  1. every key of DEFAULTS - top level, each section, each extension - is
     posted by the panel's Save (getCfg), or is listed in NO_FIELD below
  2. every posted key is filled when the panel loads (loadCfg reads it)
  3. NO_FIELD lists only keys that exist in DEFAULTS and really have no
     field, so the list cannot go stale when one gets a field
  4. the AI gateway's two notice fields show the gateway's own wording as
     their placeholder (empty = that wording) and stop at the 64 characters
     it sends

v3.3.27: the public page's six settings and the two notice texts got fields
on the operator's decision; the six left are server paths and a secret,
written once when the server is set up.

A key on the NO_FIELD list is set in the config file only. That is a
decision, so it is written down here rather than left to be rediscovered.

Usage:  python tools/check_panel_fields.py
Exit code 1 on failure.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402

# Set in the config file only; kept by apply_partial on a panel Save.
# Server paths and a webhook secret, written once at setup; the operator
# chose to leave them out of the panel (F-2026-11-30-02).
NO_FIELD = {
    "extensions.logger.log_file", "extensions.logger.log_max_mb",
    "extensions.logger.log_backups", "extensions.logger.log_compress",
    "extensions.whatsapp.app_secret",
    "extensions.imap.mta_log",
    # 2026-12-11 (F-2026-12-11-05): a property of the host's network, set
    # once with the server; a Save keeps it (the stored config is merged)
    "ip_family",
}


def _keys() -> list[str]:
    out = []
    for k, v in config.DEFAULTS.items():
        if k == "extensions":
            for ext, sect in v.items():
                out += [f"extensions.{ext}.{kk}" for kk in sect]
        elif isinstance(v, dict):
            out += [f"{k}.{kk}" for kk in v]
        else:
            out.append(k)
    return out


def _payloads(body: str) -> dict[str, str]:
    """The source of each part of getCfg's object, by dotted prefix."""
    parts = {}
    top_end = body.find("monitor:")
    parts[""] = body[:top_end]
    for k, v in config.DEFAULTS.items():
        if k == "extensions":
            for ext in v:
                m = re.search(r"\n    %s:" % re.escape(ext), body)
                if not m:
                    continue
                i = m.start()
                # an extension is one line, or an IIFE ending in })(),
                j = body.find("})(),", i) if body[m.end():m.end() + 10].startswith("(function") \
                    else body.find("\n", i + 1)
                parts[f"extensions.{ext}"] = body[i:j]
        elif isinstance(v, dict):
            m = re.search(r"\n  %s:\{" % re.escape(k), body)
            if m:
                parts[k] = body[m.start():body.find("\n", m.start() + 1)]
    return parts


def main() -> int:
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    p = []
    m = re.search(r"function getCfg\(\)\{return\{(.*?)\n  \}\}\}", html, re.S)
    body = m.group(1) if m else ""
    m = re.search(r"function loadCfg\(cfg\)\{(.*?)\n\}", html, re.S)
    load = m.group(1) if m else ""
    if not body or not load:
        print("FAIL: getCfg or loadCfg not found in static/index.html")
        return 1
    parts = _payloads(body)
    keys = _keys()
    posted = 0
    for dotted in keys:
        prefix, _, k = dotted.rpartition(".")
        src = parts.get(prefix)
        is_posted = src is not None and re.search(r"[{,\s]%s:" % re.escape(k), src)
        if dotted in NO_FIELD:
            if is_posted:
                p.append(f"3: {dotted} is posted by Save; take it off NO_FIELD")
            continue
        if not is_posted:
            p.append(f"1: Save does not post {dotted} (add a field, or list it in NO_FIELD)")
            continue
        posted += 1
        if k != "enabled" and not re.search(r"\.%s\b" % re.escape(k), load):
            p.append(f"2: the panel never fills {dotted}")
    for dotted in sorted(NO_FIELD - set(keys)):
        p.append(f"3: NO_FIELD lists {dotted}, which is not in DEFAULTS")
    gw = (ROOT / "extensions" / "ai_gateway_ext.py").read_text(encoding="utf-8")
    for fid, const in (("f-ai-rate-notice", "_DEFAULT_RATE_NOTICE"),
                       ("f-ai-daily-notice", "_DEFAULT_DAILY_NOTICE")):
        m = re.search(r'^%s = "(.*)"$' % const, gw, re.M)
        want = m.group(1) if m else None
        tag = re.search(r'<input id="%s"[^>]*>' % fid, html)
        if not want or not tag:
            p.append(f"4: {fid} or {const} not found")
            continue
        if f'placeholder="{want}"' not in tag.group(0):
            p.append(f"4: {fid} placeholder is not the gateway's own text: {want}")
        if 'maxlength="64"' not in tag.group(0):
            p.append(f"4: {fid} is not limited to the 64 characters sent")
    for x in p:
        print("  FAIL", x)
    if p:
        print(f"FAIL: {len(p)} problem(s)")
        return 1
    print(f"OK: {posted} settings have a panel field; {len(NO_FIELD)} are config-file only, by name")
    return 0


if __name__ == "__main__":
    sys.exit(main())
