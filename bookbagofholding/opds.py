#!/usr/bin/env python
# -*- coding: utf-8 -*-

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
#  Adapted for Bookbag of Holding from Mylar

import bookbagofholding
from bookbagofholding import logger, database
import cherrypy
import os
import datetime
import re
from cherrypy.lib.static import serve_file
from bookbagofholding.formatter import makeUnicode, check_int, plural, getList
from bookbagofholding.common import mimeType, zipAudio
from urllib.parse import quote_plus


searchable = ['Authors', 'Author', 'RecentBooks', 'RecentAudio',
              'RatedBooks', 'RatedAudio', 'ReadBooks', 'ToReadBooks', 'Genre', 'Genres']

cmd_list = searchable + ['root', 'Serve', 'search']


class OPDS(object):

    def __init__(self):
        self.cmd = None
        self.img = None
        self.file = None
        self.filename = None
        self.kwargs = None
        self.data = None
        self.user_agent = ''
        self.reader = ''

        self.PAGE_SIZE = check_int(bookbagofholding.CONFIG['OPDS_PAGE'], 0)

        if bookbagofholding.CONFIG['HTTP_ROOT'] is None:
            self.opdsroot = '/opds'
        elif bookbagofholding.CONFIG['HTTP_ROOT'].endswith('/'):
            self.opdsroot = bookbagofholding.CONFIG['HTTP_ROOT'] + 'opds'
        else:
            if bookbagofholding.CONFIG['HTTP_ROOT'] != '/':
                self.opdsroot = bookbagofholding.CONFIG['HTTP_ROOT'] + '/opds'
            else:
                self.opdsroot = bookbagofholding.CONFIG['HTTP_ROOT'] + 'opds'

        my_ip = cherrypy.request.headers.get('X-Forwarded-Host')
        if not my_ip:
            my_ip = cherrypy.request.headers.get('Host')
        if my_ip:
            self.opdsroot = '%s://%s%s' % (cherrypy.request.scheme, my_ip, self.opdsroot)

        self.searchroot = self.opdsroot.replace('/opds', '')

    def checkParams(self, **kwargs):
        if 'cmd' not in kwargs:
            self.cmd = 'root'

        if not bookbagofholding.CONFIG['OPDS_ENABLED']:
            self.data = self._error_with_message('OPDS not enabled')
            return

        if not self.cmd:
            if kwargs['cmd'] not in cmd_list:
                self.data = self._error_with_message('Unknown command: %s' % kwargs['cmd'])
                return
            else:
                self.cmd = kwargs.pop('cmd')

        self.kwargs = kwargs
        self.data = 'OK'

    def fetchData(self):
        if self.data == 'OK':
            remote_ip = cherrypy.request.headers.get('X-Forwarded-For')  # apache2
            if not remote_ip:
                remote_ip = cherrypy.request.headers.get('X-Host')  # lighthttpd
            if not remote_ip:
                remote_ip = cherrypy.request.headers.get('Remote-Addr')
            if not remote_ip:
                remote_ip = cherrypy.request.remote.ip

            self.user_agent = cherrypy.request.headers.get('User-Agent', '')
            if bookbagofholding.LOGLEVEL & bookbagofholding.log_dlcomms:
                logger.debug(self.user_agent)

            # NOTE Moon+ identifies as Aldiko/Moon+  so check for Moon+ first
            # at the moment we only need to identify Aldiko as it doesn't paginate properly
            IDs = ['Moon+', 'FBReader', 'Aldiko']
            for item in IDs:
                if item in self.user_agent:
                    self.reader = ' (' + item + ')'
                    break

            logger.debug('Received OPDS command from %s%s %s %s' % (remote_ip, self.reader, self.cmd, self.kwargs))

            if self.cmd == 'search':
                if 't' in self.kwargs and self.kwargs['t'] in searchable:
                    self.cmd = self.kwargs['t']
                else:
                    self.cmd = 'RecentBooks'
            methodToCall = getattr(self, "_" + self.cmd)
            _ = methodToCall(**self.kwargs)
            if self.img:
                return serve_file(self.img, content_type='image/jpeg')
            if self.file and self.filename:
                logger.debug('Downloading %s: %s' % (self.filename, self.file))
                return serve_file(self.file, mimeType(self.filename), 'attachment', name=self.filename)
            if isinstance(self.data, str):
                return self.data
            else:
                cherrypy.response.headers['Content-Type'] = "application/atom+xml;charset=utf-8"
                return feed_xml(self.data)
        else:
            return self.data

    def _picture(self, address):
        """ The address of a cover or portrait, for in the feed """
        if not address:
            return ''
        return escape(address if address.startswith('http') else '%s/%s' % (self.searchroot, address)).replace('"', '&quot;')

    def multiLink(self, bookfile, bookid):
        types = []
        multi = ''
        basename, extn = os.path.splitext(bookfile)
        for item in getList(bookbagofholding.CONFIG['EBOOK_TYPE']):
            target = basename + '.' + item
            if os.path.isfile(target):
                types.append(item)
        if len(types) > 1:
            for fmt in types:
                multi += '<link href="'
                multi += '%s?cmd=Serve&amp;bookid=%s&amp;fmt=%s' % (self.opdsroot, quote_plus(bookid), fmt)
                multi += '" rel="http://opds-spec.org/acquisition" type="' + mimeType('.' + fmt) + '"/>'
        return multi

    @staticmethod
    def _error_with_message(message):
        error = '<feed><error>%s</error></feed>' % escape(message)
        cherrypy.response.headers['Content-Type'] = "text/xml"
        return error

    def _root(self, **kwargs):
        myDB = database.DBConnection()
        feed = {'title': 'Bookbag of Holding OPDS', 'id': 'OPDSRoot', 'updated': now()}
        links = []
        entries = []

        userid = ''
        if 'user' in kwargs:
            userid = '&amp;user=%s' % quote_plus(kwargs['user'])

        links.append(getLink(href=self.opdsroot, ftype='application/atom+xml; profile=opds-catalog; kind=navigation',
                             rel='start', title='Home'))
        links.append(getLink(href=self.opdsroot, ftype='application/atom+xml; profile=opds-catalog; kind=navigation',
                             rel='self'))
        links.append(getLink(href='%s/opensearchbooks.xml' % self.searchroot,
                             ftype='application/opensearchdescription+xml', rel='search', title='Search Books'))

        res = myDB.match("select count(*) as counter from books where Status='Open'")
        if res['counter'] > 0:
            entries.append(
                {
                    'title': 'Recent eBooks (%i)' % res['counter'],
                    'id': 'RecentBooks',
                    'updated': now(),
                    'content': 'Recently Added eBooks',
                    'href': '%s?cmd=RecentBooks%s' % (self.opdsroot, userid),
                    'kind': 'acquisition',
                    'rel': 'subsection',
                }
            )

        res = myDB.match("select count(*) as counter from books where AudioStatus='Open'")
        if res['counter'] > 0:
            entries.append(
                {
                    'title': 'Recent AudioBooks (%i)' % res['counter'],
                    'id': 'RecentAudio',
                    'updated': now(),
                    'content': 'Recently Added AudioBooks',
                    'href': '%s?cmd=RecentAudio%s' % (self.opdsroot, userid),
                    'kind': 'acquisition',
                    'rel': 'subsection',
                }
            )

        res = myDB.match("select count(*) as counter from books where Status='Open' and CAST(BookRate AS INTEGER) > 0")
        if res['counter'] > 0:
            entries.append(
                {
                    'title': 'Best Rated eBooks (%i)' % res['counter'],
                    'id': 'RatedBooks',
                    'updated': now(),
                    'content': 'Best Rated eBooks',
                    'href': '%s?cmd=RatedBooks%s' % (self.opdsroot, userid),
                    'kind': 'acquisition',
                    'rel': 'subsection',
                }
            )

        cmd = "select count(*) as counter from books"
        cmd += " where AudioStatus='Open' and CAST(BookRate AS INTEGER) > 0"
        res = myDB.match(cmd)
        if res['counter'] > 0:
            entries.append(
                {
                    'title': 'Best Rated AudioBooks (%i)' % res['counter'],
                    'id': 'RatedAudio',
                    'updated': now(),
                    'content': 'Best Rated AudioBooks',
                    'href': '%s?cmd=RatedAudio%s' % (self.opdsroot, userid),
                    'kind': 'acquisition',
                    'rel': 'subsection',
                }
            )

        if userid:
            res = myDB.match('SELECT HaveRead,ToRead from users where userid=?', (kwargs['user'],))
            if res:
                readfilter = getList(res['HaveRead'])
            else:
                readfilter = []

            if len(readfilter) > 0:
                entries.append(
                    {
                        'title': 'Read Books (%i)' % len(readfilter),
                        'id': 'ReadBooks',
                        'updated': now(),
                        'content': 'Books marked as Read',
                        'href': '%s?cmd=ReadBooks%s' % (self.opdsroot, userid),
                        'kind': 'acquisition',
                        'rel': 'subsection',
                    }
                )

            if res:
                readfilter = getList(res['ToRead'])
            else:
                readfilter = []

            if len(readfilter) > 0:
                entries.append(
                    {
                        'title': 'To Read Books (%i)' % len(readfilter),
                        'id': 'ToReadBooks',
                        'updated': now(),
                        'content': 'Books marked as To-Read',
                        'href': '%s?cmd=ToReadBooks%s' % (self.opdsroot, userid),
                        'kind': 'acquisition',
                        'rel': 'subsection',
                    }
                )

        cmd = "SELECT count(*) as counter from authors WHERE Status != 'Ignored' and CAST(HaveBooks AS INTEGER) > 0"
        res = myDB.match(cmd)
        if res['counter'] > 0:
            entries.append(
                {
                    'title': 'Authors (%i)' % res['counter'],
                    'id': 'Authors',
                    'updated': now(),
                    'content': 'List of Authors',
                    'href': '%s?cmd=Authors%s' % (self.opdsroot, userid),
                    'kind': 'navigation',
                    'rel': 'subsection',
                }
            )

        res = myDB.select("select distinct BookGenre from books where Status='Open' and BookGenre != ''")
        if res and len(res) > 0:
            entries.append(
                {
                    'title': 'Genres (%i)' % len(res),
                    'id': 'Genres',
                    'updated': now(),
                    'content': 'Genres',
                    'href': '%s?cmd=Genres%s' % (self.opdsroot, userid),
                    'kind': 'acquisition',
                    'rel': 'subsection',
                }
            )

        feed['links'] = links
        feed['entries'] = entries
        self.data = feed
        return

    def _Genres(self, **kwargs):
        index = 0
        limit = self.PAGE_SIZE
        if 'Aldiko' in self.reader:  # Aldiko doesn't paginate long lists
            limit = 0

        if 'index' in kwargs:
            index = check_int(kwargs['index'], 0)
        userid = ''
        if 'user' in kwargs:
            userid = '&amp;user=%s' % quote_plus(kwargs['user'])

        myDB = database.DBConnection()
        feed = {'title': 'Bookbag of Holding OPDS - Genres', 'id': 'Genres', 'updated': now()}
        links = []
        entries = []
        links.append(getLink(href=self.opdsroot, ftype='application/atom+xml; profile=opds-catalog; kind=navigation',
                             rel='start', title='Home'))
        links.append(getLink(href='%s?cmd=Genres%s' % (self.opdsroot, userid),
                             ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='self'))
        links.append(getLink(href='%s/opensearchgenres.xml' % self.searchroot,
                             ftype='application/opensearchdescription+xml', rel='search', title='Search Genre'))
        cmd = "SELECT distinct BookGenre from books WHERE Status='Open' AND "
        args = []
        if 'query' in kwargs:
            cmd += "BookGenre LIKE ? AND "
            args.append('%%%s%%' % kwargs['query'])
        cmd += "BookGenre !='' order by BookGenre"
        results = myDB.select(cmd, args)
        if limit:
            page = results[index:(index + limit)]
        else:
            page = results
            limit = len(page)
        for genre in page:
            res = myDB.match('SELECT count(*) as counter from books where Status="Open" AND BookGenre=?',
                             (genre['BookGenre'],))
            totalbooks = res['counter']
            name = makeUnicode(genre['BookGenre'])
            entry = {
                    'title': escape('%s (%s)' % (name, totalbooks)),
                    'id': escape('genre:%s' % genre['BookGenre']),
                    'updated': now(),
                    'content': escape('%s (%s)' % (name, totalbooks)),
                    'href': '%s?cmd=Genre&amp;genre=%s%s' % (self.opdsroot, quote_plus(genre['BookGenre']), userid),
                    'author': escape('%s' % name),
                    'kind': 'navigation',
                    'rel': 'subsection',
                }

            entries.append(entry)

        if len(results) > (index + limit):
            links.append(
                getLink(href='%s?cmd=Genres&amp;index=%s%s' % (self.opdsroot, index + limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='next'))
        if index >= limit:
            links.append(
                getLink(href='%s?cmd=Genres&amp;index=%s%s' % (self.opdsroot, index - limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='previous'))

        feed['links'] = links
        feed['entries'] = entries
        fin = index + limit
        if fin > len(results):
            fin = len(results)
        logger.debug("Returning %s genre%s, %s to %s from %s" % (len(entries), plural(len(entries)), index + 1,
                                                                 fin, len(results)))
        self.data = feed
        return

    def _Genre(self, **kwargs):
        index = 0
        limit = self.PAGE_SIZE
        if 'index' in kwargs:
            index = check_int(kwargs['index'], 0)
        userid = ''
        if 'user' in kwargs:
            userid = '&amp;user=%s' % quote_plus(kwargs['user'])

        myDB = database.DBConnection()
        if 'genre' not in kwargs:
            self.data = self._error_with_message('No Genre Provided')
            return
        links = []
        entries = []
        cmd = "SELECT BookName,BookDate,BookAdded,BookDesc,BookImg,BookFile,AudioFile,books.BookID "
        cmd += "from books where (Status='Open' or AudioStatus='Open') and BookGenre=? "
        cmd += "order by BookName"
        results = myDB.select(cmd, (kwargs['genre'],))
        if not len(results):
            self.data = self._error_with_message('No results for Genre "%s"' % kwargs['genre'])
            return

        if limit:
            page = results[index:(index + limit)]
        else:
            page = results
            limit = len(page)
        for book in page:
            mime_type = None
            rel = 'file'
            if book['BookFile']:
                mime_type = self.multiLink(book['BookFile'], book['BookID'])
                if mime_type:
                    rel = 'multi'
                else:
                    mime_type = mimeType(book['BookFile'])

            elif book['AudioFile']:
                mime_type = mimeType(book['AudioFile'])
            if mime_type:
                cmd = 'SELECT AuthorName from authors,books WHERE authors.authorid = books.authorid AND '
                cmd += 'books.bookid=?'
                res = myDB.match(cmd, (book['BookID'],))
                author = res['AuthorName']
                entry = {'title': escape('%s' % book['BookName']),
                         'id': escape('book:%s' % book['BookID']),
                         'updated': opdstime(book['BookAdded']),
                         'href': '%s?cmd=Serve&amp;bookid=%s%s' % (self.opdsroot, quote_plus(book['BookID']), userid),
                         'kind': 'acquisition',
                         'rel': rel,
                         'author': escape("%s" % author),
                         'type': mime_type}

                if bookbagofholding.CONFIG['OPDS_METAINFO']:
                    entry['image'] = self._picture(book['BookImg'])
                    entry['thumbnail'] = entry['image']
                    entry['content'] = escape('%s %s' % (book['BookName'], book['BookDesc']))
                else:
                    entry['content'] = escape('%s %s' % (book['BookName'], book['BookAdded']))
                entries.append(entry)

        feed = {'title': 'Bookbag of Holding OPDS - Genre %s' % escape(kwargs['genre']),
                'id': 'genre:%s' % escape(kwargs['genre']), 'updated': now()}
        links.append(getLink(href=self.opdsroot, ftype='application/atom+xml; profile=opds-catalog; kind=navigation',
                             rel='start', title='Home'))
        links.append(getLink(href='%s?cmd=Genres%s' % (self.opdsroot, userid),
                             ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='self'))
        links.append(getLink(href='%s/opensearchbooks.xml' % self.searchroot,
                             ftype='application/opensearchdescription+xml', rel='search', title='Search Books'))

        if len(results) > (index + limit):
            links.append(
                getLink(href='%s?cmd=Genre&amp;genre=%s&amp;index=%s%s' % (self.opdsroot,
                        quote_plus(kwargs['genre']), index + limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='next'))
        if index >= limit:
            links.append(
                getLink(href='%s?cmd=Genre&amp;genre=%s&amp;index=%s%s' % (self.opdsroot,
                        quote_plus(kwargs['genre']), index - limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='previous'))

        feed['links'] = links
        feed['entries'] = entries
        fin = index + limit
        if fin > len(results):
            fin = len(results)
        logger.debug("Returning %s %s book%s, %s to %s from %s" % (len(entries), escape(kwargs['genre']),
                                                                   plural(len(entries)), index + 1, fin, len(results)))
        self.data = feed
        return

    def _Authors(self, **kwargs):
        index = 0
        limit = self.PAGE_SIZE
        if 'Aldiko' in self.reader:  # Aldiko doesn't paginate long lists
            limit = 0

        if 'index' in kwargs:
            index = check_int(kwargs['index'], 0)
        userid = ''
        if 'user' in kwargs:
            userid = '&amp;user=%s' % quote_plus(kwargs['user'])

        myDB = database.DBConnection()
        feed = {'title': 'Bookbag of Holding OPDS - Authors', 'id': 'Authors', 'updated': now()}
        links = []
        entries = []
        links.append(getLink(href=self.opdsroot, ftype='application/atom+xml; profile=opds-catalog; kind=navigation',
                             rel='start', title='Home'))
        links.append(getLink(href='%s?cmd=Authors%s' % (self.opdsroot, userid),
                             ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='self'))
        links.append(getLink(href='%s/opensearchauthors.xml' % self.searchroot,
                             ftype='application/opensearchdescription+xml', rel='search', title='Search Authors'))
        cmd = "SELECT AuthorName,AuthorID,HaveBooks,TotalBooks,DateAdded,AuthorImg from Authors WHERE "
        args = []
        if 'query' in kwargs:
            cmd += "AuthorName LIKE ? AND "
            args.append('%%%s%%' % kwargs['query'])
        cmd += "CAST(HaveBooks AS INTEGER) > 0 order by AuthorName"
        results = myDB.select(cmd, args)
        if limit:
            page = results[index:(index + limit)]
        else:
            page = results
            limit = len(page)
        for author in page:
            totalbooks = check_int(author['TotalBooks'], 0)
            havebooks = check_int(author['HaveBooks'], 0)
            lastupdated = author['DateAdded']
            name = makeUnicode(author['AuthorName'])
            entry = {
                    'title': escape('%s (%s/%s)' % (name, havebooks, totalbooks)),
                    'id': escape('author:%s' % author['AuthorID']),
                    'updated': opdstime(lastupdated),
                    'content': escape('%s (%s)' % (name, havebooks)),
                    'href': '%s?cmd=Author&amp;authorid=%s%s' % (self.opdsroot, quote_plus(author['AuthorID']), userid),
                    'author': escape('%s' % name),
                    'kind': 'navigation',
                    'rel': 'subsection',
                }

            if bookbagofholding.CONFIG['OPDS_METAINFO']:
                entry['thumbnail'] = self._picture(author['AuthorImg'])
            entries.append(entry)

        if len(results) > (index + limit):
            links.append(
                getLink(href='%s?cmd=Authors&amp;index=%s%s' % (self.opdsroot, index + limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='next'))
        if index >= limit:
            links.append(
                getLink(href='%s?cmd=Authors&amp;index=%s%s' % (self.opdsroot, index - limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='previous'))

        feed['links'] = links
        feed['entries'] = entries
        fin = index + limit
        if fin > len(results):
            fin = len(results)
        logger.debug("Returning %s author%s, %s to %s from %s" % (len(entries), plural(len(entries)), index + 1,
                                                                  fin, len(results)))
        self.data = feed
        return

    def _Author(self, **kwargs):
        index = 0
        limit = self.PAGE_SIZE
        if 'index' in kwargs:
            index = check_int(kwargs['index'], 0)
        userid = ''
        if 'user' in kwargs:
            userid = '&amp;user=%s' % quote_plus(kwargs['user'])

        myDB = database.DBConnection()
        if 'authorid' not in kwargs:
            self.data = self._error_with_message('No Author Provided')
            return
        links = []
        entries = []
        links.append(getLink(href='%s/opensearchbooks.xml' % self.searchroot,
                             ftype='application/opensearchdescription+xml', rel='search', title='Search Books'))
        author = myDB.match("SELECT AuthorName from authors WHERE AuthorID=?", (kwargs['authorid'],))
        if not author:
            self.data = self._error_with_message('No such author')
            return
        author = makeUnicode(author['AuthorName'])
        cmd = "SELECT BookName,BookDate,BookID,BookAdded,BookDesc,BookImg,BookFile,AudioFile from books WHERE "
        args = []
        if 'query' in kwargs:
            cmd += "BookName LIKE ? AND "
            args.append('%%%s%%' % kwargs['query'])
        cmd += "(Status='Open' or AudioStatus='Open') and AuthorID=? order by BookDate DESC"
        results = myDB.select(cmd, args + [kwargs['authorid']])
        if limit:
            page = results[index:(index + limit)]
        else:
            page = results
            limit = len(page)
        for book in page:
            mime_type = None
            rel = 'file'
            if book['BookFile']:
                mime_type = self.multiLink(book['BookFile'], book['BookID'])
                if mime_type:
                    rel = 'multi'
                else:
                    mime_type = mimeType(book['BookFile'])

            elif book['AudioFile']:
                mime_type = mimeType(book['AudioFile'])

            if mime_type:
                entry = {'title': escape('%s (%s)' % (book['BookName'], book['BookDate'])),
                         'id': escape('book:%s' % book['BookID']),
                         'updated': opdstime(book['BookAdded']),
                         'href': '%s?cmd=Serve&amp;bookid=%s%s' % (self.opdsroot, quote_plus(book['BookID']), userid),
                         'kind': 'acquisition',
                         'rel': rel,
                         'type': mime_type}
                if bookbagofholding.CONFIG['OPDS_METAINFO']:
                    entry['image'] = self._picture(book['BookImg'])
                    entry['thumbnail'] = entry['image']
                    entry['content'] = escape('%s - %s' % (book['BookName'], book['BookDesc']))
                    entry['author'] = escape('%s' % author)
                else:
                    entry['content'] = escape('%s (%s)' % (book['BookName'], book['BookAdded']))
                entries.append(entry)

        feed = {}
        authorname = '%s (%s)' % (escape(author), len(entries))
        feed['title'] = 'Bookbag of Holding OPDS - %s' % authorname
        feed['id'] = 'author:%s' % escape(kwargs['authorid'])
        feed['updated'] = now()
        links.append(getLink(href=self.opdsroot, ftype='application/atom+xml; profile=opds-catalog; kind=navigation',
                             rel='start', title='Home'))
        links.append(getLink(href='%s?cmd=Authors%s' % (self.opdsroot, userid),
                             ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='self'))

        if len(results) > (index + limit):
            links.append(
                getLink(href='%s?cmd=Author&amp;authorid=%s&amp;index=%s%s' % (self.opdsroot,
                        quote_plus(kwargs['authorid']), index + limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='next'))
        if index >= limit:
            links.append(
                getLink(href='%s?cmd=Author&amp;authorid=%s&amp;index=%s%s' % (self.opdsroot,
                        quote_plus(kwargs['authorid']), index - limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='previous'))
        feed['links'] = links
        feed['entries'] = entries
        self.data = feed
        fin = index + limit
        if fin > len(results):
            fin = len(results)
        logger.debug("Returning %s book%s, %s to %s from %s" % (len(entries), plural(len(entries)), index + 1,
                                                                fin, len(results)))
        return

    def _ReadBooks(self, sorder='Read', **kwargs):
        if 'user' not in kwargs:
            sorder = ''
        return self._Books(sorder, **kwargs)

    def _ToReadBooks(self, sorder='ToRead', **kwargs):
        if 'user' not in kwargs:
            sorder = ''
        return self._Books(sorder, **kwargs)

    def _RatedBooks(self, sorder='Rated', **kwargs):
        return self._Books(sorder, **kwargs)

    def _RecentBooks(self, sorder='Recent', **kwargs):
        return self._Books(sorder, **kwargs)

    def _Books(self, sorder='Recent', **kwargs):
        index = 0
        limit = self.PAGE_SIZE
        if 'index' in kwargs:
            index = check_int(kwargs['index'], 0)
        userid = ''
        if 'user' in kwargs:
            userid = '&amp;user=%s' % quote_plus(kwargs['user'])

        myDB = database.DBConnection()
        feed = {'title': 'Bookbag of Holding OPDS - %s Books' % sorder, 'id': '%s Books' % sorder, 'updated': now()}
        links = []
        entries = []
        links.append(getLink(href=self.opdsroot, ftype='application/atom+xml; profile=opds-catalog; kind=navigation',
                             rel='start', title='Home'))
        links.append(getLink(href='%s?cmd=%sBooks%s' % (self.opdsroot, sorder, userid),
                             ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='self'))
        links.append(getLink(href='%s/opensearchbooks.xml' % self.searchroot,
                             ftype='application/opensearchdescription+xml', rel='search', title='Search Books'))
        cmd = "select BookName,BookID,BookLibrary,BookDate,BookImg,BookDesc,BookRate,BookAdded,BookFile,AuthorID "
        cmd += "from books where Status='Open' "
        args = []
        if 'query' in kwargs:
            cmd += "AND BookName LIKE ? "
            args.append('%%%s%%' % kwargs['query'])
        if sorder == 'Recent':
            cmd += "order by BookLibrary DESC, BookName ASC"
        if sorder == 'Rated':
            cmd += "and CAST(BookRate AS INTEGER) > 0 order by BookRate DESC, BookDate DESC"

        results = myDB.select(cmd, args)

        readfilter = None
        if sorder == 'Read' and 'user' in kwargs:
            res = myDB.match('SELECT HaveRead from users where userid=?', (kwargs['user'],))
            if res:
                readfilter = getList(res['HaveRead'])
            else:
                readfilter = []
        if sorder == 'ToRead' and 'user' in kwargs:
            res = myDB.match('SELECT ToRead from users where userid=?', (kwargs['user'],))
            if res:
                readfilter = getList(res['ToRead'])
            else:
                readfilter = []

        if readfilter is not None:
            filtered = []
            for res in results:
                if res['BookID'] in readfilter:
                    filtered.append(res)
            results = filtered

        if limit:
            page = results[index:(index + limit)]
        else:
            page = results
            limit = len(page)
        for book in page:
            mime_type = None
            rel = 'file'
            if book['BookFile']:
                mime_type = self.multiLink(book['BookFile'], book['BookID'])
                if mime_type:
                    rel = 'multi'
                else:
                    mime_type = mimeType(book['BookFile'])

            elif book['AudioFile']:
                mime_type = mimeType(book['AudioFile'])
            if mime_type:
                title = makeUnicode(book['BookName'])
                if sorder == 'Rated':
                    dispname = escape("%s (%s)" % (title, book['BookRate']))
                else:
                    dispname = escape(title)
                entry = {'title': dispname,
                         'id': escape('book:%s' % book['BookID']),
                         'updated': opdstime(book['BookLibrary']),
                         'href': '%s?cmd=Serve&amp;bookid=%s%s' % (self.opdsroot, quote_plus(book['BookID']), userid),
                         'kind': 'acquisition',
                         'rel': rel,
                         'type': mime_type}

                if bookbagofholding.CONFIG['OPDS_METAINFO']:
                    auth = myDB.match("SELECT AuthorName from authors WHERE AuthorID=?", (book['AuthorID'],))
                    if auth:
                        author = makeUnicode(auth['AuthorName'])
                        entry['image'] = self._picture(book['BookImg'])
                        entry['thumbnail'] = entry['image']
                        entry['content'] = escape('%s - %s' % (title, book['BookDesc']))
                        entry['author'] = escape('%s' % author)
                else:
                    entry['content'] = escape('%s (%s)' % (title, book['BookAdded']))
                entries.append(entry)

            """
                <link type="application/epub+zip" rel="http://opds-spec.org/acquisition"
                title="EPUB (no images)" length="18552" href="//www.gutenberg.org/ebooks/57490.epub.noimages"/>
                <link type="application/x-mobipocket-ebook" rel="http://opds-spec.org/acquisition"
                title="Kindle (no images)" length="110360" href="//www.gutenberg.org/ebooks/57490.kindle.noimages"/>
            """

        if len(results) > (index + limit):
            links.append(
                getLink(href='%s?cmd=%sBooks&amp;index=%s%s' % (self.opdsroot, sorder, index + limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='next'))
        if index >= limit:
            links.append(
                getLink(href='%s?cmd=%sBooks&amp;index=%s%s' % (self.opdsroot, sorder, index - limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='previous'))

        feed['links'] = links
        feed['entries'] = entries
        fin = index + limit
        if fin > len(results):
            fin = len(results)
        logger.debug("Returning %s book%s, %s to %s from %s" % (len(entries), plural(len(entries)), index + 1,
                                                                fin, len(results)))
        self.data = feed
        return

    def _RatedAudio(self, sorder='Rated', **kwargs):
        return self._Audio(sorder, **kwargs)

    def _RecentAudio(self, sorder='Recent', **kwargs):
        return self._Audio(sorder, **kwargs)

    def _Audio(self, sorder='Recent', **kwargs):
        index = 0
        limit = self.PAGE_SIZE
        if 'index' in kwargs:
            index = check_int(kwargs['index'], 0)
        userid = ''
        if 'user' in kwargs:
            userid = '&amp;user=%s' % quote_plus(kwargs['user'])

        myDB = database.DBConnection()
        feed = {'title': 'Bookbag of Holding OPDS - %s AudioBooks' % sorder, 'id': '%s AudioBooks' % sorder,
                'updated': now()}
        links = []
        entries = []
        links.append(getLink(href=self.opdsroot, ftype='application/atom+xml; profile=opds-catalog; kind=navigation',
                             rel='start', title='Home'))
        links.append(getLink(href='%s?cmd=%sAudio%s' % (self.opdsroot, sorder, userid),
                             ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='self'))
        links.append(getLink(href='%s/opensearchbooks.xml' % self.searchroot,
                             ftype='application/opensearchdescription+xml', rel='search', title='Search Books'))

        cmd = "select BookName,BookID,AudioLibrary,BookDate,BookImg,BookDesc,BookRate,BookAdded,AuthorID"
        cmd += " from books WHERE "
        args = []
        if 'query' in kwargs:
            cmd += "BookName LIKE ? AND "
            args.append('%%%s%%' % kwargs['query'])
        cmd += "AudioStatus='Open'"
        if sorder == 'Recent':
            cmd += " order by AudioLibrary DESC, BookName ASC"
        if sorder == 'Rated':
            cmd += " order by BookRate DESC, BookDate DESC"
        results = myDB.select(cmd, args)

        if limit:
            page = results[index:(index + limit)]
        else:
            page = results
            limit = len(page)
        for book in page:
            title = makeUnicode(book['BookName'])
            if sorder == 'Rated':
                dispname = escape("%s (%s)" % (title, book['BookRate']))
            else:
                dispname = escape(title)
            entry = {'title': dispname,
                     'id': escape('audio:%s' % book['BookID']),
                     'updated': opdstime(book['AudioLibrary']),
                     'href': '%s?cmd=Serve&amp;audioid=%s%s' % (self.opdsroot, quote_plus(book['BookID']), userid),
                     'kind': 'acquisition',
                     'rel': 'file',
                     'type': mimeType("we_send.zip")}
            if bookbagofholding.CONFIG['OPDS_METAINFO']:
                auth = myDB.match("SELECT AuthorName from authors WHERE AuthorID=?", (book['AuthorID'],))
                if auth:
                    author = makeUnicode(auth['AuthorName'])
                    entry['image'] = self._picture(book['BookImg'])
                    entry['thumbnail'] = entry['image']
                    entry['content'] = escape('%s - %s' % (title, book['BookDesc']))
                    entry['author'] = escape('%s' % author)
            else:
                entry['content'] = escape('%s (%s)' % (title, book['BookAdded']))
            entries.append(entry)

        if len(results) > (index + limit):
            links.append(
                getLink(href='%s?cmd=%sAudio&amp;index=%s%s' % (self.opdsroot, sorder, index + limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='next'))
        if index >= limit:
            links.append(
                getLink(href='%s?cmd=%sAudio&amp;index=%s%s' % (self.opdsroot, sorder, index - limit, userid),
                        ftype='application/atom+xml; profile=opds-catalog; kind=navigation', rel='previous'))

        feed['links'] = links
        feed['entries'] = entries
        fin = index + limit
        if fin > len(results):
            fin = len(results)
        logger.debug("Returning %s AudioBook%s, %s to %s from %s" % (len(entries), plural(len(entries)), index + 1,
                                                                     fin, len(results)))
        self.data = feed
        return

    def _Serve(self, **kwargs):
        if 'bookid' in kwargs:
            if 'fmt' in kwargs:
                fmt = kwargs['fmt']
            else:
                fmt = ''
            myid = kwargs['bookid']
            myDB = database.DBConnection()
            res = myDB.match('SELECT BookFile,BookName from books where bookid=?', (myid,))
            bookfile = res['BookFile']
            if fmt:
                bookfile = os.path.splitext(bookfile)[0] + '.' + fmt
            self.file = bookfile
            self.filename = os.path.split(bookfile)[1]
            return
        elif 'issueid' in kwargs:
            myid = kwargs['issueid']
            myDB = database.DBConnection()
            res = myDB.match('SELECT IssueFile from issues where issueid=?', (myid,))
            self.file = res['IssueFile']
            self.filename = os.path.split(res['IssueFile'])[1]
            return
        elif 'audioid' in kwargs:
            myid = kwargs['audioid']
            myDB = database.DBConnection()
            res = myDB.match('SELECT AudioFile,BookName from books where BookID=?', (myid,))
            basefile = res['AudioFile']
            # zip up all the audiobook parts
            if basefile and os.path.isfile(basefile):
                target = zipAudio(os.path.dirname(basefile), res['BookName'])
                self.file = target
                self.filename = res['BookName'] + '.zip'
            return


def getLink(href=None, ftype=None, rel=None, title=None):
    link = {}
    if href:
        link['href'] = href
    if ftype:
        link['type'] = ftype
    if rel:
        link['rel'] = rel
    if title:
        link['title'] = title
    return link


def feed_xml(feed):
    """ The feed as Atom, with the additions of OPDS. The texts in it are escaped already """
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opds="http://opds-spec.org/2010/catalog">',
             '<title>%(title)s</title><id>%(id)s</id><updated>%(updated)s</updated>' % feed,
             '<author><name>Bookbag of Holding</name></author>']
    for link in feed['links']:
        title = ' title="%s"' % link['title'] if 'title' in link else ''
        lines.append('<link rel="%s" href="%s" type="%s"%s/>' % (link['rel'], link['href'], link['type'], title))
    for entry in feed['entries']:
        lines.append('<entry><title>%(title)s</title><id>%(id)s</id><updated>%(updated)s</updated>' % entry)
        if entry.get('author'):
            lines.append('<author><name>%s</name></author>' % entry['author'])
        lines.append('<content type="text">%s</content>' % entry.get('content', ''))
        if entry['rel'] == 'multi':  # a link for each format, from multiLink
            lines.append(entry['type'])
        elif entry['rel'] == 'file':
            lines.append('<link href="%s" rel="http://opds-spec.org/acquisition" type="%s"/>' % (entry['href'], entry['type']))
        else:
            lines.append('<link href="%s" rel="%s" type="application/atom+xml; profile=opds-catalog; kind=%s"/>'
                         % (entry['href'], entry['rel'], entry['kind']))
        for name, rel in (('thumbnail', 'image/thumbnail'), ('image', 'image')):
            if entry.get(name):
                lines.append('<link href="%s" type="image/jpeg" rel="http://opds-spec.org/%s"/>' % (entry[name], rel))
        lines.append('</entry>')
    lines.append('</feed>')
    # descriptions can have characters that xml doesn't allow
    return re.sub('[^\t\n\r -\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]', '', '\n'.join(lines)).encode('utf-8')


def escape(data):
    """Escape &, <, and > in a string of data.
    """
    # must do ampersand first
    data = data.replace("&", "&amp;")
    data = data.replace(">", "&gt;")
    data = data.replace("<", "&lt;")
    return data


def now():
    dtnow = datetime.datetime.now()
    return dtnow.strftime("%Y-%m-%dT%H:%M:%SZ")


def opdstime(datestr):
    # YYYY-MM-DDTHH:MM:SSZ
    if not datestr:
        return now()
    if len(datestr) == 10:
        return "%s%s" % (datestr, 'T00:00:00Z')
    elif len(datestr) == 19:
        return "%sT%sZ" % (datestr[:10], datestr[11:])
    return now()
