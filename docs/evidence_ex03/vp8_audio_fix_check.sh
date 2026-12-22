#!/bin/sh
# Compare VP8 2-pass at 1000k with plain vs :v-qualified -minrate/-maxrate.
# Same arguments as the worker's /video/encode (threads 2), 3 s of BBB 1080p.
set -e
cd /tmp
IN=/videos/big_buck_bunny_1080p_h264.mov
run() {  # $1 = label, $2 = minrate flag, $3 = maxrate flag
  for p in 1 2; do
    if [ $p = 1 ]; then
      ffmpeg -y -loglevel error -protocol_whitelist file -max_pixels 25000000 -ss 60 -t 3 -i $IN \
        -map 0:v:0 -an -c:v libvpx -b:v 1000k $2 1000k $3 1000k -deadline good -cpu-used 2 \
        -pass 1 -passlogfile /tmp/log_$1 -threads 2 -f null /dev/null
    else
      ffmpeg -y -loglevel error -protocol_whitelist file -max_pixels 25000000 -ss 60 -t 3 -i $IN \
        -map 0:v:0 -map '0:a:0?' -c:v libvpx -b:v 1000k $2 1000k $3 1000k -deadline good -cpu-used 2 \
        -pass 2 -passlogfile /tmp/log_$1 -threads 2 \
        -c:a libvorbis -b:a 128k -movflags +faststart -write_tmcd 0 /tmp/$1.webm
    fi
  done
  echo "== $1: file $(stat -c %s /tmp/$1.webm) bytes"
  echo "   video md5: $(ffmpeg -loglevel error -i /tmp/$1.webm -map 0:v -c copy -f md5 -)"
  echo "   audio md5: $(ffmpeg -loglevel error -i /tmp/$1.webm -map 0:a -c copy -f md5 -)"
  for t in v a; do
    bytes=$(ffprobe -v error -select_streams $t:0 -show_entries packet=size -of csv=p=0 /tmp/$1.webm | awk '{s+=$1} END {print s}')
    echo "   $t stream: $bytes bytes = $(awk -v b=$bytes 'BEGIN {printf "%.1f", b*8/3/1000}') kbps"
  done
}
run old -minrate -maxrate
run fixed -minrate:v -maxrate:v
