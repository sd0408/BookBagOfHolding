#  This file is part of Bookbag of Holding.
#  Bookbag of Holding is free software':'you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#  Bookbag of Holding is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#  You should have received a copy of the GNU General Public License
#  along with Bookbag of Holding.  If not, see <http://www.gnu.org/licenses/>.

"""
Unit tests for bookbagofholding.metadata.cleanup module.

Tests cover:
- which unmatched books are in the library folders, and which are only protected
- refusing to work with folders that look wrong
- deleting, not adding deleted books again, and undo
- the page for admins
"""

import os
import threading
from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata import cleanup, identity, library, migrate, sources
from bookbagofholding.metadata.record import Book, Result
from bookbagofholding.webServe import WebInterface

TABLES = ('authors', 'books', 'book_ids', 'member', 'library_check_books', 'failedsearch', 'author_ids')


@pytest.fixture
def folders(google, tmp_path, monkeypatch):
    """ Library folders, and a finished Library Update """
    for setting, name in (('EBOOK_DIR', 'ebooks'), ('AUDIO_DIR', 'audio')):
        (tmp_path / name).mkdir()
        bookbagofholding.CONFIG[setting] = str(tmp_path / name)
    monkeypatch.setattr(bookbagofholding, 'EBOOK_UPDATE', 0)
    monkeypatch.setattr(bookbagofholding, 'AUDIO_UPDATE', 0)
    db = DBConnection()
    db.upsert('library_update', {'Step': 'updated', 'Source': 'hardcover'}, {'ID': 1})
    author('Jane Doe')
    add('good', 'A Matched Book', outcome='matched', Status='Open', BookFile=make('ebooks/Jane Doe/Good/Good.epub'))
    return tmp_path


