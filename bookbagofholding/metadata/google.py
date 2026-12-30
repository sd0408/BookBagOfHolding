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


# example

"""
The Google Books source. gbquota.py keeps track of its daily quota.
"""

import re
import time
from urllib.parse import quote, quote_plus, urlencode

import bookbagofholding
from bookbagofholding import gbquota, logger
from bookbagofholding.cache import gb_json_request
from bookbagofholding.formatter import plural, unaccented_str
from bookbagofholding.metadata.record import Book, Result, State
from fuzzywuzzy import fuzz

URL = 'https://www.googleapis.com/books/v1/volumes'

# Google returns at most 20 items per page whatever maxResults says, so these cap
# the number of api hits per query rather than the number of results
GB_PAGE_LIMIT = 15  # pages per query when fetching all books by an author
GB_SEARCH_PAGE_LIMIT = 5  # pages per query for a search
# requests to fetch all books by an author, from two queries. The last page is usually an empty one
AUTHOR_REQUESTS = (4, 2 * GB_PAGE_LIMIT)

NO_ANSWER = 'Google Books did not answer. Please try again later.'


def normalise_author(name):
    """ Lowercase unaccented name with punctuation as spaces, so "J.K. Rowling" matches "J. K. Rowling" """
    name = re.sub(r'[^\w\s]', ' ', unaccented_str(name).lower())
    return ' '.join(name.split())


def author_matches(item, authorname):
    """ True if any of the authors of a volume is a close match for authorname """
    wanted = normalise_author(authorname)
    for author in item.get('volumeInfo', {}).get('authors', []):
        if fuzz.ratio(normalise_author(author), wanted) >= 90:
            return True
    return False


class GoogleBooks:
    name = 'google'
    label = 'Google Books'

    def state(self):
        problem = gbquota.key_problem()
        return State(problem=problem, paused_until=gbquota.paused_until(), outage=gbquota.is_outage(),
                     message=problem or gbquota.pause_message())

    def search(self, query):
        """ Search for an isbn, or as plain text for anything else """
        # Google Books stopped answering inauthor: and intitle: queries in late September 2026
        # (they return no results), so search with plain text and let the fuzzy matching rank
        # the results. isbn: is broken too, but plain text isbn searches find nothing either,
        # so keep using it in case Google restores it.
        if query.isbn:
            q = quote('isbn:' + query.isbn)
        else:
            text = query.text
            if query.title and query.author:
                text = '%s %s' % (query.title.split(' (')[0], query.author)  # without any series info
            q = quote_plus(text.replace('"', '').strip())
        items, hits, failed = self._get_items(q, max_pages=GB_SEARCH_PAGE_LIMIT)
        return self._result(items, hits, failed)

    def author_books(self, authorname, refresh=False):
        """ All the books by an author.
            Google Books stopped answering inauthor: queries in late September 2026, so search
            for the name as plain text, both as a phrase and unquoted as neither finds everything,
            and keep only volumes with a matching author as plain text also finds books about them
        """
        name = unaccented_str(authorname)  # google doesnt like accents in author names
        results = []
        seen = set()
        requests = 0
        any_failed = False
        for q in (quote_plus('"%s"' % name), quote_plus(name)):
            items, hits, failed = self._get_items(q, use_cache=not refresh)
            requests += hits
            any_failed = any_failed or failed
            for item in items:
                if item.get('id') not in seen and author_matches(item, authorname):
                    seen.add(item.get('id'))
                    results.append(item)
        return self._result(results, requests, any_failed)

    def book(self, bookid):
        """ A single book by its Google Books ID """
        key = bookbagofholding.CONFIG['GB_API']
        if not key:
            logger.warn('No GoogleBooks API key, check config')
        item, in_cache = gb_json_request('%s/%s?key=%s' % (URL, bookid, key))
        return self._result([item] if item else [], 0 if in_cache else 1, item is None)

    def description(self, author, title):
        """ Result with a book that has a description, if there's a close match for author and title """
        params = {}
        if bookbagofholding.CONFIG['GB_API']:
            params['key'] = bookbagofholding.CONFIG['GB_API']
        if len(bookbagofholding.CONFIG['GB_COUNTRY'] or '') == 2:
            params['country'] = bookbagofholding.CONFIG['GB_COUNTRY']
        url = '%s?q=%s' % (URL, quote_plus('%s %s' % (title, author)))
        if params:
            url += '&' + urlencode(params)
        answer, in_cache = gb_json_request(url)
        if answer and not in_cache:
            time.sleep(1)
        result = self._result((answer or {}).get('items', []), 0 if in_cache else 1, answer is None)
        result.books = [book for book in result.books if book.description != Book.description and
                        fuzz.token_set_ratio(book.title, title) > 98 and
                        fuzz.token_set_ratio(book.author, author) > 80][:1]
        return result

    def _result(self, items, requests, failed):
        result = Result([to_book(item) for item in items if item.get('id')], requests=requests)
        if failed:
            state = self.state()
            result.error = state.message or NO_ANSWER
            result.limited = bool(state.message) and not state.outage
            logger.warn(result.error)
        return result

    @staticmethod
    def _get_items(q, use_cache=True, max_pages=GB_PAGE_LIMIT):
        """ Return (items, api_hits, failed) for up to max_pages of results for an already quoted query.
            startIndex steps by the number of items actually returned, as google may return
            fewer than maxResults per page
        """
        params = {'maxResults': 40, 'printType': 'books'}
        if bookbagofholding.CONFIG['GB_API']:
            params['key'] = bookbagofholding.CONFIG['GB_API']
        else:
            logger.warn('No GoogleBooks API key, check config')
        items = []
        api_hits = 0
        for _ in range(max_pages):
            params['startIndex'] = len(items)
            url = '%s?q=%s&%s' % (URL, q, urlencode(params))
            try:
                answer, in_cache = gb_json_request(url, useCache=use_cache)
            except Exception as err:
                logger.warn('Google Books API Error [%s]: Check your API key or wait a while' %
                            getattr(err, 'reason', err))
                return items, api_hits, True
            if answer is None:
                return items, api_hits, True
            if not in_cache:
                api_hits += 1
            logger.debug('Searched Google Books for: %s page %s' % (q, len(items)))
            page = answer.get('items', [])
            if not page:
                break
            items.extend(page)
        logger.debug('Google Books found %s result%s for %s' % (len(items), plural(len(items)), q))
        return items, api_hits, False


