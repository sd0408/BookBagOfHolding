#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the pages of Activity ask for, as json. WebInterface inherits these handlers.

See web/data.py for the rules, and web/activity.py for the work behind it.
"""

import cherrypy

from bookbagofholding import logger, metadata_jobs, search_queue
from bookbagofholding.metadata import sources
from bookbagofholding.web import activity, pages, searches
from bookbagofholding.web.answers import changes, no_store, perms_of, refuse
from bookbagofholding.web.auth import Permission, get_current_user

MISSING = 'This download is not in the list any more.'


def _may(permission):
    return bool(perms_of(get_current_user()) & permission)


class ActivityHandlers:

    # DOWNLOADING ##################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataRunning(self, offset='0'):
        """ The downloads that are running. dataProgress says how far they are, because that takes longer """
        no_store()
        return activity.list_running(offset)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataProgress(self, ids=''):
        no_store()
        return activity.progress([i for i in ids.split(',') if i.isdigit()])

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataCancelDownload(self, id='', then=''):
        """ Cancels one download, or all of them """
        if then not in ('other', 'wanted', 'skipped'):
            return refuse(400, 'Choose what to do with the book.')
        if then == 'skipped' and not _may(Permission.MANAGE_BOOKS):
            return refuse(403, 'Your account may not skip books.')
        rows = activity.running() if id == 'all' else [activity.find(id)]
        if not all(row and row['Status'] == 'Snatched' for row in rows):
            return refuse(404, 'This is not downloading any more.')
        return activity.cancel(get_current_user(), rows, then, _may(Permission.SEARCH))

    # SEARCHES #####################################################

    @cherrypy.expose
    def bookSearches(self, **_):
        """ What Bookbag searches for, and how fast. It only has a new version """
        if pages.built('bookSearches'):
            return pages.page_file('bookSearches')
        raise cherrypy.HTTPRedirect('manage')

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataSearches(self, show='next', q='', offset='0'):
        no_store()
        return searches.list_searches(show if show in searches.LISTS else 'next', q, offset)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataSearchStatus(self):
        no_store()
        return searches.status()

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataPauseSearches(self, on=''):
        searches.pause(on == '1')
        return {'paused': on == '1'}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSearchPace(self, **values):
        problem = searches.set_pace(values)
        return refuse(400, problem) if problem else {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataSearchedBooks(self):
        """ How many wanted books were searched for without a result, before someone stops the searches for them """
        no_store()
        return searches.searched_books()

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataStopSearched(self, kinds=''):
        """ Marks those as not being searched for """
        chosen = [kind for kind in kinds.split(',') if kind in ('ebook', 'audiobook')]
        if not chosen:
            return refuse(400, 'Choose eBooks, audiobooks or both.')
        return {'stopped': searches.stop_searched(chosen)}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataSearchHeld(self):
        """ Searches again for the books that an older version did not find """
        return {'started': search_queue.release_held()}

    # HISTORY ######################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataHistory(self, q='', result='', provider='', sort='date', direction='desc', offset='0'):
        no_store()
        return activity.list_history(q, result, provider, sort, direction, offset)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataRetryDownload(self, id=''):
        """ Marks a download as failed, and looks for another release """
        row = activity.find(id)
        if not row:
            return refuse(404, MISSING)
        problem = activity.why_not_again(row)
        if problem:
            return refuse(409, problem)
        return activity.try_another(row, _may(Permission.SEARCH))

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataDeleteHistory(self, id=''):
        row = activity.find(id)
        if not row:
            return refuse(404, MISSING)
        if row['Status'] == 'Snatched':
            return refuse(409, 'This is downloading now. Cancel the download instead.')
        activity.forget(row)
        return {'deleted': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataClearHistory(self, results=''):
        chosen = [result for result in activity.RESULTS if result in results.split(',')]
        if not chosen:
            return refuse(400, 'Choose what to clear.')
        return {'count': activity.clear(get_current_user(), chosen)}

    # BLOCKED ######################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataBlocked(self, q='', reason='', offset='0'):
        no_store()
        return activity.list_blocked(q, reason, offset)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataUnblock(self, id='', reason=''):
        """ Allows one release again, or all of them """
        if id == 'all':
            return {'count': activity.unblock_all(reason)}
        if not activity.unblock(id):
            return refuse(404, 'This release is not blocked any more.')
        return {'count': 1}

    # LOOKUPS ######################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataLookups(self, show='unfinished', q='', offset='0'):
        no_store()
        return activity.list_lookups(show, q, offset)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataChangeLookup(self, id='', action=''):
        """ Only for admins """
        if action not in metadata_jobs.ACTIONS:
            return refuse(400, 'There is no such action.')
        if not metadata_jobs.ACTIONS[action](id):
            return refuse(409, 'This lookup has changed since the page loaded.')
        return {'hold': metadata_jobs.held() if action != 'cancel' else ''}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataEndHold(self):
        """ Asks the book sources again now, instead of when their pause ends. Only for admins """
        sources.end_holds()
        metadata_jobs.release(everything=True)
        logger.info('An admin ended the hold on metadata lookups')
        return {'released': True}
