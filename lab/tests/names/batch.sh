#!/bin/bash
# soaks in parallel, 6 at a time:  ./batch.sh ROUNDS "seed:mount:xattr ..." > log
cd "$(dirname "$0")"; T=$(mktemp -d); n=$1
for j in $2; do IFS=: read -r s k x <<<"$j"; echo "$s $k $x"; done | xargs -P 6 -L 1 sh -c 'sudo timeout 280 python3 -B ./soak.py $1 '"$n"' $2 $3 > '"$T"'/$1 2>&1; echo "  [rc=$?]" >> '"$T"'/$1' _
cat "$T"/*; rm -r "$T"
