#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Bookbag of Holding is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with Bookbag of Holding.  If not, see <http://www.gnu.org/licenses/>.


"""
Starts Bookbag of Holding with an empty data folder, adds a few books, and signs in with a browser.
"""

import contextlib
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit
from xml.sax.saxutils import escape

import pytest
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
USERNAME, PASSWORD = 'tester', 'browser-tests'
AUTHORS = 3
BOOKS_PER_AUTHOR = 5
MENU = '#sidebar, nav[aria-label=Main]'  # of the old and the new pages


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Indexer(BaseHTTPRequestHandler):
    """ A search provider that has two releases of every book, and a bad one """
    def do_GET(self):
        address = urlsplit(self.path)
        if address.path.startswith('/get/'):
            answer = '<nzb/>'
        else:
            query = parse_qs(address.query).get('q', [''])[0]
            answer = '<rss><channel>%s</channel></rss>' % ''.join(
                '<item><title>%s</title><link>http://%s/get/%s</link><pubDate>Tue, 01 Dec 2026 10:00:00 +0000</pubDate>'
                '<enclosure url="http://%s/get/%s" length="%s"/><category>7020</category></item>'
                % (escape(title), self.headers['Host'], quote(title), self.headers['Host'], quote(title), size)
                for title, size in ((query + ' epub', 6500000), (query + ' pdf', 7900000), ('Something else', 5000)))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(answer.encode())

    def log_message(self, *args):
        pass


# The titles of the test books have digits, which lowers the score of a release. Without an interval, Bookbag doesn't
# search by itself and change the books while the tests run
CONFIG = """[General]
match_ratio = 60
ebook_dir = %s
audio_dir = %s
[SearchScan]
search_bookinterval = 0
[USENET]
nzb_downloader_blackhole = 1
nzb_blackholedir = %s
[Newznab0]
dispname = Test indexer
enabled = 1
host = http://127.0.0.1:%s
api = x
"""


def add_library(dbfile, folder):
    """ The books have both kinds of status, so that every table has something to show """
    with sqlite3.connect(dbfile) as db:
        for a in range(AUTHORS):
            db.execute("INSERT INTO authors (AuthorID, AuthorName, Status, HaveBooks, TotalBooks, UnignoredBooks) "
                       "VALUES (?, ?, 'Active', ?, ?, ?)",
                       ('author%s' % a, 'Author Number%s' % a, BOOKS_PER_AUTHOR, BOOKS_PER_AUTHOR, BOOKS_PER_AUTHOR))
            for b in range(BOOKS_PER_AUTHOR):
                status = 'Open' if b % 2 else 'Wanted'
                db.execute("INSERT INTO books (BookID, AuthorID, BookName, BookLang, BookDate, BookAdded, BookRate, "
                           "BookImg, Status, AudioStatus, BookSub, BookLink, WorkPage, BookGenre, SeriesDisplay) "
                           "VALUES (?, ?, ?, 'en', '2020', '2026-01-01', 4, 'images/nocover.png', ?, ?, "
                           "'', '', '', '', '')",
                           ('book%s-%s' % (a, b), 'author%s' % a, 'Story %s of %s' % (b, a), status, status))
        for bookid, status, result in (('book1-4', 'Failed', 'The files did not unpack'), ('book2-1', 'Processed', '/x.epub')):
            db.execute("INSERT INTO wanted (BookID, NZBurl, NZBtitle, NZBdate, NZBprov, Status, NZBsize, AuxInfo, NZBmode, "
                       "Source, DownloadID, DLResult) VALUES (?, ?, 'An older release', '2026-12-28 21:14:00', 'An indexer', "
                       "?, '6.5', 'eBook', 'nzb', 'BLACKHOLE', 'x', ?)", (bookid, 'http://x/' + bookid, status, result))
        # what the pages of Review and Maintenance are about
        db.execute("INSERT INTO book_reviews (SourceID, BookID, AuthorID, Title, Subtitle, BookDate, Reason, Link) VALUES "
                   "('hc:71', 'book2-3', 'author2', 'Story 3 of 2 (Restored Text)', '', '2012', 'The titles are the same.', "
                   "'https://example.com/71'), ('hc:72', 'book2-4', 'author2', 'Story 4 of 2. A Novel', '', '2013', "
                   "'The titles are the same up to the subtitle.', '')")
        for number, title in ((1, 'Stry 2 of 1'), (2, 'zz9')):
            path = os.path.join(folder, 'unsorted', '%s.epub' % title)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w') as file:
                file.write('x' * 1500)
            db.execute("INSERT INTO unmatchedfiles (FileID, FilePath, FileName, FileSize, LibraryType, ExtractedAuthor, "
                       "ExtractedTitle, Status, DateAdded, ScanCount) VALUES (?, ?, ?, 1500, 'eBook', ?, ?, 'Unmatched', "
                       "'2026-12-28 10:00:00', 1)", ('file%s' % number, path, title + '.epub',
                                                     'Number1' if number == 1 else '', title if number == 1 else ''))
        db.execute("INSERT OR REPLACE INTO library_update (ID, Step, Paused, Source, Backup, Started, Finished) "
                   "VALUES (1, 'checked', 0, 'hardcover', '', 1, 2)")
        for bookid, outcome, title in (('book0-0', 'matched', 'Story 0 of 0'), ('book0-2', 'unmatched', ''),
                                       ('book0-4', 'unmatched', ''), ('book0-3', 'unmatched', '')):
            db.execute("INSERT INTO library_check_books (BookID, AuthorID, Outcome, SourceID, SourceTitle) VALUES "
                       "(?, 'author0', ?, '', ?)", (bookid, outcome, title))
    db.close()


