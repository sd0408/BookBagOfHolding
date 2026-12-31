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
Unit tests for bookbagofholding.metadata.identity module.

Tests cover:
- matching books from a source with the ones in our library
- asking an admin about the ones that might be the same
- refreshing an author from another source, without duplicates or changes to what people chose
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding import dbupgrade, importer
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata import identity, library, sources
from bookbagofholding.metadata.matching import edition_key
from bookbagofholding.metadata.record import Book, Result
from bookbagofholding.webServe import WebInterface


def book(bookid, title, **kwargs):
    return Book('hardcover', bookid, title=title, **dict({'author': 'Garth Nix', 'language': 'eng', 'date': '2001'},
                                                         **kwargs))


@pytest.fixture
def db(google):
    """ The app's own database, with an author """
    bookbagofholding.CONFIG.update({'IMP_PREFLANG': 'en, eng', 'SOURCE_ORDER': 'hardcover, google'})
    db = DBConnection()
    db.action('INSERT INTO authors (AuthorID, AuthorName, DateAdded, Status) VALUES '
              '("a1", "Garth Nix", "2020-01-01", "Active")')
    return db


def have(db, bookid, title, **columns):
    db.upsert('books', dict({'BookName': title, 'AuthorID': 'a1', 'Status': 'Skipped', 'AudioStatus': 'Skipped'},
                            **columns), {'BookID': bookid})
    identity.remember(db, bookid, bookid)


@pytest.mark.parametrize('title, other, same', [
    ('Mort. A Discworld Novel', 'Mort', True), ('Mort. Discworld Book 4', 'Mort', False),
    ('The Hobbit. Illustrated Edition', 'Hobbit', True), ('Dune. The Graphic Novel', 'Dune', False),
    ('Dune. House Atreides', 'Dune', False), ('St. Lucia', 'St', False), ('Sabriel. Book One', 'Sabriel', True)])
def test_edition_key(title, other, same):
    assert (edition_key(title) == edition_key(other)) is same


def test_edition_key_leaves_out_the_series():
    assert edition_key('Mort: Discworld 4', series='Discworld') == edition_key('Mort')


@pytest.mark.parametrize('title, isbn, new, bookids, doubt', [
    ('Sabriel', '', book('hc:1', 'Sabriel!'), ['b1'], ''),
    ('Sabriel (Old Kingdom 1)', '', book('hc:1', 'Sabriel'), ['b1'], ''),
    ('Sabriel. A Novel', '', book('hc:1', 'Sabriel'), ['b1'], ''),
    ('Old Kingdom. Sabriel', '', book('hc:1', 'Sabriel', series='The Old Kingdom'), ['b1'], ''),
    ('Sabriel. The Beginning', '0064471837', book('hc:1', 'Sabriel', isbns=['9780064471831']), ['b1'], ''),
    ('Sabriel. The Graphic Novel', '0064471837', book('hc:1', 'Sabriel', isbns=['9780064471831']), [], 'b1'),
    ('Unrelated', '0064471837', book('hc:1', 'Sabriel', isbns=['9780064471831']), [], 'b1'),
    ('Sabriel. The Beginning', '', book('hc:1', 'Sabriel'), [], 'b1'),
    ('Sabriell', '', book('hc:1', 'Sabriel'), [], 'b1'),
    ('Old Kingdom 1', '', book('hc:1', 'Old Kingdom 2'), [], ''),
    ('Sabriel Box Set', '', book('hc:1', 'Sabriel'), [], ''),
    ('Lirael', '', book('hc:1', 'Sabriel'), [], '')])
def test_match(db, title, isbn, new, bookids, doubt):
    have(db, 'b1', title, BookIsbn=isbn)
    found = identity.match(db, 'a1', [new])['hc:1']
    assert (found.bookids, found.doubt, bool(found.reason)) == (bookids, doubt, bool(doubt))


def test_two_editions_are_the_same_book(db):
    have(db, 'b1', 'Sabriel')
    have(db, 'b2', 'Sabriel (Anniversary)', BookFile='/x')
    assert set(identity.match(db, 'a1', [book('hc:1', 'Sabriel')])['hc:1'].bookids) == {'b1', 'b2'}
    for bookid in ('b1', 'b2'):
        identity.remember(db, bookid, 'hc:1')
    assert identity.known(db, 'hc:1') == ['b2', 'b1']  # the one with a file


