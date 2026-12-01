#!/usr/bin/env python3
"""curse_daemon — watch OpenShorts output and auto-apply the comedy bot's
"cursed POV" preset to every newly rendered clip.

Watches ~/openshorts/output for new clean clips (``<base>_clip_<n>.mp4`` — the
uncaptioned reframe), waits until each is fully written, then runs the comedy
bot (``sfx_bot.py run --preset cursed_pov --vertical``) on it. Output lands next
to the clip as ``<name>_cursed.mp4`` plus a <19 MiB Discord preview.

To avoid double captions, turn OFF OpenShorts' auto-captions for clips you want
cursed (the comedy bot burns its own green captions).

Run:  ~/openshorts/scripts/curse_daemon.py
Stop: kill the process (or Ctrl-C). Re-run to resume (already-cursed clips are
tracked in output/.curse_done.txt).
"""
import json
import subprocess
import sys
import time
from pathlib import Path

OUTPUT = Path.home() / "openshorts" / "output"
COMEDY_BOT = Path.home() / "comedy-bot"
DONE_FILE = OUTPUT / ".curse_done.txt"
INTERVAL = 15        # poll every N seconds
STABLE_FOR = 20      # file must be byte-stable this long before cursing
DERIVED_PREFIXES = ("subtitled_", "recut_", "hooked_", "hook_", "wm_", "cursed_")


def is_clean_clip(path: Path) -> bool:
    name = path.name
    if not name.endswith(".mp4"):
        return False
    if "_preview" in name or "_cursed" in name:
        return False
    if any(name.startswith(p) for p in DERIVED_PREFIXES):
        return False
    # must look like <base>_clip_<n>.mp4
    parts = name[:-4].rsplit("_clip_", 1)
    return len(parts) == 2 and parts[1].isdigit()


def _find_metadata(clip: Path):
    """The job's ``*_metadata.json`` in the same dir, or None."""
    try:
        return next(clip.parent.glob("*_metadata.json"))
    except StopIteration:
        return None


def _clip_index(clip: Path):
    """0-based clip index from ``<base>_clip_<n>.mp4``, or None."""
    parts = clip.name[:-4].rsplit("_clip_", 1)
    if len(parts) != 2:
        return None
    try:
        return int(parts[1]) - 1
    except ValueError:
        return None


def curse(clip: Path) -> bool:
    print(f"[curse] {clip.name}", flush=True)
    cmd = [str(COMEDY_BOT / ".venv" / "bin" / "python"), "sfx_bot.py",
           "run", "--preset", "cursed_pov", "--vertical"]
    meta = _find_metadata(clip)
    hook = None
    captions_file = None
    if meta is not None:
        try:
            data = json.loads(meta.read_text())
            idx = _clip_index(clip)
            shorts = data.get("shorts") or []
            hook = None
            clip_start = clip_end = None
            if idx is not None and 0 <= idx < len(shorts):
                hook = (shorts[idx].get("viral_hook_text") or "").strip() or None
                clip_start = float(shorts[idx].get("start", 0) or 0)
                clip_end = float(shorts[idx].get("end", 0) or 0)
            segs = (data.get("transcript") or {}).get("segments") or []
            if segs and clip_start is not None and clip_end is not None and clip_end > clip_start:
                caps = []
                for s in segs:
                    try:
                        s0 = float(s.get("start", 0)); s1 = float(s.get("end", 0))
                    except (TypeError, ValueError):
                        continue
                    if s1 <= clip_start or s0 >= clip_end:
                        continue
                    s0 = max(s0, clip_start) - clip_start
                    s1 = min(s1, clip_end) - clip_start
                    words = []
                    for w in (s.get("words") or []):
                        try:
                            w0 = float(w.get("start", 0)); w1 = float(w.get("end", 0))
                        except (TypeError, ValueError):
                            continue
                        if w1 <= clip_start or w0 >= clip_end:
                            continue
                        words.append({"word": (w.get("word") or "").strip(),
                                      "start": max(w0, clip_start) - clip_start,
                                      "end": min(w1, clip_end) - clip_start})
                    caps.append({"start_s": s0, "end_s": s1,
                                 "text": (s.get("text") or "").strip(),
                                 "words": words})
                captions_file = clip.parent / f"{clip.stem}_captions.json"
                captions_file.write_text(json.dumps(caps))
        except Exception as e:
            print(f"[curse] metadata read failed ({e}) — using defaults", flush=True)
    if hook:
        cmd += ["--hook", hook]
    if captions_file:
        cmd += ["--captions", str(captions_file)]
    cmd.append(str(clip))
    proc = subprocess.run(cmd, cwd=str(COMEDY_BOT))
    return proc.returncode == 0


def load_done() -> set:
    if DONE_FILE.exists():
        return {x for x in DONE_FILE.read_text().splitlines() if x}
    return set()


def save_done(done: set):
    DONE_FILE.write_text("\n".join(sorted(done)) + "\n")


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    done = load_done()
    seen = {}  # name -> (signature, first_seen_ts)

    print(f"[curse-daemon] watching {OUTPUT} "
          f"(interval {INTERVAL}s, stable {STABLE_FOR}s)", flush=True)

    while True:
        try:
            for f in OUTPUT.rglob("*.mp4"):
                if not is_clean_clip(f):
                    continue
                key = f.name
                if key in done:
                    continue
                try:
                    sig = (f.stat().st_size, f.stat().st_mtime_ns)
                except FileNotFoundError:
                    continue
                prev = seen.get(key)
                if prev and prev[0] == sig and (time.time() - prev[1]) >= STABLE_FOR:
                    if curse(f):
                        done.add(key)
                        save_done(done)
                        seen.pop(key, None)
                    else:
                        print(f"[curse] FAILED {key} — will retry", flush=True)
                        seen.pop(key, None)  # re-arm so it retries next poll
                elif not prev or prev[0] != sig:
                    seen[key] = (sig, time.time())
        except KeyboardInterrupt:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[curse-daemon] error: {e}", flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
