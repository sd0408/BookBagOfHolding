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
Unit tests for bookbagofholding.metadata.sources module.

Tests cover:
- the order of the sources
- asking the next source when one fails or doesn't know
- the combined state of all sources
- which source a book in the database comes from
"""

from unittest.mock import patch

import pytest

import bookbagofholding
from bookbagofholding.database import DBConnection
from bookbagofholding.metadata import identity, sources
from bookbagofholding.metadata.record import FAILED, FOUND, LIMITED, NOT_FOUND, Book, Query, Result, State

HIT = Result([Book('test', '1', description='Good')])
MISS = Result()
ERROR = Result(error='No answer')
READY = State()
UNSET = State(problem='no key', message='no key', unset=True)
REJECTED = State(problem='rejected', message='rejected')
PAUSED = State(paused_until=200, message='later')
PAUSED_LESS = State(paused_until=100, message='sooner')


class Fake:
    def __init__(self, name, answer=MISS, state=READY, prefix=''):
        self.name, self.answer, self._state, self.prefix = name, answer, state, prefix
        self.asked = 0

    def state(self):
        return self._state

    def ask(self, *args):
        self.asked += 1
        if self._state.message:
            return Result(error=self._state.message, limited=True, state=self._state)
        return self.answer

    search = author_books = book = description = ask


@pytest.fixture
def use(monkeypatch):
    """ Use these sources, in this order """
    def _use(*fakes):
        monkeypatch.setattr(sources, 'SOURCES', list(fakes))
        monkeypatch.setitem(bookbagofholding.CONFIG, 'SOURCE_ORDER', ','.join(fake.name for fake in fakes))
    return _use


def search(good=True):
    return sources.search(Query('x'), lambda books: good)


@pytest.mark.parametrize('setting, names', [
    ('hardcover, openlibrary, google', ['hardcover', 'openlibrary', 'google']),
    ('Google, hardcover, google', ['google', 'hardcover']),  # one that's left out isn't used
    ('nonsense', ['hardcover', 'openlibrary', 'google']), ('', ['hardcover', 'openlibrary', 'google'])])
def test_order(monkeypatch, setting, names):
    monkeypatch.setitem(bookbagofholding.CONFIG, 'SOURCE_ORDER', setting)
    assert [source.name for source in sources.in_order()] == names


@pytest.mark.parametrize('answers, status, asked', [
    ([HIT, HIT], FOUND, 1), ([MISS, HIT], FOUND, 2), ([ERROR, HIT], FOUND, 2),
    ([ERROR, MISS], FAILED, 2), ([MISS, ERROR], FAILED, 2), ([MISS, MISS], NOT_FOUND, 2)])
def test_search_falls_back(use, answers, status, asked):
    fakes = [Fake(str(n), answer) for n, answer in enumerate(answers)]
    use(*fakes)
    assert search().status == status
    assert sum(fake.asked for fake in fakes) == asked


def test_search_continues_until_there_is_a_good_match(use):
    use(Fake('a', HIT), Fake('b', HIT))
    assert len(search(good=False).books) == 2


@pytest.mark.parametrize('answer, state, status, asked', [
    (HIT, READY, FOUND, 1), (MISS, READY, NOT_FOUND, 1), (ERROR, READY, FAILED, 1), (HIT, UNSET, LIMITED, 0)])
def test_search_one_source(use, answer, state, status, asked):
    """ The others are never asked, not even if it has no answer """
    others = Fake('a', HIT), Fake('c', HIT)
    chosen = Fake('b', answer, state)
    use(others[0], chosen, others[1])
    assert sources.search(Query('x'), lambda books: False, 'b').status == status
    assert chosen.asked == asked and not any(other.asked for other in others)


@pytest.mark.parametrize('order, name, expected', [
    ('openlibrary, hardcover', '', 'hardcover'), ('openlibrary, hardcover', 'openlibrary', 'openlibrary'),
    ('openlibrary, hardcover', 'automatic', 'automatic'), ('openlibrary, hardcover', 'google', 'hardcover'),
    ('google, openlibrary', '', 'google'), ('google', 'automatic', 'google')])
def test_choice(monkeypatch, order, name, expected):
    """ Hardcover unless they chose another one that we use """
    monkeypatch.setitem(bookbagofholding.CONFIG, 'SOURCE_ORDER', order)
    assert sources.choice(name) == expected


@pytest.mark.parametrize('states, status, error', [
    ((UNSET, READY), NOT_FOUND, ''), ((REJECTED, READY), LIMITED, 'rejected'), ((PAUSED, READY), LIMITED, 'later'),
    ((UNSET, REJECTED), LIMITED, 'rejected'), ((UNSET, UNSET), LIMITED, 'no key')])
def test_nobody_has_set_up_a_source(use, states, status, error):
    """ That's only an error if there is no other source """
    use(*[Fake(str(n), state=state) for n, state in enumerate(states)])
    for result in (search(), sources.author_books('x') if states[0] is not PAUSED else search()):
        assert (result.status, result.error) == (status, error)


