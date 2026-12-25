#!/usr/bin/env python3
"""rclone 4c: a file may leave the write layer only after its content was read back from the NAS and matches.

  sudo ./rclone_4c_safe_write.py                 all writers at the same time
  sudo ./rclone_4c_safe_write.py run WRITER      one writer: a clean run, then TRIALS runs with a fault at a random time
  (internal) ./rclone_4c_safe_write.py work WRITER BASE PORT

Writers: mount    file operations on an rclone mount with --vfs-cache-mode off --dir-cache-time 0s --default-permissions
         rclone   rclone copyto / cat / moveto, no mount
         sftp     sftp -b: put with fsync, get, rename without overwriting
         reconcile  lab/reconciler/reconcile.py unchanged; the repo is a local directory with the real state/ and
                  symlinks originals, trash, derived, meta to the same kind of mount
Every step order: upload under a temporary name, read back and hash, rename, only then remove from the write layer.
Faults: kill = SIGKILL of the worker and its children; mount = SIGKILL of the rclone mount; server = the SFTP
server and its connections are killed. Checked right after the fault: every file that is gone from the write
layer is complete on the NAS disk, every deleted original is in originals/ or trash/. Then everything is
started again and the same work is repeated: all files complete, write layer empty, no temporary files.
"""
import hashlib, json, os, random, shutil, signal, subprocess, sys, time
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); PG = "/srv/pglab"; TREE = PG + "/nasdisk/ext4/rclone-lab"; MNT = "/mnt/pglab"
CONF = "/etc/pglab/rclone.conf"; SFTP = "/etc/pglab/sftp"; TRIALS = 12
WRITERS = {"mount": 2131, "rclone": 2132, "sftp": 2133, "reconcile": 2134}
FAST = ["--contimeout", "5s", "--timeout", "10s", "--low-level-retries", "1", "--retries", "1"]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def files(d): return sorted(os.path.relpath(os.path.join(a, n), d) for a, _, fs in os.walk(d) for n in fs)


