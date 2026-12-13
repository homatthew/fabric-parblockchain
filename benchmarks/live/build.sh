#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
src=.work/fabric-src
go_in_docker() {
  docker run --rm -v "$PWD/$src:/src" -v fabric-bench-go:/go -v fabric-bench-cache:/root/.cache -w /src \
    -e CGO_ENABLED=0 golang:1.26 go "$@"
}
image() {
  go_in_docker build -buildvcs=false -o "/src/build/$2/$1" "./cmd/$1"
  printf 'FROM hyperledger/fabric-%s:2.5.16\nCOPY %s /usr/local/bin/%s\n' "$1" "$1" "$1" |
    docker build -q -t "fabric-bench-$1:$2" -f - "$src/build/$2" 2>/dev/null
}
git -C "$src" reset -q --hard
git -C "$src" clean -fdq -e build
image orderer stock
image peer stock
git -C "$src" apply ../../fabric-v2.5.16.patch
go_in_docker test -skip 'TestRegistrar_RemoveChannel/remove_channel_fails' ./orderer/common/blockcutter ./orderer/common/multichannel ./core/endorser ./internal/pkg/gateway | grep -E '^(ok|FAIL|---)'
image orderer patched
image peer patched
