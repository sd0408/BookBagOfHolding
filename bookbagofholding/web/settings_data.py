#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the Settings pages ask for, as json. WebInterface inherits these handlers.

See web/data.py for the rules. The work is in web/settings.py, web/search_providers.py, web/users.py and web/system.py.
"""

import functools
import json
import secrets
import time

import cherrypy
from cherrypy.lib.static import serve_file

import bookbagofholding
from bookbagofholding import logger
from bookbagofholding.bookrename import nameVars
from bookbagofholding.calibre import calibreTest
from bookbagofholding.common import clearLog
from bookbagofholding.formatter import check_int
from bookbagofholding.metadata import google, hardcover, openlibrary, sources
from bookbagofholding.web import care, search_providers, settings, system, users
from bookbagofholding.web.answers import changes, no_store, refuse
from bookbagofholding.web.auth import get_current_user


def _answers(handler):
    """ For everything that someone can fill in wrong """
    @functools.wraps(handler)
    def answer(self, *args, **kwargs):
        try:
            return handler(self, *args, **kwargs)
        except settings.Wrong as problem:
            return refuse(400, str(problem))
    return answer


def _read(values):
    try:
        found = json.loads(values or '{}')
    except ValueError:
        found = None
    if not isinstance(found, dict):
        raise settings.Wrong('Bookbag could not read this. Load the page again.')
    return found


def _source_states():
    """ Whether each book source can be used now """
    return [{'name': source.name, 'label': source.label, 'state': 'unset' if state.unset else 'wrong' if state.problem else
             'paused' if state.message else 'ready', 'message': state.message}
            for source in sources.SOURCES for state in [source.state()]]


class SettingsHandlers:

    # ONE SECTION AT A TIME ########################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataSettings(self):
        no_store()
        return {**settings.show(get_current_user()), 'sources': _source_states()}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataSaveSettings(self, section='', values=''):
        settings.save(get_current_user(), section, _read(values))
        return {**settings.show(get_current_user()), 'sources': _source_states()}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataTestApp(self, app='', values=''):
        """ With the settings on the page, which don't have to be saved. The other tests do the same """
        works, message = settings.test_app(app, _read(values))
        return {'works': works, 'message': message}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataTestSource(self, source='', values=''):
        with settings.trying('sources', _read(values)):
            config = bookbagofholding.CONFIG
            if source == 'hardcover':
                works, message = hardcover.test_token(config['HC_TOKEN'])
            elif source == 'openlibrary':
                works, message = openlibrary.test(config['OL_CONTACT'])
            elif source == 'google':
                works, message = google.test(config['GB_API'])
            else:
                return refuse(400, 'There is no such source.')
        return {'works': bool(works), 'message': message}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataCheckFolders(self, values=''):
        return {'problems': settings.check_folders([str(path) for path in _read(values).get('paths', [])][:20])}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataNames(self, values=''):
        """ What a book would be called with these names """
        with settings.trying('names', _read(values)):
            found = nameVars('test')
        audio = found['AudioFile'].replace('$Part', '01').replace('$Total', '12')
        return {'EBOOK_DEST_FOLDER': found['FolderName'], 'EBOOK_DEST_FILE': found['BookFile'] + '.epub',
                'AUDIOBOOK_DEST_FILE': audio + '.mp3'}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataTestCalibre(self, values=''):
        """ It adds an empty book to Calibre and removes it again """
        with settings.trying('calibre', _read(values)):
            try:
                message = calibreTest() if bookbagofholding.CONFIG['IMP_CALIBREDB'] else 'Enter the Calibre program first.'
            except Exception as e:
                logger.error('Test of Calibre failed: %s %s' % (type(e).__name__, e))
                message = 'Bookbag could not start this program.'
        return {'works': 'WRITE ok' in message, 'message': message}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataApiKey(self, action=''):
        """ Shows the API key, or makes a new one. access.py doesn't list this, so it is only for admins """
        no_store()
        if action == 'new':
            bookbagofholding.CONFIG['API_KEY'] = secrets.token_hex(16)
            bookbagofholding.config_write('General')
            logger.info('Made a new API key')
        elif action != 'show':
            return refuse(400, 'There is no such action.')
        return {'key': bookbagofholding.CONFIG['API_KEY']}

    # SCHEDULES ####################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataSchedules(self):
        no_store()
        return {'tasks': system.tasks()}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataRunTask(self, task=''):
        if task not in system.TASKS:
            return refuse(400, 'There is no such task.')
        return {'saved': True} if system.run_task(task) else refuse(409, 'This task is running already.')

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataPauseTasks(self, pause=''):
        system.pause_tasks(bool(pause))
        return {'tasks': system.tasks()}

    # SEARCH PROVIDERS #############################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataProviders(self):
        no_store()
        return search_providers.show()

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataSaveProvider(self, id='', was='', values=''):
        """ Without an id, it is a new one. was is the address that it had when the page loaded """
        search_providers.save(id, was, _read(values))
        return search_providers.show()

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataTestProvider(self, id='', was='', values=''):
        started = time.time()
        works = search_providers.test(id, was, _read(values))
        return {'works': works, 'seconds': round(time.time() - started, 1)}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataRemoveProvider(self, id='', was=''):
        search_providers.remove(id, was)
        return search_providers.show()

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataUnpauseProviders(self, id=''):
        search_providers.unpause(id)
        return search_providers.show()

    # USERS ########################################################
    # access.py doesn't list these, so they are only for admins

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataUsers(self):
        no_store()
        return {'users': users.show(get_current_user()), 'method': bookbagofholding.CONFIG['AUTH_METHOD']}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataSaveUser(self, id='', username='', name='', email='', role=''):
        saved = users.save(id, username, name, email, role)
        return {'id': saved, 'link': '' if id else users.password_link(saved)}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataDeleteUser(self, id=''):
        users.delete(get_current_user(), id)
        return {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @_answers
    def dataPasswordLink(self, id=''):
        no_store()
        return {'link': users.password_link(id)}

    # LOGS #########################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataLogs(self, q='', level='INFO', place='', limit='0'):
        no_store()
        return system.logs(q, level, place, check_int(limit, 0))

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataLogLevel(self, details=''):
        system.log_details(bool(details))
        return {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataClearLogs(self):
        logger.info(clearLog())
        return {'saved': True}

    @cherrypy.expose
    def downloadLog(self):
        """ A copy without passwords and keys, for a bug report """
        path = system.save_logs()
        if not path:
            raise cherrypy.HTTPError(500, 'Bookbag could not save the log. The folder for log files is missing.')
        no_store()
        return serve_file(path, 'application/zip', 'attachment', 'bookbag-log-%s.zip' % time.strftime('%Y-%m-%d'))

    # STATUS #######################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataStatus(self):
        no_store()
        return system.status()

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataResetCounters(self):
        system.reset_counters()
        return system.status()

    # MAINTENANCE ##################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataFindPictures(self):
        return {'saved': True} if care.find_pictures() else refuse(409, 'Bookbag is looking for them already.')
