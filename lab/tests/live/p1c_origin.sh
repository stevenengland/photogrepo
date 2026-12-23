#!/bin/bash
# Part 1c: app changed f.jpg (copied up), then the master renames f.jpg to g.jpg. What does a FRESH mount show?
set -u; cd "$(dirname "$0")"; . ../../setup/lab.env
OPT=xino=off,index=off,metacopy=off,redirect_dir=nofollow; M=$PGLAB/scratch/live-org; mkdir -p $M
try() { local n=$1 wr=$2 lo=$3 u=$4; rm -rf $NASDISK/ext4/live-org $u; mkdir -p $NASDISK/ext4/live-org $u/upper $u/work
  echo MASTER > $wr/live-org/f.jpg; m() { mount -t overlay overlay -o lowerdir=$lo/live-org,upperdir=$u/upper,workdir=$u/work,$OPT $M; }
  m; echo APP > $M/f.jpg; umount $M; mv $wr/live-org/f.jpg $wr/live-org/g.jpg; sync; echo 2 > /proc/sys/vm/drop_caches; m
  a="f=$(cat $M/f.jpg) g=$(cat $M/g.jpg)"; b="g first: $(umount $M; echo 2 > /proc/sys/vm/drop_caches; m; cat $M/g.jpg)"; umount $M
  setfattr -x trusted.overlay.origin $u/upper/f.jpg; m; echo "$n: $a | $b | after removing trusted.overlay.origin (unmounted): f=$(cat $M/f.jpg) g=$(cat $M/g.jpg)   [right: f=APP g=MASTER]"; umount $M; rm -rf $NASDISK/ext4/live-org $u; }
U=$LOCAL/ext4/live-org
try "local ext4 " $NASDISK/ext4 $NASDISK/ext4 $U; try "NFS v4 rw  " $NAS/nfs4-ext4 $NAS/nfs4-ext4 $U; try "NFS v4 ro  " $NAS/nfs4-ext4 $NAS/nfs4ro-ext4 $U; try "NFS v3     " $NAS/nfs3-ext4 $NAS/nfs3-ext4 $U; try "SMB        " $NAS/smb-ext4 $NAS/smb-ext4 $U
rmdir $M
