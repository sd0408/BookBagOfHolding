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
Unit tests for bookbagofholding.bulkadd module.

Tests cover:
- parse_author_list() input cleaning
- start_bulk_add() validation
- mark_audiobooks_wanted() status rules
- queue_author() existing / not found handling
- bulk_add_authors() failures and audio search
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import bulkadd
from bookbagofholding.database import DBConnection


@pytest.fixture
def bulk_env(temp_db):
    """A clean job state, a test database, and a GoogleBooks key so jobs can start."""
    original_config = dict(bookbagofholding.CONFIG)
    bookbagofholding.CONFIG['GB_API'] = 'test-key'
    bookbagofholding.CONFIG['IMP_AUTOSEARCH'] = 0
    bulkadd._job.clear()
    bulkadd._job.update(bulkadd._empty_job())
    with patch('bookbagofholding.bulkadd.update_totals'):
        yield DBConnection()
    bulkadd._job.clear()
    bulkadd._job.update(bulkadd._empty_job())
    bookbagofholding.CONFIG.clear()
    bookbagofholding.CONFIG.update(original_config)


def add_author_row(db, authorid, name):
    db.action('INSERT INTO authors (AuthorID, AuthorName, Status) VALUES (?, ?, "Active")', (authorid, name))


def add_book_row(db, bookid, authorid, status='Skipped', audiostatus='Skipped'):
    db.action('INSERT INTO books (BookID, AuthorID, BookName, Status, AudioStatus) VALUES (?, ?, ?, ?, ?)',
              (bookid, authorid, 'Book %s' % bookid, status, audiostatus))


class TestParseAuthorList:

    def test_one_per_line(self):
        assert bulkadd.parse_author_list('Terry Pratchett\nNeil Gaiman') == ['Terry Pratchett', 'Neil Gaiman']

    def test_semicolons_and_windows_newlines(self):
        assert bulkadd.parse_author_list('A Author;B Author\r\nC Author') == ['A Author', 'B Author', 'C Author']

    def test_commas_are_kept_in_names(self):
        assert bulkadd.parse_author_list('Pratchett, Terry') == ['Pratchett, Terry']

    def test_strips_blanks_quotes_comments_and_whitespace(self):
        text = '\n  "Terry   Pratchett"  \n\n# my list\n\'Neil Gaiman\'\n'
        assert bulkadd.parse_author_list(text) == ['Terry Pratchett', 'Neil Gaiman']

    def test_removes_case_insensitive_duplicates(self):
        assert bulkadd.parse_author_list('Neil Gaiman\nneil gaiman\nNEIL GAIMAN') == ['Neil Gaiman']

    def test_empty_input(self):
        assert bulkadd.parse_author_list('') == []
        assert bulkadd.parse_author_list(None) == []


class TestStartBulkAdd:

    def test_rejects_empty_list(self, bulk_env):
        started, message = bulkadd.start_bulk_add('  \n ')
        assert started is False
        assert 'No author names' in message

    def test_rejects_when_no_gb_key(self, bulk_env):
        bookbagofholding.CONFIG['GB_API'] = ''
        started, message = bulkadd.start_bulk_add('Neil Gaiman')
        assert started is False
        assert 'API key' in message

    def test_rejects_too_many(self, bulk_env):
        names = '\n'.join('Author %s' % i for i in range(bulkadd.MAX_AUTHORS + 1))
        started, message = bulkadd.start_bulk_add(names)
        assert started is False
        assert 'Too many' in message

    def test_rejects_while_running(self, bulk_env):
        bulkadd._job['running'] = True
        started, message = bulkadd.start_bulk_add('Neil Gaiman')
        assert started is False
        assert 'already running' in message

    @patch('bookbagofholding.bulkadd.threading.Thread')
    def test_starts_thread_and_sets_state(self, mock_thread, bulk_env):
        started, message = bulkadd.start_bulk_add('Neil Gaiman\nTerry Pratchett')
        assert started is True
        mock_thread.assert_called_once()
        assert mock_thread.call_args.kwargs['args'] == [['Neil Gaiman', 'Terry Pratchett'], '', ()]
        status = bulkadd.get_status()
        assert status['running'] is True
        assert status['total'] == 2


