rclone v1.76.1, kernel 7.0.0-56-generic
Every (operation x view state) pair has its own small tree and its own mounted view. "Right" = listing and
content of the view equal what a freshly mounted overlay shows that uses the NAS disk itself as lower and a
copy of the same write layer. So "right" includes that the app's own delete or edit still wins.
Cell: seconds after the change until the view was right | STALE (still the old state at the end of the
polling) | WRONG CONTENT (neither old nor new) | ESTALE, ERR [errno] (the view returns errors). A trailing o/n/E is what a file handle opened before the change
returns afterwards: old content, new content, error (dir-held-open: listing of the open directory).


#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: refresh-dirs + drop2 (steps took 0.9 s, rc: {"result": {"fresh3/edit-tmp-rename.changed-by-app": "OK","fresh3/edit-tmp-rename.changed-by-app/d": "OK","fresh3/edit-tmp-rename.changed-by)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.9 | 0.9 | 1.0 o | 1.0 ok | 1.0 | 1.0 | 1.0 |
| delete | 1.0 | 1.0 | 1.0 o | 1.0 ok | 1.0 | 1.0 | 1.1 |
| rename | 1.1 | 1.1 | 1.1 o | 1.1 ok | 1.1 | 1.1 | 1.2 |
| move | 1.2 | 1.2 | 1.2 o | 1.2 ok | 1.2 | 1.2 | 1.2 |
| rename-dir | 1.2 | 1.2 | 1.3 o | 1.3 ok | 1.3 | 1.3 | 1.3 |
| edit-inplace | 1.3 | 1.3 | 1.3 n | 1.3 ok | 1.3 | 1.4 | 1.4 |
| edit-samesize | 1.4 | 1.4 | 1.4 n | 1.4 ok | 1.4 | 1.4 | 1.4 |
| edit-tmp-rename | 1.5 | 1.5 | 1.5 n | 1.5 ok | 1.5 | 1.5 | 1.5 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: refresh-dirs + drop3 (steps took 1.5 s, rc: {"result": {"fresh4/edit-tmp-rename.changed-by-app": "OK","fresh4/edit-tmp-rename.changed-by-app/d": "OK","fresh4/edit-tmp-rename.changed-by)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 1.5 | 1.5 | 1.6 o | 1.6 ok | 1.6 | 1.6 | 1.6 |
| delete | 1.6 | 1.7 | 1.7 E | 1.7 ok | 1.7 | 1.7 | 1.7 |
| rename | 1.7 | 1.7 | 1.7 E | 1.8 ok | 1.8 | 1.8 | 1.8 |
| move | 1.8 | 1.8 | 1.9 E | 1.9 ok | 1.9 | 1.9 | 1.9 |
| rename-dir | 1.9 | 2.0 | 2.0 E | 2.0 ok | 2.0 | 2.0 | 2.0 |
| edit-inplace | 2.1 | 2.1 | 2.1 n | 2.1 ok | 2.1 | 2.1 | 2.1 |
| edit-samesize | 2.2 | 2.2 | 2.2 n | 2.2 ok | 2.2 | 2.2 | 2.2 |
| edit-tmp-rename | 2.2 | 2.3 | 2.3 n | 2.3 ok | 2.3 | 2.3 | 2.3 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: forget-dirs + drop2 (steps took 0.3 s, rc: {"forgotten": ["fresh7/edit-tmp-rename.parent-in-upper/e","fresh7/edit-tmp-rename.held-open/e","fresh7/edit-tmp-rename.dir-held-open/d","fre)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.3 | 0.3 | ESTALE o | ESTALE ok | 0.3 | 0.3 | 0.3 |
| delete | 0.4 | 0.4 | ESTALE o | ESTALE ok | 0.4 | 0.4 | 0.4 |
| rename | 0.4 | 0.4 | ESTALE o | ESTALE ok | 0.4 | 0.5 | 0.5 |
| move | 0.5 | 0.5 | ESTALE o | ESTALE ok | 0.5 | 0.5 | 0.5 |
| rename-dir | 0.5 | 0.6 | 0.6 o | 0.6 ok | 0.6 | 0.6 | 0.6 |
| edit-inplace | 0.6 | 0.6 | ESTALE o | ESTALE ok | 0.7 | 0.7 | 0.7 |
| edit-samesize | 0.7 | 0.7 | ESTALE o | ESTALE ok | 0.7 | 0.7 | 0.7 |
| edit-tmp-rename | 0.8 | 0.8 | ESTALE o | ESTALE ok | 0.8 | 0.8 | 0.8 |

#### kernel overlay, dir-cache-time 87600h; changed through a second rw rclone mount; refresh: refresh-dirs + drop2 (steps took 0.6 s, rc: {"result": {"fresh9/edit-tmp-rename.changed-by-app": "OK","fresh9/edit-tmp-rename.changed-by-app/d": "OK","fresh9/edit-tmp-rename.changed-by)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.6 | 0.6 | 0.6 o | 0.6 ok | 0.6 | 0.7 | 0.7 |
| delete | 0.7 | 0.7 | 0.7 o | 0.7 ok | 0.7 | 0.7 | 0.7 |
| rename | 0.7 | 0.7 | 0.7 o | 0.7 ok | 0.8 | 0.8 | 0.8 |
| move | 0.8 | 0.8 | 0.8 o | 0.8 ok | 0.8 | 0.8 | 0.8 |
| rename-dir | 0.8 | 0.9 | 0.9 o | 0.9 ok | 0.9 | 0.9 | 0.9 |
| edit-inplace | 0.9 | 0.9 | 0.9 n | 0.9 ok | 1.0 | 1.0 | 1.0 |
| edit-samesize | 1.0 | 1.0 | 1.0 n | 1.0 ok | 1.0 | 1.0 | 1.0 |
| edit-tmp-rename | 1.0 | 1.1 | 1.1 n | 1.1 ok | 1.1 | 1.1 | 1.1 |

#### kernel overlay, dir-cache-time 87600h; changed through the lower mount itself; refresh: drop2 (steps took 0.0 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.0 | 0.0 | 0.1 o | 0.1 ok | 0.1 | 0.1 | 0.1 |
| delete | 0.1 | 0.1 | 0.1 o | 0.1 ok | 0.2 | 0.2 | 0.2 |
| rename | 0.2 | 0.2 | 0.2 o | 0.2 ok | 0.2 | 0.2 | 0.2 |
| move | 0.3 | 0.3 | 0.3 o | 0.3 ok | 0.3 | 0.3 | 0.3 |
| rename-dir | 0.3 | 0.3 | ESTALE o | 0.4 ok | 0.4 | 0.4 | 0.4 |
| edit-inplace | 0.4 | 0.4 | 0.4 n | 0.4 ok | 0.4 | 0.5 | 0.5 |
| edit-samesize | 0.5 | 0.5 | 0.5 n | 0.5 ok | 0.5 | 0.5 | 0.5 |
| edit-tmp-rename | 0.5 | 0.5 | ESTALE o | 0.6 ok | 0.6 | 0.6 | 0.6 |

#### kernel overlay, dir-cache-time 5s, attr-timeout 1h; changed on the NAS disk; refresh: drop2 (steps took 0.0 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.0 | 3.0 | 3.1 o | 3.1 ok | 3.1 | 3.1 | 3.1 |
| delete | 0.1 | 3.1 | 3.1 E | 3.2 ok | 3.2 | 0.2 | 0.2 |
| rename | 0.2 | 3.2 | 3.2 E | 3.2 ok | 3.2 | 3.2 | 3.3 |
| move | 0.3 | 3.3 | 3.3 E | 3.3 ok | 3.3 | 3.3 | 3.4 |
| rename-dir | 0.4 | 3.4 | 3.4 E | 3.4 ok | 3.4 | 3.4 | 3.5 |
| edit-inplace | 0.5 | WRONG CONTENT 'edited' | WRONG CONTENT 'edited' n | WRONG CONTENT 'edited' ok | WRONG CONTENT 'edited' | 0.7 | 0.8 |
| edit-samesize | 0.8 | 0.8 | 0.8 n | 0.8 ok | 0.8 | 0.8 | 0.8 |
| edit-tmp-rename | 0.9 | WRONG CONTENT 'edited' | WRONG CONTENT 'edited' n | WRONG CONTENT 'edited' ok | WRONG CONTENT 'edited' | 1.1 | 1.1 |

#### kernel overlay, dir-cache-time 87600h, attr-timeout 0s; changed on the NAS disk; refresh: refresh-dirs + drop2 (steps took 0.8 s, rc: {"result": {"fresh24/edit-tmp-rename.changed-by-app": "OK","fresh24/edit-tmp-rename.changed-by-app/d": "OK","fresh24/edit-tmp-rename.changed)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.8 | 0.8 | 0.9 o | 0.9 ok | 0.9 | 0.9 | 0.9 |
| delete | 0.9 | 1.0 | 1.0 o | 1.0 ok | 1.0 | 1.0 | 1.0 |
| rename | 1.1 | 1.1 | 1.1 o | 1.1 ok | 1.1 | 1.1 | 1.2 |
| move | 1.2 | 1.2 | 1.2 o | 1.2 ok | 1.3 | 1.3 | 1.3 |
| rename-dir | 1.3 | 1.3 | 1.3 o | 1.4 ok | 1.4 | 1.4 | 1.4 |
| edit-inplace | 1.4 | 1.4 | 1.5 n | 1.5 ok | 1.5 | 1.5 | 1.5 |
| edit-samesize | 1.5 | 1.6 | 1.6 n | 1.6 ok | 1.6 | 1.6 | 1.6 |
| edit-tmp-rename | 1.6 | 1.7 | 1.7 n | 1.7 ok | 1.7 | 1.7 | 1.7 |

#### run 24 (refresh-dirs + drop2) five more times

- 56 of 56 cells right, slowest 2.0 s
- 56 of 56 cells right, slowest 1.9 s
- 56 of 56 cells right, slowest 1.6 s
- 56 of 56 cells right, slowest 1.3 s
- 56 of 56 cells right, slowest 1.2 s
