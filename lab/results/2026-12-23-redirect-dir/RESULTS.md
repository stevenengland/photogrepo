# redirect_dir: may apps rename master directories? (23.12.2026)

Kernel 7.0.0-56, Immich v4.0.1, PhotoPrism 261029. Reconciler under test: the prototype as of commit
b546818 (hashes in `r3-reconciler.log`). Scripts: `lab/tests/redirect-dir/`.

| Log | Content |
|---|---|
| `r1-overlay.log` | 20 action sequences and 7 changes of the master underneath, `on` versus `nofollow`, lower on ext4, NFS v4.2, SMB; `userxattr` |
| `r2-lxc.log` | the same option in an unprivileged LXC container |
| `r3-reconciler.log` | the prototype on every write layer, a reference handling, effect on the second app |
| `r4-apps.log` | PhotoPrism with `on`, a switch back to `nofollow`, restore of both apps |

## Verdict

**Leave it off (`nofollow`) for now.** The kernel side works. The reconciler prototype is not safe with it, it
cannot be used in an unprivileged container, and once a write layer contains a redirect the option cannot
be switched back without the app losing state. Turning it on is possible later under these conditions:

1. the reconciler follows the five rules below and has tests for them;
2. the view is mounted by Docker or the host with `trusted.*` xattrs, not with `userxattr`;
3. a check refuses to mount a write layer that contains redirects with any option other than `on`.

## Plain overlay

- `on`: all 20 sequences (rename, nested, twice, back, across parents, into a new directory, swap, delete,
  change and add inside, new directory at the old name, delete the old parent) look exactly like the same
  sequence on a normal directory, also after a remount. Results on NFS v4.2 and SMB are identical to ext4.
- What a rename leaves in the write layer: a whiteout at the old name and a directory with
  `trusted.overlay.redirect` at the new one (`05` for the same parent, `/2023/05` across parents). No file is copied.
- `nofollow`: every rename of a master directory returns EXDEV, nothing is written.

| A write layer with redirects, mounted later with | Result |
|---|---|
| `on`, `follow`, `off` | correct view (`off` only because this kernel has `redirect_always_follow=Y`) |
| `nofollow` | mount succeeds; the renamed directory gives "Operation not permitted", its files are missing |
| `nofollow`, directory moved into a new directory | mount succeeds; the directory is **empty, without an error** |

| Master changed between two mounts, after the app renamed `05` to `05-new` | View |
|---|---|
| file added to or deleted from `05` | follows in `05-new` |
| `05` renamed to `05-new` as well, renamed otherwise, removed, or its parent renamed | `05-new` is **empty, without an error**; a renamed directory shows up under its new master name if that is not `05-new` |
| a directory `05-new` added to the master | its files are hidden |

## Unprivileged container

`userxattr` and `redirect_dir=on` exclude each other (`overlayfs: conflicting options`), on the host and in
the container. Without `userxattr` the mount in the container fails with the same message. A view the host mounts
with `on` and passes in works, also for uid 1000 in the container.

## Reconciler prototype

The suspicion is confirmed, and there are worse cases. Nothing was lost for good in any case: files ended in
`trash/`. Reproduce one with `sudo python3 rd.py recon <lower> <upper> <reconciler dir> --case <name>`.

| # | Case | What the prototype does | Severity |
|---|---|---|---|
| 1 | `rename-add-inside`, `rename-file-inside` | after the new file is taken in, the now empty redirect directory is pruned; the whiteout at the old name remains and a later cycle **trashes the whole directory** the app only renamed | wrong delete |
| 2 | `rename-out-then-delete-parent` | the directory moved out first is **trashed with its old parent** in the first cycle | wrong delete |
| 3 | `rename-new-dir-at-old` | the opaque directory counts as a delete: originals the app still shows are **trashed**, the renamed directory then gives "Stale file handle" | wrong delete |
| 4 | `rename-delete-inside`, `rename-deldir-inside`, `delete-then-rename` | whiteout removed, original not trashed, **no journal entry**: the deleted photo comes back | lost delete |
| 5 | `swap-two-dirs` | both redirects pruned, the renames are undone without a message | lost rename |
| 6 | 14 of the 20 sequences | `expect` does not know redirects, so the listing check of `cycle.sh` fails and the apps stay stopped. In cases 1 and 2 the check passes and does **not** catch the damage | blocks the cycle |

