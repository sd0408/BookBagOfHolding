#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What the pages for getting in and the profile ask for, as json. WebInterface inherits these handlers.

See web/data.py for the rules. The work is in web/entry.py and web/profile.py. web/access.py lists most of the first
part as public, because nobody is signed in there yet.
"""

import cherrypy

import bookbagofholding
from bookbagofholding.formatter import check_int
from bookbagofholding.web import entry, pages, profile
from bookbagofholding.web.answers import answers, changes, no_store, refuse
from bookbagofholding.web.auth import generate_user_api_key, get_current_user, get_user_count, revoke_user_api_key


class EntryHandlers:

    # WITHOUT SIGNING IN ###########################################

    @cherrypy.expose
    def askAccess(self):
        """ Where someone asks for an account. It only has a new version """
        if not pages.built('askAccess') or not bookbagofholding.CONFIG['ASK_ACCOUNT']:
            raise cherrypy.HTTPRedirect('home')
        return pages.page_file('askAccess')

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataEntry(self):
        """ What the pages for getting in need to know. Everyone can read this """
        no_store()
        config = bookbagofholding.CONFIG
        return {'method': config['AUTH_METHOD'], 'ask': bool(config['ASK_ACCOUNT']), 'contact': config['ADMIN_EMAIL'],
                'users': bool(get_user_count()), 'admin': pages.is_admin(pages.signed_in())}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @answers
    def dataSignIn(self, username='', password='', stay='', to=''):
        entry.sign_in(username, password, bool(stay))
        return {'to': entry.safe_address(to) or 'home'}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @answers
    def dataAskLink(self, username='', email=''):
        entry.ask_for_link(username, email)
        return {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @answers
    def dataAskAccount(self, username='', name='', email='', message=''):
        entry.ask_for_account(username, name, email, message)
        return {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataPasswordFor(self, token=''):
        """ Whose password someone can choose with this link """
        no_store()
        user = entry.user_for_link(token)
        return {'username': user['UserName'] if user else ''}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @answers
    def dataNewPassword(self, token='', password=''):
        entry.use_link(token, password)
        return {'saved': True}

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @answers
    def dataMakeAdmin(self, username='', password=''):
        """ The first step of the setup. The others use the handlers of the settings """
        entry.make_admin(username, password)
        return {'saved': True}

    # FOR ADMINS ###################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @answers
    def dataLookIn(self, kind='', path=''):
        return entry.look_in(kind, path)

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataForgetQuestion(self, id=''):
        entry.forget_question(check_int(id, 0))
        return {'saved': True}

    # THE PROFILE ##################################################

    @cherrypy.expose
    @cherrypy.tools.json_out()
    def dataProfile(self):
        no_store()
        return profile.show(get_current_user())

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @answers
    def dataSaveProfile(self, username='', name='', email='', bookType=''):
        profile.save(get_current_user(), username, name, email, bookType)
        return profile.show(get_current_user())

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @answers
    def dataChangePassword(self, current='', password=''):
        profile.change_password(get_current_user(), current, password)
        return profile.show(get_current_user())

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    def dataOwnKey(self, action=''):
        """ A new key is shown once """
        no_store()
        user = get_current_user()
        if action == 'new':
            return {'key': generate_user_api_key(user['UserID'])}
        if action == 'remove':
            revoke_user_api_key(user['UserID'])
            return {'key': ''}
        return refuse(400, 'There is no such action.')

    @cherrypy.expose
    @cherrypy.tools.json_out()
    @changes
    @answers
    def dataSignOut(self, session=''):
        profile.sign_out(get_current_user(), session)
        return profile.show(get_current_user())
