#!/bin/bash
# Starts a Docker image the way a new installation would, and checks that it works.
# Usage: scripts/test_docker_image.sh IMAGE
# Set SKIP_CALIBRE=1 to test an image that was built without Calibre.
set -euo pipefail

image="$1"
name="bookbag-test-$$"
# An id that no user in the image has, so files with the wrong owner are noticed
id=1234

cleanup() { docker rm -f -v "$name" > /dev/null 2>&1 || true; }
trap cleanup EXIT
fail() {
  echo "FAILED: $1"
  docker logs "$name" 2>&1 | tail -50
  exit 1
}

docker run -d --name "$name" -e PUID=$id -e PGID=$id "$image" > /dev/null

ready=""
echo "Waiting for the web interface"
for _ in $(seq 60); do
  docker exec "$name" curl -sfL http://localhost:5299/home 2> /dev/null | grep -q "Initial Setup" && ready=1 && break
  sleep 2
done
[ -n "$ready" ] || fail "the setup page did not appear"

starts=$(docker logs "$name" 2>&1 | grep -c "Starting BookBagOfHolding..." || true)
[ "$starts" = 1 ] || fail "the application started $starts times"

wrong=$(docker exec "$name" find /config ! -user $id)
[ -z "$wrong" ] || fail "these files have the wrong owner: $wrong"

echo "Checking the Python libraries"
docker exec "$name" /lsiopy/bin/python3 -c "
import sys, apscheduler, bcrypt, bencode, bs4, cherrypy, cherrypy_cors, cryptography, feedparser, fuzzywuzzy
import Levenshtein, magic, mako, OpenSSL, requests, rfeed, tinytag, urllib3
from unrar import rarfile
print('Python', sys.version.split()[0])
" || fail "a Python library is missing"

echo "Checking the programs"
docker exec "$name" sh -c 'command -v unrar && command -v gs' || fail "a program is missing"
if [ -z "${SKIP_CALIBRE:-}" ]; then
  docker exec "$name" sh -c '
    echo "A short book." > /tmp/book.txt &&
    ebook-convert /tmp/book.txt /tmp/book.epub > /tmp/convert.log 2>&1 &&
    ebook-convert /tmp/book.epub /tmp/book.mobi >> /tmp/convert.log 2>&1 &&
    test -s /tmp/book.mobi && calibredb --version || { cat /tmp/convert.log; exit 1; }' \
    || fail "Calibre could not convert a book"
fi

echo "The image works"
