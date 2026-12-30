#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the handlers in web/data.py and web/book_data.py have in common.
"""

import functools

import cherrypy

from bookbagofholding.web import pages
from bookbagofholding.web.auth import PERM_ADMIN


def changes(handler):
    """ Another website can make a browser send a form, but not with this header """
    @functools.wraps(handler)
    def check(self, *args, **kwargs):
        if cherrypy.request.method != 'POST' or cherrypy.request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            return refuse(405, 'This needs a POST request from a page of Bookbag.')
        return handler(self, *args, **kwargs)
    return check


def refuse(status, message):
    cherrypy.response.status = status
    return {'message': message}


def no_store():
    """ The answer is different for everyone and changes all the time """
    cherrypy.response.headers['Cache-Control'] = 'no-store'


def perms_of(user):
    return PERM_ADMIN if pages.is_admin(user) else user['Perms'] or 0
