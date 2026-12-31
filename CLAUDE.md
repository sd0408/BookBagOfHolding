# Bookbag of Holding - System Architecture Documentation

## Overview

Bookbag of Holding is an open-source book/magazine metadata aggregation and download automation system. It monitors authors and retrieves metadata for digital reading materials (ebooks, audiobooks, magazines, comics) by integrating with multiple book databases and download sources.

**License:** GNU GPL v3
**Source Repository:** [GitHub](https://github.com/sd0408/BookBagOfHolding)
**Public Documentation:** https://bookbagofholding.gitlab.io/

---

## Quick Reference

| Item | Details |
|------|---------|
| **Entry Point** | `BookBagOfHolding.py` |
| **Config File** | `config.ini` (INI format) |
| **Database** | SQLite 3 with WAL mode (schema version 61) |
| **Web Framework** | CherryPy + Mako templates, and Next.js for the new pages (see "New Pages") |
| **Scheduler** | APScheduler |
| **Python Version** | Python 3.12+ |
| **Default Port** | 5299 |

---

## Workflow Requirements

### Testing Requirements

**IMPORTANT:** When adding or modifying code, you MUST:

1. **Write unit tests** for any new functions, classes, or significant code changes
2. **Update existing tests** if behavior changes
3. **Run the full test suite** after completing each task:

```bash
source .venv/bin/activate && python -m pytest bookbagofholding/unittests/
```

Do not consider a task complete until:
- New code has corresponding unit tests in `bookbagofholding/unittests/`
- All tests pass (both new and existing)
- If tests fail, fix the issues before moving on

### Test File Conventions

- Test files go in `bookbagofholding/unittests/`
- Name test files `test_<module>.py` matching the module being tested
- Use pytest fixtures from `conftest.py` for database and config setup
- Mock external dependencies (cherrypy, database) as needed

### Documentation Requirements

**IMPORTANT:** Keep the README.md updated as the project evolves.

When making changes that affect user-facing functionality, you MUST update `README.md`:

1. **New Features** - Add to the Features section and Usage documentation
2. **Configuration Changes** - Update the Configuration section with new settings
3. **API Changes** - Update the REST API documentation
4. **New Dependencies** - Update installation instructions if needed
5. **Breaking Changes** - Clearly document in a visible location
6. **New Download Clients/Providers** - Add to the appropriate tables

The README serves as both user documentation and contributor guide. It should always reflect the current state of the application.

**README Structure:**
- `README.md` - User-facing documentation (installation, usage, configuration)
- `CLAUDE.md` - Developer/architecture documentation (this file)

When in doubt, update the README. Outdated documentation is worse than no documentation.

---

## Project Structure

```
BookBagOfHolding/
├── BookBagOfHolding.py              # Main entry point
├── bookbagofholding/                # Core application package
│   ├── __init__.py               # Global config, constants, initialization (68KB)
│   ├── webStart.py               # CherryPy server initialization
│   ├── webServe.py               # Web interface routes (226KB, 154+ handlers)
│   ├── web/access.py             # Who may call which handler and API command. Read before adding one
│   ├── web/pages.py              # Shows the old or the new version of a page, and sends the new files
│   ├── web/data.py               # The json that the new pages ask for
│   ├── web/book_data.py          # The same for everything about books: the handlers
│   ├── web/books.py              # What those handlers do. Filters, getting books, releases, editing
│   ├── web/author_data.py        # The handlers for authors, series and adding them
│   ├── web/authors.py            # Lists, gets, edits and removes authors, and the books of a series
│   ├── web/adding.py             # Finds new authors and books at the sources, and reads csv files
│   ├── web/search_data.py        # The handlers for the search box, requests and the reading list
│   ├── web/asked.py              # Lists and stops what friends asked for
│   ├── web/activity_data.py      # The handlers for downloads, the history, blocked releases and lookups
│   ├── web/activity.py           # Lists and changes those, and looks for another release
│   ├── bookrequests.py           # Remembers who asked for which book. Call remember() before a book becomes Wanted
│   ├── web/searches.py           # What Activity > Searches shows, and the settings of the pace
│   ├── web/care_data.py          # The handlers for Review, Maintenance, the library update and cleanup
│   ├── web/review.py             # Questions about duplicates, and files without a book
│   ├── web/care.py               # Scans, the export and restarting
│   ├── web/entry_data.py         # The handlers for signing in, the first setup, password links and the profile
│   ├── web/entry.py              # What the first three do. Everyone can reach it without signing in
│   ├── web/profile.py            # What people change about their own account
│   ├── web/settings_data.py      # The handlers for the settings, providers, users, logs, schedules and status
│   ├── web/settings.py           # Every setting that the new pages show, and how a section is checked and saved
│   ├── web/search_providers.py   # Lists, saves, tests and removes search providers
│   ├── web/users.py              # Adds and changes users, and always keeps an admin
│   ├── web/system.py             # Schedules, the log and the system status
│   ├── web/errors.py             # The page for wrong addresses and failures. Failures go to the log
│   ├── web/answers.py            # How handlers answer, and @changes
│   ├── web/auth.py               # Users, roles, passwords and sessions
│   ├── api.py                    # REST API endpoints (100+ commands)
│   ├── database.py               # SQLite abstraction layer
│   ├── dbupgrade.py              # Schema versioning (v1-v61)
│   ├── common.py                 # Utilities & scheduler management
│   ├── logger.py                 # Rotating log system
│   ├── cache.py                  # HTTP caching & requests
│   ├── gbquota.py                # Google Books daily quota tracking and pause
│   ├── metadata_jobs.py          # Saved queue of metadata lookups, with retries
│   ├── fuzz.py                   # Scores how alike two titles are. Use this, not rapidfuzz itself
│   ├── formatter.py              # Text/data formatting utilities
│   ├── classes.py                # Data model classes (NZB, torrent results)
│   │
│   ├── metadata/                 # Everything that knows about book data sources
│   │   ├── record.py             # Book, Query and Result, shared by every source
│   │   ├── hardcover.py          # Hardcover source, and its token
│   │   ├── openlibrary.py        # Open Library source
│   │   ├── google.py             # Google Books source
│   │   ├── gate.py               # Paces requests, pauses after limits and outages
│   │   ├── identity.py           # Which book in the library is which at a source, and questions for admins
│   │   ├── matching.py           # Compares titles and authors, merges duplicates
│   │   ├── languages.py          # Languages and isbns, chooses an edition
│   │   ├── sources.py            # The list of sources, asked in order
│   │   ├── search.py             # Ranks what the sources find for a search
│   │   ├── migrate.py            # Moves an existing library to another source, with a report and undo
│   │   ├── cleanup.py            # Deletes books that the new source doesn't know and that aren't on disk
│   │   └── library.py            # Saves books from the sources in the database
│   │
│   ├── # Search & Providers
│   ├── searchbook.py             # Searches for one or a few books, right now
│   ├── search_queue.py           # When to search for each wanted book, and the thread that does it
│   ├── indexers.py               # Counts requests to indexers, and keeps searches in the background under 80%
│   ├── searchmag.py              # Magazine search logic
│   ├── searchrss.py              # RSS/Wishlist search
│   ├── providers.py              # Provider adapter interface
│   ├── torrentparser.py          # TPB, KAT, WWT, ZOO, LIME, TDL parsers
│   ├── directparser.py           # LibGen direct parsing
│   │
│   ├── # Download Clients
│   ├── downloadmethods.py        # NZB & torrent download dispatch
│   ├── sabnzbd.py                # SABnzbd integration
│   ├── nzbget.py                 # NZBGet integration
│   ├── qbittorrent.py            # qBittorrent integration
│   ├── rtorrent.py               # rTorrent integration
│   ├── utorrent.py               # uTorrent integration
│   ├── transmission.py           # Transmission integration
│   ├── deluge.py                 # Deluge integration
│   ├── synology.py               # Synology DownloadStation
│   │
│   ├── # Library Management
│   ├── librarysync.py            # Library scanning & import
│   ├── postprocess.py            # Download post-processing (104KB)
│   ├── bookwork.py               # Book metadata & series management
│   ├── bookrename.py             # File renaming utilities
│   ├── magazinescan.py           # Magazine management
│   ├── importer.py               # CSV & book import
│   ├── calibre.py                # Calibre integration
│   ├── images.py                 # Image download & caching
│   │
│   ├── # Services
│   ├── opds.py                   # OPDS catalog service
│   ├── rssfeed.py                # RSS feed generation
│   ├── notifiers/                # Notification backends (14 services)
│   │
│   ├── # Utilities
│   ├── version.py                # Version info
│   ├── versioncheck.py           # Update checker
│   ├── csvfile.py                # CSV handling
│   ├── resultlist.py             # Search result processing
│   ├── magnet2torrent.py         # Magnet link conversion
│   └── unittests/                # Unit tests
│
├── cherrypy/                     # Bundled CherryPy framework
├── mako/                         # Bundled Mako template engine
├── lib/                          # Bundled Python 2 libraries
│   ├── apscheduler/              # Job scheduler
│   ├── requests/                 # HTTP library
│   ├── bencode/                  # Torrent encoding
│   ├── deluge_client/            # Deluge RPC
│   ├── cherrypy_cors.py          # CORS support
│   └── six/                      # Python 2/3 compatibility
├── lib3/                         # Bundled Python 3 libraries
│
├── data/
│   ├── interfaces/
│   │   ├── bookstrap/            # Modern Bootstrap UI (Mako templates)
│   │   └── legacy/               # Legacy UI template
│   ├── css/                      # Stylesheets
│   ├── js/                       # JavaScript assets
│   └── images/                   # UI images
│
├── frontend/                     # The new pages. Built into data/frontend, which is not in git
│   ├── app/                      # One folder for each page, with the name of its handler
│   ├── components/               # The menu, the pages and their parts
│   ├── lib/                      # Requests, the menu entries, the theme
│   └── tests/                    # vitest
│
├── init/                         # OS-specific init scripts
│   ├── bookbagofholding.service     # systemd service file
│   ├── bookbagofholding.init        # init.d script
│   └── ...
│
└── # Example Files
    ├── example_custom_notification.py
    ├── example_ebook_convert.py
    ├── example_preprocessor.py
    └── example.monthnames.json
```

---

## Tech Stack

### Core Framework
| Component | Technology | Version/Notes |
|-----------|------------|---------------|
| Web Server | CherryPy | v18+ bundled |
| Templates | Mako | Bundled |
| Database | SQLite 3 | WAL mode, FK enforced |
| Scheduler | APScheduler | Bundled in lib/ |
| HTTP Client | Requests | Bundled in lib/ |

### Python Compatibility
- Python 3.12+ required
- Dependencies managed via `pyproject.toml`

### Key Libraries
- **RapidFuzz** - Fuzzy string matching for book/author verification
- **BeautifulSoup4** - HTML parsing for web scraping
- **FeedParser** - RSS/Atom feed parsing
- **Bencode** - Torrent file encoding/decoding

---

## Architecture

### Startup Flow

```
BookBagOfHolding.py
    │
    ├── Parse command-line arguments (optparse)
    ├── Set paths (PROG_DIR, DATADIR, CONFIGFILE)
    ├── Detect system encoding
    │
    └── bookbagofholding.initialize()
        ├── Create/verify data directories
        ├── Initialize logging system
        ├── Load config.ini → CONFIG dict
        ├── Connect to SQLite database
        ├── Check/upgrade database schema
        └── Initialize cache directories
            │
            └── webStart.initialize()
                ├── Configure CherryPy
                ├── Set up static file serving
                ├── Register URL routes
                └── Start CherryPy engine
                    │
                    └── bookbagofholding.start()
                        ├── Start APScheduler
                        ├── Schedule background jobs
                        └── Enter main event loop
```

### Command-Line Options

```
-d, --daemon      Run as daemon (non-Windows)
-q, --quiet       Don't log to console
--debug           Show debug log messages
--nolaunch        Don't open browser
--update          Force update check
--port PORT       Override HTTP port
--datadir DIR     Override data directory
--config FILE     Override config file
-p, --pidfile     Write PID to file
--loglevel LEVEL  Set debug log level
--reset-password USERNAME  Ask for a new password for this user, save it and exit
```

### Threading Model

| Thread Name | Purpose |
|-------------|---------|
| MAIN | Main event loop, signal handling |
| WEBSERVER | CherryPy HTTP server |
| BOOKSEARCHES | Searches for wanted books, one at a time |
| search_magazine | Magazine search task |
| PostProcessor | Download post-processing |
| checkForUpdates | Version checking |
| sync_to_gr | Goodreads sync |
| METADATAJOBS | Runs the saved metadata lookups |

---

## Database Schema

**Database Version:** 61 (stored as `PRAGMA user_version`)

### Core Tables

#### authors
```sql
AuthorID        TEXT UNIQUE PRIMARY KEY
AuthorName      TEXT UNIQUE
AuthorImg       TEXT          -- Author image URL
AuthorLink      TEXT          -- Goodreads link
LastBookImg     TEXT          -- Most recent book cover
Status          TEXT          -- Active/Paused/Ignored
HaveBooks       INTEGER       -- Count of owned books
TotalBooks      INTEGER       -- Total known books
UnignoredBooks  INTEGER       -- Non-ignored count
Manual          INTEGER       -- User edited flag
GRfollow        INTEGER       -- Goodreads follow status
LastBookID      TEXT          -- Most recent book ID
NewBooks        TEXT          -- Status for new eBooks by this author, empty to use the setting
NewAudio        TEXT          -- The same for new audiobooks
```

#### books
```sql
BookID          TEXT UNIQUE PRIMARY KEY
AuthorID        TEXT FK → authors (CASCADE DELETE)
BookName        TEXT
BookSub         TEXT          -- Subtitle
BookDesc        TEXT          -- Description
BookGenre       TEXT
BookIsbn        TEXT
BookPub         TEXT          -- Publisher
BookRate        TEXT          -- Rating
BookPages       INTEGER
BookImg         TEXT          -- Cover image
BookFile        TEXT          -- File path
BookDate        TEXT          -- Publication date
BookLang        TEXT          -- Language code
Status          TEXT          -- Open/Wanted/Have/Skipped
Manual          INTEGER       -- User edited
SeriesDisplay   TEXT          -- Formatted series info
BookLibrary     TEXT          -- Import date
AudioFile       TEXT          -- Audiobook path
AudioStatus     TEXT          -- Audio status
WorkPage        TEXT          -- Goodreads work URL
WorkID          TEXT          -- Goodreads work ID
Requester       TEXT          -- User who requested
```

#### wanted
```sql
BookID          TEXT FK → books
NZBurl          TEXT          -- Download URL
NZBtitle        TEXT          -- Search result title
NZBdate         TEXT          -- Posted date
NZBprov         TEXT          -- Provider name
NZBsize         TEXT          -- File size
Status          TEXT          -- Snatched/Processed/Failed
Source          TEXT          -- Download client name
DownloadID      TEXT          -- Client tracking ID
DLResult        TEXT          -- Download result code
```

#### magazines
```sql
Title           TEXT UNIQUE PRIMARY KEY
Regex           TEXT          -- Match pattern
Status          TEXT          -- Active/Paused
IssueStatus     TEXT          -- Default issue status
MagazineAdded   TEXT
LastAcquired    TEXT
IssueDate       TEXT
LatestCover     TEXT          -- Cached cover path
DateType        TEXT          -- Date format type
CoverPage       INTEGER       -- Cover page number
```

#### series
```sql
SeriesID        INTEGER UNIQUE PRIMARY KEY
SeriesName      TEXT
Status          TEXT          -- Active/Ignored
Have            INTEGER       -- Owned count
Total           INTEGER       -- Total books
```

#### member (series membership)
```sql
SeriesID        INTEGER FK → series (CASCADE)
BookID          TEXT FK → books (CASCADE)
WorkID          TEXT
SeriesNum       TEXT          -- Position in series
```

#### users
```sql
UserID          TEXT UNIQUE PRIMARY KEY
UserName        TEXT UNIQUE
Password        TEXT          -- MD5 hashed
Email           TEXT
Perms           INTEGER       -- Permission bitmask
HaveRead        TEXT          -- Goodreads read list
ToRead          TEXT          -- Goodreads to-read list
BookType        TEXT          -- Preferred format
SendTo          TEXT          -- Email destination
```

### Other Tables
- **issues** - Magazine issues (FK → magazines)
- **seriesauthors** - Series-author relationships
- **sync** - Goodreads/Calibre sync state
- **isbn** - ISBN word index for searching
- **failedsearch** - Failed search tracking with retry
- **languages** - ISBN-language mapping
- **stats** - Metadata statistics
- **downloads** - Provider download counts
- **pastissues** - Historical magazine issues
- **metadata_jobs** - Metadata lookups waiting to be done (see metadata_jobs.py)
- **book_ids** - IDs of our books at the sources (FK → books). One book can have several, and several can share one
- **author_ids** - IDs of our authors at the sources, and when we last loaded their books from each (FK → authors)
- **library_update**, **library_checks**, **library_check_books** - Progress and report of moving the library to another source (see metadata/migrate.py)
- **cleanup_books**, **deleted_books** - Which unmatched books are on disk, and what was deleted, so it isn't added again (see metadata/cleanup.py)
- **search_queue** - When to search for each wanted book, and which ones we stopped with (see search_queue.py)
- **search_run** - When the last search for all began, and for how many books
- **indexer_use**, **indexer_limits** - Requests in each hour, and what the indexers say about their limits (see indexers.py)
- **book_searches** - When we last searched for a book in each format, and what came of it
- **saved_views** - Filters and columns of the Books page that someone saved
- **book_requests** - Which friend asked for which book, also before the book is in the library (see bookrequests.py)
- **account_questions** - Who asks for an account or a new password, until an admin answers (see web/entry.py)
- **book_reviews** - Books that may be the same as one we have, until an admin decides

---

## Configuration System

### Config File Format
INI format via `configparser`, stored in `config.ini`

### Key Configuration Sections

```ini
[General]
HTTP_PORT = 5299
HTTP_HOST = 0.0.0.0
HTTP_ROOT = /
HTTPS_ENABLED = 0
HTTP_LOOK = bookstrap          # UI theme: bookstrap/legacy
LAUNCH_BROWSER = 1
API_ENABLED = 1
USER_ACCOUNTS = 0
EBOOK_DIR = /path/to/ebooks
AUDIO_DIR = /path/to/audiobooks
DOWNLOAD_DIR = /path/to/downloads

[SearchScan]
SEARCH_BOOKINTERVAL = 360      # Minutes between looking for newly wanted books, 0 for no searches by itself
SEARCH_SHARE = 80              # Percent of the limit of an indexer for searches by itself
SEARCH_ASSUMED = 100           # Requests a day for an indexer with an unknown limit
SEARCH_MINDAYS = 7             # Each book waits a random number of days between these two
SEARCH_MAXDAYS = 30
SEARCH_TRIES = 2               # Searches without a result before we stop with a book, 0 for never
SEARCH_MAGINTERVAL = 360       # Hours between magazine searches
SCAN_INTERVAL = 10             # Minutes between post-processing
SEARCHRSS_INTERVAL = 20        # Minutes between RSS searches
WISHLIST_INTERVAL = 24         # Hours between wishlist checks
VERSIONCHECK_INTERVAL = 24     # Hours between update checks

[Quality]
MATCH_RATIO = 80               # Fuzzy matching threshold
DLOAD_RATIO = 90               # Download decision threshold
REJECT_WORDS = sample,xxx      # Words to reject
REJECT_MAXSIZE = 0             # Max file size (MB, 0=unlimited)
EBOOK_TYPE = epub,mobi,pdf     # Accepted ebook formats
AUDIOBOOK_TYPE = mp3,m4b       # Accepted audiobook formats

[API Keys]
GR_API =                       # Goodreads API key
SOURCE_ORDER = hardcover, openlibrary, google
HC_TOKEN =                     # Hardcover token, required for new installations
OL_CONTACT =                   # Sent to Open Library
GB_API =                       # Google Books API key
GB_LIMIT = 0                   # Google Books requests a day, 0 if unknown
LT_DEVKEY =                    # LibraryThing developer key
```

### Configuration Categories

1. **CONFIG_GIT** - Git/update related settings
2. **CONFIG_NONWEB** - Internal settings not exposed in web UI
3. **CONFIG_NONDEFAULT** - Advanced features (OPDS, audiobooks, etc.)
4. **CONFIG_DEFINITIONS** - Main settings with type, section, default

### Configuration Access
```python
import bookbagofholding

# Read config value
value = bookbagofholding.CONFIG['HTTP_PORT']

# Write config value
bookbagofholding.CONFIG['HTTP_PORT'] = 8080
bookbagofholding.config_write('General')
```

---

## Web Interface

### URL Routes (WebInterface class in webServe.py)

| Route | Handler | Purpose |
|-------|---------|---------|
| `/` | index() | Dashboard |
| `/config` | config() | Settings page |
| `/authors` | authors() | Author list |
| `/author/<id>` | authorPage() | Author details |
| `/books` | books() | Book list |
| `/book/<id>` | bookPage() | Book details |
| `/magazines` | magazines() | Magazine list |
| `/issues/<title>` | issues() | Magazine issues |
| `/series` | series() | Series list |
| `/members/<id>` | members() | Series members |
| `/audio` | audio() | Audiobooks |
| `/logs` | logs() | Log viewer |
| `/history` | history() | Download history |
| `/search/<type>` | search() | Manual search |
| `/api` | api() | REST API endpoint |
| `/opds/*` | OPDS class | OPDS catalog |

### Template System
- **Engine:** Mako
- **Location:** `data/interfaces/modern/`
- **Features:** Permission checking, caching, auto-reload in debug mode

### New Pages

The frontend is being rewritten with Next.js, React and Tailwind CSS, on the branch `epic/new-frontend`. That branch is
merged into master after each phase, so every phase must be ready for production.

- Next.js only runs during the build. `output: "export"` writes plain files, which `web/pages.py` sends. There is no
  Node.js in the Docker image, so server actions, middleware and dynamic routes don't work.
- A page keeps the address of the old one. Its handler has `@switchable`, which sends the new page or continues with the
  old template. IDs stay in the query, like `authorPage?AuthorID=...`.
- The new version is the default. `OLD_PAGES` in config.ini has the pages that an admin set back, and the cookie
  `bookbag_pages` what someone chose for themselves. Without the built files everyone gets the old page.
- All links and requests are relative, because Bookbag can run under `HTTP_ROOT`. Use `<a>` and not `next/link`, because
  the server decides which version to show.
- The new pages must work next to the old ones: link to the handler, whether it has a new version or not. An old page
  about the settings belongs in the list in `lib/settings.ts`, and anything else in `mainMenu()` in `lib/menu.ts`.

To add a page: make `frontend/app/<handler>/page.tsx`, add the handler to `PAGES` in `web/pages.py` and put `@switchable`
under its `@cherrypy.expose`. Put its data in `web/data.py`, or in a class of its own like `BookHandlers` in
`web/book_data.py`, with a name that starts with `data`, and list that in `web/access.py`. Anything that changes something needs `@changes`. Add the page to `browser_tests/test_new_pages.py` or another file there, and
to `HAVE_NEW_VERSION` in `test_pages.py`.

`book`, `editBook`, `seriesMembers`, `bookSearches`, `bookRequests`, `readingList`, `maintenance` and `askAccess` have no old version, so they stay out of `PAGES`.
`search` and `searchForAuthor` are the same new page. Lists of books use `components/book-list.tsx`, with `useBookRows()` for getting and selecting them.

The tabs of Activity are pages of their own, each in `ActivityShell`. A list there is a `Grid`, which is a table on a
wide screen and cards on a phone, with `useParts()` for getting its rows and `selection` for ticking them. `UserBlacklisted` is the only reason in the table
`blacklist` that always blocks a release, and only for one book. The settings can switch off the others.

`shutdown` and `restart` open Maintenance, which asks first. The Docker image sets `BOOKBAG_SUPERVISED=1`, because s6 starts
Bookbag again when it ends. Without it, a restart starts the next copy itself. A lookup can start later with
`enqueue(delay=...)`, so that a click by mistake can be undone.

To add a setting, put it in `CONFIG_DEFINITIONS` and in a group in `web/settings.py`, and the page and its search show it. A
section with parts of its own has them in `components/settings-parts.tsx`. The browser never gets a saved password or key: it only
hears whether there is one, and sends an empty text to keep it or null to remove it. A test of settings that aren't saved
uses `trying()`. Pages in the settings use `SettingsShell`. Someone who may not open the settings gets Maintenance and Logs in the
main menu.

The pages in `ENTRY` in `web/pages.py` open before someone signs in. `home` leads to `signIn`, or to `setup` while there are no
users, and `to` is the page that someone wanted. Their handlers are in `PUBLIC` in `web/access.py`, so they must not say
whether an account exists, and anything that someone can guess needs a limit. The later steps of the setup use the handlers of
the settings. A page shows a form only after it runs, because what a password manager fills in before that gets lost.
`dbupdate.html` is what everyone sees during an upgrade, and stays when the old pages go.

Lists use `components/list.tsx`, and keep their filters in the address with `useAddress()`. The server filters, sorts and
sends one part at a time, because a library can have 45,000 books. A search that someone asks for goes through
`searchbook.search_now()`, so a book is never searched twice at once. It sends many books to `search_queue.py`. Never search
for many books in a loop of your own: anything that isn't for a person who waits belongs in `indexers.Search(background=True)`.
A book with `Stopped` in `search_queue` must never get back into the automatic search. The owner decided that. `Held` is for
books that a version before schema 60 searched for in vain, and only an admin ends it. `book_searches.Complete` says
whether all indexers answered, and is empty for those older searches.

### Authentication
- HTTP Basic Auth (HTTP_USER, HTTP_PASS)
- User accounts with granular permissions
- Cookie-based sessions (ll_uid cookie)

### Permission System

```python
perm_config     = 1      # Access config page
perm_logs       = 2      # Access logs
perm_history    = 4      # Access history
perm_managebooks = 8     # Access manage page
perm_magazines  = 16     # Access magazines
perm_audio      = 32     # Access audiobooks
perm_ebook      = 64     # Access ebooks
perm_series     = 128    # Access series
perm_edit       = 256    # Edit book/author details
perm_search     = 512    # Search Goodreads/Google
perm_status     = 1024   # Change book status
perm_force      = 2048   # Run background tasks
perm_download   = 4096   # Download files

perm_guest  = 4320       # Basic read access
perm_friend = 5856       # Guest + search/status
perm_admin  = 65535      # Full access
```

---

`web/access.py` checks every request before the handler runs. A handler in `WebInterface` that is not listed there needs
an admin. When you add one that others may use, add it to the list for its permission, and use the permission that the
button or page has in the templates. API commands work the same way: a command that is not in `API_PERMISSIONS` needs
the key of an admin.

`ALSO` there names handlers that need a second permission, and `need()` is for one where only some actions do.

Handlers that manage accounts also have `@admin_only`. Never log a password reset token, or show it to
anyone but an admin.

---

## REST API

### Endpoint
`/api?cmd=<command>&<parameters>`

### Authentication
- API key via `apikey` parameter or HTTP Basic Auth

### Common Commands

#### Authors
| Command | Parameters | Description |
|---------|------------|-------------|
| getIndex | | List all authors |
| getAuthor | id | Author details |
| pauseAuthor | id | Pause author |
| resumeAuthor | id | Resume author |
| ignoreAuthor | id | Ignore author |
| refreshAuthor | id | Refresh metadata |

#### Books
| Command | Parameters | Description |
|---------|------------|-------------|
| getWanted | | List wanted books |
| getSnatched | | List snatched books |
| getRead | | List read books |
| forceBookSearch | | Trigger book search |
| queueBook | id | Queue book download |

#### Magazines
| Command | Parameters | Description |
|---------|------------|-------------|
| getMagazines | | List magazines |
| getIssues | name | List issues |
| forceMagSearch | | Trigger magazine search |

#### System
| Command | Parameters | Description |
|---------|------------|-------------|
| getLogs | | Get log entries |
| clearLogs | | Clear logs |
| getDebug | | Debug info |
| forceLibraryScan | | Scan library |
| forceProcess | | Run post-processor |
| shutdown | | Shutdown server |
| restart | | Restart server |

---

## External Integrations

### Metadata Sources

| Source | Module | Purpose |
|--------|--------|---------|
| Hardcover | metadata/hardcover.py | First source. BookIDs start with `hc:` |
| Open Library | metadata/openlibrary.py | Second source. BookIDs start with `ol:` |
| Google Books | metadata/google.py | Last source. BookIDs have no prefix |
| LibraryThing | bookwork.py | Language detection from an ISBN |

### Download Providers

#### Torrent Trackers
- **TPB** (The Pirate Bay) - torrentparser.py
- **KAT** (KickAss Torrents) - torrentparser.py
- **WWT** (WorldWideTorrents) - torrentparser.py
- **ZOO** (Zooqle) - torrentparser.py
- **LIME** (LimeTorrents) - torrentparser.py
- **TDL** (TorrentDownloads) - torrentparser.py

#### Direct Sources
- **LibGen** (GEN, GEN2) - directparser.py

#### NZB Indexers
- Newznab/Torznab protocol (configurable)
- Custom RSS feeds

### Download Clients

#### Usenet
| Client | Module | Config Prefix |
|--------|--------|---------------|
| SABnzbd | sabnzbd.py | SAB_ |
| NZBGet | nzbget.py | NZBGET_ |
| Synology | synology.py | SYNOLOGY_NZB_ |

#### Torrent
| Client | Module | Config Prefix |
|--------|--------|---------------|
| qBittorrent | qbittorrent.py | QBITTORRENT_ |
| rTorrent | rtorrent.py | RTORRENT_ |
| uTorrent | utorrent.py | UTORRENT_ |
| Transmission | transmission.py | TRANSMISSION_ |
| Deluge | deluge.py | DELUGE_ |
| Synology | synology.py | SYNOLOGY_TOR_ |

#### Blackhole
Drop files to filesystem folder (fallback method)

### Library Integration
- **Calibre** - calibre.py - Format conversion, metadata sync

### Notification Services (notifiers/)

| Service | Module | Config Prefix |
|---------|--------|---------------|
| Email | email_notify.py | EMAIL_ |
| Twitter | tweet.py | TWITTER_ |
| Pushbullet | pushbullet.py | PUSHBULLET_ |
| Pushover | pushover.py | PUSHOVER_ |
| Telegram | telegram.py | TELEGRAM_ |
| Slack | slack.py | SLACK_ |
| Boxcar | boxcar.py | BOXCAR_ |
| Prowl | prowl.py | PROWL_ |
| Growl | growl.py | GROWL_ |
| NMA | nma.py | NMA_ |
| AndroidPN | androidpn.py | ANDROIDPN_ |
| Custom | custom_notify.py | CUSTOM_ |

---

## Background Tasks

### Scheduled Jobs (APScheduler)

| Job Name | Function | Default Interval | Module |
|----------|----------|------------------|--------|
| search_book | Find books that became wanted, for the search queue | 360 minutes | searchbook.py |
| search_magazine | Search for magazines | 360 hours | searchmag.py |
| search_rss_book | Search RSS feeds | 20 minutes | searchrss.py |
| search_wishlist | Search Goodreads wishlists | 24 hours | searchrss.py |
| PostProcessor | Post-process downloads | 10 minutes | postprocess.py |
| checkForUpdates | Check for updates | 24 hours | versioncheck.py |
| sync_to_gr | Sync to Goodreads | 48 hours | grsync.py |

### Job Management
```python
from bookbagofholding.common import scheduleJob

# Schedule or restart a job
scheduleJob(action='Start', target='search_book')
scheduleJob(action='Restart', target='PostProcessor')
```

---

## Post-Processing Pipeline

Located in [postprocess.py](bookbagofholding/postprocess.py)

### Process Flow

```
Download Complete
    │
    ├── File format detection (EBOOK_TYPE, AUDIOBOOK_TYPE)
    ├── Metadata extraction
    │   ├── OPF files
    │   ├── ID3 tags (audio)
    │   └── Filename parsing
    │
    ├── Book identification
    │   ├── ISBN lookup
    │   ├── Title/author matching
    │   └── Fuzzy matching (fuzz.py)
    │
    ├── File organization
    │   ├── Apply EBOOK_DEST_FOLDER template
    │   ├── Rename files per EBOOK_DEST_FILE
    │   └── Set permissions (DIR_PERM, FILE_PERM)
    │
    ├── Cover extraction
    │   └── Cache to CACHEDIR
    │
    ├── Database update
    │   ├── Set BookFile/AudioFile path
    │   ├── Update Status → 'Open'
    │   └── Update BookLibrary date
    │
    ├── Optional Calibre sync
    │
    └── Notification dispatch
```

### Filename Templates

```
$Author     → Author name
$Title      → Book title
$Series     → Series name
$SeriesNum  → Series number
$Year       → Publication year
$ISBN       → ISBN number
```

---

## OPDS Catalog

Located in [opds.py](bookbagofholding/opds.py)

### Endpoints
| Path | Description |
|------|-------------|
| `/opds` | Root catalog |
| `/opds/Authors` | Browse by author |
| `/opds/Magazines` | Browse magazines |
| `/opds/Series` | Browse by series |
| `/opds/search` | Search interface |

### Features
- OPDS 1.2 compatible
- Optional authentication (OPDS_AUTHENTICATION)
- Direct file downloads
- Search functionality

---

## Logging System

Located in [logger.py](bookbagofholding/logger.py)

### Configuration
```ini
LOGDIR = /path/to/logs
LOGSIZE = 204800           # Max size in bytes (default 200KB)
LOGFILES = 10              # Number of backup files
LOGLEVEL = 1               # 1=INFO, 2=DEBUG
```

### Extended Debug Flags (bitwise)
```python
log_magdates    = 4        # Magazine date matching
log_searchmag   = 8        # Search logging
log_dlcomms     = 16       # Download communication
log_dbcomms     = 32       # Database operations
log_postprocess = 64       # Post-processing details
log_fuzz        = 128      # Fuzzy matching
log_serverside  = 256      # Server processing
log_fileperms   = 512      # File permissions
log_grsync      = 1024     # Goodreads sync
log_cache       = 2048     # Cache operations
log_libsync     = 4096     # Library sync
log_admin       = 8192     # Admin operations
```

---

## Key Design Patterns

1. **Global Configuration Pattern** - Centralized `bookbagofholding.CONFIG` dictionary
2. **Database Abstraction** - `DBConnection` class with thread-safe locking
3. **Adapter/Provider Pattern** - Pluggable search providers in providers.py
4. **Factory Pattern** - `NZBDownloadMethod()`, `TORDownloadMethod()` dispatch
5. **Scheduler/Job Pattern** - APScheduler for cron-like execution
6. **Template Method** - Post-processing pipeline with format detection
7. **Observer Pattern** - Notification system with multiple backends
8. **State Machine** - Book/author status transitions

---

## Development Guidelines

### Running the Application
```bash
# Standard run
python BookBagOfHolding.py

# With debug logging
python BookBagOfHolding.py --debug

# As daemon (Linux/Mac)
python BookBagOfHolding.py -d

# Custom port and data directory
python BookBagOfHolding.py --port 8080 --datadir /custom/path
```

### Database Access
```python
from bookbagofholding import database

myDB = database.DBConnection()

# Single row query
result = myDB.match('SELECT * FROM authors WHERE AuthorID=?', [author_id])

# Multiple rows
results = myDB.select('SELECT * FROM books WHERE Status=?', ['Wanted'])

# Insert/Update
myDB.action('UPDATE books SET Status=? WHERE BookID=?', ['Open', book_id])

# Upsert (INSERT OR REPLACE)
myDB.upsert('authors', {'AuthorName': name}, {'AuthorID': id})
```

A `DBConnection` closes itself when nothing refers to it any more, so fetch the rows from `action()` before then.

### Adding a Metadata Source
1. Create a module in `bookbagofholding/metadata/` with a class that has the same methods as `GoogleBooks`
   (`state`, `search`, `author_books`, `book`, `description` and `end_hold`) and returns `Result` objects
2. Give it a unique `name`, `label` and BookID `prefix`, and `author_requests`
3. Add it to `SOURCES` in `metadata/sources.py`, and its name to `SOURCE_ORDER` in `__init__.py`

`HC_TOKEN` gives access to someone's Hardcover account. Never log it, and only show `hardcover.masked_token()`.

BookIDs never change, because files, downloads and Calibre refer to them. Never assume that a BookID is the ID at
the source we use now: use `identity.known()` or `identity.find()`.

The rest of the application must not call a source directly. Use `importer.search_with_error()` to search,
and `importer.addAuthorToDB()` or `importer.import_book()` to add something through the queue.

### Adding a New Provider
1. Create parser in `torrentparser.py` or `directparser.py`
2. Add provider config in `__init__.py` CONFIG_DEFINITIONS
3. Add toggle in `providers.py` test_provider()
4. Add UI controls in `data/interfaces/bookstrap/config.html`

### Adding a Notification Service
1. Create module in `bookbagofholding/notifiers/`
2. Implement `notify_snatch()` and `notify_download()`
3. Add config parameters to `__init__.py`
4. Register in `notifiers/__init__.py`

---

## Testing

Unit tests are located in `bookbagofholding/unittests/`

```bash
# Run tests (from project root)
python -m pytest bookbagofholding/unittests/
```

`npm test` in `frontend/` tests parts of the new pages, and `npm run build` checks their types.

Browser tests are in `browser_tests/`. They start the application without internet access, add a few books, and open
every page. Add new pages to the lists in `test_pages.py`. Set `BROWSER_PATH` to use a browser that is already installed.
`scripts/test_docker_image.sh` checks that a Docker image starts. Pull requests, and pushes to master and to
`epic/**` branches, run all of these. Only master and version tags publish a Docker image.

### Dependencies

`uv.lock` holds the exact version of every Python library, and the tests and the Docker image both install from it.
After changing the dependencies in `pyproject.toml`, run `uv lock` and commit both files. The Docker base images are
pinned by digest. Dependabot opens pull requests for newer versions.

See [UNITTESTING.md](UNITTESTING.md) for details.

---

## Version History

- **Database Schema:** v61 (current)
- **Branch:** master
- Auto-updates from GitLab repository

---

## Resources

- **Source Code:** https://github.com/sd0408/BookBagOfHolding
- **Documentation:** https://bookbagofholding.gitlab.io/
- **Community:** Reddit r/Bookbag of Holding
- **Issues:** GitLab Issues
