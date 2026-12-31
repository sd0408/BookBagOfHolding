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
The web interface: the pages, the handlers that send their data, and what apps and feed readers ask for.
"""

import os
from urllib.parse import urlencode, urlsplit, urlunsplit

import cherrypy
from cherrypy.lib.static import serve_file

import bookbagofholding
from bookbagofholding import database, logger
from bookbagofholding.common import mimeType, zipAudio
from bookbagofholding.formatter import check_int, getList, makeBytestr, plural
from bookbagofholding.opds import OPDS
from bookbagofholding.rssfeed import genFeed
from bookbagofholding.web import pages
from bookbagofholding.web.activity_data import ActivityHandlers
from bookbagofholding.web.auth import (clear_session_cookie, get_current_user, get_session_from_cookie, get_user_by_id,
                                       revoke_session)
from bookbagofholding.web.author_data import AuthorHandlers
from bookbagofholding.web.book_data import BookHandlers
from bookbagofholding.web.care_data import CareHandlers
from bookbagofholding.web.data import DataHandlers
from bookbagofholding.web.entry_data import EntryHandlers
from bookbagofholding.web.pages import PageHandlers
from bookbagofholding.web.search_data import SearchHandlers
from bookbagofholding.web.settings_data import SettingsHandlers


# noinspection PyProtectedMember
class WebInterface(PageHandlers, DataHandlers, BookHandlers, AuthorHandlers, SearchHandlers, ActivityHandlers,
                   CareHandlers, SettingsHandlers, EntryHandlers):
    # Checks who is calling before any handler runs. See web/access.py for who may use what
    _cp_config = {'tools.access.on': True}

    @cherrypy.expose
    def index(self):
        raise cherrypy.HTTPRedirect("home")

    @cherrypy.expose
    def logout(self):
        session_id = get_session_from_cookie()
        if session_id:
            revoke_session(session_id)  # or a copy of the cookie would still work
        clear_session_cookie()
        raise cherrypy.HTTPRedirect("home")

    # OLD ADDRESSES #####################################################

    # People may have a bookmark of these. The page that they lead to checks who is asking

    @cherrypy.expose
    def audio(self, **_):
        raise cherrypy.HTTPRedirect('books?audiobook=have')

    @cherrypy.expose
    def audioWall(self, **_):
        raise cherrypy.HTTPRedirect('books?audiobook=have')

    @cherrypy.expose
    def bookWall(self, **_):
        raise cherrypy.HTTPRedirect('books')

    @cherrypy.expose
    def openBook(self, bookid='', **_):
        """ It sent the file. Now the page of the book has a button for each format """
        raise cherrypy.HTTPRedirect('book?' + urlencode({'BookID': bookid}) if bookid else 'books')

    @cherrypy.expose
    def pageVersions(self):
        raise cherrypy.HTTPRedirect('config')

    @cherrypy.expose
    def switchPage(self, page='', version='', **query):
        """ Every page had an old and a new version for a while """
        if page not in pages.PAGES + pages.ENTRY:
            raise cherrypy.NotFound()
        raise cherrypy.HTTPRedirect(page + ('?' + urlencode(query, doseq=True) if query else ''))

    @cherrypy.expose
    def shutdown(self):
        """ The Maintenance page asks before it does this, so that a link on another website can't do it """
        raise cherrypy.HTTPRedirect('maintenance?ask=shutdown')

    @cherrypy.expose
    def restart(self):
        raise cherrypy.HTTPRedirect('maintenance?ask=restart')

    # FEEDS AND APPS ####################################################

    @cherrypy.expose
    def rssFeed(self, **kwargs):
        if 'type' in kwargs:
            ftype = kwargs['type']
        else:
            return

        if 'limit' in kwargs:
            limit = kwargs['limit']
        else:
            limit = '10'

        # url might end in .xml
        if not limit.isdigit():
            try:
                limit = int(limit.split('.')[0])
            except (IndexError, ValueError):
                limit = 10

        # RSS readers can't sign in, so the address has the ID of the user
        reader = get_current_user()
        userid = kwargs.get('user') or (reader['UserID'] if reader else '')
        user = get_user_by_id(userid)
        if not user and not pages.is_admin(reader):
            cherrypy.response.status = 403
            return "Sign in, or add your user ID to the address."

        scheme, netloc, path, qs, anchor = urlsplit(cherrypy.url())
        netloc = cherrypy.request.headers.get('X-Forwarded-Host')
        if not netloc:
            netloc = cherrypy.request.headers.get('Host')

        remote_ip = cherrypy.request.headers.get('X-Forwarded-For')  # apache2
        if not remote_ip:
            remote_ip = cherrypy.request.headers.get('X-Host')  # lighthttpd
        if not remote_ip:
            remote_ip = cherrypy.request.headers.get('Remote-Addr')
        if not remote_ip:
            remote_ip = cherrypy.request.remote.ip

        filename = 'BookbagOfHolding_RSS_' + ftype + '.xml'
        path = path.replace('rssFeed', '').rstrip('/')
        baseurl = urlunsplit((scheme, netloc, path, qs, anchor))
        logger.debug("RSS Feed request %s %s%s: %s %s" % (limit, ftype, plural(limit), remote_ip, userid))
        cherrypy.response.headers["Content-Type"] = 'application/rss+xml'
        cherrypy.response.headers["Content-Disposition"] = 'attachment; filename="%s"' % filename
        res = genFeed(ftype, limit=limit, user=userid, baseurl=baseurl)
        return makeBytestr(res)

    @cherrypy.expose
    def serveBook(self, feedid=None):
        logger.debug("Serve Book [%s]" % feedid)
        return self.serveItem(feedid, "book")

    @cherrypy.expose
    def serveAudio(self, feedid=None):
        logger.debug("Serve Audio [%s]" % feedid)
        return self.serveItem(feedid, "audio")

    @cherrypy.expose
    def serveIssue(self, feedid=None):
        logger.debug("Serve Issue [%s]" % feedid)
        return self.serveItem(feedid, "issue")

    @cherrypy.expose
    def serveItem(self, feedid, ftype):
        # the ID of the user, who may not have signed in, and then the ID of the item. Old user IDs are shorter
        myDB = database.DBConnection()
        res = myDB.match("SELECT UserID,Perms,BookType from users where UserID != '' and "
                         "substr(?, 1, length(UserID))=UserID order by length(UserID) desc", (feedid or '',))
        if res:
            userid, itemid = res['UserID'], feedid[len(res['UserID']):]
            perm = check_int(res['Perms'], 0)
            preftype = res['BookType']
        else:
            logger.debug("No user for [%s]" % feedid)
            return

        if not perm & bookbagofholding.perm_download:
            logger.debug("Insufficient permissions for userID [%s]" % userid)
            return

        if ftype == 'audio':
            res = myDB.match('SELECT AudioFile,BookName from books WHERE BookID=?', (itemid,))
            if res:
                basefile = res['AudioFile']
                # zip up all the audiobook parts
                if basefile and os.path.isfile(basefile):
                    target = zipAudio(os.path.dirname(basefile), res['BookName'])
                    return self.send_file(target, name=res['BookName'] + '.zip')

        basefile = None
        if ftype == 'book':
            res = myDB.match('SELECT BookFile from books WHERE BookID=?', (itemid,))
            if res and res['BookFile']:
                basefile = res['BookFile']
                basename, extn = os.path.splitext(basefile)
                types = []
                for item in getList(bookbagofholding.CONFIG['EBOOK_TYPE']):
                    target = basename + '.' + item
                    if os.path.isfile(target):
                        types.append(item)

                # serve user preferred type if available, or system preferred type
                if preftype and preftype in types:
                    basefile = basename + '.' + preftype
                elif types:
                    basefile = basename + '.' + types[0]

        if basefile and os.path.isfile(basefile):
            logger.debug('Opening %s %s' % (ftype, basefile))
            return self.send_file(basefile)

        else:
            logger.warn("No file found for %s %s" % (ftype, itemid))

    @cherrypy.expose
    def opds(self, **kwargs):
        op = OPDS()
        op.checkParams(**kwargs)
        return op.fetchData()

    @cherrypy.expose
    def api(self, **kwargs):
        from bookbagofholding.api import Api
        a = Api()
        # noinspection PyArgumentList
        a.checkParams(**kwargs)
        return a.fetchData

    @staticmethod
    def send_file(basefile, name=None):
        if name and name.endswith('zip'):
            return serve_file(basefile, mimeType(basefile), "attachment", name=name)
        return serve_file(basefile, mimeType(basefile), "attachment")
