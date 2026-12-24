import json, os, datetime

RESUME_PATH = os.path.expanduser("~/ia_favorites_resume.json")
try:
    with open(RESUME_PATH) as f:
        data = json.load(f)
except Exception:
    data = {}

before = len(data)
already_had = set(data.keys())

# Last-known track_change per show, from history.
last_seen = {}  # identifier -> (ts, track(1-indexed), of, title)
with open(os.path.expanduser("~/ia_favorites.log")) as f:
    for line in f:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            entry = json.loads(line)
        except Exception:
            continue
        if entry.get("event") != "track_change":
            continue
        show = entry.get("show") or {}
        identifier = show.get("identifier")
        ts_str = entry.get("ts")
        track = entry.get("track")
        of = entry.get("of")
        if not identifier or not ts_str or track is None or not of:
            continue
        ts = datetime.datetime.fromisoformat(ts_str).timestamp()
        prev = last_seen.get(identifier)
        if prev is None or ts > prev[0]:
            last_seen[identifier] = (ts, track, of, show.get("title"))

added = []
skipped_ambiguous = []
skipped_existing = []
for identifier, (ts, track, of, title) in last_seen.items():
    if identifier in already_had:
        skipped_existing.append((title, track, of))
        continue
    if track >= of:
        # Last known track was the show's final one — ambiguous (finished
        # and walked away vs. genuinely stuck there). Skip rather than
        # risk resuming a finished show mid-way.
        skipped_ambiguous.append((title, track, of))
        continue
    data[identifier] = {"track": track - 1, "of": of}  # 0-indexed
    added.append((title, track, of))

tmp = RESUME_PATH + ".tmp"
with open(tmp, "w") as f:
    json.dump(data, f)
os.replace(tmp, RESUME_PATH)

print(f"ia_favorites resume: {before} -> {len(data)} entries")
print(f"\nAdded ({len(added)}):")
for title, track, of in sorted(added):
    print(f"  {title} -- track {track} of {of}")
print(f"\nSkipped, already had a resume point ({len(skipped_existing)}):")
for title, track, of in sorted(skipped_existing):
    print(f"  {title}")
print(f"\nSkipped, ambiguous (last known track was the final one) ({len(skipped_ambiguous)}):")
for title, track, of in sorted(skipped_ambiguous):
    print(f"  {title} -- track {track} of {of}")