# ------------------------------------------------------------------ the three small writers
def work(writer, base, port):
    up = base + "/upper"; rem = "%s/w-%s/originals" % (TREE, writer); ropt = ["--config", CONF, "--sftp-port", port, "--sftp-known-hosts-file", base + "/kh"] + FAST
    def rc(*a, **k): return subprocess.run(["rclone", *a, *ropt], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, **k).stdout
    def sftp(*lines):
        r = subprocess.run(["sftp", "-q", "-b", "-", "-P", port, "-i", SFTP + "/client_key", "-o", "UserKnownHostsFile=" + base + "/kh", "-o", "ConnectTimeout=5", "pglab@127.0.0.1"],
                           input="\n".join(lines) + "\n", text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode: raise IOError(r.stdout.strip().split("\n")[-1])
        return r.stdout
    for rel in files(up):
        src = up + "/" + rel; h = sha(src); tmp = os.path.dirname(rel) + "/.pg-tmp-" + os.path.basename(rel)
        if writer == "mount":
            m = MNT + "/w-mount/w-mount/originals/"; os.makedirs(os.path.dirname(m + rel), exist_ok=True)
            if os.path.lexists(m + rel):
                if sha(m + rel) != h: raise IOError("other content under that name: " + rel)
            else:
                with open(src, "rb") as i, open(m + tmp, "wb") as o: shutil.copyfileobj(i, o, 1 << 20)
                if sha(m + tmp) != h: raise IOError("read back differs")
                os.rename(m + tmp, m + rel)
        elif writer == "rclone":
            r = "pgnas:" + rem + "/"
            def back(p):
                p = subprocess.Popen(["rclone", "cat", r + p, *ropt], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL); x = hashlib.sha256()
                for b in iter(lambda: p.stdout.read(1 << 20), b""): x.update(b)
                return x.hexdigest() if p.wait() == 0 else None
            there = json.loads(rc("lsjson", "--files-only", r + os.path.dirname(rel)) if json.loads(rc("lsjson", "--dirs-only", r)) else "[]")
            if os.path.basename(rel) in [x["Name"] for x in there]:
                if back(rel) != h: raise IOError("other content under that name: " + rel)
            else:
                rc("copyto", src, r + tmp)
                if back(tmp) != h: raise IOError("read back differs")
                rc("moveto", r + tmp, r + rel)
        else:
            q = lambda p: '"%s"' % p; loc = base + "/back"
            def fetch(p):
                try: sftp("get %s %s" % (q(rem + "/" + p), q(loc))); return sha(loc)
                finally:
                    if os.path.exists(loc): os.unlink(loc)
            if os.path.basename(rel) in [os.path.basename(x) for x in sftp("-ls -1 " + q(rem + "/" + os.path.dirname(rel))).split("\n")]:
                if fetch(rel) != h: raise IOError("other content under that name: " + rel)
            else:
                sftp("-mkdir " + q(rem + "/" + os.path.dirname(rel)), "put -f %s %s" % (q(src), q(rem + "/" + tmp)))
                if fetch(tmp) != h: raise IOError("read back differs")
                sftp("rename -l %s %s" % (q(rem + "/" + tmp), q(rem + "/" + rel)))
        os.unlink(src)


# ------------------------------------------------------------------ harness
class Bench:
    def __init__(self, w):
        self.w, self.port, self.base, self.nas = w, WRITERS[w], PG + "/local/ext4/w-" + w, TREE + "/w-" + w
        self.m = MNT + "/w-" + w; self.usesmount = w in ("mount", "reconcile")
        shutil.rmtree(self.base, ignore_errors=True); os.makedirs(self.base)
        open(self.base + "/kh", "w").write(open(SFTP + "/known_hosts").read().replace(":2022 ", ":%d " % self.port))
        c = open(SFTP + "/sshd_config").read().replace(":2022\n", ":%d\n" % self.port).replace("/run/pglab-sftp.pid", self.base + "/pid"); open(self.base + "/sshd", "w").write(c)
    def server_up(self): subprocess.run(["/usr/sbin/sshd", "-f", self.base + "/sshd"], check=True); time.sleep(.3)
    def server_down(self):
        try: p = int(open(self.base + "/pid").read())
        except (OSError, ValueError): return
        kids = subprocess.run("pgrep -P %d; for c in $(pgrep -P %d); do pgrep -P $c; done" % (p, p), shell=True, stdout=subprocess.PIPE, text=True).stdout.split()
        for k in [p] + [int(x) for x in kids]:
            try: os.kill(k, signal.SIGKILL)
            except OSError: pass
        try: os.unlink(self.base + "/pid")
        except OSError: pass
    def mount_up(self):
        if not self.usesmount: return
        os.makedirs(self.m, exist_ok=True)
        subprocess.run(["rclone", "mount", "pgnas:" + TREE, self.m, "--config", CONF, "--allow-other", "--sftp-port", str(self.port), "--sftp-known-hosts-file", self.base + "/kh", "--vfs-cache-mode", "off", "--dir-cache-time", "0s", "--default-permissions", *FAST[:-2], "--daemon"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    def mount_pid(self): return [int(x) for x in subprocess.run(["pgrep", "-f", "rclone mount pgnas:%s %s " % (TREE, self.m)], stdout=subprocess.PIPE, text=True).stdout.split()]
    def mount_down(self):
        if self.usesmount: subprocess.run(["umount", "-l", self.m], stderr=subprocess.DEVNULL); [os.kill(p, 9) for p in self.mount_pid()]
    def seed(self):
        b = self.base; shutil.rmtree(self.nas, ignore_errors=True); shutil.rmtree(b + "/upper", ignore_errors=True); shutil.rmtree(b + "/repo", ignore_errors=True)
        for d in ("originals/2024", "trash", "derived", "meta"): os.makedirs(self.nas + "/" + d)
        os.makedirs(b + "/upper/2024"); self.sums = {}; self.gone = {}
        for i, size in enumerate([20000, 300000, 80 << 20, 5000, 400000, 20 << 20, 1000]):
            p = "2024/n%d.jpg" % i; open(b + "/upper/" + p, "wb").write(os.urandom(size)); self.sums[p] = sha(b + "/upper/" + p)
        if self.w == "reconcile":
            for i in range(5):
                p = "2024/d%d.jpg" % i; open(self.nas + "/originals/" + p, "wb").write(os.urandom(9000)); self.gone[p] = sha(self.nas + "/originals/" + p); os.mknod(b + "/upper/" + p, 0o600 | 0o020000, 0)
            os.makedirs(b + "/repo/state")
            for d in ("originals", "trash", "derived", "meta"): os.symlink("%s/w-reconcile/%s" % (self.m, d), b + "/repo/" + d)
        subprocess.run(["chown", "-R", "pglab:pglab", self.nas], check=True)
    def cmd(self):
        if self.w == "reconcile": return ["python3", "-B", HERE + "/../../reconciler/reconcile.py", "apply", "--repo", self.base + "/repo", "--upper", "app=" + self.base + "/upper"]
        return [sys.executable, os.path.abspath(__file__), "work", self.w, self.base, str(self.port)]
    def check(self, final=False):
        up = self.base + "/upper/"; o = self.nas + "/originals/"; bad = []; left = 0
        trash = {sha(os.path.join(a, f)) for a, _, fs in os.walk(self.nas + "/trash") for f in fs}
        for p, h in self.sums.items():
            nas = os.path.exists(o + p) and sha(o + p) == h
            if os.path.lexists(up + p):
                left += 1
                if sha(up + p) != h: bad.append("damaged in the write layer: " + p)
            elif not nas: bad.append("LOST: " + p)
            if os.path.exists(o + p) and not nas: bad.append("incomplete under its final name on the NAS: " + p)
        for p, h in self.gone.items():
            if h not in trash and not (os.path.exists(o + p) and sha(o + p) == h): bad.append("LOST original: " + p)
            left += os.path.lexists(up + p)
        if final:
            if left: bad.append("%d entries left in the write layer" % left)
            t = [f for f in files(self.nas) if "pg-tmp" in f or f.endswith(".partial")]
            if t: bad.append("temporary files left: %s" % t)
        return bad, left
    def go(self): return subprocess.Popen(self.cmd(), stdout=open(self.base + "/out", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    def tail(self): return (open(self.base + "/out").read().strip().split("\n") or [""])[-1][-150:]
    def run(self):
        print("\n### %s" % self.w); self.server_up(); self.seed(); self.mount_up()
        t = time.time(); rc = self.go().wait(); dur = time.time() - t; bad, _ = self.check(True)
        print("clean run: 7 files, 101 MB%s: rc=%d, %.1f s, %s" % (", 5 deletes" if self.gone else "", rc, dur, "; ".join(bad) or "all complete on the NAS, write layer empty")); sys.stdout.flush()
        random.seed(7); sumbad = 0; faults = ["kill", "server"] + (["mount"] if self.usesmount else [])
        for i in range(TRIALS):
            self.mount_down(); self.seed(); self.mount_up(); f = faults[i % len(faults)]; at = random.uniform(.05, .95) * dur
            p = self.go(); time.sleep(at)
            if f == "kill": os.killpg(p.pid, signal.SIGKILL)
            elif f == "server": self.server_down()
            else: [os.kill(x, 9) for x in self.mount_pid()]
            try: rc = p.wait(40)
            except subprocess.TimeoutExpired: os.killpg(p.pid, 9); rc = "no end within 40 s"
            msg = "" if f == "kill" else self.tail()
            bad, left = self.check()
            if f == "server": self.server_up()
            self.mount_down(); self.mount_up()
            rc2 = self.go().wait(); bad2, _ = self.check(True); sumbad += bool(bad or bad2)
            print("%-6s at %4.1f s: rc=%s, %2d entries still in the write layer, %s | repeated: rc=%d, %s%s" % (f, at, rc, left, "; ".join(bad) or "nothing lost", rc2, "; ".join(bad2) or "all complete", "  [" + self.tail() + "]" if bad2 else "")); sys.stdout.flush()
        print("trials with a violation: %d of %d" % (sumbad, TRIALS))
        self.mount_down(); self.server_down(); shutil.rmtree(self.base); shutil.rmtree(self.nas)
        if os.path.isdir(self.m): os.rmdir(self.m)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["work"]: work(*a[1:])
    elif a[:1] == ["run"]: Bench(a[1]).run()
    else:
        print(__doc__.split("\n\n", 2)[2])
        ps = [subprocess.Popen([sys.executable, __file__, "run", w], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for w in WRITERS]
        for p in ps: print(p.communicate()[0], end="")
