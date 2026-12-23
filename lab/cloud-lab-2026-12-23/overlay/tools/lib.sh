# shared helpers for the overlay lab
LAB=/home/claude/photogrepo-lab/overlay
T=$LAB/tools
mk_lower() { # $1 = dir ; standard synthetic archive
  local L=$1; mkdir -p $L/2024/trip $L/2023
  for f in 2024/IMG_1.jpg 2024/IMG_2.jpg 2024/IMG_3.jpg 2024/trip/a.jpg 2024/trip/b.jpg 2023/old.jpg; do
    head -c 4096 /dev/urandom > $L/$f; done
  echo "sidecar" > $L/2024/IMG_2.jpg.xmp
}
manifest() { ( cd $1 && find . -type f -print0 | sort -z | xargs -0 sha256sum; find . -printf '%p %m %s %T@ %i\n' | sort ); }
new_case() { # $1 name -> creates $C/{lower,upper,work,merged} with std lower, snapshot manifest
  C=$LAB/lab/$1; umount $C/merged 2>/dev/null; rm -rf $C; mkdir -p $C/{lower,upper,work,merged}
  mk_lower $C/lower; manifest $C/lower > $C/lower.before
}
ovm() { mount -t overlay overlay -o lowerdir=$C/lower,upperdir=$C/upper,workdir=$C/work${1:+,$1} $C/merged; }
ovu() { umount $C/merged; }
du_upper() { python3 $T/dumpupper.py $C/upper; }
lower_check() { manifest $C/lower > $C/lower.after; if cmp -s $C/lower.before $C/lower.after; then echo "LOWER: byte-identical + same mode/mtime/ino"; else echo "LOWER: CHANGED"; diff $C/lower.before $C/lower.after | head; fi; }
