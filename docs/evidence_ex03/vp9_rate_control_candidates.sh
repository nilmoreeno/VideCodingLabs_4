#!/bin/sh
# VP9 rate-control candidates (P2 Ex 3b): BBB 1080p 0-20 s, 2-pass, worker's
# speed options (-deadline good -cpu-used 2 -threads 8). Video bitrate only.
cd /tmp
SRC=/videos/big_buck_bunny_1080p_h264.mov
IN="-nostdin -y -loglevel error -protocol_whitelist file -ss 0 -t 20 -i $SRC -map 0:v:0 -an"
SPEED="-deadline good -cpu-used 2 -threads 8"
run() {
  name="$1"; shift
  t0=$(date +%s)
  timeout -s KILL 300 ffmpeg $IN -c:v libvpx-vp9 "$@" $SPEED -pass 1 -passlogfile /tmp/pl_$name -f null /dev/null &&
  timeout -s KILL 300 ffmpeg $IN -c:v libvpx-vp9 "$@" $SPEED -pass 2 -passlogfile /tmp/pl_$name /tmp/$name.webm
  rc=$?
  t1=$(date +%s)
  bytes=$(ffprobe -v error -select_streams v:0 -show_entries packet=size -of csv=p=0 /tmp/$name.webm | awk '{s+=$1} END{print s}')
  echo "$name exit=$rc time=$((t1-t0))s video_bytes=$bytes kbps=$(awk -v b=$bytes 'BEGIN{printf "%.1f", b*8/20/1000}') args: $*"
}
run current -b:v 1000k -minrate 1000k -maxrate 1000k
run a_bufsize -b:v 1000k -minrate 1000k -maxrate 1000k -bufsize 2000k
run b_vbr -b:v 1000k