class TestMarkAudiobooksWanted:

    def test_only_changes_skipped_audio_on_non_ignored_books(self, bulk_env):
        db = bulk_env
        add_author_row(db, 'a1', 'Author One')
        add_book_row(db, 'skipped', 'a1', audiostatus='Skipped')
        add_book_row(db, 'nullaudio', 'a1', audiostatus=None)
        add_book_row(db, 'have', 'a1', audiostatus='Have')
        add_book_row(db, 'open', 'a1', audiostatus='Open')
        add_book_row(db, 'snatched', 'a1', audiostatus='Snatched')
        add_book_row(db, 'audioignored', 'a1', audiostatus='Ignored')
        add_book_row(db, 'ebookignored', 'a1', status='Ignored', audiostatus='Skipped')

        changed = bulkadd.mark_wanted('a1', "AudioBook")

        assert sorted(changed) == ['nullaudio', 'skipped']
        rows = {r['BookID']: r['AudioStatus'] for r in db.select('SELECT BookID, AudioStatus FROM books')}
        assert rows['skipped'] == 'Wanted'
        assert rows['nullaudio'] == 'Wanted'
        assert rows['have'] == 'Have'
        assert rows['open'] == 'Open'
        assert rows['snatched'] == 'Snatched'
        assert rows['audioignored'] == 'Ignored'
        assert rows['ebookignored'] == 'Skipped'

    def test_only_touches_the_given_author(self, bulk_env):
        db = bulk_env
        add_author_row(db, 'a1', 'Author One')
        add_author_row(db, 'a2', 'Author Two')
        add_book_row(db, 'b1', 'a1')
        add_book_row(db, 'b2', 'a2')

        bulkadd.mark_wanted('a1', "AudioBook")

        assert db.match('SELECT AudioStatus FROM books WHERE BookID="b2"')['AudioStatus'] == 'Skipped'


class TestQueueAuthor:

    def test_nothing_is_wanted_by_default(self, bulk_env):
        add_author_row(bulk_env, 'a1', 'Neil Gaiman')
        add_book_row(bulk_env, 'b1', 'a1')
        status = bulkadd.bulk_add_authors(['Neil Gaiman'])
        assert (status['audio_wanted'], status['ebook_wanted']) == (0, 0)
        assert tuple(bulk_env.match('SELECT Status, AudioStatus FROM books')) == ('Skipped', 'Skipped')

    def test_existing_author_is_not_reloaded_but_audio_is_wanted(self, bulk_env):
        db = bulk_env
        add_author_row(db, 'a1', 'Neil Gaiman')
        add_book_row(db, 'b1', 'a1')
        with patch('bookbagofholding.bulkadd.addAuthorToDB') as mock_add:
            result, info = bulkadd.queue_author('Neil Gaiman', '', ('AudioBook',))
        mock_add.assert_not_called()
        assert result == 'existing'
        assert info['books'] == 0
        assert info['wanted'] == {'AudioBook': ['b1']}

    def test_invalid_name_is_not_found(self, bulk_env):
        with patch('bookbagofholding.bulkadd.addAuthorToDB') as mock_add:
            result, _ = bulkadd.queue_author('x')
        mock_add.assert_not_called()
        assert result == 'not_found'


class TestBulkAddAuthors:
    """Whole batches are in test_metadata_queue.py."""

    def test_one_failure_does_not_stop_the_batch(self, bulk_env):
        add_author_row(bulk_env, 'a1', 'Neil Gaiman')
        real = bulkadd.queue_author

        def flaky(name, requester, libraries):
            if name == 'Broken Author':
                raise RuntimeError('boom')
            return real(name, requester)

        with patch('bookbagofholding.bulkadd.queue_author', side_effect=flaky):
            status = bulkadd.bulk_add_authors(['Broken Author', 'Neil Gaiman'])
        assert status['not_found'] == ['Broken Author']
        assert [a['name'] for a in status['existing']] == ['Neil Gaiman']
        assert status['error'] == ''
        assert status['running'] is False

    @pytest.mark.parametrize('enabled', [0, 1])
    def test_audio_search_follows_autosearch_setting(self, bulk_env, enabled):
        bookbagofholding.CONFIG['IMP_AUTOSEARCH'] = enabled
        add_author_row(bulk_env, 'a1', 'Neil Gaiman')
        add_book_row(bulk_env, 'b1', 'a1')
        with patch.object(bookbagofholding, 'USE_NZB', return_value=1, create=True), \
                patch('bookbagofholding.importer.threading.Thread') as mock_thread:
            bulkadd.bulk_add_authors(['Neil Gaiman'], '', ('AudioBook',))
        assert mock_thread.call_count == enabled
        if enabled:
            assert mock_thread.call_args.kwargs['args'] == [[{'bookid': 'b1'}], 'AudioBook']