class TestAuthorBooks:
    @pytest.mark.parametrize('state, answer, asked', [
        (UNSET, MISS, 1), (REJECTED, MISS, 1), (READY, MISS, 1), (PAUSED, MISS, 0), (READY, ERROR, 0)])
    def test_next_source_is_not_asked_if_the_first_will_be_back(self, use, state, answer, asked):
        second = Fake('b', HIT)
        use(Fake('a', answer, state), second)
        result = sources.author_books('x')
        assert second.asked == asked
        assert bool(result.books) == bool(asked) and bool(result.error) != bool(asked)

    @pytest.mark.parametrize('switch, own, state, asked, source', [
        (0, 'b', READY, [0, 1, 0], 'b'), (0, 'a', READY, [1, 0, 0], 'a'), (0, 'removed', READY, [1, 0, 0], 'a'),
        (1, 'b', READY, [1, 0, 0], 'a'), (1, 'b', UNSET, [0, 1, 0], 'b'), (1, 'c', REJECTED, [0, 0, 1], 'c'),
        (1, 'a', READY, [1, 0, 0], 'a'), (1, 'removed', UNSET, [0, 1, 0], 'b')])
    def test_author_we_have(self, use, monkeypatch, switch, own, state, asked, source):
        """ We only change to the first choice, and only if that's turned on """
        monkeypatch.setitem(bookbagofholding.CONFIG, 'SWITCH_SOURCE', switch)
        fakes = [Fake('a', HIT, state), Fake('b', HIT), Fake('c', HIT)]
        use(*fakes)
        assert sources.author_books('x', own=own).source == source
        assert [fake.asked for fake in fakes if not fake._state.problem] == \
            [n for n, fake in zip(asked, fakes) if not fake._state.problem]


def test_description(use):
    """ The first one that matches and has a description """
    use(Fake('a', Result([Book('a', '1'), Book('a', '2', title='Other', description='Wrong')])), Fake('b', HIT))
    result = sources.description('x', 'y', lambda book: book.title != 'Other')
    assert [book.description for book in result.books] == ['Good']
    use(Fake('a'), Fake('b', state=PAUSED))
    assert sources.description('x', 'y', lambda book: True).error == 'later'


@pytest.mark.parametrize('states, message', [
    ([READY, READY], ''), ([PAUSED, READY], ''), ([PAUSED, PAUSED_LESS], 'sooner'), ([UNSET, PAUSED], 'later'),
    ([REJECTED], 'rejected')])
def test_state(use, states, message):
    use(*[Fake(str(n), state=state) for n, state in enumerate(states)])
    assert sources.state().message == message
    assert sources.notices() == [state.message for state in states if state not in (READY, UNSET)]


def test_source_of_a_book():
    assert [sources.source_of(bookid).name for bookid in ('hc:1', 'ol:OL1W', 'zyTCAlFPjgYC', '12345')] == \
        ['hardcover', 'openlibrary', 'google', 'google']
    assert [sources.identifier(bookid) for bookid in ('hc:1', 'ol:OL1W', 'zyT', '12345')] == \
        [('hardcover', '1'), ('openlibrary', 'OL1W'), ('google', 'zyT'), ('goodreads', '12345')]
    assert sources.main_source(['hc:1', 'x', 'hc:2']) == 'hardcover'
    assert sources.main_source([]) == ''


@pytest.mark.parametrize('switch, state, blocked', [
    (1, READY, set()), (1, PAUSED, {'google', 'hardcover', 'moved', 'new'}), (1, REJECTED, {'hardcover', 'moved'}),
    (0, PAUSED, {'hardcover', 'moved', 'new'}), (0, REJECTED, {'hardcover', 'moved'})])
def test_blocked_authors(use, temp_db, monkeypatch, switch, state, blocked):
    monkeypatch.setitem(bookbagofholding.CONFIG, 'SWITCH_SOURCE', switch)
    db = DBConnection()
    for author, books in [('google', ['x', 'y', 'hc:1']), ('hardcover', ['hc:2', 'hc:3', 'z']), ('moved', ['w']),
                          ('new', [])]:
        db.action('INSERT INTO authors (AuthorID, AuthorName) VALUES (?, ?)', (author, author))
        for book in books:
            db.action('INSERT INTO books (BookID, AuthorID) VALUES (?, ?)', (book, author))
    use(Fake('hardcover', state=state, prefix='hc:'), Fake('google'))
    identity.remember_author(db, 'moved', 'hardcover', '7')
    assert identity.blocked_authors() == blocked
