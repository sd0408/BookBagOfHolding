#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
Tests what people see when an address is wrong or something fails.
"""

from unittest.mock import patch

import cherrypy
import pytest

from bookbagofholding.unittests.test_web_access import Site
from bookbagofholding.web import errors


class Broken:
    @cherrypy.expose
    def refused(self):
        raise cherrypy.HTTPError(403, 'Ask <an> admin.')

    @cherrypy.expose
    def broken(self):
        raise ValueError('a secret detail')

    @cherrypy.expose
    def gone(self):
        raise cherrypy.HTTPError(404, 'This book is gone.')


@pytest.fixture
def site(api_config, temp_db):
    site = Site(Broken())
    site.app.config['/'] = {'error_page.default': errors.page}
    return site


BROWSER = {'HTTP_ACCEPT': 'text/html,*/*'}


def test_a_wrong_address(site):
    answer = site.get('/nonsense', **BROWSER)
    assert answer['status'] == 404 and 'There is nothing here' in answer['body'] and 'href="/home"' in answer['body']
    assert 'Traceback' not in answer['body'] and 'nonsense' not in answer['body']
    assert 'This book is gone.' in site.get('/gone', **BROWSER)['body']


def test_something_refused(site):
    answer = site.get('/refused', **BROWSER)
    assert answer['status'] == 403 and 'Ask &lt;an&gt; admin.' in answer['body']


def test_a_failure_goes_to_the_log(site):
    with patch.object(errors, 'logger') as logger:
        answer = site.get('/broken', **BROWSER)
    assert answer['status'] == 500 and 'Something went wrong' in answer['body'] and 'secret' not in answer['body']
    assert '/broken' in logger.error.call_args.args[0] and "ValueError: a secret detail" in logger.error.call_args.args[0]


def test_an_app_gets_only_the_text(site):
    answer = site.get('/refused')
    assert (answer['status'], answer['body'].strip()) == (403, 'Ask <an> admin.')  # CherryPy adds spaces
    assert answer['headers']['Content-Type'].startswith('text/plain')
    assert '<html' not in site.get('/refused', HTTP_X_REQUESTED_WITH='XMLHttpRequest', **BROWSER)['body']
