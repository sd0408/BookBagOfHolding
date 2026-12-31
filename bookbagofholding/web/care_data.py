#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the pages of Review and Maintenance ask for, as json. WebInterface inherits these handlers.

See web/data.py for the rules, and web/review.py and web/care.py for the work behind it.
"""

import time

import cherrypy

from bookbagofholding.formatter import check_int, getList
from bookbagofholding.metadata import cleanup, identity, migrate
from bookbagofholding.web import books, care, pages, review
from bookbagofholding.web.answers import changes, no_store, refuse
from bookbagofholding.web.auth import get_current_user

PAGE = 60
MISSING = 'This file is not in the list any more.'


def _one_kind(name):
    found = books.kinds_for(get_current_user(), name) if name else []
    return found[0] if len(found) == 1 else None


def _rows(rows):
    """ The rows of the reports in metadata/, with the names that the pages use """
    return [{'id': row.get('BookID') or row['AuthorID'], 'bookId': row.get('BookID') or '', 'authorId': row['AuthorID'],
             'title': row.get('BookName') or '', 'author': row['AuthorName'], 'found': row.get('SourceTitle') or '',
             'note': row.get('Reason') or row.get('Note') or '', 'keep': bool(row.get('Keep'))} for row in rows]


class CareHandlers:

    # PAGES ########################################################

    @cherrypy.expose
    def maintenance(self, **_):
        """ Scans, exports and restarting. It only has a new version """
        if pages.built('maintenance'):
            return pages.page_file('maintenance')
        raise cherrypy.HTTPRedirect('home')

    # THE SAME BOOK ################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataQuestions(self, q='', offset='0'):
        no_store()
        return review.list_questions(get_current_user(), q, offset)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataAnswer(self, id='', answer=''):
        """ With "undo", the question is open again """
        if answer == 'undo':
            problem = review.take_back(id)
            return refuse(409, problem) if problem else {'saved': True}
        if answer not in (identity.SAME, identity.DIFFERENT):
            return refuse(400, 'There is no such answer.')
        if not review.answer(get_current_user(), id, answer):
            return refuse(409, 'Someone has answered this since the page loaded.')
        return {'saved': True}

    # FILES WITHOUT A BOOK #########################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataFiles(self, show='unmatched', kind='', q='', offset='0'):
        no_store()
        return review.list_files(get_current_user(), show, kind, q, offset)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataFileChoices(self, id='', q=''):
        no_store()
        user = get_current_user()
        row = review.find_file(user, id)
        return {'books': review.choices(user, row, q)} if row else refuse(404, MISSING)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataMatchFile(self, id='', BookID=''):
        row = review.find_file(get_current_user(), id)
        if not row:
            return refuse(404, MISSING)
        title, problem = review.link(row, BookID, 'Chosen by someone')
        return {'title': title, 'problem': problem} if title else refuse(409, problem)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataTryFile(self, id=''):
        """ Looks for the book of one file again, or of all of them """
        user = get_current_user()
        if id == 'all':
            return {'started': True} if review.try_all(user) else refuse(409, 'This is running already.')
        row = review.find_file(user, id)
        if not row:
            return refuse(404, MISSING)
        bookid, title, problem = review.try_again(row)
        return refuse(409, problem) if problem and not bookid else {'bookId': bookid, 'title': title, 'problem': problem}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataChangeFile(self, ids='', action=''):
        """ For one file or a few """
        user = get_current_user()
        rows = [row for row in (review.find_file(user, id) for id in dict.fromkeys(getList(ids))) if row]
        actions = {'ignore': review.ignore, 'forget': review.forget, 'unignore': review.stop_ignoring}
        if not rows:
            return refuse(404, MISSING)
        if action not in actions or any(row['Status'] == 'Matched' for row in rows):
            return refuse(400, 'There is no such action.')
        for row in rows:
            actions[action](row)
        return {'count': len(rows)}

    # MAINTENANCE ##################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataMaintenance(self):
        no_store()
        user = get_current_user()
        found = care.status(user)
        if pages.is_admin(user):
            found['update'] = migrate.progress()
        return found

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataScan(self, kind='', action=''):
        chosen = _one_kind(kind)
        if not chosen or action not in ('start', 'stop'):
            return refuse(400, 'Choose what to scan.')
        problem = care.start_scan(chosen) if action == 'start' else \
            '' if care.stop_scan(chosen) else 'This scan has just finished.'
        return refuse(409, problem) if problem else {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataProcessDownloads(self):
        return {'started': care.process_downloads()}

    @cherrypy.expose
    def exportBooks(self, kind='', state=''):
        chosen = _one_kind(kind)
        if not chosen or state not in care.EXPORTS:
            raise cherrypy.HTTPError(400, 'Choose which books to export.')
        no_store()
        cherrypy.response.headers['Content-Type'] = 'text/csv;charset=utf-8'
        cherrypy.response.headers['Content-Disposition'] = 'attachment; filename="bookbag-%ss-%s-%s.csv"' % (
            chosen.name, state, time.strftime('%Y-%m-%d'))
        return care.export(chosen, state)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataRestart(self, action=''):
        if action not in ('restart', 'shutdown'):
            return refuse(400, 'Choose what to do.')
        care.stop_bookbag(action == 'restart')
        return {'started': care.STARTED}

    # LIBRARY UPDATE AND CLEANUP ###################################
    # access.py doesn't list these, so they are only for admins

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataLibraryUpdate(self, show='matched', q='', offset='0'):
        no_store()
        rows, total = migrate.report(show, q, max(0, check_int(offset, 0)), PAGE)
        return dict(migrate.status(), rows=_rows(rows), total=total)

    UPDATE_ACTIONS = {'check': migrate.start_check, 'update': migrate.start_update, 'pause': migrate.pause,
                      'resume': migrate.resume, 'undo': migrate.undo}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataChangeUpdate(self, action=''):
        if action not in self.UPDATE_ACTIONS:
            return refuse(400, 'There is no such action.')
        problem = self.UPDATE_ACTIONS[action]()
        return refuse(409, problem) if problem else {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataCleanup(self, show='missing', q='', offset='0'):
        no_store()
        rows, total = cleanup.report(show, q, max(0, check_int(offset, 0)), PAGE)
        found = cleanup.status()
        return dict(found, steps=found['total'], rows=_rows(rows), total=total)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataChangeCleanup(self, action='', groups='', BookID=''):
        if action in ('keep', 'unkeep'):
            problem = cleanup.keep(BookID, action == 'keep')
        elif action in (cleanup.CHECK, cleanup.DELETE, cleanup.UNDO):
            problem = cleanup.start(action, groups)
        else:
            return refuse(400, 'There is no such action.')
        return refuse(409, problem) if problem else {'saved': True}
