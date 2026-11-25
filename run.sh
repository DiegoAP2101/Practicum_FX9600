#!/bin/sh
set -eu
cd "$(dirname "$0")"
sh ./build.sh
exec java -cp out-linux fx9600demo.Main "$@"
