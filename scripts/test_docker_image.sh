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

echo "Checking that the new pages are in the image"
docker exec "$name" sh -c '
  cd /app/bookbagofholding/data/frontend && test -f home.html &&
  file=$(find _next/static -name "*.js" | head -1) &&
  curl -sf "http://localhost:5299/frontend/$file" | grep -q .' || fail "the new pages are missing"

starts=$(docker logs "$name" 2>&1 | grep -c "Starting BookBagOfHolding..." || true)
[ "$starts" = 1 ] || fail "the application started $starts times"

wrong=$(docker exec "$name" find /config ! -user $id)
[ -z "$wrong" ] || fail "these files have the wrong owner: $wrong"

echo "Checking that the command for a forgotten password finds the database"
# As in the README. There are no users yet, so it stops before it asks for a password
answer=$(docker exec -u abc "$name" /lsiopy/bin/python3 /app/bookbagofholding/BookBagOfHolding.py \
  --datadir /config --reset-password nobody 2>&1 || true)
[[ "$answer" == *"There is no user 'nobody'"* ]] || fail "it could not reset a password: $answer"

echo "Checking the Python libraries"
docker exec "$name" /lsiopy/bin/python3 -c "
import sys, apscheduler, bcrypt, bencode, bs4, cherrypy, cherrypy_cors, cryptography, feedparser
import magic, mako, OpenSSL, rapidfuzz, rarfile, requests, rfeed, tinytag, urllib3
print('Python', sys.version.split()[0])
" || fail "a Python library is missing"

echo "Checking that it can open a compressed .rar file"
# This file is from the tests of the rarfile library
docker exec "$name" /lsiopy/bin/python3 -c "
import base64, io, rarfile
data = base64.b64decode('UmFyIRoHAQAJ78hvCwEFBwQGAQGAgIAA3vVwchwCAroABIAQtoMCoua3xYAbAQpzdGVzdDEudHh0waw3REQj+iP2l/1iU1G+TJGBQQKMwQN5'
                        'XL9Ho6otoDaT3aBYAEACANRQBHb2xH8y6p8ypcTM14PfABDoLYkcAgKNAASAELaDAqLmt8XAGwEKc3Rlc3QyLnR4dEUVCmABAAgD37f7'
                        '9vwdd1ZRAwUEAA==')
rar = rarfile.RarFile(io.BytesIO(data))
assert all(len(rar.read(f)) == f.file_size > 0 for f in rar.infolist())
" || fail "a .rar file could not be opened"

echo "Checking the programs"
docker exec "$name" sh -c 'command -v unrar && command -v gs' || fail "a program is missing"
if [ -z "${SKIP_CALIBRE:-}" ]; then
  docker exec "$name" sh -c '
    echo "A short book." > /tmp/book.txt &&
    ebook-convert /tmp/book.txt /tmp/book.epub > /tmp/convert.log 2>&1 &&
    ebook-convert /tmp/book.epub /tmp/book.mobi >> /tmp/convert.log 2>&1 &&
    test -s /tmp/book.mobi && calibredb --version || { cat /tmp/convert.log; exit 1; }' \
    || fail "Calibre could not convert a book"

  echo "Checking that the application can add a book to a Calibre library"
  docker exec -w /app/bookbagofholding "$name" /lsiopy/bin/python3 -c "
import bookbagofholding, tempfile
from bookbagofholding import calibre
bookbagofholding.SYS_ENCODING = 'UTF-8'
bookbagofholding.CONFIG.update({
    'LOGLIMIT': 500, 'IMP_CALIBREDB': 'calibredb', 'CALIBRE_USE_SERVER': 0, 'CALIBRE_LIBRARY': tempfile.mkdtemp()})
ok, message = calibre.calibreImportBook('/tmp/book.epub', 'hc:123', 'Jane Doe', 'A Test')
assert ok, message
res, err, rc = calibre.calibredb('add_custom_column', ['haveread', 'haveread', 'bool'])
assert not rc, err
res, err, rc = calibre.calibredb('set_custom', ['haveread', '1', 'true'], [])
assert not rc, err
book, = calibre.calibreList('haveread', '')
assert (book['title'], book['authors'], book['*haveread']) == ('A Test', 'Jane Doe', True), book
res, err, rc = calibre.calibredb('list', None, ['--for-machine', '--fields', 'identifiers,isbn,formats'])
assert '123' in res and 'EPUB' in res.upper(), res + err
res, err, rc = calibre.calibredb('remove', ['1'], [])
assert not rc and calibre.calibreList('', '') == [], err
" || fail "the application could not use calibredb"
fi

echo "The image works"