def test_similar_book_of_the_same_source_is_another_book(db):
    """ An exact match wins, whatever the order """
    have(db, 'b1', 'The Creature')
    found = identity.match(db, 'a1', [book('hc:1', 'The Creatures'), book('hc:2', 'Creature')])
    assert found['hc:2'].bookids == ['b1']
    assert not found['hc:1'].bookids and not found['hc:1'].doubt


# REFRESHING FROM ANOTHER SOURCE ###################################

KEPT = ('BookID', 'AuthorID', 'BookName', 'Status', 'AudioStatus', 'BookFile', 'AudioFile', 'Manual', 'Requester',
        'BookLibrary')


def refresh(*books, source='hardcover', **kwargs):
    answer = Result(list(books), source=source, authorid='77')
    with patch.object(sources, 'author_books', return_value=answer) as ask:
        library.load_author_books('a1', 'Garth Nix', **kwargs)
    importer.update_totals('a1')
    return ask


@pytest.fixture
def old_library(db):
    """ From before there were source IDs """
    have(db, 'b1', 'Sabriel', Status='Open', BookFile='/books/s.epub', BookIsbn='0064471837', BookDate='1995-06-01',
         BookLang='en')
    have(db, 'b2', 'Lirael. Daughter of the Clayr', Status='Wanted', Requester='me ')
    have(db, 'b3', 'Abhorsen', Manual='1', BookDesc='Mine')
    have(db, 'b4', 'Clariel', Status='Ignored', AudioStatus='Have')
    return db


NEW = [book('hc:1', 'Sabriel', description='Good', date='1995', series='The Old Kingdom', series_num='1',
            isbn='9780000000002', rating=4.5),
       book('hc:2', 'Lirael', series='The Old Kingdom', series_num='2'),
       book('hc:3', 'Abhorsen', description='New', series='The Old Kingdom', series_num='3'),
       book('hc:4', 'Clariel'), book('hc:5', 'Goldenhand', date='2016'), book('hc:6', 'Next', date='2999')]


def test_refresh_changes_nothing_that_people_chose(old_library):
    db = old_library
    before = {row['BookID']: [row[column] for column in KEPT] for row in db.select('SELECT * FROM books')}
    for _ in range(2):
        refresh(*NEW, bookstatus='Wanted', audiostatus='Wanted', refresh=True)
        rows = {row['BookID']: row for row in db.select('SELECT * FROM books')}
        assert {bookid: [rows[bookid][column] for column in KEPT] for bookid in before} == before
        # an old book that only the new source knows isn't downloaded, but a new one is
        assert {bookid: rows[bookid]['Status'] for bookid in rows if bookid not in before} == \
            {'hc:5': 'Skipped', 'hc:6': 'Wanted'}
        sabriel = rows['b1']
        assert (sabriel['BookDesc'], sabriel['BookRate'], sabriel['SeriesDisplay']) == \
            ('Good', 4.5, 'The Old Kingdom #1')
        assert (sabriel['BookDate'], sabriel['BookIsbn'], sabriel['BookLang']) == ('1995-06-01', '0064471837', 'en')
        assert (rows['b3']['BookDesc'], rows['b3']['SeriesDisplay']) == ('Mine', 'The Old Kingdom #3')
        questions, total = identity.reviews()
        assert (total, questions[0]['BookID'], questions[0]['SourceID']) == (1, 'b2', 'hc:2')
    series = db.select('SELECT * FROM series')
    assert [(row['SeriesName'], row['Total'], row['Have']) for row in series] == [('The Old Kingdom', 2, 1)]
    dbupgrade.check_db(db)
    assert len(db.select('SELECT * FROM member')) == 2


def test_a_source_that_knows_less_does_not_remove_anything(old_library):
    refresh(book('hc:1', 'Sabriel', description='Good', rating=4))
    refresh(book('hc:1', 'Sabriel'))
    row = old_library.match('SELECT * FROM books WHERE BookID="b1"')
    assert (row['BookDesc'], row['BookRate']) == ('Good', 4)


