"""Run a script and die (exit code 9, no cleanup) right before its Nth change to the file system.
    python3 killer.py N script.py args...      N = 0: never die, print the number of changes to stderr
A copy counts twice: before it starts and after half of the data."""
import os, runpy, shutil, sys

limit, count = int(sys.argv[1]), 0


def step():
    global count
    count += 1
    if count == limit:
        os._exit(9)


def guard(mod, name):
    real = getattr(mod, name)
    def f(*a, **k):
        step(); return real(*a, **k)
    setattr(mod, name, f)


for n in ("rename", "replace", "unlink", "rmdir", "mkdir", "removexattr"):
    guard(os, n)
real_copy = shutil.copyfileobj


def copyfileobj(fi, fo, *a):
    step(); data = fi.read(); half = len(data) // 2
    fo.write(data[:half]); fo.flush(); step(); fo.write(data[half:])


shutil.copyfileobj = copyfileobj
shutil._USE_CP_SENDFILE = shutil._USE_CP_COPY_FILE_RANGE = False      # copy2 goes through copyfileobj too
sys.argv = sys.argv[2:]
sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])))
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
finally:
    if limit == 0: print("steps %d" % count, file=sys.stderr)