Also with `nofollow`, when a tool answers EXDEV with copy and delete (`mv` does):

| # | Case | What the prototype does |
|---|---|---|
| 7 | `copy-mv` | classified as `rename_dir` and skipped in every cycle. So `rename_dir` **does** occur with the option off, unlike the block D notes say |
| 8 | `copy-mv-add-inside`, `-delete-inside`, `-change-inside` | trashes the originals, skips the renames because their source is gone, takes the copies in one cycle later. Content is kept, but the photos are missing from the master (and so from the other app) for one cycle |

Smallest correct handling (checked by `rd.py ref`: 20 of 20 sequences correct for each policy, a second run
finds nothing to do; the code is a test aid, not a proposal for the product):

1. Translate every write-layer path below a redirect to the master path it stands for (`lower_path`) and use
   that for trash and ingest.
2. A whiteout or opaque directory never deletes files that are still shown through a redirect whose source is
   at or below it.
3. The marker stays as long as it hides such a source.
4. A new file goes to the master path that shows up at the app's path. If that path is taken (new directory at
   the old name, renames kept private), it stays in the write layer and is reported.
5. Never prune a directory that carries a redirect. `expect` has to follow redirects too.

For case 8: carry out renames before the `delete_dir` they come from, or leave `files_moved_elsewhere` out of the trash
step (the classifier already reports the list). Case 8's fix was not run.

## How it combines with question 6

- **Renames stay private to the app** (master unchanged): fits `on` well. The rename costs no space and the
  app keeps its directory. Price: the redirect stays for good, so conditions 1 to 3 hold for good, a
  later rename of that directory by photogrepo has to update the redirect in every write layer, and
  uploads into a new directory at the old name cannot reach the master.
- **Renames are applied to the master:** the write layer is clean after each cycle, so `nofollow` can come back. But the
  other app's entries stay at the old path: in the test its sidecar was orphaned and a file it had
  deleted came back. Files change their path for every photo in the directory, and block D showed that a new
  path is a new asset in Immich. Not run with Immich for a directory.

## The apps

- **PhotoPrism, `on`:** WebDAV MOVE of `2023/06`, `2025/06` and the parent `2022` returned 201 (403 with `nofollow`).
  After an index 127 files had a new path, all with the same photo uid; album, person, favourite, edits kept.
  Automatic titles changed to the new directory name ("Renamed / 2023") and a folder album was added.
  Delete and upload inside, a container restart and a new mount all worked. Master unchanged.
- **Switch back to `nofollow` with that write layer:** the container starts normally. The next index with cleanup
  removed 124 photos; the album was empty, the person had no files. With `on` again and another
  index the photos came back with **new uids**: album, favourite, edited title and caption stayed lost.
- **Immich** has no function that renames directories. In its server code `rename` is called for single files only
  (storage template, generated files, database backup), and the storage template skips external
  assets. Read from the code in the container, not tried with `on`.

## State afterwards

Both stacks were put back from the copy made at the start, with the committed compose files (`nofollow`). State of
both apps, all photo uids, both write layers and the master digest are identical to the start; the open
conflict on `IMG_0140.jpg` is untouched. The copy was deleted.

## Not run

- The reconciler on the PhotoPrism write layer with redirects (classifier only), because the lab master was off limits.
- A second app on the same renamed directory with real Immich, NFS v3 and rclone as lower, xfs and btrfs as upper.
- NFS and SMB used one read-write mount for lower and changes; stale caches of a separate read-only mount are
  covered in block A, not here.
