#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the pages about authors and series ask for, as json. WebInterface inherits these handlers.

See web/data.py for the rules, and web/authors.py and web/adding.py for the work behind it.
"""

import json
import threading

import cherrypy

from bookbagofholding import bulkadd
from bookbagofholding.common import aaUpdate
from bookbagofholding.database import DBConnection
from bookbagofholding.formatter import check_int
from bookbagofholding.metadata import sources
from bookbagofholding.metadata_jobs import held
from bookbagofholding.searchbook import have_providers
from bookbagofholding.web import adding, authors, books, care
from bookbagofholding.web.answers import changes, no_store, perms_of, refuse
from bookbagofholding.web.auth import Permission, get_current_user

MAX_SELECTED = 500
MISSING = 'Bookbag does not have this author any more.'
NO_SERIES = 'Bookbag does not have this series any more.'
CHOOSE = 'Choose eBooks, audiobooks or both.'


def _ids(value):
    return [authorid for authorid in value.split(',') if authorid][:MAX_SELECTED]


def _kinds(user, names):
    return books.kinds_for(user, names) if names else []


def _upload(field, limit):
    """ The content of a file that someone sent, or None. One byte too many shows that it is too large """
    return field.file.read(limit + 1) if getattr(field, 'file', None) else None


class AuthorHandlers:

    # AUTHORS ######################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataAuthors(self, view='following', q='', letter='', sort='name', direction='asc', offset='0'):
        no_store()
        return authors.list_authors(get_current_user(), view, q, letter, sort, direction, offset)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataAuthor(self, AuthorID=''):
        no_store()
        return authors.author_details(get_current_user(), AuthorID) or refuse(404, MISSING)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataAuthorSeries(self, AuthorID=''):
        no_store()
        if not authors.find(AuthorID):
            return refuse(404, MISSING)
        return {'series': authors.author_series(get_current_user(), AuthorID)}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSetAuthors(self, AuthorIDs='', state=''):
        if state not in authors.STATES or not _ids(AuthorIDs):
            return refuse(400, 'Choose an author first.')
        return {'count': authors.set_state(_ids(AuthorIDs), state)}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataRefreshAuthors(self, AuthorIDs=''):
        """ Looks for new books by these authors, or by everyone that we follow """
        user = get_current_user()
        if AuthorIDs:
            count = authors.refresh(_ids(AuthorIDs), user['UserID'])
            return {'count': count, 'held': held()} if count else refuse(404, MISSING)
        if not any(thread.name == 'AAUPDATE' for thread in threading.enumerate()):
            threading.Thread(target=aaUpdate, name='AAUPDATE', args=[False, False, user['UserID']]).start()
        return {'count': 0, 'held': held()}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataScanAuthor(self, AuthorID='', kind=''):
        chosen = _kinds(get_current_user(), kind)
        if not authors.find(AuthorID) or len(chosen) != 1:
            return refuse(404, MISSING)
        if not care.scan_author(authors.find(AuthorID), chosen[0]):
            return refuse(409, 'There is no folder for this author yet.')
        return {'started': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataRemoveAuthors(self, AuthorIDs='', files=''):
        if not _ids(AuthorIDs):
            return refuse(400, 'Choose an author first.')
        if files == '1' and not perms_of(get_current_user()) & Permission.EDIT:
            return refuse(403, 'Your account may not delete files.')
        failed = authors.remove(_ids(AuthorIDs), files == '1')
        if failed:
            return refuse(500, 'Bookbag could not delete all files of %s. The log says more.' % ', '.join(failed[:3]))
        return {'removed': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataGetAuthors(self, AuthorIDs='', kinds='', what='', search=''):
        """ Gets every missing book of these authors, or with what=new the ones that come later """
        user = get_current_user()
        chosen, ids = _kinds(user, kinds), [i for i in dict.fromkeys(_ids(AuthorIDs)) if authors.find(i)]
        if not ids:
            return refuse(404, MISSING)
        if not chosen:
            return refuse(400, CHOOSE)
        if what == 'new':
            for authorid in ids:
                authors.set_new_books(authorid, {kind.name: True for kind in chosen})
            return {'count': 0, 'searching': False, 'providers': have_providers()}
        if search == '1' and not perms_of(user) & Permission.SEARCH:
            return refuse(403, 'Your account may not search for books.')
        found = authors.get_missing(user, chosen, search == '1', ' WHERE AuthorID IN (%s)' % ', '.join('?' * len(ids)), ids)
        return {**found, 'providers': have_providers()}

    # EDIT #########################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataEditAuthor(self, AuthorID=''):
        no_store()
        row = authors.find(AuthorID)
        if not row:
            return refuse(404, MISSING)
        return {
            'name': row['AuthorName'], 'born': row['AuthorBorn'] or '', 'died': row['AuthorDeath'] or '',
            'image': authors.portrait(row['AuthorImg']), 'keep': row['Manual'] in ('1', 1, 'True'),
            'new': {kind.name: {'Wanted': 'wanted', 'Skipped': 'skipped'}.get(row[authors.NEW[kind.name]] or '', '')
                    for kind in books.kinds_for(get_current_user())},
        }

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSaveAuthor(self, AuthorID='', name='', born='', died='', keep='', **new):
        row = authors.find(AuthorID)
        if not row:
            return refuse(404, MISSING)
        problem = authors.save_author(row, {'name': name, 'born': born, 'died': died, 'keep': keep,
                                            **{kind: new[kind] for kind in authors.NEW if kind in new}})
        return refuse(400, problem) if problem else {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSetPortrait(self, AuthorID='', address='', picture=None):
        if not authors.find(AuthorID):
            return refuse(404, MISSING)
        problem = authors.set_portrait(AuthorID, address.strip(), _upload(picture, books.MAX_PICTURE))
        if problem:
            return refuse(400, problem)
        return {'image': authors.portrait(authors.find(AuthorID)['AuthorImg'])}

    # SERIES #######################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataSeries(self, SeriesID=''):
        no_store()
        return authors.series_details(get_current_user(), SeriesID) or refuse(404, NO_SERIES)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataGetSeries(self, SeriesID='', kinds='', search=''):
        user = get_current_user()
        chosen = _kinds(user, kinds)
        if not DBConnection().match('SELECT SeriesID FROM series WHERE SeriesID=?', (SeriesID,)):
            return refuse(404, NO_SERIES)
        if not chosen:
            return refuse(400, CHOOSE)
        if search == '1' and not perms_of(user) & Permission.SEARCH:
            return refuse(403, 'Your account may not search for books.')
        found = authors.get_missing(user, chosen, search == '1',
                                    ', member WHERE member.BookID=books.BookID AND SeriesID=?', (SeriesID,))
        return {**found, 'providers': have_providers()}

    # ADD ##########################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataListStatus(self):
        """ How far the list of authors is that someone added last """
        no_store()
        return bulkadd.get_status()

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataListEstimate(self, count='0'):
        """ How long adding so many authors takes """
        return {'message': bulkadd.estimate(min(check_int(count, 0), bulkadd.MAX_AUTHORS))}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataSources(self):
        """ Where someone can look for a new book or author, with the one that is chosen at first """
        no_store()
        return {'sources': [{'name': name, 'label': label} for name, label in sources.choices()],
                'first': sources.choice()}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataFindAuthors(self, q='', source=''):
        no_store()
        if len(q.strip()) < 2:
            return refuse(400, 'Type the name of an author.')
        found, problem = adding.find_authors(q.strip(), source)
        return refuse(502, problem) if problem and not found else {'authors': found}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataAddAuthor(self, name='', what='none', kinds=''):
        user = get_current_user()
        chosen = _kinds(user, kinds)
        if what in ('all', 'new') and not chosen:
            return refuse(400, CHOOSE)
        if what == 'all' and not perms_of(user) & Permission.STATUS:
            return refuse(403, 'Your account may not get books.')
        authorid = adding.add_author(user, name, what, chosen)
        return {'id': authorid} if authorid else refuse(400, 'Type the name of an author.')

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataAddAuthors(self, names='', kinds=''):
        """ Starts to add a list of authors. bulkAddAuthorsStatus says how far it is """
        user = get_current_user()
        chosen = _kinds(user, kinds)
        if chosen and not perms_of(user) & Permission.STATUS:
            return refuse(403, 'Your account may not get books.')
        started, message = bulkadd.start_bulk_add(names, user['UserID'], [kind.library for kind in chosen])
        return {'started': True} if started else refuse(409, message)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataStopAuthors(self):
        return {'stopped': bulkadd.stop()}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataFindBooks(self, q='', author='', source=''):
        no_store()
        if len(q.strip()) < 2:
            return refuse(400, 'Type a title.')
        found, problem = adding.find_new_books(get_current_user(), q.strip(), author.strip(), source)
        return refuse(502, problem) if problem and not found else {'books': found}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataAddBook(self, BookID='', title='', kinds='', search='', follow=''):
        user = get_current_user()
        chosen = _kinds(user, kinds)
        if not BookID or not chosen:
            return refuse(400, CHOOSE)
        saved, problem = adding.add_book(user, BookID, title, chosen, search == '1', follow)
        return {'id': saved, 'message': problem}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataReadCsv(self, file=None):
        content = _upload(file, adding.MAX_CSV)
        if not content:
            return refuse(400, 'Choose a file first.')
        rows, problem = adding.read_csv(content)
        return refuse(400, problem) if problem else {'rows': adding.check_csv(get_current_user(), rows)}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataImportCsv(self, rows='', kinds=''):
        user = get_current_user()
        chosen = _kinds(user, kinds)
        if not chosen:
            return refuse(400, CHOOSE)
        try:
            rows = [row for row in json.loads(rows) if isinstance(row, dict)]
        except (ValueError, TypeError):
            return refuse(400, 'Choose a file first.')
        return adding.import_rows(user, rows, chosen)
