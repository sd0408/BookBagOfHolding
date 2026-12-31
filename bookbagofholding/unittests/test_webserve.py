#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests old addresses, and what apps and feed readers ask for. The pages and their data have tests of their own.
"""

import base64
import xml.etree.ElementTree as ElementTree

import pytest

import bookbagofholding
from bookbagofholding.database import DBConnection
from bookbagofholding.unittests.test_web_access import PASSWORD
from bookbagofholding.unittests.test_web_books import add_files, site  # noqa: F401

ROOT = 'http://books'
ATOM = '{http://www.w3.org/2005/Atom}'
FRIEND = {'HTTP_AUTHORIZATION': 'Basic ' + base64.b64encode(('friend:' + PASSWORD).encode()).decode()}


@pytest.mark.parametrize('old, new', [
    ('', 'home'), ('audio', 'books?audiobook=have'), ('audioWall', 'books?audiobook=have'), ('bookWall', 'books'),
    ('openBook?bookid=hc:1&library=eBook', 'book?BookID=hc%3A1'), ('openBook', 'books'), ('pageVersions', 'config'),
    ('switchPage?page=authorPage&version=old&AuthorID=hc:1', 'authorPage?AuthorID=hc%3A1'),
    ('restart', 'maintenance?ask=restart'), ('shutdown', 'maintenance?ask=shutdown')])
def test_old_addresses(site, old, new):  # noqa: F811
    answer = site.get('/' + old, 'admin')
    assert (answer['status'], answer['headers']['Location']) == (303, 'http://books/' + new)


def test_an_old_address_only_leads_to_pages(site):  # noqa: F811
    assert site.get('/switchPage?page=//evil.example&version=new', 'admin')['status'] == 404


# OPDS #############################################################


@pytest.fixture
def opds(site):  # noqa: F811
    bookbagofholding.CONFIG.update({'OPDS_ENABLED': 1, 'OPDS_AUTHENTICATION': 0, 'OPDS_PAGE': 30, 'HTTP_ROOT': '',
                                    'OPDS_METAINFO': 1, 'HTTPS_ENABLED': 0})
    myDB = DBConnection()
    myDB.action("UPDATE authors SET HaveBooks=1, AuthorImg='images/nophoto.png'")
    myDB.action("UPDATE books SET BookName='War & \x0bPeace <1>', BookDesc='A \"good\" & old <b>book</b>', "
                "BookImg='cache/book/b1.jpg' WHERE BookID='b1'")
    add_files(site)
    DBConnection().action("UPDATE books SET AudioLibrary='2026-03-01' WHERE BookID='b1'")

    def feed(query=''):
        answer = site.get('/opds' + query, **FRIEND)
        assert answer['status'] == 200 and answer['headers']['Content-Type'].startswith('application/atom+xml'), answer
        return ElementTree.fromstring(answer['body'])
    return feed


def entries(feed):
    return [entry.find(ATOM + 'title').text for entry in feed.iter(ATOM + 'entry')]


def test_every_list_in_the_catalog(opds, site):  # noqa: F811
    """ Follows all links, like someone who looks around in an app """
    todo, seen = [ROOT + '/opds'], set()
    while todo:
        address = todo.pop()
        if address in seen or 'search' in address:
            continue
        seen.add(address)
        for link in opds(address.replace(ROOT + '/opds', '')).iter(ATOM + 'link'):
            assert link.get('href').startswith(ROOT), link.attrib
            if 'opds-catalog' in link.get('type'):
                todo.append(link.get('href').split('#')[0])
    assert len(seen) > 5


def test_a_book_in_the_catalog(opds, site):  # noqa: F811
    feed = opds('?cmd=Author&authorid=a1')
    assert 'War & Peace <1>' in entries(feed)[0]
    entry = next(feed.iter(ATOM + 'entry'))
    assert 'A "good" & old' in entry.find(ATOM + 'content').text
    links = {link.get('rel'): link.get('href') for link in entry.iter(ATOM + 'link')}
    assert links['http://opds-spec.org/image'] == ROOT + '/cache/book/b1.jpg'
    assert site.get(links['http://opds-spec.org/acquisition'].replace(ROOT, ''), **FRIEND)['body'] in ('EPUB', 'PDF')


@pytest.mark.parametrize('address', ['?cmd=Authors', '?cmd=RecentBooks', '?cmd=RecentAudio', '?cmd=Genres',
                                     '?cmd=Author&authorid=a1'])
def test_a_search_is_not_sql(opds, address):
    assert len(entries(opds(address))) > 0
    assert entries(opds(address + "&query=%27%20OR%201%3D1%20--%20")) == []
    assert entries(opds(address + "&query=nothing-like-this")) == []


def test_a_wrong_address_in_the_catalog(opds, site):  # noqa: F811
    for query in ('?cmd=Author&authorid=x', '?cmd=%3Cb%3E', '?cmd=Serve&bookid=x'):
        assert '<b>' not in site.get('/opds' + query, **FRIEND)['body']


def test_covers(opds):
    from bookbagofholding.opds import OPDS
    catalog = OPDS()
    assert catalog._picture('https://x/a.jpg?b=1&c="') == 'https://x/a.jpg?b=1&amp;c=&quot;'
    assert catalog._picture(None) == ''


# FEEDS ############################################################


def test_rss_feed(site):  # noqa: F811
    add_files(site)
    DBConnection().action("UPDATE books SET BookLibrary='2026-03-01 10:00:00' WHERE BookID='b1'")
    answer = site.get('/rssFeed?type=eBook&limit=5.xml', 'friend')
    feed = ElementTree.fromstring(answer['body'])
    item, = feed.iter('item')
    file = site.get(item.find('link').text.replace('http://books', ''))
    assert file['status'] == 200 and file['body'] in ('EPUB', 'PDF')
    assert feed.find('channel/link').text == 'http://books/books'
