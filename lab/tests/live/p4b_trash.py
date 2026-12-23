#!/usr/bin/env python3
"""Part 4: Immich's trash expires (30 days). Time passes by moving asset.deletedAt back 31 days in the TEST database; the
expiry itself is Immich's own nightly job, started by setting nightlyTasks.startTime to the next minute. daemon.py is
stopped, so every step is visible on its own.   sudo ./p4b_trash.py"""
from p3_live import *
import datetime
def psql(q): return sh("""docker exec pg_immich_postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "$0"' "%s" """ % q.replace('"', '\\"'))
def rows(p): return "; ".join("%s%s%s" % (a[:8], " offline" if o == "t" else "", " in trash" if d == "t" else " active") for a, o, d in (l.split("|") for l in psql("""select id, "isOffline", "deletedAt" is not null from asset where "originalPath"='/mnt/view/%s' order by "createdAt" """ % p).split("\n") if l)) or "no asset"
Q = "2025/06/PORTRAIT_%s.jpg"
C = dict(gone=("03_5", "file deleted in the master"), back=("03_4", "deleted, back at the same path, scanned"), back_noscan=("05_2", "deleted, back at the same path, NOT scanned"),
  u_plain=("01_6", "user trash; file untouched"), u_young=("02_4", "user trash; file untouched; not yet 30 days"), u_rename=("02_5", "user trash; file renamed in the master"),
  u_newfile=("02_6", "user trash; deleted in the master, scanned, ANOTHER photo at the path, scanned"), u_replace=("03_6", "user trash; picture replaced in the master, scanned"),
  u_stale=("05_3", "user trash; picture replaced in the master, view not renewed"))
C = {k: (Q % a, b) for k, (a, b) in C.items()}; sha = lambda p: live.sha(ORI + p)[:8] if os.path.exists(ORI + p) else "-"
def show_(t): print("\n## " + t); [print("  %-12s %-34s master %-9s view %-4s PhotoPrism %-28s Immich %s" % (k, p, sha(p), "yes" if os.path.lexists(V + "/immich/view/" + p) else "no", pp_state(p).split(" title")[0][:60], rows(p))) for k, (p, _) in C.items()]; sys.stdout.flush()
def scan(): im_scan(); im_wait(); pp_index()
def other(p, i): direct(newjpg("other%d.jpg" % i, "2026:04:0%d 10:00:00" % i, bright="0.2%d" % i), p)
def direct(f, p): shutil.copyfile(f, O + p + ".pg-tmp"); os.rename(O + p + ".pg-tmp", O + p)
def nightly():
    s, c = immich.call("GET", "/system-config"); t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=1); t += datetime.timedelta(minutes=t.second > 50); c["nightlyTasks"]["startTime"] = t.strftime("%H:%M"); s, r = immich.call("PUT", "/system-config", c); assert s == 200, r
    print("\nnightly job set to %s" % c["nightlyTasks"]["startTime"]); time.sleep(5 + (t.replace(second=0, microsecond=0) - datetime.datetime.now(datetime.timezone.utc)).total_seconds()); im_wait(); time.sleep(2); im_wait()
    print(sh("docker logs --since 90s pg_immich_server 2>&1 | sed 's/\\x1b\\[[0-9;]*m//g' | grep -iE 'expired trash|FileDelete.*rror|unlink' | cut -c30-200")); c["nightlyTasks"]["startTime"] = "00:00"; immich.call("PUT", "/system-config", c)
if __name__ == "__main__":
    for k, (p, t) in C.items(): print("%-12s %s" % (k, t))
    for k in C:
        if k.startswith("u_"): a = im(C[k][0]); immich.call("PUT", "/assets/" + a["id"], dict(isFavorite=True, description="user " + k))
    time.sleep(2); im_wait(); refresh(L()); show_("start")
    save = {k: TMP + "/keep-" + k for k in ("back", "back_noscan")}; [shutil.copy2(O + C[k][0], f) for k, f in save.items()]
    s, r = immich.call("DELETE", "/assets", dict(ids=[im(C[k][0])["id"] for k in C if k.startswith("u_")], force=False)); assert s == 204, r
    im_wait(); d = L().run(); print("\nputting photos in Immich's trash changes the write layer: %s" % ({k: v for k, v in d.items() if v and k != "masked"} or "nothing to carry over"))
    for k in ("gone", "back", "back_noscan", "u_newfile"): os.unlink(O + C[k][0])
    os.rename(O + C["u_rename"][0], O + Q % "02_5-new"); other(C["u_replace"][0], 1); refresh(L()); scan(); show_("master: deleted / renamed / replaced; view renewed, both apps scanned")
    print("  u_rename: new path %s -> Immich %s" % (Q % "02_5-new", rows(Q % "02_5-new")))
    shutil.copy2(save["back"], O + C["back"][0]); other(C["u_newfile"][0], 2); refresh(L()); scan(); show_("back / other photo at the path; view renewed, scanned"); print("  back: Immich %s" % im_state(C["back"][0]))
    shutil.copy2(save["back_noscan"], O + C["back_noscan"][0]); refresh(L()); other(C["u_stale"][0], 3); show_("back_noscan returns, view renewed, no scan; u_stale replaced, view NOT renewed")
    n = psql("""with x as (update asset set "deletedAt"="deletedAt" - interval '31 days' where "deletedAt" is not null and "originalPath" <> '/mnt/view/%s' returning 1) select count(*) from x""" % C["u_young"][0]); print("\ndeletedAt moved back 31 days: %s assets, of them offline: %s" % (n, psql("""select count(*) from asset where "deletedAt" is not null and "isOffline" """)))
    m0 = {os.path.relpath(os.path.join(d, f), ORI) for d, _, fs in os.walk(ORI) for f in fs}
    nightly(); show_("after the nightly job (nothing carried over yet)"); u = ups(gen())["immich"]
    import stat; print("  whiteouts in Immich's write layer: %s" % sorted(os.path.relpath(os.path.join(d, f), u) for d, _, fs in os.walk(u) for f in fs if stat.S_ISCHR(os.lstat(os.path.join(d, f)).st_mode)))
    f, d = refresh(L()); print("\nlive pass: %s" % {k: v for k, v in d.items() if v and k != "masked"}); m1 = {os.path.relpath(os.path.join(d_, f), ORI) for d_, _, fs in os.walk(ORI) for f in fs}
    print("left the master: %s\nin trash/: %s" % (sorted(m0 - m1), {k: intrash(p) for k, (p, _) in C.items() if p in m0 - m1})); print("undecided: %s" % L().st["held"])
    scan(); show_("view renewed, both apps scanned"); print("  back_noscan: Immich %s\n               PhotoPrism %s" % (im_state(C["back_noscan"][0]), pp_state(C["back_noscan"][0])))
