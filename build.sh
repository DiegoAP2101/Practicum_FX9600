#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p out-linux
# El backend de Windows se carga por reflexion; macOS/Linux usan LLRP.
find src -name '*.java' ! -name '* *' ! -name 'ZebraSource.java' -print > out-linux/sources.txt
javac --release 17 -encoding UTF-8 -d out-linux @out-linux/sources.txt
