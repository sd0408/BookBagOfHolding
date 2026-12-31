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
Unit tests for bookbagofholding.metadata.migrate module.

Tests cover:
- the check, which changes nothing in the library
- the update, which only changes details, and never what people chose
- pausing, resuming, rate limits, failures and undo
- the page for admins
"""

import os
import sqlite3
from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import metadata_jobs
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata import identity, migrate, sources
from bookbagofholding.metadata.record import Book, Result, State
from bookbagofholding.webServe import WebInterface

STATUSES = ('Open', 'Wanted', 'Skipped', 'Ignored', 'Have')


class Hardcover:
    """ A fake source that knows most of the books, some under a similar title """
    name = 'hardcover'
    label = 'Hardcover'
    prefix = 'hc:'
    author_requests = (2, 2)
    daily_limit = 5000

    def __init__(self):
        self.now = State()
        self.asked = []
        self.broken = ()

    def state(self):
        return self.now

    def author_books(self, name, refresh=False, authorid=''):
        self.asked.append((name, authorid))
        if self.now.message:
            return Result(error=self.now.message, limited=True, state=self.now)
        if name in self.broken:
            return Result(error='No answer', state=State())
        n = int(name.split()[-1])
        if n == 9:
            return Result()  # doesn't know them
        return Result([
            Book('hardcover', 'hc:%s1' % n, 'First Book', author=name, description='Better', rating=4.5, series='Saga',
                 series_num='1', isbn='9780000000002', cover='http://new', date='1999-02-03', language='eng'),
            Book('hardcover', 'hc:%s2' % n, 'Second Book', author=name, isbns=['9780064471831']),
            Book('hardcover', 'hc:%s3' % n, 'Third: A New Start', author=name, description='Third'),
            Book('hardcover', 'hc:%s5' % n, 'Not In The Library', author=name)], authorid=str(n))


@pytest.fixture
def source(google, monkeypatch):
    """ A library of 10 authors with 4 books each, from Google. The tests run the queue themselves """
    metadata_jobs.stop()
    for thread in [metadata_jobs._worker_thread()]:
        if thread:
            thread.join(10)
    db = DBConnection()
    for n in range(10):
        db.action('INSERT INTO authors (AuthorID, AuthorName, Status, DateAdded) VALUES (?, ?, "Active", "2024-01-01")',
                  ('a%s' % n, 'Author %s' % n))
        for number, title in enumerate(('First Book', 'Zweites Second Book', 'Third', 'Only Google Has This'), 1):
            bookid = 'g%s%s' % (n, number)
            db.upsert('books', {
                'AuthorID': 'a%s' % n, 'BookName': title, 'BookDesc': 'Old', 'BookIsbn': '0064471837' if number == 2 else '',
                'Status': STATUSES[(n + number) % 5], 'AudioStatus': STATUSES[n % 5], 'BookFile': '/books/%s' % bookid,
                'BookImg': 'cache/book/%s.jpg' % bookid, 'Manual': '1' if n == 4 else None, 'BookDate': '1999',
                'BookLang': 'en'}, {'BookID': bookid})
            identity.remember(db, bookid, bookid, 'upgrade')
    fake = Hardcover()
    monkeypatch.setattr(sources, 'SOURCES', [fake] + [one for one in sources.SOURCES if one.name == 'google'])
    bookbagofholding.CONFIG['SOURCE_ORDER'] = 'hardcover, google'
    with patch.object(bookbagofholding, 'config_write'):
        yield fake


def run(limit=500):
    while limit and metadata_jobs.run_next():
        limit -= 1


def library():
    """ Everything about the library that isn't part of the check itself """
    db = DBConnection()
    return {table: [tuple(row) for row in db.select('SELECT * FROM %s ORDER BY 1, 2, 3' % table)]
            for table in ('books', 'authors', 'series', 'member', 'book_ids')}


def kept():
    """ What must never change """
    return [tuple(row) for row in DBConnection().select(
        'SELECT BookID, AuthorID, BookName, Status, AudioStatus, BookFile, Manual, BookImg, BookLang '
        'FROM books ORDER BY BookID')]


def value(query, *args):
    return DBConnection().match(query, args)[0]


