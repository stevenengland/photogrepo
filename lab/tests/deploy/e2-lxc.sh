#!/bin/bash
# Everything in ONE unprivileged LXC container (Incus): Docker, the service container, two app containers.
# The host only mounts the master with rclone (root:root, no uid/gid/umask) and passes it in.   sudo ./e2-lxc.sh
cd "$(dirname "$0")"; . ./common.sh; C=pgb-lxc; R=/srv/pglab/nasdisk/ext4/dep; X="incus exec $C --"; D="$X docker"; M=/mnt/pglab
mkdir -p $R/originals/2024 $M/dep-ro $M/dep-rw /run/pglab-dep
for i in 1 2 3 4 5 6; do echo "photo $i, original" > $R/originals/2024/p$i.jpg; done; chown -R pglab: $R
rclone mount pgnas:$R $M/dep-ro --read-only --allow-other --dir-cache-time 87600h --attr-timeout 0s --contimeout 5s --rc --rc-addr unix:///run/pglab-dep/rc.sock --rc-no-auth --config=/etc/pglab/rclone.conf 2>/dev/null & P1=$!
rclone mount pgnas:$R $M/dep-rw --allow-other --vfs-cache-mode off --dir-cache-time 100ms --contimeout 5s $RWOPT --config=/etc/pglab/rclone.conf 2>/dev/null & P2=$!
for i in $(seq 80); do mountpoint -q $M/dep-ro && mountpoint -q $M/dep-rw && [ -S /run/pglab-dep/rc.sock ] && break; sleep .1; done
chown 1000000:1000000 /run/pglab-dep /run/pglab-dep/rc.sock
incus config device add $C depro disk source=$M/dep-ro path=/master-ro readonly=true >/dev/null; incus config device add $C deprw disk source=$M/dep-rw path=/master-rw >/dev/null; incus config device add $C deprc disk source=/run/pglab-dep path=/rc >/dev/null
$X mkdir -p /srv/dep/work /srv/dep/views /srv/dep/t; $X sh -c 'mount --bind /srv/dep/views /srv/dep/views && mount --make-shared /srv/dep/views'
for f in svc.py ../../names/names.py ../live/swapview.py; do incus file push -q $f $C/srv/dep/t/; done
$D image inspect python:3-alpine >/dev/null 2>&1 || docker save python:3-alpine | $X docker load -q
say "what the container sees: $($X uname -r), uid map $($X cat /proc/self/uid_map | tr -s ' ')"; $X ls -ln /master-ro/originals/2024 | sed -n '2p'
$D run -d --name dep-svc --cap-add SYS_ADMIN --security-opt apparmor=unconfined -v /srv/dep/t:/t:ro -v /master-rw:/repo -v /master-ro:/master:ro -v /rc:/rc -v /srv/dep/work:/work -v /srv/dep/views:/views:rshared -v /var/run/docker.sock:/var/run/docker.sock \
  -e REPO=/repo -e DATA=/master/originals -e RC=/rc/rc.sock -e WORK=/work -e VIEWS=/views -e APPS=a=dep-a,b=dep-b -e OWNER=1000:1000 -e NS=user python:3-alpine sleep infinity >/dev/null
S="$D exec dep-svc python3 -B /t/svc.py"; $S 2>&1 | tail -3
for a in a b; do $D run -d --name dep-$a --security-opt no-new-privileges --cap-drop ALL -v /srv/dep/views/$a:/live:rslave alpine:3 sleep infinity >/dev/null; done
say "apps, uid 1000 in the container"; user_actions; say "renewal by the service, apps running"; $S 2>&1 | tail -3; show
say "master on the NAS"; (cd $R && find . -type f | sort | tr '\n' ' '; cat originals/2024/p2.jpg; ls -ln originals/2024 | tail -1 | cut -c1-50)
say "somebody adds and renames files on the NAS itself"; echo "photo 9, original" > $R/originals/2024/p9.jpg; mv $R/originals/2024/p5.jpg $R/originals/2024/five.jpg; sleep .3; $S 2>&1 | tail -3; show | head -2; app dep-b 'cat /live/view/2024/p9.jpg /live/view/2024/five.jpg'
say "Docker daemon restarted inside the LXC container"; $X systemctl restart docker; sleep 3; $D ps -a --format '{{.Names}} {{.Status}}' | grep dep- ; $D start dep-svc dep-a dep-b >/dev/null; show | head -1
say "LXC container restarted: what an app sees before the service has run"; incus restart $C; for i in $(seq 40); do $D info >/dev/null 2>&1 && break; sleep .5; done; $X sh -c 'mount --bind /srv/dep/views /srv/dep/views && mount --make-shared /srv/dep/views'
$D start dep-svc dep-a >/dev/null; echo "app started first, sees: [$(app dep-a 'ls /live/view')]"; chown 1000000:1000000 /run/pglab-dep/rc.sock; $X sh -c 'sleep 0'; $D exec -e FREEZE=0 dep-svc python3 -B /t/svc.py 2>&1 | tail -2; $D start dep-b >/dev/null; show | head -2
$D rm -f dep-svc dep-a dep-b >/dev/null; $X umount -l /srv/dep/views/a/view /srv/dep/views/b/view /srv/dep/views; $X rm -rf /srv/dep
for d in depro deprw deprc; do incus config device remove $C $d >/dev/null; done; kill $P1 $P2; wait 2>/dev/null; sleep .5; rmdir $M/dep-ro $M/dep-rw; rm -rf /run/pglab-dep /srv/pglab/nasdisk/ext4/dep