def test_unchanged_books_cost_nothing(old_library):
    """ Only the books that changed at the source are saved, and only new covers are downloaded """
    def covers(*books):
        with patch.object(library, 'cache_img', side_effect=lambda kind, name, *_, **__: (
                'cache/book/%s.jpg' % name, True, False)) as cache_img, \
                patch.object(library, '_save_series') as save:
            refresh(*books, refresh=True)
        return cache_img.call_count, save.call_count

    def books(**changes):
        return [book('hc:1', 'Sabriel', **dict({'cover': 'http://a', 'rating': 4.21, 'readers': 5}, **changes)),
                book('hc:3', 'Abhorsen', cover='http://b'), book('hc:5', 'Goldenhand', cover='http://c')]

    covers(*books())
    assert covers(*books()) == (0, 1)  # we don't change the one that was edited by hand, but look every time
    assert covers(*books(readers=6, rating=4.22)) == (0, 1)
    assert covers(*books(description='New')) == (0, 2)
    assert covers(*books(description='New', cover='http://new')) == (1, 2)
    old_library.action('UPDATE books SET BookImg="images/nocover.png" WHERE BookID="b1"')
    assert covers(*books(description='New', cover='http://new')) == (1, 2)
    old_library.action('UPDATE books SET Manual="0" WHERE BookID="b3"')
    assert covers(*books(description='New', cover='http://new')) == (1, 1)
    assert covers(*books(description='New', cover='http://new')) == (0, 0)


def test_source_of_an_author(old_library):
    assert identity.author_source(old_library, 'a1') == 'google'
    refresh(*NEW)
    ask = refresh(*NEW)
    ask.assert_called_once_with('Garth Nix', False, 'hardcover', {'hardcover': '77'})
    ask = refresh(*NEW, first_load=True)
    assert ask.call_args.args[2] == ''


def test_book_of_a_coauthor_is_left_alone(old_library):
    old_library.action('INSERT INTO authors (AuthorID, AuthorName) VALUES ("a2", "Sean Williams")')
    old_library.action('UPDATE books SET AuthorID="a2" WHERE BookID="b1"')
    identity.remember(old_library, 'b1', 'hc:1')
    refresh(book('hc:1', 'Sabriel', description='New'))
    row = old_library.match('SELECT * FROM books WHERE BookID="b1"')
    assert (row['AuthorID'], row['BookDesc']) == ('a2', None)
    assert len(old_library.select('SELECT * FROM books')) == 4


def test_book_that_two_authors_have(db):
    db.action('INSERT INTO authors (AuthorID, AuthorName) VALUES ("a2", "Sean Williams")')
    have(db, 'b1', 'Troubletwisters')
    have(db, 'b2', 'Troubletwisters', AuthorID='a2')
    new = book('hc:1', 'Troubletwisters')
    for authorid, bookids in (('a1', ['b1']), ('a2', ['b1', 'b2'])):
        assert identity.match(db, authorid, [new])['hc:1'].bookids == bookids
        identity.remember(db, bookids[-1], 'hc:1')
    assert identity.known(db, 'hc:1') == ['b1', 'b2']
    assert identity.match(db, 'a2', [new])['hc:1'].how == 'known'


def test_find(old_library):
    for new in (book('hc:1', 'SABRIEL'), book('hc:2', 'Something Else', isbns=['9780064471831'])):
        assert identity.find(old_library, new) == 'b1'
    for new in (book('hc:3', 'Lirael'), book('hc:4', 'Sabriel', author='Someone Else')):
        assert identity.find(old_library, new) == ''


# THE PAGE FOR ADMINS ##############################################

def test_questions(db):
    for bookid, status in (('b1', 'Skipped'), ('b2', 'Open')):
        have(db, bookid, bookid, AudioStatus=status)
        for sourceid in (bookid + '1', bookid + '2'):
            identity.ask(db, book('hc:' + sourceid, sourceid), 'a1', bookid, 'Similar')
    questions, total = identity.reviews()
    assert total == 4 and [row['BookID'] for row in questions] == ['b2', 'b2', 'b1', 'b1']  # what we own is first
    assert [row['Owned'] for row in questions] == [1, 1, 0, 0]
    assert identity.question(db, 'b1', 'hc:b12')['SourceTitle'] == 'b12'
    identity.decide(identity.question(db, 'b1', 'hc:b12')['ReviewID'], identity.DIFFERENT)
    assert identity.question(db, 'b1', 'hc:b12')['SourceTitle'] == 'b11'
    assert identity.question(db, 'b3', '') == {}


