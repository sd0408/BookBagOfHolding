#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the new pages about books ask for, as json. WebInterface inherits these handlers.

See web/data.py for the rules, and web/books.py for the work behind it.
"""

import os
import threading

import cherrypy
from cherrypy.lib.static import serve_file

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.common import mimeType, scheduleJob, zipAudio
from bookbagofholding.database import DBConnection, add_to_blacklist
from bookbagofholding.images import getBookCover
from bookbagofholding.searchbook import have_providers, search_book
from bookbagofholding.web import books, pages
from bookbagofholding.web.answers import changes, no_store, perms_of, refuse
from bookbagofholding.web.auth import Permission, get_current_user

MAX_SELECTED = 500
MISSING = 'Bookbag does not have this book any more.'
FILTERS = ('view', 'q', 'reading', 'lang', 'genre', 'rating', 'since', 'until', 'series', 'author', 'ebook',
           'audiobook')


def _ids(value):
    """ The books that someone selected. IDs have no commas """
    return [bookid for bookid in value.split(',') if bookid][:MAX_SELECTED]


def _kind(user, name):
    """ One kind that this person may see, or None """
    found = books.kinds_for(user, name) if name else []
    return found[0] if len(found) == 1 else None


class BookHandlers:

    # PAGES ########################################################

    @cherrypy.expose
    def book(self, BookID='', **_):
        """ The page of one book. It only has a new version """
        if pages.built('book'):
            return pages.page_file('book')
        row = DBConnection().match('SELECT AuthorID FROM books WHERE BookID=?', (BookID,))
        raise cherrypy.HTTPRedirect('authorPage?AuthorID=%s' % row['AuthorID'] if row else 'books')

    # LISTS ########################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataBooks(self, sort='added', direction='desc', offset='0', **filters):
        no_store()
        return books.list_books(get_current_user(), sort, direction, offset,
                                **{name: filters[name] for name in FILTERS if filters.get(name)})

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataBookChoices(self):
        no_store()
        user = get_current_user()
        views = DBConnection().select('SELECT Name, Query FROM saved_views WHERE UserID=? ORDER BY Name COLLATE NOCASE',
                                      (user['UserID'],))
        return {**books.list_choices(user), 'views': [{'name': v['Name'], 'query': v['Query']} for v in views]}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSaveView(self, name='', query=''):
        """ Saves a view of the Books page for this person. Without a query it is removed """
        name = name.strip()
        if not name or len(name) > 60 or len(query) > 2000:
            return refuse(400, 'Give the view a name of up to 60 letters.')
        user, myDB = get_current_user(), DBConnection()
        if query:
            myDB.action('INSERT OR REPLACE INTO saved_views (UserID, Name, Query) VALUES (?, ?, ?)',
                        (user['UserID'], name, query))
        else:
            myDB.action('DELETE FROM saved_views WHERE UserID=? AND Name=?', (user['UserID'], name))
        return {'saved': bool(query)}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataWanted(self, kind='', q='', author='', sort='added', direction='desc', offset='0'):
        no_store()
        found = books.list_wanted(get_current_user(), kind, q, author, sort, direction, offset)
        return found if found else refuse(400, 'There is no such kind of book.')

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSearchWanted(self):
        """ Starts the search for every wanted book, like the schedule does """
        if not have_providers():
            return refuse(409, 'No search provider is switched on. An admin can add one in the settings.')
        if not books.searching_all():
            threading.Thread(target=search_book, name='SEARCHALLBOOKS', args=[]).start()
            scheduleJob(action='Restart', target='search_book')
            if bookbagofholding.USE_RSS():
                scheduleJob(action='Restart', target='search_rss_book')
        return {'searching': True}

    # ONE BOOK #####################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataBook(self, BookID=''):
        no_store()
        return books.book_details(get_current_user(), BookID) or refuse(404, MISSING)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSetReading(self, BookID='', state=''):
        if not books.find(BookID):
            return refuse(404, MISSING)
        if not books.set_reading(get_current_user(), BookID, state):
            return refuse(409, 'A reading list needs an account of your own.')
        return {'reading': state}

    @cherrypy.expose
    def downloadBook(self, BookID='', kind='', file=''):
        """ Sends a file of a book: a type like epub, the number of a part, or "zip" for a whole audiobook """
        user = get_current_user()
        row, chosen = books.find(BookID), _kind(user, kind)
        if not row or not chosen:
            raise cherrypy.HTTPError(404, MISSING)
        path = row[chosen.file]
        if chosen is books.EBOOK:
            types = books.ebook_types(path)
            preferred = dict(user).get('BookType') or ''
            wanted = file or (preferred if preferred in types else '') or (types[0] if types else '')
            if wanted in types:
                path = '%s.%s' % (os.path.splitext(path)[0], wanted)
                return serve_file(path, mimeType(path), 'attachment')
        else:
            parts = books.audio_parts(path)
            if file == 'zip' and parts:
                return serve_file(zipAudio(os.path.dirname(path), row['BookName'].replace(os.sep, ' ')),
                                  'application/zip', 'attachment', name=row['BookName'] + '.zip')
            number = int(file) if file.isdigit() else 1
            if 1 <= number <= len(parts):
                return serve_file(parts[number - 1], mimeType(parts[number - 1]), 'attachment')
        raise cherrypy.HTTPError(404, 'This file is not there any more.')

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataGetBooks(self, BookIDs='', kinds='', search=''):
        """ Marks books as wanted. With search=1 it also looks for them right away """
        user = get_current_user()
        ids, chosen = _ids(BookIDs), books.kinds_for(user, kinds) if kinds else []
        if not ids or not chosen:
            return refuse(400, 'Choose a book, and an eBook or an audiobook.')
        if search == '1' and not perms_of(user) & Permission.SEARCH:
            return refuse(403, 'Your account may not search for books.')
        found = books.get_books(user, ids, chosen, search == '1')
        return {**found, 'providers': have_providers()}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSetBooks(self, BookIDs='', kinds='', state=''):
        user = get_current_user()
        ids, chosen = _ids(BookIDs), books.kinds_for(user, kinds) if kinds else []
        if not ids or not chosen or state not in ('have', 'skipped', 'wanted'):
            return refuse(400, 'Choose a book, and an eBook or an audiobook.')
        return {'count': books.set_state(user, ids, chosen, state)}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataRemoveBooks(self, BookIDs='', kinds='', files=''):
        user = get_current_user()
        ids, chosen = _ids(BookIDs), books.kinds_for(user, kinds) if kinds else []
        if not ids or not chosen:
            return refuse(400, 'Choose a book, and an eBook or an audiobook.')
        failed = books.remove_books(ids, chosen, files == '1')
        if failed:
            return refuse(500, 'Bookbag could not delete the files of %s. The log says more.' % ', '.join(failed[:3]))
        return {'removed': True}

    # RELEASES #####################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataReleases(self, BookID='', kind='', everything=''):
        """ Asks every provider, so this can take a minute """
        no_store()
        row, chosen = books.find(BookID), _kind(get_current_user(), kind)
        if not row or not chosen:
            return refuse(404, MISSING)
        if not have_providers():
            return refuse(409, 'No search provider is switched on. An admin can add one in the settings.')
        try:
            return {'releases': books.find_releases(row, chosen.library, everything == '1')}
        except Exception as e:
            logger.error('Search for releases failed: %s %s' % (type(e).__name__, str(e)))
            return refuse(500, 'The search stopped with an error. The log says more.')

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataDownloadRelease(self, BookID='', kind='', url='', provider='', mode='', size=''):
        chosen = _kind(get_current_user(), kind)
        if not chosen or not books.find(BookID):
            return refuse(404, MISSING)
        if not url.startswith(('http://', 'https://', 'magnet:')):
            return refuse(400, 'This release has no address to download from.')
        worked, problem = self.snatch(BookID, mode, provider, url, size, chosen.library)
        if not worked:
            return refuse(502, 'The download did not start. %s' % (problem or 'The log says more.'))
        return {'started': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataBlockRelease(self, BookID='', kind='', url='', provider='', title=''):
        chosen = _kind(get_current_user(), kind)
        if not chosen or not books.find(BookID) or not url or not title:
            return refuse(404, MISSING)
        add_to_blacklist(url, title, provider, BookID, chosen.library, 'UserBlacklisted')
        return {'blocked': True}

    # EDIT #########################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataEditBook(self, BookID=''):
        """ The values of a book, and the authors and series to choose from """
        no_store()
        row = books.find(BookID)
        if not row:
            return refuse(404, MISSING)
        myDB = DBConnection()
        series = myDB.match('SELECT SeriesName, SeriesNum FROM series, member WHERE series.SeriesID=member.SeriesID '
                            'AND BookID=?', (BookID,))
        return {
            'title': row['BookName'], 'subtitle': row['BookSub'] or '', 'author': row['AuthorName'],
            'released': '' if (row['BookDate'] or '0000') == '0000' else row['BookDate'],
            'series': series['SeriesName'] if series else '', 'number': (series['SeriesNum'] or '') if series else '',
            'genre': row['BookGenre'] or '', 'language': row['BookLang'] or '',
            'description': books.plain_text(row['BookDesc']), 'keep': row['Manual'] in ('1', 1, 'True'),
            'cover': books.cover_link(row['BookImg']),
            'authors': [a['AuthorName'] for a in myDB.select('SELECT AuthorName FROM authors ORDER BY AuthorName')],
            'allSeries': [s['SeriesName'] for s in myDB.select('SELECT SeriesName FROM series ORDER BY SeriesName')],
        }

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSaveBook(self, BookID='', title='', subtitle='', author='', released='', series='', number='', genre='',
                     language='', description='', keep=''):
        row = books.find(BookID)
        if not row:
            return refuse(404, MISSING)
        if description.strip() == books.plain_text(row['BookDesc']):
            description = row['BookDesc'] or ''  # it was not edited, so keep its markup
        problem = books.save_book(row, {
            'title': title, 'subtitle': subtitle, 'author': author, 'released': released, 'series': series,
            'number': number, 'genre': genre, 'language': language, 'description': description, 'keep': keep})
        return refuse(400, problem) if problem else {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataCovers(self, BookID=''):
        """ Other covers for a book. This asks a few websites, so it can take a while """
        no_store()
        if not books.find(BookID):
            return refuse(404, MISSING)
        found = []
        for source, (_, label) in books.COVERS.items():
            link = books.cover_link(getBookCover(BookID, source)[0])
            if link:
                found.append({'source': source, 'label': label, 'link': link})
        return {'covers': found}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSetCover(self, BookID='', source='', address='', picture=None):
        if not books.find(BookID):
            return refuse(404, MISSING)
        content = picture.file.read(books.MAX_PICTURE + 1) if getattr(picture, 'file', None) else None
        problem = books.set_cover(BookID, source, address.strip(), content)
        if problem:
            return refuse(400, problem)
        return {'cover': books.cover_link('cache/book/%s.jpg' % BookID)}
