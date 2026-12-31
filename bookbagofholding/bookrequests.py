#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Remembers which friend asked for which book, so that they can follow it, and the people who look after the library can
stop it. A request never waits for anyone, and there is no limit. web/asked.py has the lists.

In the table book_requests, BookID can be an ID at a source until the book is in the library. Made is 1 if the book was
not wanted before this request, so nobody else wants it if the request goes away. Stopped is the name of who stopped it.
"""

import time

from bookbagofholding.database import DBConnection
from bookbagofholding.web.auth import PERM_ADMIN, Permission

COLUMNS = {'eBook': 'Status', 'AudioBook': 'AudioStatus'}


def is_friend(user):
    """ Whether the books that this person gets are requests. The others look after the library """
    return bool(user) and user['Role'] != 'admin' and user['Perms'] != PERM_ADMIN and \
        not (user['Perms'] or 0) & Permission.MANAGE_BOOKS


def remember(userid, bookids, library, title=''):
    """ Call this before the books are marked as Wanted. It does nothing for people who are not a friend.
        title is for a book that we don't have yet """
    myDB = DBConnection()
    if not userid or not is_friend(myDB.match('SELECT Role, Perms FROM users WHERE UserID=?', (userid,))):
        return
    for bookid in bookids:
        book = myDB.match('SELECT %s AS State FROM books WHERE BookID=?' % COLUMNS[library], (bookid,))
        if book and book['State'] in ('Open', 'Have'):
            continue
        made = 0 if book and book['State'] in ('Wanted', 'Snatched') else 1
        myDB.action('INSERT INTO book_requests (UserID, BookID, Library, Title, Time, Made, Stopped) '
                    'VALUES (?, ?, ?, ?, ?, ?, "") ON CONFLICT (UserID, BookID, Library) DO UPDATE SET '
                    'Time=excluded.Time, Made=max(Made, excluded.Made), Stopped=""',
                    (userid, bookid, library, title, int(time.time()), made))


def still_asked(bookid, library):
    return bool(DBConnection().match('SELECT BookID FROM book_requests WHERE BookID=? AND Library=? AND Stopped=""',
                                     (bookid, library)))


def saved_as(sourceid, bookid):
    """ A book that was asked for by its ID at a source is in the library now """
    if sourceid != bookid:
        DBConnection().action('UPDATE OR REPLACE book_requests SET BookID=? WHERE BookID=?', (bookid, sourceid))
