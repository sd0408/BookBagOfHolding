#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the search box, the requests and the reading list ask for, as json. WebInterface inherits these handlers.

See web/data.py for the rules, and web/asked.py for the requests. The search at the book sources is in
web/author_data.py.
"""

import cherrypy

from bookbagofholding import bookrequests
from bookbagofholding.web import asked, books, pages
from bookbagofholding.web.answers import changes, no_store, refuse
from bookbagofholding.web.auth import get_current_user

MISSING = 'Bookbag does not have this request any more.'


class SearchHandlers:

    # PAGES ########################################################

    @cherrypy.expose
    def bookRequests(self, **_):
        """ What friends asked for. It only has a new version """
        if pages.built('bookRequests'):
            return pages.page_file('bookRequests')
        raise cherrypy.HTTPRedirect('books')

    @cherrypy.expose
    def readingList(self, **_):
        """ The books that someone wants to read. It only has a new version """
        if pages.built('readingList'):
            return pages.page_file('readingList')
        raise cherrypy.HTTPRedirect('books')

    # DATA #########################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataSearch(self, q=''):
        """ The best matches in the library """
        no_store()
        if not q.strip():
            return {'books': [], 'total': 0, 'authors': []}
        return books.find_in_library(get_current_user(), q.strip())

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataRequests(self, view='all', offset='0'):
        no_store()
        return asked.list_requests(get_current_user(), view, offset)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataStopRequest(self, RequestID=''):
        """ Friends take back their own request, and the people who look after the library can stop everyone's """
        user = get_current_user()
        row = asked.find(user, RequestID)
        if not row:
            return refuse(404, MISSING)
        if not bookrequests.is_friend(user):
            asked.stop(user, row)
        elif row['State'] == 'Snatched':
            return refuse(409, 'This book is downloading already.')
        else:
            asked.take_back(user, row)
        return {'stopped': True}
