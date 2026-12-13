#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
fabric=2.5.16
samples=$(git -C .work/fabric-samples rev-parse HEAD 2>/dev/null || true)
pinned=5789681b4f4d24e58fa40f19a69f5496892374b6
os=$(uname -s | tr '[:upper:]' '[:lower:]')
case $(uname -m) in
  arm64 | aarch64) arch=arm64 compose=aarch64 ;;
  *) arch=amd64 compose=x86_64 ;;
esac
mkdir -p .work/bin
if [ ! -d .work/fabric-src ]; then
  git clone -q --depth 1 -b "v$fabric" https://github.com/hyperledger/fabric .work/fabric-src
fi
if [ "$samples" != "$pinned" ]; then
  git init -q .work/fabric-samples
  git -C .work/fabric-samples fetch -q --depth 1 https://github.com/hyperledger/fabric-samples "$pinned"
  git -C .work/fabric-samples checkout -q "$pinned"
fi
if [ ! -x .work/fabric-samples/bin/peer ]; then
  curl -fsSL "https://github.com/hyperledger/fabric/releases/download/v$fabric/hyperledger-fabric-$os-$arch-$fabric.tar.gz" |
    tar xz -C .work/fabric-samples bin config
fi
if [ ! -x .work/bin/docker-compose ]; then
  curl -fsSL -o .work/bin/docker-compose "https://github.com/docker/compose/releases/download/v2.39.4/docker-compose-$os-$compose"
  chmod +x .work/bin/docker-compose
fi
if [ ! -x .work/go/bin/go ]; then
  curl -fsSL "https://go.dev/dl/go1.26.12.$os-$arch.tar.gz" | tar xz -C .work
  ln -sf ../go/bin/go .work/bin/go
fi
for image in orderer peer ccenv baseos; do docker pull -q "hyperledger/fabric-$image:$fabric"; done
(cd caliper && npm ci --no-audit --no-fund)
./build.sh
