#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the new pages ask for, as json. WebInterface inherits these handlers.

web/access.py decides who may call each one, and a handler that isn't listed there needs an admin. A handler that
returns less to some people checks the permission itself. Everything that changes something needs @changes. The books
have their own file, web/book_data.py.
"""

import time
from urllib.parse import urlencode

import cherrypy

import bookbagofholding
from bookbagofholding import database, metadata_jobs
from bookbagofholding.formatter import check_int
from bookbagofholding.metadata import hardcover, sources
from bookbagofholding.postprocess import getDownloadProgress
from bookbagofholding.web import asked, entry, pages
from bookbagofholding.web.answers import changes, no_store, perms_of, refuse
from bookbagofholding.web.auth import Permission, get_current_user

HAVE = "('Open', 'Have')"
JUST_ADDED = 12
DOWNLOADS = 5


def _count(query, args=()):
    return database.DBConnection().match('SELECT count(*) AS n FROM ' + query, args)['n']


def _waiting_counts(user):
    """ How many decisions wait for this user on the Review page """
    perms = perms_of(user)
    found = {}
    if perms & Permission.MANAGE_BOOKS:
        found['duplicates'] = _count('book_reviews, books, authors WHERE Decision IS NULL AND '
                                     'books.BookID=book_reviews.BookID AND authors.AuthorID=book_reviews.AuthorID')
        found['files'] = _count("unmatchedfiles WHERE Status='Unmatched'")
    return found


def _shelf(perms):
    """ The books whose file came in last, with both kinds in one list """
    kinds = []
    if perms & Permission.EBOOK:
        kinds.append(('Status', 'BookLibrary', 'ebook'))
    if perms & Permission.AUDIO and bookbagofholding.SHOW_AUDIO:
        kinds.append(('AudioStatus', 'AudioLibrary', 'audiobook'))
    found = {}
    for status, added, kind in kinds:
        for row in database.DBConnection().select(
                'SELECT BookID, books.AuthorID, BookName, AuthorName, BookImg, %s AS Added FROM books, authors '
                'WHERE books.AuthorID=authors.AuthorID AND books.%s IN %s AND %s IS NOT NULL AND %s != "" '
                'ORDER BY %s DESC LIMIT %s' % (added, status, HAVE, added, added, added, JUST_ADDED)):
            book = found.setdefault(row['BookID'], {
                'id': row['BookID'], 'title': row['BookName'], 'author': row['AuthorName'], 'authorId': row['AuthorID'],
                'cover': '' if 'nocover' in (row['BookImg'] or 'nocover') else row['BookImg'], 'added': '', 'kinds': []})
            book['added'] = max(book['added'], row['Added'])
            book['kinds'].append(kind)
    return sorted(found.values(), key=lambda b: b['added'], reverse=True)[:JUST_ADDED]


def _formats(perms):
    """ How many books people have and want of each kind """
    found = {}
    if perms & Permission.EBOOK:
        found['ebooks'] = 'Status'
    if perms & Permission.AUDIO and bookbagofholding.SHOW_AUDIO:
        found['audiobooks'] = 'AudioStatus'
    return {name: {'have': _count('books WHERE %s IN %s' % (status, HAVE)),
                   'wanted': _count("books WHERE %s='Wanted'" % status)} for name, status in found.items()}


def _switches():
    on = pages.switched_on()
    return [{'name': name, 'title': title, 'new': name in on, 'ready': pages.built(name)}
            for name, title in pages.PAGES.items()]


def _notices(user):
    """ What is wrong, and where to do something about it """
    found = []
    if not pages.is_admin(user):
        return found
    waiting = entry.count_questions()
    if waiting:
        found.append({'title': 'Someone can not sign in' if waiting == 1 else '%s people can not sign in' % waiting,
                      'link': 'userAdmin', 'action': 'Open users',
                      'text': 'They ask for an account or a new password.'})
    problem = hardcover.token_problem()
    _, reminder = hardcover.reminder()
    if problem == hardcover.UNSET:
        found.append({'title': 'Hardcover has no token', 'link': 'config?section=sources', 'action': 'Open settings',
                      'text': 'Lookups use the other sources until you add one. It is free.'})
    elif problem:
        found.append({'title': 'Hardcover rejected the token', 'link': 'config?section=sources', 'action': 'Open settings',
                      'text': 'Lookups use the other sources until you add a new one.'})
    elif reminder:
        found.append({'title': 'The Hardcover token needs a look', 'link': 'config?section=sources', 'action': 'Open settings',
                      'text': reminder})
    else:
        found += [{'title': 'A book source is paused', 'link': 'metadataQueue', 'action': 'See the queue', 'text': text}
                  for text in sources.notices()]
    now = time.time()
    # Google Books is in this list too, but sources.notices() already has it
    blocked = [entry['name'] for entry in bookbagofholding.PROVIDER_BLOCKLIST
               if entry['resume'] > now and entry['name'] != 'googleapis']
    if blocked:
        found.append({'title': 'A search provider is paused' if len(blocked) == 1 else 'Search providers are paused',
                      'link': 'config?section=providers', 'action': 'Check settings',
                      'text': '%s gave an error or no answer.' % ', '.join(blocked)})
    return found


class DataHandlers:
    """ The names start with "data", so that nobody mistakes one for a page """

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataSession(self):
        """ Who is signed in, and what the menu needs """
        no_store()
        user = get_current_user()
        perms = perms_of(user)
        waiting = _waiting_counts(user)
        return {
            'name': user['Name'] or user['UserName'],
            'role': user['Role'] or 'guest',
            'admin': pages.is_admin(user),
            'permissions': [p.name.lower() for p in Permission if perms & p],
            'audio': bool(bookbagofholding.SHOW_AUDIO),
            'accounts': bookbagofholding.CONFIG.get('AUTH_METHOD', 'Forms') != 'None',
            'signOut': bookbagofholding.CONFIG.get('AUTH_METHOD', 'Forms') == 'Forms',
            'scanning': bool(bookbagofholding.AUTHORS_UPDATE),
            'review': sum(waiting.values()),
            'waiting': waiting,
            'requests': asked.count_open(user) if perms & (Permission.STATUS | Permission.MANAGE_BOOKS) else 0,
            'downloads': _count("wanted WHERE Status='Snatched'") if perms & Permission.HISTORY else 0,
            'lookups': metadata_jobs.count_unfinished(),
        }

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataHome(self):
        no_store()
        user = get_current_user()
        perms = perms_of(user)
        browse = perms & (Permission.EBOOK | Permission.AUDIO)
        return {
            'waiting': _waiting_counts(user),
            'notices': _notices(user),
            'justAdded': _shelf(perms),
            'formats': _formats(perms),
            'authors': {
                'total': _count("authors WHERE Status != 'Ignored'"),
                'paused': _count("authors WHERE Status = 'Paused'")} if browse else None,
            'lookups': metadata_jobs.count_unfinished(),
            'hardcoverLeft': hardcover.requests_left(),
        }

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataDownloads(self):
        """ The first downloads that are running. This asks the download apps, so it can take a while """
        no_store()
        found = []
        rows = database.DBConnection().select(
            "SELECT rowid AS id, NZBtitle, Source, DownloadID, AuxInfo FROM wanted WHERE Status='Snatched' "
            "ORDER BY NZBdate DESC LIMIT %s" % DOWNLOADS)
        for row in rows:
            progress = -1
            if row['Source'] and row['DownloadID']:
                progress = getDownloadProgress(row['Source'], row['DownloadID'])
            progress = check_int(progress, -1)
            found.append({'id': row['id'], 'title': (row['NZBtitle'] or 'Unknown').replace('.', ' '),
                          'kind': 'Audiobook' if row['AuxInfo'] == 'AudioBook' else 'eBook',
                          'app': row['Source'] or '', 'progress': progress if 0 <= progress <= 100 else None})
        return {'downloads': found, 'total': _count("wanted WHERE Status='Snatched'")}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataPages(self):
        """ The switch of every page. Only for admins """
        no_store()
        return {'pages': _switches()}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSetPage(self, name='', version=''):
        """ Changes the version of a page for everyone. Only for admins """
        if name not in pages.PAGES or version not in (pages.OLD, pages.NEW):
            return refuse(400, 'There is no such page or version.')
        if version == pages.NEW and not pages.built(name):
            return refuse(409, 'The files of the new page are missing, so it can not be switched on.')
        pages.set_default(name, version)
        return {'pages': _switches()}

    @cherrypy.expose
    def switchPage(self, page='', version='', **query):
        """ Shows the other version of a page, and remembers that for this person """
        if page not in pages.PAGES or version not in (pages.OLD, pages.NEW):
            raise cherrypy.NotFound()
        pages.choose(page, version)
        raise cherrypy.HTTPRedirect('%s/%s%s' % (cherrypy.request.script_name, page,
                                                 '?' + urlencode(query, doseq=True) if query else ''))

    @cherrypy.expose
    def pageVersions(self):
        """ Where admins switch pages. It only has a new version """
        if not pages.built('pageVersions'):
            raise cherrypy.HTTPRedirect('config')
        return pages.page_file('pageVersions')

    @cherrypy.expose
    def frontend(self, *parts):
        return pages.asset(parts)

    frontend._cp_config = {'tools.gzip.on': True,
                           'tools.gzip.mime_types': ['text/css', 'text/javascript', 'application/javascript']}
