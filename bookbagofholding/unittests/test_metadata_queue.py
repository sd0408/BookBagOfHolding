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
Tests for everything that goes through the metadata jobs queue, with a fake Google Books,
the real worker thread and the app's own database.

Tests cover:
- bulk adds that run out of quota, with and without a restart
- adding single authors and books
- CSV imports, library scans and wishlists
- scheduled and manual refreshes
"""

import threading
import time
from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import bulkadd, common, csvfile, importer, metadata_jobs as jobs
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata import NEVER_LOADED

NAMES = ['%s %s' % (first, last) for first in ('Alma', 'Boris', 'Clara', 'Dmitri', 'Edwina',
                                               'Felix', 'Greta', 'Hugo', 'Imogen', 'Jasper')
         for last in ('Quill', 'Vance', 'Zimmer', 'Okafor', 'Lindqvist',
                      'Bramble', 'Thorne', 'Mackenzie', 'Dupont', 'Yamada')]


def rows(query, *args):
    return DBConnection().select(query, args)


def value(query, *args):
    return DBConnection().match(query, args)[0]


def bulk_add(names, libraries=('AudioBook',)):
    """ Run a whole bulk add here, not in its own thread """
    with patch.object(bulkadd.threading, 'Thread') as thread:
        started, message = bulkadd.start_bulk_add('\n'.join(names), 'u1', libraries)
    assert started, message
    return bulkadd.bulk_add_authors(*thread.call_args.kwargs['args'])


def settle(timeout=30):
    """ Wait until the queue is empty, or held """
    deadline = time.time() + timeout
    jobs._wake.set()
    while time.time() < deadline:
        busy = value('SELECT count(*) FROM metadata_jobs WHERE Status IN ("Pending", "Running", "Waiting")')
        if not busy or (jobs.held() and not value('SELECT count(*) FROM metadata_jobs WHERE Status="Running"')):
            return
        time.sleep(0.02)
    raise AssertionError('the queue is stuck')


def restart():
    jobs.stop()
    for thread in threading.enumerate():
        if thread.name == jobs.THREAD_NAME:
            thread.join(10)
    jobs.start()


class TestBulkAdd:
    @pytest.mark.parametrize('restarted', [False, True])
    def test_100_authors_that_hit_the_limit_partway_all_finish_after_the_reset(self, google, restarted):
        google.library = {name: ['First %s' % name, 'Second %s' % name] for name in NAMES}
        google.limit = 150  # four requests each
        status = bulk_add(NAMES)
        assert 0 < len(status['added']) < 100
        assert len(status['added']) + len(status['waiting']) == 100
        assert status['not_found'] == []
        assert 'daily limit' in status['notice']
        assert value('SELECT count(*) FROM authors') == 100
        calls = google.calls
        assert calls == 151  # nothing after the first refusal

        if restarted:
            from bookbagofholding.dbupgrade import check_db
            check_db(DBConnection())
            restart()
        google.reset_quota()
        settle()
        assert value('SELECT count(*) FROM authors') == 100
        assert value('SELECT count(*) FROM books') == 200
        assert value('SELECT count(*) FROM books WHERE AudioStatus="Wanted"') == 200
        assert not rows('SELECT * FROM authors WHERE DateAdded=?', NEVER_LOADED)
        assert not rows('SELECT * FROM metadata_jobs WHERE Status!="Done"')

    def test_only_adding_authors_wants_nothing(self, google):
        bookbagofholding.CONFIG.update({'NEWAUTHOR_STATUS': 'Wanted', 'NEWAUTHOR_AUDIO': 'Wanted'})
        google.library = {'Alma Quill': ['Ink', 'Paper']}
        status = bulk_add(['Alma Quill'], ())
        assert (status['books_added'], status['audio_wanted'], status['ebook_wanted']) == (2, 0, 0)
        assert {tuple(row) for row in rows('SELECT Status, AudioStatus FROM books')} == {('Skipped', 'Skipped')}

    def test_unknown_author_is_reported_and_removed(self, google):
        google.library = {'Alma Quill': ['Ink']}
        status = bulk_add(['Alma Quill', 'Nobody Real'])
        assert [a['name'] for a in status['added']] == ['Alma Quill']
        assert status['not_found'] == ['Nobody Real']
        assert (status['books_added'], status['audio_wanted'], status['processed']) == (1, 1, 2)
        assert value('SELECT count(*) FROM authors') == 1

    def test_one_search_for_the_batch_and_one_for_each_late_author(self, google):
        google.library = {'Alma Quill': ['Ink'], 'Hugo Thorne': ['Rose'], 'Felix Vance': ['Mask']}
        google.limit = 8
        with patch.object(bulkadd, 'autosearch') as search:
            bulk_add(['Alma Quill', 'Hugo Thorne', 'Felix Vance'])
            search.assert_called_once_with(['Ink', 'Rose'], 'AudioBook')
            google.reset_quota()
            settle()
        assert search.call_args.args == (['Mask'], 'AudioBook')

    def test_short_rate_limit_does_not_end_the_batch(self, google):
        from bookbagofholding import gbquota
        google.library = {'Alma Quill': ['Ink']}
        gbquota.pause(1, 'Queries per minute')
        with patch.object(jobs, 'IDLE_WAIT', 0.1):
            status = bulk_add(['Alma Quill'])
        assert len(status['added']) == 1


class TestAuthors:
    def test_add_waits_for_the_books(self, google):
        google.library = {'Alma Quill': ['Ink']}
        name, authorid, new = importer.addAuthorNameToDB('Alma Quill', requester='u1')
        assert (name, new) == ('Alma Quill', True)
        assert value('SELECT BookName FROM books WHERE AuthorID=?', authorid) == 'Ink'
        assert value('SELECT Requester FROM metadata_jobs') == 'u1'

    def test_add_returns_and_is_finished_later_when_out_of_quota(self, google):
        google.library = {'Alma Quill': ['Ink']}
        google.limit = 0
        assert 'saved in the queue' in importer.addAuthorToDB('Alma Quill')
        assert value('SELECT count(*) FROM authors') == 1
        google.reset_quota()
        settle()
        assert value('SELECT count(*) FROM books') == 1

    def test_author_without_books_is_not_queued_when_the_worker_starts_meanwhile(self, google):
        with patch.object(importer, 'update_author_image', side_effect=lambda *_: importer.queue_unloaded_authors()):
            importer.addAuthorToDB('Alma Quill', addbooks=False)
        assert value('SELECT Status FROM authors') == 'Ignored'
        assert not rows('SELECT * FROM metadata_jobs')

    def test_deleted_author_does_not_come_back(self, google):
        google.library = {'Alma Quill': ['Ink']}
        google.limit = 0
        importer.addAuthorToDB('Alma Quill')
        DBConnection().action('DELETE FROM authors')
        google.reset_quota()
        settle()
        assert value('SELECT count(*) FROM authors') == 0

    def test_failure_keeps_the_status_and_the_old_date(self, google):
        DBConnection().action('INSERT INTO authors (AuthorID, AuthorName, Status, DateAdded) '
                              'VALUES ("a1", "Alma Quill", "Paused", "2020-01-01")')
        google.down = True
        importer.addAuthorToDB(authorid='a1', refresh=True)
        assert tuple(rows('SELECT Status, DateAdded FROM authors')[0]) == ('Paused', '2020-01-01')
        assert value('SELECT Status FROM metadata_jobs') == jobs.RETRYING

    def test_unloaded_authors_are_queued_at_startup(self, google):
        google.library = {'Alma Quill': ['Ink']}
        DBConnection().action('INSERT INTO authors (AuthorID, AuthorName, Status, DateAdded) '
                              'VALUES ("a1", "Alma Quill", "Active", ?)', (NEVER_LOADED,))
        restart()
        deadline = time.time() + 10
        while not rows('SELECT * FROM books') and time.time() < deadline:
            time.sleep(0.05)
        assert value('SELECT count(*) FROM books') == 1

    def test_update_all_and_scheduled_update(self, google):
        google.library = {'Alma Quill': ['Ink'], 'Hugo Thorne': ['Rose']}
        for name in google.library:
            DBConnection().action('INSERT INTO authors (AuthorID, AuthorName, Status, DateAdded) '
                                  'VALUES (?, ?, "Active", "2020-01-01")', (name, name))
        google.limit = 0
        assert common.authorUpdate(restart=False).startswith('Queued update')
        settle()
        assert 'daily limit' in common.authorUpdate(restart=False)
        assert common.aaUpdate() == 'Queued updates for 2 active authors'
        assert value('SELECT count(*) FROM metadata_jobs') == 2  # one joined the scheduled update
        google.reset_quota()
        settle()
        assert not rows('SELECT * FROM authors WHERE DateAdded="2020-01-01"')


class TestBooks:
    def test_only_the_book_asked_for_is_wanted(self, google):
        bookbagofholding.CONFIG.update({'NEWAUTHOR_STATUS': 'Wanted', 'NEWAUTHOR_BOOKS': 1})
        google.library = {'Alma Quill': ['Ink', 'Paper']}
        job = importer.import_book('Ink', 'Wanted', wait=True)
        assert job['Status'] == jobs.DONE
        settle()
        assert {r['BookID']: r['Status'] for r in rows('SELECT * FROM books')} == {'Ink': 'Wanted', 'Paper': 'Skipped'}

    def test_wishlist_book_keeps_its_requester_through_a_pause(self, google):
        google.library = {'Alma Quill': ['Ink']}
        google.limit = 0
        importer.import_book('Ink', 'Wanted', 'Wanted', wishlist='MyList')
        settle()
        assert not rows('SELECT * FROM books')  # no half finished book
        google.reset_quota()
        settle()
        assert tuple(rows('SELECT Status, AudioStatus, Requester, AudioRequester FROM books')[0]) == \
            ('Wanted', 'Wanted', 'MyList ', 'MyList ')

    def test_book_that_arrived_meanwhile_is_not_reset(self, google):
        google.library = {'Alma Quill': ['Ink']}
        importer.addAuthorToDB('Alma Quill')
        DBConnection().action('UPDATE books SET Status="Open", AudioStatus="Skipped"')
        importer.import_book('Ink', 'Wanted', 'Wanted', wait=True)
        assert tuple(rows('SELECT Status, AudioStatus FROM books')[0]) == ('Open', 'Wanted')

    def test_unknown_book(self, google):
        assert importer.import_book('Nope', wait=True)['Status'] == jobs.NOT_FOUND


class TestImports:
    def test_csv_rows_are_wanted_after_the_reset(self, google, tmp_path):
        google.library = {'Alma Quill': ['Ink'], 'Hugo Thorne': ['Rose']}
        folder = tmp_path / 'csv'
        folder.mkdir()
        (folder / 'wanted.csv').write_text('Author,Title\nAlma Quill,Ink\nHugo Thorne,Rose\n')
        google.limit = 4
        with patch('bookbagofholding.csvfile.csv_file', return_value=str(folder / 'wanted.csv')), \
                patch('bookbagofholding.csvfile.open', lambda name, mode: open(name), create=True):
            msg = csvfile.import_CSV(str(folder))
        assert '1 waiting to be looked up' in msg and '0 eBooks not found' in msg
        google.reset_quota()
        settle()
        assert {r['BookID']: r['Status'] for r in rows('SELECT * FROM books')} == {'Ink': 'Wanted', 'Rose': 'Wanted'}

    @pytest.mark.parametrize('known, status, unmatched', [(True, 'Open', 0), (False, None, 1)])
    def test_scanned_files_are_matched_after_the_reset(self, google, tmp_path, known, status, unmatched):
        from bookbagofholding.librarysync import LibraryScan
        google.library = {'Alma Quill': ['Ink' if known else 'Something Else Entirely']}
        library = tmp_path / 'library'
        folder = library / 'Alma Quill' / 'Ink'
        folder.mkdir(parents=True)
        (folder / 'Ink - Alma Quill.epub').write_bytes(b'x')
        bookbagofholding.CONFIG.update({'EBOOK_DIR': str(library), 'FOUND_STATUS': 'Open', 'IMP_RENAME': 0,
                                        'EBOOK_DEST_FILE': '$Title - $Author'})
        google.limit = 0
        with patch.object(bookbagofholding, 'DIRECTORY', return_value=str(library)):
            LibraryScan(str(library), 'eBook')
            assert not rows('SELECT * FROM unmatchedfiles')
            google.reset_quota()
            settle()
        assert value('SELECT count(*) FROM unmatchedfiles') == unmatched
        if status:
            assert value('SELECT Status FROM books WHERE BookID="Ink"') == status


class TestOutage:
    def test_outage_holds_the_queue_and_counts_as_a_failed_attempt(self, google):
        google.library = {name: ['Book of ' + name] for name in NAMES[:5]}
        google.down = True
        for name in NAMES[:5]:
            importer.addAuthorToDB(name, wait=False)
        settle()
        assert google.calls == 3  # then google gets a rest
        assert 'not answering' in jobs.held()
        assert [(r['Status'], r['Attempts']) for r in rows('SELECT * FROM metadata_jobs ORDER BY JobID')] == \
            [(jobs.RETRYING, 1), (jobs.RETRYING, 1)] + [(jobs.PENDING, 0)] * 3
        google.down = False
        google.reset_quota()
        DBConnection().action('UPDATE metadata_jobs SET NextTry=0')
        settle()
        jobs._wake.set()
        time.sleep(0.5)
        assert value('SELECT count(*) FROM books') == 5