@pytest.fixture(scope='module')
def server(tmp_path_factory):
    """ The address of a running copy of the application """
    datadir = tmp_path_factory.mktemp('data')
    port = free_port()
    address = 'http://127.0.0.1:%s/' % port
    # The application can't reach the internet, so the tests don't depend on other sites or use anyone's quota
    env = dict(os.environ, NO_PROXY='127.0.0.1', no_proxy='127.0.0.1')
    for name in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy'):
        env[name] = 'http://127.0.0.1:9'
    indexer = ThreadingHTTPServer(('127.0.0.1', 0), Indexer)
    threading.Thread(target=indexer.serve_forever, daemon=True).start()
    (datadir / 'nzb').mkdir()
    (datadir / 'ebooks').mkdir()
    (datadir / 'audiobooks').mkdir()
    (datadir / 'config.ini').write_text(CONFIG % (
        datadir / 'ebooks', datadir / 'audiobooks', datadir / 'nzb', indexer.server_port))
    output = datadir / 'output.txt'
    with open(output, 'w') as log:
        process = subprocess.Popen([sys.executable, 'BookBagOfHolding.py', '--nolaunch', '--port', str(port),
                                    '--datadir', str(datadir), '--config', str(datadir / 'config.ini')],
                                   cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        for _ in range(60):
            try:
                # The web server starts first, and shows another page until the new database is ready
                page = opener.open(address + 'home', timeout=5).read()
                if ((b'Initial Setup' in page or b'First setup' in page) and
                        'Database updated to version' in output.read_text()):
                    break
            except OSError:
                pass
            if process.poll() is not None:
                break
            time.sleep(0.5)
        else:
            process.kill()
            process.wait()
        if process.poll() is not None:
            pytest.fail('The application did not start:\n' + output.read_text())
        add_library(str(datadir / 'bookbagofholding.db'), str(datadir / 'ebooks'))
        yield address
    finally:
        indexer.shutdown()
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
        # a restart from the web interface starts another process, in the same group
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)


@pytest.fixture(scope='module')
def context(server):
    """ A browser that is signed in as the admin, and that doesn't load anything from other sites """
    with sync_playwright() as playwright:
        # BROWSER_PATH uses a browser that is already installed, instead of the one from Playwright
        browser = playwright.chromium.launch(executable_path=os.environ.get('BROWSER_PATH'))
        context = browser.new_context()
        context.set_default_timeout(10000)
        context.route(lambda url: not url.startswith(server), lambda route: route.abort())
        # test_entry_pages.py uses the new pages for this
        context.add_cookies([{'name': 'bookbag_pages', 'value': 'setup-old.signIn-old', 'url': server}])
        page = context.new_page()
        page.goto(server + 'setup')
        page.fill('#username', USERNAME)
        page.fill('#password', PASSWORD)
        page.fill('#password2', PASSWORD)
        page.fill('#hc_token', 'not-a-real-token')
        page.click('button[type=submit]')
        page.get_by_text('Your admin account has been created').wait_for()
        page.goto(server + 'home')
        page.fill('#username', USERNAME)
        page.fill('#password', PASSWORD)
        page.click('button[type=submit]')
        page.locator(MENU).first.wait_for()
        page.close()
        context.clear_cookies(name='bookbag_pages')
        yield context
        browser.close()


@pytest.fixture
def page(context):
    """ A new tab, with a list of the problems that happened in it """
    page = context.new_page()
    page.problems = []
    page.on('pageerror', lambda e: page.problems.append(str(e)))
    # DataTables reports a failed request in an alert
    page.on('dialog', lambda d: (page.problems.append(d.message), d.dismiss()))
    page.on('response', lambda r: page.problems.append('%s %s' % (r.status, r.url)) if r.status >= 500 else None)
    yield page
    page.close()
