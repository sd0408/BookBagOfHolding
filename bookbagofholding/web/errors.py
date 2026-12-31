#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software, licensed under the GNU GPL v3.


"""
What people see instead of a page when an address is wrong, or when something fails. It doesn't need the files of the
new pages, a template or the database, because any of those can be what failed.
"""

import html

import cherrypy

from bookbagofholding import logger

PAGE = '''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>%(title)s - Bookbag of Holding</title>
    <link rel="icon" href="%(root)s/images/ll32.png">
    <style>
        body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 24px;
               box-sizing: border-box; background: #10312d; color: #14211f; font: 16px/1.5 system-ui, sans-serif; }
        main { width: 100%%; max-width: 400px; box-sizing: border-box; padding: 36px 32px; border-radius: 16px; background: #fff; }
        h1 { margin: 16px 0 8px; font-size: 26px; line-height: 1.2; }
        p { margin: 0 0 20px; overflow-wrap: anywhere; }
        a { display: inline-block; padding: 11px 18px; border-radius: 10px; background: #10312d; color: #fff;
            font-weight: 600; text-decoration: none; }
        @media (prefers-color-scheme: dark) {
            body { background: #091110; color: #e8f0ed; }
            main { background: #15211e; }
            a { background: #e8f0ed; color: #14211f; }
        }
    </style>
</head>
<body>
    <main>
        <img src="%(root)s/images/ll128.png" alt="" width="72" height="72">
        <h1>%(title)s</h1>
        <p>%(text)s</p>
        <a href="%(root)s/home">Go to Home</a>
    </main>
</body>
</html>
'''


def page(status, message, traceback, version):
    """ CherryPy calls this for every error but 401, and escapes the texts before """
    code = int(status.split()[0])
    if code >= 500:
        logger.error('%s failed: %s' % (cherrypy.request.path_info, html.unescape(traceback or message)))
        message = 'Bookbag could not do this. The log says more.'
    headers = cherrypy.request.headers
    # a script or an app gets only the text
    if 'text/html' not in headers.get('Accept', '') or headers.get('X-Requested-With'):
        cherrypy.response.headers['Content-Type'] = 'text/plain;charset=utf-8'
        return html.unescape(message)
    if code >= 500:
        title = 'Something went wrong'
    elif code == 404:
        title = 'There is nothing here'
        if message.startswith('The path '):  # what CherryPy says about an address without a handler
            message = 'Bookbag has no page with this address.'
    elif code == 403:
        title = 'This is not for you'
    else:
        title = 'Bookbag can not do this'
    cherrypy.response.headers['Content-Type'] = 'text/html;charset=utf-8'
    return PAGE % {'title': title, 'text': message, 'root': cherrypy.request.script_name}