class TestEstimate:
    @pytest.mark.parametrize('count, used, ahead, paused, expected', [
        (0, 0, 0, False, ['']),
        (10, 0, 0, False, ['between 40 and 300 requests', '0 have been used', 'load today']),
        (100, 1, 0, False, ['between 400 and 3,000', '1 has been used', 'up to 3 more days']),
        (33, 0, 0, False, ['load today']),
        (33, 11, 0, False, ['up to 1 more day for']),
        (33, 0, 1, False, ['1 lookup is ahead', 'up to 1 more day for']),
        (10, 0, 0, True, ['up to 1 more day for'])])
    def test_estimate(self, bulk_env, count, used, ahead, paused, expected):
        from bookbagofholding import metadata_jobs
        for number in range(ahead):
            metadata_jobs.enqueue('author', str(number), 'Someone')
        with patch('bookbagofholding.gbquota.calls_today', return_value=used), \
                patch('bookbagofholding.gbquota.pause_message', return_value='Paused' if paused else ''):
            message = bulkadd.estimate(count)
        assert all(part in message for part in expected)
        assert bool(message) == bool(count)

    @pytest.mark.parametrize('token, left, expected', [
        ('x', None, ['200 requests to Hardcover', 'standard limit is 5,000', 'about 4 minutes']),
        ('x', 300, ['300 are left today', 'about 4 minutes']),
        ('x', 100, ['100 are left today', 'up to 1 more day']),
        ('', None, ['200 requests to Open Library', 'about 4 minutes'])])
    def test_other_sources(self, bulk_env, monkeypatch, token, left, expected):
        monkeypatch.setitem(bookbagofholding.CONFIG, 'SOURCE_ORDER', 'hardcover, openlibrary, google')
        monkeypatch.setitem(bookbagofholding.CONFIG, 'HC_TOKEN', token)
        with patch('bookbagofholding.metadata.hardcover.requests_left', return_value=left):
            message = bulkadd.estimate(100)
        assert all(part in message for part in expected), message


class TestBothKinds:

    def test_ebooks_are_wanted_too(self, bulk_env):
        add_author_row(bulk_env, 'a1', 'Neil Gaiman')
        add_book_row(bulk_env, 'b1', 'a1', audiostatus='Skipped')
        bulk_env.action("UPDATE books SET Status='Skipped'")
        status = bulkadd.bulk_add_authors(['Neil Gaiman'], '', ('eBook', 'AudioBook'))
        assert (status['ebook_wanted'], status['audio_wanted']) == (1, 1)
        assert bulk_env.match("SELECT Status FROM books WHERE BookID='b1'")['Status'] == 'Wanted'

    def test_only_following_gets_nothing(self, bulk_env):
        with patch('bookbagofholding.bulkadd.addAuthorToDB', return_value=1) as add, \
                patch('bookbagofholding.bulkadd.metadata_jobs.get_job', return_value={'JobKey': 'a9'}):
            assert bulkadd.queue_author('Neil Gaiman')[0] == 'queued'
        assert add.call_args[1]['bookstatus'] == add.call_args[1]['audiostatus'] == 'Skipped'
        assert not set(add.call_args[1]) & {'audio_wanted', 'ebook_wanted'}

    def test_stop_keeps_the_names_that_are_left(self, bulk_env):
        assert bulkadd.stop() is False
        add_author_row(bulk_env, 'a1', 'Neil Gaiman')
        real = bulkadd.queue_author

        def stop_after(name, requester, libraries):
            bulkadd._update(running=True)
            assert bulkadd.stop() is True
            return real(name, requester, libraries)

        with patch('bookbagofholding.bulkadd.queue_author', side_effect=stop_after):
            status = bulkadd.bulk_add_authors(['Neil Gaiman', 'Terry Pratchett'])
        assert status['stopped'] == ['Terry Pratchett'] and status['processed'] == 2
        assert status['running'] is False
