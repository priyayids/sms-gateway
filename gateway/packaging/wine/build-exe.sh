#!/bin/bash
# Build ../deploy/sms-gateway.exe on Linux with Wine in Docker. Run from the repository root.
# Usage: build-exe.sh [commit or tree, default HEAD] [output folder, default deploy]
# The exe works without a Windows PC, but Wine isn't Windows: test it on real Windows.
set -e
W=$(mktemp -d); mkdir -p "$W/src" "$W/out"
git archive "${1:-HEAD}" gateway | tar -x -C "$W/src"
(cd gateway && uv export --frozen --no-dev --group build --no-hashes --no-emit-project -q -o "$W/req.txt")
cp gateway/packaging/wine/build.sh gateway/packaging/wine/smoke.sh "$W/"
docker build -q -t smsgw-wine-build gateway/packaging/wine
docker run --rm -v "$W:/work" smsgw-wine-build bash -c 'bash /work/build.sh && timeout 300 bash /work/smoke.sh'
O="${2:-deploy}"; mkdir -p "$O"
cp "$W/out/sms-gateway.exe" "$O/"
echo "Done: $O/sms-gateway.exe"