def to_book(item):
    """ Convert a Google Books volume """
    info = item.get('volumeInfo', {})
    book = Book(source=GoogleBooks.name, id=item['id'])
    for name, key in [('title', 'title'), ('subtitle', 'subtitle'), ('language', 'language'),
                      ('publisher', 'publisher'), ('date', 'publishedDate'), ('rating', 'averageRating'),
                      ('rating_count', 'ratingsCount'), ('pages', 'pageCount'), ('description', 'description'),
                      ('link', 'canonicalVolumeLink')]:
        if key in info:
            setattr(book, name, info[key])
    if info.get('authors'):
        book.author = info['authors'][0]
    if info.get('categories'):
        book.genre = info['categories'][0]
    book.cover = info.get('imageLinks', {}).get('thumbnail', book.cover)
    identifiers = info.get('industryIdentifiers')
    if identifiers and identifiers[0].get('type') in ['ISBN_10', 'ISBN_13']:
        book.isbn = identifiers[0]['identifier']
    book.series, book.series_num = series_from_title(book.title, book.subtitle)
    return book


def series_from_title(title, subtitle):
    # googlebooks has a few series naming systems in the authors books page...
    # title or subtitle (seriesname num) eg (Discworld 24)
    # title or subtitle (seriesname #num) eg (Discworld #24)
    # title or subtitle (seriesname Series num)  eg (discworld Series 24)
    # subtitle Book num of seriesname  eg Book 24 of Discworld
    # There may be others...
    #
    try:

        seriesNum, series = subtitle.split('Book ')[1].split(' of ')
    except (IndexError, ValueError):
        series = ""
        seriesNum = ""

    if not series:
        for item in [title, subtitle]:
            if ' Series ' in item:
                try:
                    series, seriesNum = item.split('(')[1].split(' Series ')
                    seriesNum = seriesNum.rstrip(')').lstrip('#')
                except (IndexError, ValueError):
                    series = ""
                    seriesNum = ""
            if not series and '#' in item:
                try:
                    series, seriesNum = item.rsplit('#', 1)
                    series = series.split('(')[1].strip()
                    seriesNum = seriesNum.rstrip(')')
                except (IndexError, ValueError):
                    series = ""
                    seriesNum = ""
            if not series and ' ' in item:
                try:
                    series, seriesNum = item.rsplit(' ', 1)
                    series = series.split('(')[1].strip()
                    seriesNum = seriesNum.rstrip(')')
                    # has to be unicode for isnumeric()
                    if not (u"%s" % seriesNum).isnumeric():
                        series = ""
                        seriesNum = ""
                except (IndexError, ValueError):
                    series = ""
                    seriesNum = ""
            if series and seriesNum:
                break

    return series, seriesNum