def test_check_update_and_undo(source):
    before, chosen = library(), kept()
    assert migrate.status()['step'] == ''
    assert migrate.start_update() and not library() != before  # not without a check

    assert migrate.start_check() == ''
    run()
    status = migrate.status()
    assert (status['step'], status['done'], status['failed']) == ('checked', 10, 0)
    # every book is matched or listed. "Third" is a question, and Hardcover doesn't know author 9
    assert status['books'] == {'matched': 18, 'uncertain': 9, 'unmatched': 13}
    assert library() == before
    assert bookbagofholding.CONFIG['SWITCH_SOURCE'] == 0

    # an answer counts at once
    question = identity.reviews(search='Author 1')[0][0]
    assert identity.decide(question['ReviewID'], identity.SAME) == 'hc:13'
    assert migrate.status()['books'] == {'matched': 19, 'uncertain': 8, 'unmatched': 13}

    source.asked.clear()
    assert migrate.start_update() == ''
    run()
    status = migrate.status()
    assert (status['step'], status['books']['matched']) == ('updated', 19)
    assert kept() == chosen
    assert len(source.asked) == 9 and ('Author 1', '1') in source.asked  # we know who they are now
    row = DBConnection().match('SELECT * FROM books WHERE BookID="g11"')
    assert (row['BookDesc'], row['BookRate'], row['BookDate'], row['SeriesDisplay']) == \
        ('Better', 4.5, '1999-02-03', 'Saga #1')
    assert value('SELECT BookDesc FROM books WHERE BookID="g13"') == 'Third'
    assert value('SELECT BookDesc FROM books WHERE BookID="g23"') == 'Old'
    assert value('SELECT BookDesc FROM books WHERE BookID="g41"') == 'Old'  # edited by hand
    assert value('SELECT count(*) FROM books WHERE BookID LIKE "hc:%"') == 0
    assert bookbagofholding.CONFIG['SWITCH_SOURCE'] == 1

    # undo leaves alone what happened since
    db = DBConnection()
    db.action('UPDATE books SET Status="Open", BookFile="/new" WHERE BookID="g11"')
    db.action('UPDATE books SET Manual="1", BookDesc="Mine" WHERE BookID="g21"')
    db.action('INSERT INTO books (BookID, AuthorID, BookName) VALUES ("new", "a1", "New")')
    assert migrate.undo() == ''
    assert (value('SELECT Status FROM books WHERE BookID="g11"'), value('SELECT BookFile FROM books WHERE BookID="g11"'),
            value('SELECT BookDesc FROM books WHERE BookID="g11"')) == ('Open', '/new', 'Old')
    assert value('SELECT BookDesc FROM books WHERE BookID="g21"') == 'Mine'
    old = {row[11]: row for row in before['books']}
    now = {row[11]: row for row in library()['books']}
    assert set(now) - set(old) == {'new'}
    assert [bookid for bookid in old if old[bookid] != now[bookid]] == ['g11', 'g21']
    assert bookbagofholding.CONFIG['SWITCH_SOURCE'] == 0
    assert migrate.status()['step'] == 'checked'
    # and we can do it again
    assert migrate.start_update() == ''
    run()
    assert value('SELECT BookDesc FROM books WHERE BookID="g31"') == 'Better'


def test_undo_right_away_restores_everything(source):
    before = library()
    migrate.start_check()
    run()
    migrate.start_update()
    run()
    after = library()
    assert after != before
    assert migrate.undo() == ''
    for table, rows in library().items():
        assert rows == before[table], table


def test_backup(source):
    migrate.start_check()
    run()
    with patch('shutil.disk_usage') as usage:
        usage.return_value.free = 10
        before = library()
        assert 'backup' in migrate.start_update()
    run()
    assert library() == before and migrate.status()['step'] == 'checked'
    migrate.start_update()
    backup = os.path.join(os.path.dirname(bookbagofholding.DBFILE), migrate.status()['backup'])
    assert sqlite3.connect(backup).execute('SELECT count(*) FROM books').fetchone()[0] == 40
    run()
    os.remove(backup)
    assert 'gone' in migrate.undo()


def test_pause_and_resume(source):
    migrate.start_check()
    run(3)
    assert migrate.pause() == ''
    run()
    status = migrate.status()
    assert (status['done'], status['paused'], len(source.asked)) == (3, True, 3)
    assert migrate.resume() == ''
    run()
    assert migrate.status()['step'] == 'checked'
    assert len(source.asked) == 10  # nobody twice
    migrate.start_update()
    run(2)
    assert migrate.undo() and migrate.start_check()  # not while it's running
    migrate.pause()
    assert migrate.undo() == ''
    assert not DBConnection().select('SELECT * FROM books WHERE BookDesc!="Old"')


