#!/bin/bash
# Evidence collection T1-T10 (verbose; raw output goes to logs/). Not the PASS/FAIL script.
. /home/claude/photogrepo-lab/overlay/tools/lib.sh
r() { echo "\$ $*"; eval "$*" 2>&1; }
M() { echo '$C/merged'; }
big() { head -c 52428800 /dev/urandom > $C/lower/big.bin; manifest $C/lower > $C/lower.before; }
pyx() { python3 -c "$1" 2>&1; }

t1() { new_case t1; ovm; cd $C
  r "rm merged/2024/IMG_1.jpg"; r "ls -la merged/2024"; r "python3 $T/dumpupper.py upper"; r "ls -la work work/work"
  cd /; ovu; lower_check; }

t2() { new_case t2; ovm; cd $C
  r "echo NEWCONTENT > merged/2024/IMG_1.jpg   # truncate+write"
  r "echo APPEND >> merged/2024/IMG_2.jpg       # append in place"
  r "python3 $T/dumpupper.py upper"
  r "cmp <(head -c 4096 upper/2024/IMG_2.jpg) lower/2024/IMG_2.jpg && echo 'upper copy = lower bytes + appended tail'; tail -c 7 upper/2024/IMG_2.jpg"
  cd /; ovu; lower_check; }

t3() { for op in "chmod 600" "touch -d 2020-01-01" "setfattr"; do
    new_case t3; big; ovm; cd $C; sync; echo 3 > /proc/sys/vm/drop_caches
    echo "--- metadata op on 50 MB lower file: $op"
    if [ "$op" = setfattr ]; then r "time python3 -c \"import os; os.setxattr('merged/big.bin','user.rating',b'5')\""
    else r "time $op merged/big.bin"; fi
    r "python3 $T/dumpupper.py upper"; r "du -k upper/big.bin"
    r "cmp upper/big.bin lower/big.bin && echo 'upper copy content == lower content'"
    cd /; ovu; lower_check; done
  echo "--- same with -o metacopy=on (information only; NOT refresh-safe per kernel docs)"
  new_case t3; big; ovm metacopy=on; cd $C; grep " $C/merged " /proc/mounts | grep -o 'metacopy=[a-z]*\|redirect_dir=[a-z]*'
  r "time chmod 600 merged/big.bin"; r "python3 $T/dumpupper.py upper"; r "du -k upper/big.bin"
  cd /; ovu; lower_check; }

t4() { new_case t4; big; ovm; cd $C
  r "python3 -c \"import os; os.rename('merged/2024/IMG_1.jpg','merged/2024/IMG_1_renamed.jpg'); print('rename(2) within dir OK')\""
  r "python3 -c \"import os; os.rename('merged/2024/IMG_2.jpg','merged/2023/IMG_2.jpg'); print('rename(2) across dirs OK')\""
  r "time python3 -c \"import os; os.rename('merged/big.bin','merged/2023/big.bin'); print('rename(2) of 50 MB file OK')\""
  r "python3 $T/dumpupper.py upper"
  r "cmp upper/2024/IMG_1_renamed.jpg lower/2024/IMG_1.jpg && echo 'renamed upper file is a full byte copy of the lower file'"
  cd /; ovu; lower_check; }

t5() { new_case t5; ovm; cd $C
  echo "--- default (redirect_dir=$(cat /sys/module/overlay/parameters/redirect_dir))"
  r "python3 -c \"import os; os.rename('merged/2024/trip','merged/2024/trip_renamed')\""
  r "strace -f -e trace=rename,renameat,renameat2 mv merged/2024/trip merged/2024/trip_renamed 2>&1 | tail -5 || mv -v merged/2024/trip merged/2024/trip_renamed"
  [ -d merged/2024/trip_renamed ] || r "mv -v merged/2024/trip merged/2024/trip_renamed"
  r "ls -la merged/2024 merged/2024/trip_renamed"
  r "python3 $T/dumpupper.py upper"
  cd /; ovu; lower_check
  echo "--- with -o redirect_dir=on"
  new_case t5r; ovm redirect_dir=on; cd $C; grep " $C/merged " /proc/mounts | grep -o 'redirect_dir=[a-z]*'
  r "python3 -c \"import os; os.rename('merged/2024/trip','merged/2024/trip_renamed'); print('rename(2) of directory OK')\""
  r "ls -la merged/2024/trip_renamed"
  r "python3 $T/dumpupper.py upper"
  cd /; ovu; lower_check; }

t6() { new_case t6; ovm; cd $C
  r "head -c 3000 /dev/urandom > merged/2024/NEW_1.jpg"
  r "echo '<xmp/>' > merged/2024/IMG_1.jpg.xmp      # sidecar next to a lower file"
  r "mkdir merged/2025 && echo x > merged/2025/first.jpg"
  r "mkdir -p merged/2024/trip/sub"
  r "python3 $T/dumpupper.py upper"
  cd /; ovu; lower_check; }

t7() { new_case t7; ovm; cd $C
  r "rm -r merged/2024/trip"; r "ls -la merged/2024"; r "python3 $T/dumpupper.py upper"
  cd /; ovu; lower_check
  echo "--- variant: delete only SOME files then rmdir fails / delete all children but keep dir"
  new_case t7b; ovm; cd $C
  r "rm merged/2024/trip/a.jpg merged/2024/trip/b.jpg"; r "python3 $T/dumpupper.py upper"
  r "rmdir merged/2024/trip"; r "python3 $T/dumpupper.py upper"
  cd /; ovu; lower_check; }

t8() { new_case t8; ovm; cd $C
  r "rm merged/2024/IMG_1.jpg && echo RECREATED > merged/2024/IMG_1.jpg"
  r "rm -r merged/2024/trip && mkdir merged/2024/trip && echo n > merged/2024/trip/new.jpg"
  r "ls -la merged/2024/trip"
  r "python3 $T/dumpupper.py upper"
  cd /; ovu; lower_check; }

t9() { new_case t9; ovm; cd $C
  r "python3 -c \"open('merged/2024/IMG_1.jpg','rb').read()\"   # read-only open"
  r "python3 $T/dumpupper.py upper"
  r "python3 -c \"open('merged/2024/IMG_1.jpg','r+b').close()\"  # O_RDWR, no write"
  r "python3 $T/dumpupper.py upper"
  r "cmp upper/2024/IMG_1.jpg lower/2024/IMG_1.jpg && echo 'copy-up content identical to lower'"
  r "stat -c 'lower mtime=%y' lower/2024/IMG_1.jpg; stat -c 'upper mtime=%y' upper/2024/IMG_1.jpg"
  cd /; ovu; lower_check; }

"$@"
