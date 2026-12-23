#!/bin/bash
# Show the state of the lab environment: mounts, exports, listeners.
cd "$(dirname "$0")"; . ./lab.env
echo "== mounts below $PGLAB"
findmnt -rno TARGET,FSTYPE,OPTIONS | grep "^$PGLAB" | awk '{o=$3; if (length(o)>70) o=substr(o,1,70)"..."; printf "%-34s %-8s %s\n",$1,$2,o}'
echo "== NFS exports"; sudo exportfs -v 2>/dev/null | paste - - | awk '{print $1, $2, substr($3,1,90)}'
echo "== listeners of NFS/SMB/rpc (non-loopback listeners are firewalled by table inet pglab)"
sudo ss -H -ltnp | awk '$4 ~ /:(111|139|445|2049|20048|32765|32803)$/ {print $4, $6}' | sort -u
echo "== firewall"; sudo nft list table inet pglab 2>/dev/null | grep -E 'dport|iifname' | sed 's/^ *//'
