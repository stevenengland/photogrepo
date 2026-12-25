rclone v1.76.1, kernel 7.0.0-56-generic
Every (operation x view state) pair has its own small tree and its own mounted view. "Right" = listing and
content of the view equal what a freshly mounted overlay shows that uses the NAS disk itself as lower and a
copy of the same write layer. So "right" includes that the app's own delete or edit still wins.
Cell: seconds after the change until the view was right | STALE (still the old state at the end of the
polling) | WRONG CONTENT (neither old nor new) | ESTALE, ERR [errno] (the view returns errors). A trailing o/n/E is what a file handle opened before the change
returns afterwards: old content, new content, error (dir-held-open: listing of the open directory).


#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: none (steps took 0.0 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.1 | STALE | STALE o | STALE ok | STALE | STALE | STALE |
| delete | 0.2 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | 0.4 | 0.4 |
| rename | 0.4 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | STALE | STALE |
| move | 0.6 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | STALE | STALE |
| rename-dir | 0.9 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | ERR [5] | ERR [5] |
| edit-inplace | 1.2 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | 1.6 | 1.6 |
| edit-samesize | 1.6 | 1.6 | 1.6 n | 1.6 ok | 1.6 | 1.6 | 1.6 |
| edit-tmp-rename | 1.7 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | 1.8 | 1.8 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: refresh-dirs (steps took 2.6 s, rc: {"result": {"fresh1/edit-tmp-rename.changed-by-app": "OK","fresh1/edit-tmp-rename.changed-by-app/d": "OK","fresh1/edit-tmp-rename.changed-by)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 2.7 | 2.7 | 2.8 o | 2.8 ok | 2.9 | 2.9 | 2.9 |
| delete | 2.9 | 2.9 | 3.0 o | 3.0 ok | 3.0 | 3.1 | ESTALE |
| rename | 3.1 | 3.2 | 3.2 o | 3.2 ok | 3.2 | 3.2 | ESTALE |
| move | 3.3 | 3.3 | 3.3 o | 3.3 ok | 3.4 | 3.4 | ESTALE |
| rename-dir | 3.5 | 3.5 | 3.6 o | 3.6 ok | ESTALE | ESTALE | ESTALE |
| edit-inplace | 3.7 | 3.7 | 3.7 n | 3.8 ok | 3.8 | 3.8 | 3.8 |
| edit-samesize | 3.8 | 3.9 | 3.9 n | 3.9 ok | 3.9 | 4.0 | 4.0 |
| edit-tmp-rename | 4.0 | 4.0 | 4.0 n | 4.0 ok | 4.0 | 4.0 | 4.1 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: refresh-recursive (steps took 1.8 s, rc: {"result": {"fresh2": "OK"}})

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 1.8 | 1.8 | 1.9 o | 1.9 ok | 1.9 | 1.9 | 1.9 |
| delete | 1.9 | 2.0 | 2.0 o | 2.0 ok | 2.0 | 2.1 | ESTALE |
| rename | 2.1 | 2.1 | 2.2 o | 2.2 ok | 2.2 | 2.3 | ESTALE |
| move | 2.3 | 2.3 | 2.4 o | 2.4 ok | 2.4 | 2.4 | ESTALE |
| rename-dir | 2.5 | 2.5 | 2.5 o | 2.5 ok | ESTALE | ESTALE | ESTALE |
| edit-inplace | 2.6 | 2.7 | 2.7 n | 2.7 ok | 2.7 | 2.8 | 2.8 |
| edit-samesize | 2.8 | 2.8 | 2.8 n | 2.8 ok | 2.9 | 2.9 | 2.9 |
| edit-tmp-rename | 2.9 | 2.9 | 2.9 n | 3.0 ok | 3.0 | 3.0 | 3.0 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: forget-dirs (steps took 2.3 s, rc: {"forgotten": ["fresh5/edit-tmp-rename.deleted-by-app/e","fresh5/edit-tmp-rename.held-open/d","fresh5/edit-tmp-rename.held-open","fresh5/edi)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 2.4 | ESTALE | ESTALE o | ESTALE ok | ESTALE | ESTALE | ESTALE |
| delete | 2.5 | ESTALE | ESTALE o | ESTALE ok | ESTALE | ESTALE | ESTALE |
| rename | 2.6 | ESTALE | ESTALE o | ESTALE ok | ESTALE | ESTALE | ESTALE |
| move | 2.7 | ESTALE | ESTALE o | ESTALE ok | ESTALE | ESTALE | ESTALE |
| rename-dir | 2.8 | ESTALE | ESTALE o | ESTALE ok | ESTALE | ESTALE | ESTALE |
| edit-inplace | 3.0 | ESTALE | ESTALE o | ESTALE ok | ESTALE | ESTALE | ESTALE |
| edit-samesize | 3.2 | ESTALE | ESTALE o | ESTALE ok | ESTALE | ESTALE | ESTALE |
| edit-tmp-rename | 3.3 | ESTALE | ESTALE o | ESTALE ok | ESTALE | ESTALE | ESTALE |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: forget-files (steps took 0.6 s, rc: {"forgotten": ["fresh6/edit-tmp-rename.never-read/d/F","fresh6/edit-tmp-rename.deleted-by-app/d/F","fresh6/edit-tmp-rename.held-open/d/F","f)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.7 | 0.7 | 0.7 o | 0.8 ok | 0.8 | 0.8 | 0.8 |
| delete | 0.8 | 0.8 | 0.9 o | 0.9 ok | 0.9 | 0.9 | ESTALE |
| rename | 1.0 | 1.0 | 1.0 o | 1.1 ok | 1.1 | 1.1 | ESTALE |
| move | 1.2 | STALE | STALE o | STALE ok | STALE | STALE | ESTALE |
| rename-dir | 1.4 | STALE | STALE o | STALE ok | STALE | STALE | ESTALE |
| edit-inplace | 1.5 | 1.6 | 1.6 n | 1.6 ok | 1.6 | 1.7 | 1.7 |
| edit-samesize | 1.7 | 1.7 | 1.7 n | 1.8 ok | 1.8 | 1.8 | 1.8 |
| edit-tmp-rename | 1.8 | 1.9 | 1.9 n | 1.9 ok | 1.9 | 1.9 | 2.0 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: sighup + view-remount (steps took 4.8 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 4.8 | 4.9 | 4.9 o | 4.9 ok | 4.9 | 4.9 | 5.0 |
| delete | 5.0 | 5.0 | 5.0 o | 5.0 ok | 5.0 | 5.0 | 5.1 |
| rename | 5.1 | 5.1 | 5.1 o | 5.1 ok | 5.1 | 5.2 | 5.2 |
| move | 5.2 | 5.2 | 5.2 o | 5.2 ok | 5.3 | 5.3 | 5.3 |
| rename-dir | 5.3 | 5.3 | 5.4 o | 5.4 ok | 5.4 | 5.4 | 5.4 |
| edit-inplace | 5.5 | 5.5 | 5.5 o | 5.5 ok | 5.5 | 5.6 | 5.6 |
| edit-samesize | 5.6 | 5.7 | 5.7 o | 5.7 ok | 5.8 | 5.8 | 5.8 |
| edit-tmp-rename | 6.0 | 6.0 | 6.1 o | 6.1 ok | 6.1 | 6.2 | 6.2 |

#### kernel overlay, dir-cache-time 87600h; changed through the lower mount itself; refresh: none (steps took 0.0 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.0 | 0.1 | 0.2 o | 0.2 ok | 0.2 | 0.3 | 0.3 |
| delete | 0.4 | 0.4 | 0.4 o | 0.4 ok | 0.4 | 0.5 | ESTALE |
| rename | 0.5 | 0.6 | 0.6 o | 0.6 ok | 0.6 | 0.7 | STALE |
| move | 0.8 | 0.8 | 0.8 o | 0.9 ok | 0.9 | 1.0 | STALE |
| rename-dir | 1.2 | ESTALE | ESTALE o | ESTALE ok | ESTALE | ESTALE | ESTALE |
| edit-inplace | 1.5 | 1.6 | 1.6 n | 1.6 ok | 1.6 | 1.6 | 1.6 |
| edit-samesize | 1.6 | 1.7 | 1.7 n | 1.7 ok | 1.7 | 1.8 | 1.8 |
| edit-tmp-rename | 1.9 | ESTALE | ESTALE o | ESTALE ok | ESTALE | 2.0 | ESTALE |

#### kernel overlay, dir-cache-time 5s, attr-timeout 1h; changed on the NAS disk; refresh: none (steps took 0.0 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.1 | 0.1 | 0.2 o | 0.3 ok | 0.3 | 0.4 | 0.5 |
| delete | 0.5 | 0.6 | 0.6 o | 0.6 ok | 0.7 | 0.7 | 0.8 |
| rename | 0.8 | 0.9 | 1.0 o | 1.0 ok | 1.1 | 1.2 | 1.2 |
| move | 1.3 | 1.4 | 1.4 o | 1.4 ok | 1.5 | 1.5 | 1.5 |
| rename-dir | 1.5 | 1.6 | 1.6 o | 1.6 ok | 1.7 | 1.7 | 1.8 |
| edit-inplace | 1.8 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | 2.6 | 2.7 |
| edit-samesize | 2.9 | 2.9 | 2.9 n | 3.0 ok | 3.0 | 3.1 | 3.1 |
| edit-tmp-rename | 3.1 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | 3.8 | 3.9 |

#### fuse-overlayfs, dir-cache-time 5s; changed on the NAS disk; refresh: none (steps took 0.0 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 0.1 | STALE | STALE o | STALE ok | STALE | 0.3 | STALE |
| delete | 0.4 | STALE | STALE o | ERR [2] ok | STALE | 0.6 | 0.6 |
| rename | 0.7 | STALE | STALE o | ERR [2] ok | STALE | 0.8 | STALE |
| move | 0.9 | STALE | STALE o | ERR [2] ok | STALE | STALE | STALE |
| rename-dir | 3.1 | ERR [2] | ERR [2] o | ERR [2] ok | STALE | STALE | STALE |
| edit-inplace | 1.5 | STALE | STALE o | STALE ok | STALE | 1.9 | 1.9 |
| edit-samesize | 2.0 | STALE | STALE o | STALE ok | STALE | 2.3 | 2.3 |
| edit-tmp-rename | 2.5 | STALE | STALE o | STALE ok | STALE | 2.7 | 2.7 |

#### fuse-overlayfs, dir-cache-time 87600h; changed on the NAS disk; refresh: refresh-dirs (steps took 2.9 s, rc: {"result": {"fresh15/edit-tmp-rename.changed-by-app": "OK","fresh15/edit-tmp-rename.changed-by-app/d": "OK","fresh15/edit-tmp-rename.changed)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 2.9 | STALE | STALE o | STALE ok | STALE | 3.0 | STALE |
| delete | 3.0 | STALE | STALE o | ERR [2] ok | STALE | 3.0 | 3.0 |
| rename | 3.1 | STALE | STALE o | ERR [2] ok | STALE | 3.2 | STALE |
| move | 3.3 | STALE | STALE o | ERR [2] ok | STALE | STALE | STALE |
| rename-dir | 4.5 | ERR [2] | ERR [2] o | ERR [2] ok | STALE | STALE | STALE |
| edit-inplace | 3.5 | STALE | STALE o | STALE ok | STALE | 3.6 | 3.7 |
| edit-samesize | 3.8 | STALE | STALE o | STALE ok | STALE | 3.9 | 3.9 |
| edit-tmp-rename | 3.9 | STALE | STALE o | STALE ok | STALE | 4.1 | 4.1 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: swap (steps took 1.2 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 1.3 | STALE | STALE o | STALE ok | STALE | STALE | STALE |
| delete | 1.4 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | 1.5 | 1.5 |
| rename | 1.6 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | STALE | STALE |
| move | 1.9 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | STALE | STALE |
| rename-dir | 2.0 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | ERR [5] | ERR [5] |
| edit-inplace | 2.1 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | 2.4 | 2.4 |
| edit-samesize | 2.4 | 2.5 | 2.5 n | 2.5 ok | 2.5 | 2.5 | 2.5 |
| edit-tmp-rename | 2.5 | ERR [5] | ERR [5] E | ERR [5] ok | ERR [5] | 3.0 | 3.0 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: refresh-dirs + swap (steps took 3.7 s, rc: {"result": {"fresh17/edit-tmp-rename.changed-by-app": "OK","fresh17/edit-tmp-rename.changed-by-app/d": "OK","fresh17/edit-tmp-rename.changed)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 3.8 | 3.8 | 3.8 o | 3.9 ok | 3.9 | 3.9 | 3.9 |
| delete | 4.0 | 4.0 | 4.0 o | 4.1 ok | 4.1 | 4.1 | 4.1 |
| rename | 4.1 | 4.1 | 4.1 o | 4.2 ok | 4.2 | 4.3 | 4.3 |
| move | 4.3 | 4.4 | 4.4 o | 4.5 ok | 4.5 | 4.5 | 4.5 |
| rename-dir | 4.6 | 4.6 | 4.6 o | 4.6 ok | 4.6 | 4.7 | 4.7 |
| edit-inplace | 4.7 | 4.8 | 4.8 n | 4.8 ok | 4.8 | 4.8 | 4.8 |
| edit-samesize | 4.9 | 4.9 | 4.9 n | 4.9 ok | 4.9 | 4.9 | 4.9 |
| edit-tmp-rename | 4.9 | 5.0 | 5.0 n | 5.0 ok | 5.0 | 5.0 | 5.1 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: refresh-recursive + swap (steps took 2.0 s, rc: {"result": {"fresh18": "OK"}})

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 2.1 | 2.1 | 2.1 o | 2.1 ok | 2.2 | 2.2 | 2.2 |
| delete | 2.2 | 2.2 | 2.2 o | 2.2 ok | 2.3 | 2.3 | 2.3 |
| rename | 2.3 | 2.3 | 2.3 o | 2.4 ok | 2.4 | 2.4 | 2.4 |
| move | 2.4 | 2.4 | 2.5 o | 2.5 ok | 2.5 | 2.5 | 2.5 |
| rename-dir | 2.5 | 2.5 | 2.6 o | 2.6 ok | 2.6 | 2.6 | 2.6 |
| edit-inplace | 2.6 | 2.7 | 2.7 n | 2.7 ok | 2.7 | 2.7 | 2.7 |
| edit-samesize | 2.8 | 2.8 | 2.8 n | 2.8 ok | 2.8 | 2.8 | 2.8 |
| edit-tmp-rename | 2.9 | 2.9 | 2.9 n | 3.0 ok | 3.0 | 3.0 | 3.0 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: sighup + swap (steps took 1.0 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 1.1 | 1.1 | 1.2 o | 1.2 ok | 1.3 | 1.3 | 1.3 |
| delete | 1.4 | 1.4 | 1.4 o | 1.4 ok | 1.4 | 1.4 | 1.4 |
| rename | 1.5 | 1.5 | 1.6 o | 1.6 ok | 1.7 | 1.7 | 1.8 |
| move | 1.8 | 1.9 | 1.9 o | 1.9 ok | 2.0 | 2.0 | 2.0 |
| rename-dir | 2.1 | 2.1 | 2.1 o | 2.1 ok | 2.1 | 2.1 | 2.2 |
| edit-inplace | 2.2 | 2.2 | 2.2 o | 2.2 ok | 2.3 | 2.3 | 2.3 |
| edit-samesize | 2.3 | 2.3 | 2.3 o | 2.3 ok | 2.3 | 2.4 | 2.4 |
| edit-tmp-rename | 2.4 | 2.4 | 2.4 o | 2.5 ok | 2.5 | 2.5 | 2.5 |

#### kernel overlay, dir-cache-time 87600h; changed on the NAS disk; refresh: gen (steps took 2.5 s, new rclone mount after 1.85 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 2.6 | 2.6 | 2.6 o | 2.7 ok | 2.7 | 2.7 | 2.7 |
| delete | 2.8 | 2.8 | 2.8 o | 2.8 ok | 2.8 | 2.8 | 2.9 |
| rename | 2.9 | 2.9 | 2.9 o | 2.9 ok | 2.9 | 3.0 | 3.0 |
| move | 3.0 | 3.0 | 3.0 o | 3.0 ok | 3.1 | 3.1 | 3.1 |
| rename-dir | 3.2 | 3.2 | 3.2 o | 3.2 ok | 3.2 | 3.2 | 3.2 |
| edit-inplace | 3.2 | 3.2 | 3.3 o | 3.3 ok | 3.4 | 3.4 | 3.4 |
| edit-samesize | 3.4 | 3.4 | 3.4 o | 3.5 ok | 3.5 | 3.5 | 3.5 |
| edit-tmp-rename | 3.5 | 3.6 | 3.6 o | 3.6 ok | 3.6 | 3.6 | 3.6 |

#### kernel overlay, dir-cache-time 87600h; changed through a second rw rclone mount; refresh: gen (steps took 1.8 s, new rclone mount after 1.22 s)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 1.8 | 1.8 | 1.8 o | 1.8 ok | 1.8 | 1.9 | 1.9 |
| delete | 1.9 | 1.9 | 1.9 o | 1.9 ok | 1.9 | 1.9 | 1.9 |
| rename | 2.0 | 2.0 | 2.0 o | 2.0 ok | 2.0 | 2.0 | 2.0 |
| move | 2.1 | 2.1 | 2.1 o | 2.1 ok | 2.1 | 2.1 | 2.2 |
| rename-dir | 2.2 | 2.2 | 2.3 o | 2.3 ok | 2.3 | 2.3 | 2.3 |
| edit-inplace | 2.3 | 2.3 | 2.3 o | 2.4 ok | 2.4 | 2.4 | 2.4 |
| edit-samesize | 2.4 | 2.5 | 2.5 o | 2.5 ok | 2.5 | 2.5 | 2.5 |
| edit-tmp-rename | 2.5 | 2.5 | 2.5 o | 2.6 ok | 2.6 | 2.6 | 2.6 |

#### kernel overlay, dir-cache-time 87600h, attr-timeout 0s; changed on the NAS disk; refresh: refresh-dirs + swap (steps took 2.7 s, rc: {"result": {"fresh22/edit-tmp-rename.changed-by-app": "OK","fresh22/edit-tmp-rename.changed-by-app/d": "OK","fresh22/edit-tmp-rename.changed)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 2.7 | 2.7 | 2.8 o | 2.8 ok | 2.8 | 2.8 | 2.9 |
| delete | 2.9 | 2.9 | 2.9 o | 2.9 ok | 2.9 | 2.9 | 3.0 |
| rename | 3.0 | 3.0 | 3.0 o | 3.0 ok | 3.0 | 3.0 | 3.0 |
| move | 3.1 | 3.1 | 3.1 o | 3.1 ok | 3.1 | 3.1 | 3.1 |
| rename-dir | 3.1 | 3.2 | 3.2 o | 3.2 ok | 3.2 | 3.2 | 3.2 |
| edit-inplace | 3.2 | 3.3 | 3.3 n | 3.3 ok | 3.3 | 3.3 | 3.3 |
| edit-samesize | 3.3 | 3.3 | 3.3 n | 3.4 ok | 3.4 | 3.4 | 3.4 |
| edit-tmp-rename | 3.4 | 3.4 | 3.4 n | 3.5 ok | 3.5 | 3.5 | 3.5 |

#### kernel overlay, dir-cache-time 87600h, attr-timeout 0s; changed through a second rw rclone mount; refresh: refresh-dirs + swap (steps took 1.5 s, rc: {"result": {"fresh23/edit-tmp-rename.changed-by-app": "OK","fresh23/edit-tmp-rename.changed-by-app/d": "OK","fresh23/edit-tmp-rename.changed)

| operation | never-read | cached | held-open | dir-held-open | parent-in-upper | deleted-by-app | changed-by-app |
|---|---|---|---|---|---|---|---|
| add | 1.6 | 1.6 | 1.6 o | 1.6 ok | 1.6 | 1.6 | 1.6 |
| delete | 1.7 | 1.7 | 1.7 o | 1.7 ok | 1.7 | 1.7 | 1.7 |
| rename | 1.7 | 1.7 | 1.7 o | 1.7 ok | 1.8 | 1.8 | 1.8 |
| move | 1.8 | 1.8 | 1.9 o | 1.9 ok | 1.9 | 2.0 | 2.0 |
| rename-dir | 2.0 | 2.0 | 2.0 o | 2.0 ok | 2.0 | 2.1 | 2.1 |
| edit-inplace | 2.1 | 2.1 | 2.1 n | 2.1 ok | 2.2 | 2.2 | 2.2 |
| edit-samesize | 2.2 | 2.2 | 2.2 n | 2.3 ok | 2.3 | 2.3 | 2.3 |
| edit-tmp-rename | 2.3 | 2.4 | 2.4 n | 2.4 ok | 2.4 | 2.4 | 2.4 |

#### run 20 (gen) five more times

- 56 of 56 cells right, slowest 1.7 s
- 56 of 56 cells right, slowest 1.7 s
- 56 of 56 cells right, slowest 1.7 s
- 56 of 56 cells right, slowest 1.8 s
- 56 of 56 cells right, slowest 1.7 s

#### run 22 (refresh-dirs + swap) five more times

- 56 of 56 cells right, slowest 1.7 s
- 56 of 56 cells right, slowest 3.2 s
- 56 of 56 cells right, slowest 3.3 s
- 56 of 56 cells right, slowest 3.8 s
- 56 of 56 cells right, slowest 1.5 s
