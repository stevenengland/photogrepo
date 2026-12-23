# Shared by the rclone_*.sh scripts (run them as root). Needs lab/setup/21-rclone.sh.
cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
MNT=/mnt/pglab
TREE=$NASDISK/ext4/rclone-lab             # the tree as the NAS sees it
CONF=/etc/pglab/rclone.conf
W=$LOCAL/ext4/$(basename "$0" .sh)       # write layers of the calling script
SAFE=xino=off,index=off,metacopy=off,redirect_dir=nofollow
# rcmount NAME [rclone options]: extra test mount of the NAS tree at $MNT/NAME; prints the options, sets PID_<NAME>
rcmount() { local n=$1; shift; mkdir -p "$MNT/$n"
  echo "\$ rclone mount pgnas:<tree> <mnt>/$n $*"
  rclone mount "pgnas:$TREE" "$MNT/$n" --config "$CONF" --log-file "$PGLAB/scratch/rclone-$n.log" "$@" --daemon || { echo "  mount failed"; return 1; }
  printf -v "PID_${n//-/_}" %s "$(pgrep -f "rclone mount pgnas:$TREE $MNT/$n " | head -1)"; }
rcumount() { local n; for n in "$@"; do umount "$MNT/$n" 2>/dev/null || umount -l "$MNT/$n" 2>/dev/null; rmdir "$MNT/$n" 2>/dev/null; rm -f "$PGLAB/scratch/rclone-$n.log"; done; }
ovl() { mkdir -p "$2/upper" "$2/work" "$3"; mount -t overlay overlay -o "lowerdir=$1,upperdir=$2/upper,workdir=$2/work,$SAFE" "$3"; }
# Other tests on this VM also write drop_caches. drops: how often that happened so far. locked CMD: run
# CMD while nobody else does.
drops() { awk '/^drop_slab/{print $2}' /proc/vmstat; }
LOCK=$PGLAB/scratch/caches.lock
locked() { exec 9>"$LOCK"; flock 9; "$@"; local rc=$?; flock -u 9; exec 9>&-; return $rc; }
dropc() { locked sh -c "echo ${1:-2} > /proc/sys/vm/drop_caches"; }
# sftpd PORT: a private SFTP server for one test, so that stopping it disturbs nobody. Use the mount options
# in SFTPOPT. sftpd_stop PORT / sftpd_start PORT stop (with its connections) and start it again.
sftpd() { local d=$PGLAB/scratch/sftpd-$1; mkdir -p "$d"; sed "s/:2022\$/:$1/; s#^PidFile.*#PidFile $d/pid#" /etc/pglab/sftp/sshd_config > "$d/conf"
  sed "s/:2022 /:$1 /" /etc/pglab/sftp/known_hosts > "$d/known_hosts"; SFTPOPT="--sftp-port $1 --sftp-known-hosts-file $d/known_hosts"; sftpd_start "$1"; }
sftpd_start() { /usr/sbin/sshd -f "$PGLAB/scratch/sftpd-$1/conf"; sleep .5; }
sftpd_stop() { local p c; p=$(cat "$PGLAB/scratch/sftpd-$1/pid"); for c in $(pgrep -P "$p"); do kill $(pgrep -P "$c") "$c" 2>/dev/null; done; kill "$p"; sleep .3; }
sftpd_end() { sftpd_stop "$1" 2>/dev/null; rm -rf "$PGLAB/scratch/sftpd-$1"; }