@pytest.fixture
def web(old_library):
    refresh(*NEW)
    with patch('cherrypy.request') as request, patch('cherrypy.response'), \
            patch.object(WebInterface, 'is_admin', return_value=True) as admin, \
            patch.object(WebInterface, 'requester', return_value='u1'):
        request.cookie = {}
        request.method = 'POST'
        self = WebInterface()
        self.admin, self.db = admin, old_library
        yield self


@pytest.mark.parametrize('decision, status, added', [('same', None, False), ('different', 'Skipped', True)])
def test_answers(web, decision, status, added):
    assert web.getBookMatches(search='nothing')['total'] == 0
    question, = web.getBookMatches(search='lira')['books']
    with patch.object(sources, 'book', return_value=Result([NEW[1]])):
        assert web.bookMatchAction(decision, question['ReviewID'])['success']
        assert not web.bookMatchAction(decision, question['ReviewID'])['success']  # only once
        if added:
            importer.import_book('hc:2', wait=20)
    row = web.db.match('SELECT Status FROM books WHERE BookID="hc:2"')
    assert (row['Status'] if row else None) == status
    refresh(*NEW)
    assert web.getBookMatches()['total'] == 0  # we don't ask again
    assert identity.known(web.db, 'hc:2') == (['hc:2'] if added else ['b2'])
    assert web.db.match('SELECT Status, BookName FROM books WHERE BookID="b2"')['Status'] == 'Wanted'


def test_only_admins(web):
    import cherrypy
    bookbagofholding.CONFIG['OLD_PAGES'] = 'bookMatches'
    review = web.getBookMatches()['books'][0]['ReviewID']
    web.db.action('INSERT INTO users (UserID, UserName) VALUES ("u1", "u1")')  # or it shows the setup page
    assert 'matchRows' in web.bookMatches()
    web.admin.return_value = False
    with pytest.raises(cherrypy.HTTPRedirect):
        web.bookMatches()
    assert web.getBookMatches()['books'] == []
    assert not web.bookMatchAction('same', review)['success']
    web.admin.return_value = True
    assert not web.bookMatchAction('nonsense', review)['success']
    web.db.action('DELETE FROM books WHERE BookID="b2"')
    assert web.getBookMatches()['total'] == 0


def test_refreshing_300_authors_does_not_use_google(db):
    """ One request to Hardcover for each author, once we know who they are """
    from bookbagofholding import common
    db.action('DELETE FROM authors')
    bookbagofholding.CONFIG.update({'HC_TOKEN': 'x' * 30, 'SWITCH_SOURCE': 1})
    for n in range(300):
        db.action('INSERT INTO authors (AuthorID, AuthorName, Status, DateAdded) VALUES (?, ?, "Active", "2020-01-01")',
                  (str(n), 'Author %s' % n))
        db.action('INSERT INTO books (BookID, AuthorID, BookName, Status) VALUES (?, ?, ?, "Open")',
                  ('g%s' % n, str(n), 'Book %s' % n))
    asked = []

    def ask(query, **variables):
        asked.append(query)
        if 'search(' in query:
            hit = {'document': {'id': variables['q'].split()[-1], 'name': variables['q'], 'books_count': 1}}
            return {'search': {'results': {'hits': [hit]}}}
        number = variables['id']
        return {'books': [{'id': number, 'title': 'Book %s' % number, 'editions': [{'isbn_13': '9780000000002'}],
                           'contributions': [{'author_id': number, 'author': {'name': 'x'}}]}]}

    with patch('bookbagofholding.metadata.hardcover._ask', side_effect=ask), \
            patch('bookbagofholding.cache.requests.get', side_effect=AssertionError('Google was asked')) as google:
        for expected in (600, 300):
            asked.clear()
            db.action('DELETE FROM metadata_jobs')
            db.action('UPDATE authors SET DateAdded="2020-01-01"')
            common.aaUpdate(refresh=True, wait=True)
            assert len(asked) == expected
    assert not google.called
    assert [tuple(row) for row in db.select('SELECT count(*), min(Status), max(Status), count(SeriesDisplay) '
                                            'FROM books')] == [(300, 'Open', 'Open', 0)]
    assert not db.select('SELECT * FROM authors WHERE DateAdded="2020-01-01"')