def make(name):
    path = os.path.join(os.path.dirname(bookbagofholding.CONFIG['EBOOK_DIR']), name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write('x')
    return path


def author(name):
    DBConnection().action('INSERT INTO authors (AuthorID, AuthorName, Status, DateAdded) VALUES (?, ?, "Active", '
                          '"2024-01-01")', (name, name))


def add(bookid, title, by='Jane Doe', outcome='unmatched', **columns):
    db = DBConnection()
    db.upsert('books', dict({'AuthorID': by, 'BookName': title, 'Status': 'Skipped', 'AudioStatus': 'Skipped'},
                            **columns), {'BookID': bookid})
    identity.remember(db, bookid, bookid, 'upgrade')
    if outcome:
        db.upsert('library_check_books', {'AuthorID': by, 'Outcome': outcome}, {'BookID': bookid})


def run(step, groups=''):
    error = cleanup.start(step, groups)
    for thread in threading.enumerate():
        if thread.name == 'LIBRARYCLEANUP':
            thread.join(30)
    return error or cleanup.status()['error']


def groups():
    return {row['BookID']: row['Category'] for row in DBConnection().select('SELECT * FROM cleanup_books')}


def there():
    return {row['BookID'] for row in DBConnection().select('SELECT BookID FROM books')}


def library_rows():
    db = DBConnection()
    return {table: sorted(map(repr, (tuple(row) for row in db.select('SELECT * FROM %s' % table)))) for table in TABLES}


def test_groups(folders):
    add('file', 'Has File', BookFile=make('ebooks/Jane Doe/Has File/x.epub'))
    add('audio', 'Has Audio', AudioFile=make('audio/Jane Doe/Has Audio/01.mp3'))
    make('audio/Jane Doe/Has Audio/02.mp3')
    add('copy', 'Has Audio (Unabridged)')  # the file is linked to the other one
    add('snatched', 'On Its Way', Status='Snatched')
    add('folder', 'The Loose Book')
    make('ebooks/Jane Doe/Loose Book, The Loose Book/whatever.epub')
    add('spelling', 'Colours of Autumn')
    make('ebooks/Doe, Jane - Colors of Autumn.mobi')
    add('scanned', 'Hidden Title')
    make('ebooks/unsorted/zz9.pdf')
    DBConnection().action('INSERT INTO unmatchedfiles (FileID, FilePath, ExtractedAuthor, ExtractedTitle, Status) VALUES '
                          '("1", ?, "Jane Doe", "Hidden Title", "Unmatched")', (str(folders / 'ebooks/unsorted/zz9.pdf'),))
    add('gone', 'Lost File', Status='Open', BookFile='/nowhere/lost.epub')
    add('owned', 'Marked Owned', AudioStatus='Have')
    add('manual', 'Edited', Manual='1')
    add('reading', 'To Read')
    DBConnection().action('INSERT INTO users (UserID, UserName, ToRead) VALUES ("u", "u", "x, reading")')
    author('John Unknown')
    add('unknown', 'Something', by='John Unknown')
    add('wanted', 'Wanted One', Status='Wanted', AudioStatus='Wanted')
    add('skipped', 'Notebook')
    make('ebooks/Jane Doe/Notebook/notes.txt')  # not a book
    make('ebooks/Someone Else/The Notebook Murders.epub')
    add('uncertain', 'Unsure', outcome='uncertain')
    DBConnection().action('INSERT INTO book_reviews (SourceID, BookID, AuthorID) VALUES ("hc:9", "uncertain", "Jane Doe")')
    add('later', 'Matched Later')
    identity.remember(DBConnection(), 'later', 'hc:8', 'title')
    add('new', 'Never Checked', outcome='')
    before = library_rows()

    assert run('check') == ''
    assert groups() == {
        'file': 'file', 'audio': 'file', 'snatched': 'file', 'folder': 'similar', 'spelling': 'similar',
        'scanned': 'similar', 'gone': 'chosen', 'owned': 'chosen', 'manual': 'chosen', 'reading': 'chosen',
        'unknown': 'author', 'wanted': 'missing', 'skipped': 'missing', 'copy': 'missing'}
    assert library_rows() == before
    assert cleanup.status()['groups'] == {'file': 3, 'similar': 3, 'chosen': 4, 'author': 1, 'missing': 3}
    rows, total = cleanup.report('similar', 'hidden')
    assert (total, rows[0]['Note'].endswith('zz9.pdf')) == (1, True)

    assert run('delete', 'missing,file,nonsense') == ''
    assert cleanup.status()['message'] == 'Deleted 3 books.'
    assert {'file', 'audio', 'snatched', 'unknown', 'manual', 'uncertain', 'later', 'new', 'good'} <= there()
    assert not {'wanted', 'skipped', 'copy'} & there()
    assert os.path.isfile(str(folders / 'audio/Jane Doe/Has Audio/02.mp3'))


@pytest.mark.parametrize('title, name, found', [
    ('It', 'Jane Doe/It.epub', True),
    ('It', 'Jane Doe/It Ends.epub', True),  # rather keep one too many
    ('It', 'Jane Doe/Bitter.epub', False),
    ('Dune. The Graphic Novel', 'Jane Doe/Dune.epub', True),
    ('Dune Messiah', 'Jane Doe/Dune.epub', False),
    ('Jane Doe', 'Jane Doe/Other.epub', False),
    ("The Devil's Own", 'Jane Doe - The Devils Own (2001).epub', True),
    ('Été', 'Jane Doe/Ete.epub', True),
    ('Winter', 'Someone Else/Winter.epub', True),
    ('Winter', 'Someone Else/Winter Is Here.epub', False)])
def test_names(folders, title, name, found):
    add('x', title)
    make('ebooks/' + name)
    assert run('check') == ''
    assert groups()['x'] == ('similar' if found else 'missing')


def test_wrong_folders(folders):
    add('x', 'Notebook')
    bookbagofholding.CONFIG['EBOOK_DIR'] = str(folders / 'unmounted')
    assert 'can not be found' in run('check')
    (folders / 'unmounted').mkdir()
    DBConnection().action('UPDATE books SET BookFile="/gone/good.epub" WHERE BookID="good"')
    assert 'Only 0 of the 1' in run('check')
    bookbagofholding.CONFIG['EBOOK_DIR'] = ''
    assert 'not in Settings' in run('check')
    DBConnection().action('UPDATE books SET BookFile="", Status="Skipped"')
    bookbagofholding.CONFIG['AUDIO_DIR'] = ''
    assert 'Set the eBook' in run('check')
    assert groups() == {}


def test_unreadable_folder(folders):
    add('x', 'Notebook')

    def walk(folder, onerror):
        onerror(PermissionError(13, 'no', folder + '/' + name))
        return iter(())

    with patch('os.walk', walk):
        name = 'Jane'
        assert 'can not be read' in run('check')
        name = '#recycle'
        assert run('check') == ''


def test_folder_goes_away_before_deleting(folders):
    add('x', 'Notebook')
    run('check')
    os.rename(str(folders / 'ebooks'), str(folders / 'away'))
    assert 'can not be found' in run('delete', 'missing')
    assert 'x' in there()


def test_delete_looks_again(folders):
    for bookid in ('arrived', 'kept', 'changed', 'plain', 'late'):
        add(bookid, 'Book ' + bookid)
    run('check')
    make('ebooks/Jane Doe/Book arrived.epub')
    assert cleanup.keep('kept', True) == '' and cleanup.keep('nonsense', True)
    DBConnection().action('UPDATE books SET Manual="1" WHERE BookID="changed"')
    backup = migrate._backup

    def slow(myDB, reason):
        identity.remember(DBConnection(), 'late', 'hc:1', 'title')
        return backup(myDB, reason)

    with patch.object(migrate, '_backup', slow):
        assert run('delete', 'missing') == ''
    assert there() == {'good', 'arrived', 'kept', 'changed', 'late'}
    run('check')
    assert cleanup.status()['kept']['missing'] == 1  # still
    assert run('delete', 'missing') == '' and 'kept' in there()
    cleanup.keep('kept', False)
    run('delete', 'missing')
    assert 'kept' not in there()


def test_no_backup_no_delete(folders):
    add('x', 'Notebook')
    run('check')
    with patch.object(migrate, '_backup', side_effect=OSError('full')):
        assert 'backup' in run('delete', 'missing')
    assert 'x' in there()


def test_undo(folders):
    author('John Unknown')
    add('u1', 'One', by='John Unknown')
    identity.remember_author(DBConnection(), 'John Unknown', 'google', 'g')
    add('x', 'Notebook', Requester='me ')
    db = DBConnection()
    db.action('INSERT INTO series (SeriesID, SeriesName) VALUES (1, "S")')
    db.action('INSERT INTO member (SeriesID, BookID) VALUES (1, "x")')
    db.action('INSERT INTO failedsearch (BookID, Library) VALUES ("x", "eBook")')
    for authorid in ('Jane Doe', 'John Unknown'):
        cleanup.update_totals(authorid)
    run('check')
    before = library_rows()
    assert run('delete', 'missing,author') == ''
    assert there() == {'good'}
    db.action('DELETE FROM authors WHERE TotalBooks=0')  # as check_db does
    assert cleanup.status()['undo'] == 2
    assert run('undo') == ''
    assert library_rows() == before
    assert groups() == {'x': 'missing', 'u1': 'author'}
    assert 'nothing to undo' in run('undo')


def test_deleted_books_stay_away(folders):
    add('g1', 'Notebook')
    add('g2', 'Some Story')
    run('check')
    run('delete', 'missing')
    books = [Book('google', 'g1', 'Notebook', author='Jane Doe', language='en'),
             Book('google', 'g3', 'The Notebook', author='Jane Doe', language='en'),
             Book('google', 'g4', 'Brand New', author='Jane Doe', language='en'),
             Book('hardcover', 'hc:5', 'Some Story', author='Jane Doe', language='en')]
    with patch.object(sources, 'author_books', return_value=Result(books)):
        library.load_author_books('Jane Doe', 'Jane Doe', refresh=True)
        assert there() == {'good', 'g4', 'hc:5'}
        # someone wants it after all
        with patch.object(sources, 'book', return_value=Result(books[:1])):
            assert library.add_book('g1').saved_as == 'g1'
        assert not DBConnection().match('SELECT * FROM deleted_books WHERE BookID="g1"')
        # or adds the author again
        DBConnection().action('DELETE FROM books')
        library.load_author_books('Jane Doe', 'Jane Doe', first_load=True)
        assert 'g1' in there()


def test_cannot_start(folders, monkeypatch):
    assert 'Choose' in run('delete', 'file')
    monkeypatch.setattr(bookbagofholding, 'EBOOK_UPDATE', 1)
    assert 'scan' in run('check')
    monkeypatch.setattr(bookbagofholding, 'EBOOK_UPDATE', 0)
    for step, text in (('update', 'busy'), ('', 'first')):
        DBConnection().action('UPDATE library_update SET Step=?', (step,))
        assert text in run('check')


def test_page(folders):
    import cherrypy
    bookbagofholding.CONFIG['OLD_PAGES'] = 'libraryCleanup'
    add('x', 'Notebook')
    DBConnection().action('INSERT INTO users (UserID, UserName) VALUES ("u1", "u1")')
    web = WebInterface()
    with patch('cherrypy.request') as request, patch('cherrypy.response'), \
            patch.object(WebInterface, 'is_admin', return_value=True) as admin:
        request.cookie = {}
        request.method = 'POST'
        assert 'cleanupActions' in web.libraryCleanup()
        with patch.object(cleanup, 'start', return_value='') as start:
            assert web.libraryCleanupAction('delete', groups='missing')['success']
            start.assert_called_once_with('delete', 'missing')
        run('check')
        answer = web.getLibraryCleanup(search='note')
        assert (answer['total'], answer['rows'][0]['BookID'], answer['step']) == (1, 'x', '')
        assert web.libraryCleanupAction('keep', bookid='x')['success']
        assert not web.libraryCleanupAction('nonsense')['success']
        request.method = 'GET'
        assert not web.libraryCleanupAction('delete', groups='missing')['success']
        request.method = 'POST'
        admin.return_value = False
        assert web.getLibraryCleanup() == {} and not web.libraryCleanupAction('delete', groups='missing')['success']
        with pytest.raises(cherrypy.HTTPRedirect):
            web.libraryCleanup()
    assert 'x' in there()
