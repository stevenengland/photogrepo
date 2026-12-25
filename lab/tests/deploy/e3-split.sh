#!/bin/bash
# The apps live in their own unprivileged LXC container, the service runs outside, on the host (as it would on a Proxmox node).
# The view reaches the LXC container by mount propagation.   sudo ./e3-split.sh
cd "$(dirname "$0")"; . ./common.sh; C=pgb-lxc; X="incus exec $C --"; R=/srv/pglab/nasdisk/ext4/dep; W=/srv/pglab/local/ext4/dep; u() { $X setpriv --reuid 1000 --regid 1000 --clear-groups sh -c "$1"; }
mkdir -p $R/originals/2024 $W/work $W/views; for i in 1 2 3; do echo "photo $i, original" > $R/originals/2024/p$i.jpg; done; mount --bind $W/views $W/views; mount --make-shared $W/views
run() { REPO=/srv/pglab/nas/nfs4-ext4/dep DATA=nfs4:127.0.0.1:/srv/pglab/nasdisk-ro/ext4/dep WORK=$W/work VIEWS=$W/views APPS=a=x OWNER=1001000:1001000 FREEZE=0 PYTHONPATH=../../names:../live python3 -B svc.py; }
mkdir -p $W/views/a/view; for p in rslave private; do echo "-- device with propagation=$p"; incus config device add $C dep-$p disk source=$W/views/a path=/live-$p propagation=$p recursive=true 2>&1; done
say "first mount after the container got the directory"; run; for p in rslave private; do echo "$p: [$($X ls /live-$p/view)]"; done
say "app user in the container"; u 'cd /live-rslave/view/2024 && ls -ln | sed -n 2p && rm p1.jpg && echo delete ok; mv p2.jpg other.jpg && echo rename ok; echo new > up.jpg && echo upload ok'
say "renewal from the host, container running"; run; u 'cd /live-rslave/view/2024 && ls && cat other.jpg up.jpg'; ls $R/originals/2024 $R/trash/*/2024 | tr '\n' ' '; echo
say "container restarted"; incus restart $C; sleep 3; u 'ls /live-rslave/view/2024'; run; u 'ls /live-rslave/view/2024'
for p in rslave private; do incus config device remove $C dep-$p >/dev/null; done
umount -l $W/views/a/view; umount -l $W/views; for i in /run/master-*; do umount -l $i; rmdir $i; done; rm -rf /srv/pglab/local/ext4/dep /srv/pglab/nasdisk/ext4/dep
