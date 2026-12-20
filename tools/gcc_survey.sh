#!/bin/sh
# gcc_survey.sh <decomp-root> <outdir> [extra include dir]: compile every .c/.cpp of a dsd/mwcc decompilation with devkitARM GCC
# (-fsyntax-only, ARM11 target) and record the first error of each file: how far the matching C is from a GCC build.
R=$1; O=$2; X=$3; B=${DEVKITARM:-/opt/devkitpro/devkitARM}/bin
mkdir -p $O
INC="-I$R/include"; [ -n "$X" ] && INC="$INC -I$X"
for d in $(find $R/libs -type d -name include); do INC="$INC -I$d"; done
export INC O B
find $R/src $R/libs \( -name '*.c' -o -name '*.cpp' \) | sort > $O/files.txt
xargs -P8 -I{} sh -c '
  f={}; case $f in *.cpp) cc="$B/arm-none-eabi-g++ -std=gnu++03 -fpermissive";; *) cc="$B/arm-none-eabi-gcc -std=gnu99";; esac
  out=$($cc -fsyntax-only -w -march=armv6k -mfloat-abi=hard -fno-exceptions -fno-rtti -fsigned-char -DSDK_ARM9 -DSDK_CODE_ARM -DSDK_FINALROM $INC "$f" 2>&1 | grep -m1 "error")
  if [ -z "$out" ]; then echo "OK $f"; else echo "ERR $f :: $out"; fi
' < $O/files.txt > $O/result.txt 2>/dev/null
echo "files $(wc -l < $O/files.txt), ok $(grep -c "^OK" $O/result.txt), errors $(grep -c "^ERR" $O/result.txt)"