def test_other_lookups_go_first(source):
    migrate.start_check()
    run(2)
    metadata_jobs.HANDLERS['test'] = lambda params: source.asked.append('someone')
    try:
        metadata_jobs.enqueue('test', 'x', 'x')
        run(1)
    finally:
        del metadata_jobs.HANDLERS['test']
    assert source.asked[-1] == 'someone'


def test_limits_and_failures(source):
    """ A limit or outage only makes us wait, and an author that keeps failing doesn't stop the others """
    source.broken = ('Author 2',)
    migrate.start_check()
    run(1)
    source.now = State(paused_until=9999999999, message='Later')
    run()
    status = migrate.status()
    assert (status['step'], status['done'], status['reason'], status['paused']) == ('check', 1, 'Later', False)
    assert status['held']
    source.now = State()
    assert migrate.status()['held']  # the job still waits for the time it was told
    metadata_jobs.release()
    run()
    status = migrate.status()
    assert (status['step'], status['done'], status['failed']) == ('checked', 10, 1)
    assert not status['held']
    rows, total = migrate.report('failed')
    assert (total, rows[0]['AuthorName'], rows[0]['Reason']) == (1, 'Author 2', 'No answer')
    assert source.asked.count(('Author 2', '')) == migrate.MAX_TRIES


def test_job_that_gave_up_can_be_resumed(source):
    migrate.start_check()
    DBConnection().action('UPDATE metadata_jobs SET Status="Failed", Reason="Hardcover is down"')
    status = migrate.status()
    assert (status['paused'], status['reason']) == (True, 'Hardcover is down')
    migrate.resume()
    run()
    assert migrate.status()['step'] == 'checked'


def test_cannot_start(source):
    source.now = State(problem='No token', message='No token')
    assert migrate.start_check() == migrate.status()['problem'] == 'No token'
    assert migrate.status()['held'] and not migrate.status()['reason']
    source.now = State(problem='No token', message='No token', unset=True)
    assert not migrate.status()['held']  # trying again won't help
    source.now = State()
    bookbagofholding.CONFIG['SOURCE_ORDER'] = 'google, hardcover'
    assert 'Google Books is the first' in migrate.start_check()
    bookbagofholding.CONFIG['SOURCE_ORDER'] = 'hardcover'
    migrate.start_check()
    run()
    bookbagofholding.CONFIG['SOURCE_ORDER'] = 'google'
    assert 'has changed' in migrate.start_update()


@pytest.mark.parametrize('authors, text', [(10, '1 minute.'), (300, '15 minutes'), (2000, '2 hours'), (6000, '3 days')])
def test_estimate(source, authors, text):
    assert text in migrate._estimate(authors)


def test_page(source):
    import cherrypy
    bookbagofholding.CONFIG['OLD_PAGES'] = 'libraryUpdate'
    DBConnection().action('INSERT INTO users (UserID, UserName) VALUES ("u1", "u1")')
    web = WebInterface()
    with patch('cherrypy.request') as request, patch('cherrypy.response'), \
            patch.object(WebInterface, 'is_admin', return_value=True) as admin:
        request.cookie = {}
        request.method = 'POST'
        assert 'updateActions' in web.libraryUpdate()
        assert web.libraryUpdateAction('check')['success']
        run()
        answer = web.getLibraryUpdate(show='uncertain', search='Author 3')
        assert (answer['step'], answer['total'], answer['rows'][0]['SourceTitle']) == ('checked', 1, 'Third: A New Start')
        question = answer['rows'][0]
        assert question['Reason'] and web.bookMatchAction('same', question['ReviewID'])['success']
        assert web.getLibraryUpdate(show='uncertain', search='Author 3')['total'] == 0
        assert web.getLibraryUpdate(show='matched', search='Author 3')['total'] == 3
        assert 'ReviewID' not in web.getLibraryUpdate(show='matched')['rows'][0]
        assert not web.libraryUpdateAction('pause')['success']
        assert not web.libraryUpdateAction('nonsense')['success']
        request.method = 'GET'
        assert not web.libraryUpdateAction('update')['success']
        request.method = 'POST'
        admin.return_value = False
        assert web.getLibraryUpdate() == {} and not web.libraryUpdateAction('update')['success']
        with pytest.raises(cherrypy.HTTPRedirect):
            web.libraryUpdate()
    assert migrate.status()['step'] == 'checked'
