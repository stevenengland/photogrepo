N=/srv/pglab/nas/nfs4-ext4/_mt; D=/srv/pglab/nasdisk/ext4/_mt
for i in $(seq 1 40); do
  rm -rf $N; mkdir -p $N/2024/trip $N/2023
  n1=$(stat -c '%y' $N); d1=$(stat -c '%y' $D); sleep 0.05; n2=$(stat -c '%y' $N)
  [ "$n1" = "$d1" ] || echo "run $i: client saw ${n1:17:12} while server had ${d1:17:12}; client 50 ms later: ${n2:17:12}"
done; rm -rf $N; echo finished
