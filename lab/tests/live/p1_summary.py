#!/usr/bin/env python3
"""Condense the p1-*.log files: per lower and refresh mode how many of the 48 cases were right at once,
later, never (within the polling time), and which kinds of wrong answers were seen."""
import collections, re, sys
OPS = ["add", "delete", "rename", "move", "rendir", "edit-same", "edit-grow", "replace"]
data = {}
for f in sys.argv[1:]:
    mode = re.search(r"p1-(\w+)\.log", f).group(1); low = None
    for l in open(f):
        m = re.match(r"== (.*)", l)
        if m: low = m.group(1).strip(); data[(low, mode)] = {}; continue
        m = re.match(r"   (\S+)\s+(\S+)\s+(l.*|c.*)$", l)
        if low and m and m.group(1) in OPS: data[(low, mode)][(m.group(1), m.group(2))] = m.group(3)
print("%-23s %-9s %7s %6s %6s %6s   %s" % ("lower <changed through", "refresh", "at once", "<=5 s", "later", "never", "wrong answers seen (cases)"))
for low in dict.fromkeys(k[0] for k in data):
    for mode in ("none", "drop", "swap", "swapdrop", "gen"):
        d = data.get((low, mode))
        if d is None: continue
        c = collections.Counter(); kinds = collections.Counter()
        for v in d.values():
            if ">" in v: c["never"] += 1
            elif max(map(int, re.findall(r"<(\d+)", v)) , default=0) <= 5: c["soon"] += 1
            else: c["later"] += 1
            for k in ("ESTALE", "MIX", "EIO", "part"):
                if k in v: kinds[k] += 1
            if re.search(r"content: \S+ [^l]*old", v): kinds["old content"] += 1
        print("%-23s %-9s %7d %6d %6d %6d   %s" % (low, mode, 48 - len(d), c["soon"], c["later"], c["never"], ", ".join("%s %d" % x for x in kinds.items())))
print("\nnot right at once after a refresh, by case:")
for (low, mode), d in data.items():
    if mode != "none" and d: print("  %s | %s: %s" % (low, mode, "; ".join("%s/%s (%s)" % (*k, re.sub(r"\s+", " ", v)) for k, v in list(d.items())[:7]) + (" ... %d in all" % len(d) if len(d) > 7 else "")))
