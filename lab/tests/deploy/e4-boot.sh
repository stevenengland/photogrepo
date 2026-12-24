#!/bin/bash
# Which restart policy keeps an app down after a boot until the service starts it?   sudo ./e4-boot.sh
C=pgb-lxc; X="incus exec $C --"; D="$X docker"; P="no on-failure unless-stopped always"
for p in $P; do $D run -d --name dep-$p --restart $p alpine:3 sleep infinity >/dev/null; $D run -d --name dep-stop-$p --init --restart $p alpine:3 sleep infinity >/dev/null; done
s() { echo "-- $1"; for p in $P; do echo "$p: $($D inspect -f '{{.State.Status}} (exit {{.State.ExitCode}})' dep-$p), clean exit on stop: $($D inspect -f '{{.State.Status}} (exit {{.State.ExitCode}})' dep-stop-$p)"; done; }
s started; $X systemctl restart docker; sleep 4; s "docker daemon restarted"
$D start dep-no dep-on-failure dep-stop-no dep-stop-on-failure >/dev/null; incus restart $C; for i in $(seq 40); do $D info >/dev/null 2>&1 && break; sleep .5; done; sleep 4; s "LXC container restarted"
for p in $P; do $D rm -f dep-$p dep-stop-$p >/dev/null; done
