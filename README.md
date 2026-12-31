# BookBagOfHolding

**Your digital reading companion for automated book, audiobook, and magazine management.**

[![CI](https://github.com/sd0408/BookBagOfHolding/actions/workflows/ci.yml/badge.svg)](https://github.com/sd0408/BookBagOfHolding/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

BookBagOfHolding is an open-source metadata aggregation and download automation system for digital reading materials. It monitors your favorite authors, tracks new releases, and automates the acquisition and organization of ebooks, audiobooks, magazines, and comics.

> **Note:** This project is a modernized fork of [LazyLibrarian](https://gitlab.com/LazyLibrarian/LazyLibrarian). We extend our gratitude to the original developers and community.

---

## Table of Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Quick Start](#quick-start)
  - [Docker (Recommended)](#docker-recommended)
  - [Manual Installation](#manual-installation)
- [Configuration](#configuration)
  - [Basic Settings](#basic-settings)
  - [Metadata Sources](#metadata-sources)
  - [Download Clients](#download-clients)
  - [Search Providers](#search-providers)
- [Usage](#usage)
  - [Web Interface](#web-interface)
  - [REST API](#rest-api)
  - [OPDS Catalog](#opds-catalog)
  - [Command Line Options](#command-line-options)
- [Advanced Configuration](#advanced-configuration)
  - [Post-Processing](#post-processing)
  - [Calibre Integration](#calibre-integration)
  - [Running as a Service](#running-as-a-service)
- [Contributing](#contributing)
  - [Development Setup](#development-setup)
  - [Code Style](#code-style)
  - [Testing](#testing)
  - [Pull Request Guidelines](#pull-request-guidelines)
- [Project Structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Features

### Core Functionality
- **Author Monitoring** - Follow your favorite authors and automatically track new releases
- **Multi-Source Metadata** - Looks up books on Hardcover, Open Library and Google Books
- **Automated Downloads** - Searches and downloads based on your preferences
- **Library Management** - Organize, rename, and manage your digital collection
- **Series Information** - Shows the series of each book and its number, from Hardcover or Open Library

### Supported Media Types
- **Ebooks** - epub, mobi, pdf, azw3, cbr, cbz, and more
- **Audiobooks** - mp3, m4b, m4a, flac
- **Magazines** - PDF issues with date tracking
- **Comics** - cbr, cbz formats

### Download Client Support

| Usenet | Torrent |
|--------|---------|
| SABnzbd | qBittorrent |
| NZBGet | rTorrent |
| Synology NZB | Transmission |
| | Deluge |
| | uTorrent |
| | Synology Torrent |

### Additional Features
- **Modern Web UI** - Responsive Bootstrap 5 interface
- **REST API** - Full programmatic access
- **OPDS Catalog** - Compatible with e-reader apps
- **Post-Processing** - Automatic file organization and renaming
- **Calibre Integration** - Format conversion and library sync
- **Multi-Platform** - Linux, macOS, Windows, Docker

---

## Quick Start

### Docker (Recommended)

The easiest way to run BookBagOfHolding is with Docker:

```bash
docker run -d \
  --name bookbagofholding \
  -p 5299:5299 \
  -v /path/to/config:/config \
  -v /path/to/books:/books \
  -v /path/to/downloads:/downloads \
  --restart unless-stopped \
  ghcr.io/sd0408/bookbagofholding:latest
```

Or with Docker Compose:

```yaml
# docker-compose.yml
services:
  bookbagofholding:
    image: ghcr.io/sd0408/bookbagofholding:latest
    container_name: bookbagofholding
    ports:
      - "5299:5299"
    volumes:
      - /path/to/config:/config
      - /path/to/books:/books
      - /path/to/downloads:/downloads
    environment:
      - PUID=1000
      - PGID=1000
      - TZ=America/New_York
    restart: unless-stopped
```

Then start it:

```bash
docker-compose up -d
```

Access the web interface at `http://localhost:5299`

### Manual Installation

#### Requirements
- Python 3.12 or higher
- pip (Python package manager)

#### System Libraries (Optional but Recommended)

Some features require system libraries to be installed:

**macOS (Homebrew):**
```bash
brew install libmagic unrar
```

**Ubuntu/Debian:**
```bash
sudo apt install libmagic1 unrar
```

**Fedora/RHEL:**
```bash
sudo dnf install file-libs unrar
```

| Library | Purpose | Required For |
|---------|---------|--------------|
| libmagic | File type detection | Accurate file identification |
| unrar | RAR archive extraction | Processing RAR downloads |

> **Note:** The Docker image includes all system libraries pre-installed.

#### Installation Steps

1. **Clone the repository**
   ```bash
   git clone https://github.com/sd0408/BookBagOfHolding.git
   cd BookBagOfHolding
   ```

2. **Create a virtual environment (recommended)**
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Linux/macOS
   # or
   .venv\Scripts\activate     # Windows
   ```

3. **Install dependencies**
   ```bash
   pip install -e .
   ```

   The new pages are optional here. Without them Bookbag shows the old version of every page. To build them, install
   [Node.js](https://nodejs.org/) 22 or newer and run `npm ci && npm run build` in the `frontend` folder. The Docker
   image already has them.

4. **Run the application**
   ```bash
   python BookBagOfHolding.py
   ```

5. **Access the web interface**

   Open your browser to `http://localhost:5299`

---

## Configuration

On first run, BookBagOfHolding creates a `config.ini` file in your data directory. The first page you see helps you
in five steps: an admin account, a [Hardcover token](#hardcover-required), the folders of your library, a download app with a
search provider, and your first authors. You can do the downloads later. You can also configure settings through the web interface at **Settings** or by editing the file directly.

### Basic Settings

| Setting | Default | Description |
|---------|---------|-------------|
| `HTTP_PORT` | 5299 | Web interface port |
| `HTTP_HOST` | 0.0.0.0 | Bind address |
| `EBOOK_DIR` | | Path to your ebook library |
| `AUDIO_DIR` | | Path to audiobook library |
| `DOWNLOAD_DIR` | | Path for downloads |
| `LAUNCH_BROWSER` | 1 | Open browser on startup |

### Metadata Sources

BookBagOfHolding asks these sources in order, and goes on to the next one when a source is not available or
has no good match. You can change the order in **Settings → Book sources**, and a source that you leave out is
not used.

| Source | Used for | Setup | Published limit |
|--------|----------|-------|-----------------|
| Hardcover | Search, author book lists, series | A free token is required | 60 requests a minute, and 5,000 a day |
| Open Library | When Hardcover has no match or is not available | None | 1 request a second, or 3 with a contact |
| Google Books | Last resort, and authors who were added from it | Optional API key | 1,000 requests a day |

When you search by hand you choose the source yourself, and Hardcover is selected at first. **Automatic** asks the
sources in order as described above. A source that you leave out of the order can't be chosen. Everything that
BookBagOfHolding looks up by itself, such as imports and library scans, always uses the order.

#### Hardcover (Required)
1. Create a free account at [Hardcover](https://hardcover.app/)
2. Copy the token from [your API page](https://hardcover.app/account/api)
3. Paste it into the setup page when you first start BookBagOfHolding, or into **Settings → Book sources** if you
   are upgrading, and press **Test**

The token gives access to your Hardcover account. It is stored in `config.ini`, is only sent to Hardcover, and is
never shown in full or written to the logs. Tokens expire after a year at most, and admins see a reminder 30 days
and 7 days before that. Hardcover can also reset tokens at any time. If a token stops working, or you upgrade
without one, your library keeps working and lookups use the other sources until an admin adds a new token.

#### Open Library
No key is needed. If you enter an email or web address as the **Contact address**, it is sent to Open Library
with each request, and it allows BookBagOfHolding to send three requests a second in place of one.

#### Books that you already have
Authors who are already in your library keep getting their books from the source they were added from. To update
them from the first source in your list, turn on **Update all authors from the first source** in **Settings →
Book sources**. Books are then matched by ISBN and title, so they aren't added twice. A book that you have keeps its title, status,
files, language, ISBN and any changes that you made by hand, and gets a better description, rating, cover and
series. Older books that only the new source knows are added as **Skipped**, so they are never downloaded by surprise.

##### Moving an existing library to Hardcover
**Maintenance → Library update** does this for the whole library, and turns on that setting when it is finished:

1. **Check my library** looks up all your authors, and shows which books it matched, which ones need your answer and
   which ones it didn't find. It changes nothing in your library.
2. **Update matched books** saves a backup of the database next to it, and then saves the new details of the matched
   books. It adds and removes no books.
3. **Undo** puts the old details back, and keeps whatever else has changed since.

You can pause and resume at any time, and the work goes on after a restart. It takes up to three requests for each
author in total, so with the 5,000 requests a day that Hardcover allows, a library with more than 2,500 authors needs
more than a day for the check. The backup contains your user accounts, so keep it private. You can delete it when
you no longer need to undo.

##### Deleting the books that were not found
After the check or the update, open **Maintenance → Library cleanup** (admins only). It deletes the
entries of books that the new source doesn't know and that you have no file of. It never deletes files.

1. **Check my folders** looks in your eBook and AudioBook folders, and lists the books that were not found:

   | Group | Deleted |
   |-------|---------|
   | Not in your folders, including books marked as Wanted | Yes, unless you clear the box |
   | None of the author's books were found, so the author may not have been recognized | Only if you choose it |
   | Edited by hand, marked as owned, or on a user's reading list | Only if you choose it |
   | Looks like a file that isn't linked to a book | Only if you choose it |
   | In your library, or being downloaded | Never |

2. **Keep** protects a single book, also the next time.
3. **Delete** checks your folders again, saves a backup of the database next to it, and then deletes the books. Deleted
   books don't come back when their author is refreshed. They can if Hardcover learns about them, if you add the
   book yourself, or if you add the author again.
4. **Undo** puts back the books of the last time from the backup.

Nothing is checked or deleted if a folder is missing or can't be read, or if most of the files that BookBagOfHolding
knows are not on the disk, for example because a drive isn't connected.

If BookBagOfHolding isn't sure that a book is one you have, it doesn't add it. Admins and managers can answer
**Same book** or **Different books** under **Review → Possible duplicates**. The books that you have are first. **Same book**
links the two, and the details are updated with the next update of the author. **Different books** keeps your book as it is,
and adds the other one as Skipped. **Undo** asks the last question again, for a minute after **Different books**.

#### Google Books API (Optional)
1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select existing
3. Enable the Books API
4. Create an API key
5. Add to Config → API Keys → Google Books API

> **Note:** Since late September 2026 Google Books returns no results for field-restricted
> queries (`inauthor:`, `intitle:`, `isbn:`), even with a valid key. Author and title lookups
> now use plain-text searches, filtered by author and ranked by fuzzy match, instead. Searching
> by ISBN will find nothing until Google restores `isbn:` queries.

Google allows each API key 1,000 requests a day by default, and resets the count at midnight Pacific
time. When the limit is reached BookBagOfHolding stops calling Google until the reset, and searches
show when that will be. The pause and the number of calls made today are kept across restarts.

Adding authors and books, bulk adds, CSV imports, library scans and author refreshes all go through a
saved queue, so running out of quota or restarting delays them and never loses them. Things people ask
for run before scheduled refreshes. If a source doesn't answer, a lookup is tried again after 1, 5, 15 and
60 minutes and then every 6 hours, up to 8 times. After three failed requests in a row the whole queue
takes a break of 1 to 15 minutes, so a long outage doesn't use up the tries of every lookup. Files that a library scan couldn't match because
the sources were unavailable are scanned again when the lookup is done.

Authors with a book from the last two years are updated every 30 days, and the others every 90 days. You can change
this with **Keep answers of the book sources for** in **Settings → General**. An update asks Hardcover for one list, and only saves the books that
changed.

**Metadata queue** in the menu shows every lookup that is waiting, who asked for it, why it is waiting and
when it will be tried next. Everyone who is signed in can see it, and admins can retry, cancel or move
lookups to the front. The add-author, bulk-add and search pages say so when Google Books is paused, the
bulk-add page estimates how long a list will take, and author pages say if their books haven't loaded.

Admins can end a hold early with **Try again now**, on the Metadata queue and Library Update pages. Use it after you
change to a plan with a higher limit, for example. If the source still refuses, the hold comes back. The
button **Ask it again** in **Settings → Search providers** does the same for a search provider that is paused.

If you enter the daily limit of your key in Settings, scheduled and bulk lookups stop at 70% of it, so that the
rest is left for people who are searching.

If Google rejects the API key itself, searches say so and ask for an admin to check the key in Settings.

#### LibraryThing (Optional)
1. Get a developer key from [LibraryThing](https://www.librarything.com/services/keys.php)
2. Add it as the **LibraryThing key** in **Settings → Book sources**

### Download Clients

Choose your app with **Add an app** in **Settings → Download apps**. **Test connection** tries what you typed, before you
save it. These are the same settings in `config.ini`:

#### SABnzbd Example
```ini
SAB_HOST = localhost
SAB_PORT = 8080
SAB_API = your_api_key
SAB_CAT = books
```

#### qBittorrent Example
```ini
QBITTORRENT_HOST = localhost
QBITTORRENT_PORT = 8080
QBITTORRENT_USER = admin
QBITTORRENT_PASS = your_password
QBITTORRENT_LABEL = books
```

### Search Providers

**Settings → Search providers** lists your providers, whether they are paused, and how many searches they had today if they
have a limit. **Add a provider** adds a Newznab or Torznab indexer, an RSS feed or wish list, a torrent site or a direct
download. **Test** tries what you typed, before you save it.

---

## Usage

### Web Interface

The web interface provides full control over BookBagOfHolding:

| Page | Description |
|------|-------------|
| **Home** | What needs you, running downloads, the newest books and library stats |
| **Authors** | Browse and manage followed authors |
| **Books** | All eBooks and audiobooks, with filters, your own views, and a button to get any single book |
| **Series** | The books of a series in their order. The page of an author and of a book link to it |
| **Wanted** | Books that Bookbag searches for, with the result of the last search |
| **Activity** | Running downloads, what friends asked for, the searches for wanted books, the download history and blocked releases |
| **Metadata queue** | Authors and books that wait for the book sources |
| **Review** | Books that may be the same, and files that Bookbag couldn't match to a book |
| **Maintenance** | Scans, library update and cleanup, import and export, and restarting. A part of **Settings**, and an entry of its own for managers |
| **Settings** | All settings, with a search box, and the users, the logs and the system status |

#### New and Old Pages

The web interface was rebuilt, and everyone sees the new pages. The old ones stay for a while, in case something is
missing or does not work for you.

- To see the old version of a page, use the link at the bottom of it. This only changes that page, in that browser.
  The old page has a link back to the new one.
- To set a page back to the old version for everyone, sign in as an admin and open **Settings → New pages**. The same
  page switches it on again.
- The new pages have a light and a dark look. By default they do the same as your device, and you can choose one in the
  menu under the first letter of your name.

#### Adding an Author
1. Navigate to **Authors** → **Add an author**
2. Search by name. If the author isn't there, choose another source
3. Click **Add**, and choose what to download:
   - **Follow, and get every book** puts all of their books on the Wanted list
   - **Follow, and get new books only** shows the older books as skipped, and gets each book that appears later
   - **Only add the author** downloads nothing until you ask for a book
4. Choose audiobooks, eBooks or both. This goes before the settings for new authors and new books

The page of the author opens at once, and says how many lookups go first while the books wait to load.

#### Adding a Book
1. Type a title, an author or an ISBN in the search box at the top. It shows what is in your library while you type
2. Press Enter to look at the book sources too. **Add** next to the search box opens the same page
3. If the book isn't there, choose another source: Hardcover, Open Library, Google Books or Automatic
4. Click **Get**, and choose an audiobook, an eBook or both. Bookbag can search at once, let you choose the release, or
   wait for the next scheduled search
5. Tick **Also follow** to get the new books of the author as well. Without it, only this book is added

#### Requests from Friends
Friends have a **Request** button where others have **Get**. A request needs no approval and there is no limit, so Bookbag
starts looking at once.

- **My requests** shows a friend what happened to each book, and can cancel a request until the download starts
- **Activity → Requests** shows admins and managers what friends asked for. **Stop** ends a request for everyone who asked for that
  book, and cancels its download. The friend sees that it was stopped, and can ask again
- If a friend cancels a request, the book stays on the Wanted list when somebody else wants it too

#### Downloads and Their History
**Activity** has a tab for each of these. Admins and managers can use them:

- **Downloading** shows how far each download is. When you cancel one, choose if Bookbag looks for another release, keeps
  the book on the Wanted list, or stops looking for it
- **History** shows what was downloaded and why something failed. **Try another** blocks the release for that book and looks
  for a different one, in one step. A finished download has **This is the wrong book** under **Details**, which does the same
  and leaves the files where they are
- **Clear history** can keep the finished, the failed or the unfinished downloads. Unfinished ones are cancelled
- **Blocked** shows the releases that Bookbag doesn't take again, and for which book. **Allow again** removes one

#### Files Without a Book
**Review → Files without a book** lists what a library scan found but couldn't match. **Choose the book** suggests books with a
similar name, and searches your library. **Try all again** helps after you added authors or books. You can also ignore a
file, or remove it from the list until the next scan. Tick several files to do that for all of them. None of this changes or deletes the file.

#### Maintenance
- **Scan now** looks for new and missing files, shows how many folders are done, and can be stopped. It refuses to start if
  the folder is missing or empty, for example because a drive isn't connected
- **Finished downloads → Do it now** moves downloads that are ready into the library
- **Look for them** finds covers and portraits that are missing
- **Export** makes a CSV file of the books that you have or want, which Bookbag can import again
- **Restart or shut down** is for admins. In Docker there is only **Restart**, because the container starts Bookbag again

#### Settings
Each section is saved by itself: a bar at the bottom says what you changed, with **Save changes** and **Undo**. **Find a setting**
finds one by its name. A saved password or key is never shown again. Leave its field empty to keep it.

- **Schedules** shows when each task ran and runs next. **Run now** starts one, and **Pause every task** stops them until you
  restart them, or Bookbag restarts
- **Library folders** says if Bookbag can read and write in each folder, and **File names** shows an example while you type
- **Sign-in and access** and **Users** are for admins. Bookbag refuses a change that would lock everyone out
- **Users → Add a user** gives you a link with which the new user chooses a password. It works once, in the next 24 hours
- **Logs** can show only problems, or the messages about searches, downloads, scans or lookups. **Save a copy** makes a zip file
  without your passwords, for a bug report
- **System status** shows the versions, the free disk space, and how many books came from each provider

Exporting and importing users as a CSV file is only possible on the old version of **Users**.

#### Reading List
Every book has the buttons **Add to reading list** and **Mark as read**. Your own list is under **Reading list**, in the
menu or under the first letter of your name. Guests have one too. In a list of books, tick several of them and choose
**My reading** to change them all.

#### Adding a List of Authors
1. Navigate to **Authors** → **Paste a list**
2. Paste author names, one per line, or use **Load from a file** with a `.txt` or `.csv` (only the first CSV column is used)
3. Choose what to get. **Only add the authors** is the default and marks nothing as Wanted. You can also get every
   audiobook, every eBook or both. The page estimates how long the list takes
4. Click **Add authors**. **Stop** leaves out the authors that haven't loaded yet
5. The page shows what came of every name, with a button to copy the names that were not added

Notes:
- Books that you have, that are downloading or that you ignored are left alone, as are audiobooks whose eBook is ignored
- Authors already in your library aren't reloaded. Their books are marked Wanted too if you chose to get them
- Authors with no books found are skipped and not left in your library
- If a source can't be reached, or its daily limit runs out, the remaining authors are saved and listed as **Waiting**. Their books load automatically later, and what you chose happens then
- If **Search when added** (`IMP_AUTOSEARCH`) is on in Settings, a search starts when the list finishes; otherwise the scheduled search picks them up
- Up to 500 authors per list, one list at a time. You can leave the page and come back; the result is kept until the next list starts

#### Importing Books from a CSV File
Navigate to **Authors** → **Add an author** → **CSV file**. The first line of the file needs the columns **Title** and
**Author**, and it can have an **ISBN** column. An export from Goodreads works too. Bookbag shows which books it knows
before it imports anything. Books that it doesn't know are looked up in the background. A file can have 2,000 books.

#### Managing Authors

**Authors** has the tabs **Following**, **Paused**, **Nothing in library yet** and **Everyone**, with the number of books that
you have and want of each author.

- **Get books** gets every missing book of an author, only the ones released from now on, or the ones that you tick. For
  someone without the permission to manage books the button is called **Request books**.
- **A book is missing** on an author's page finds a book at the sources that is not in the list yet.
- The **Series** tab shows the books of each series in their order, and **Get the missing books** gets the rest of one.
- **Check for new books** looks for new books now, instead of at the next scheduled update.
- **Pause** stops the updates of an author, and **Ignore** also hides them. **Follow** starts them again.
- **Edit details** changes the name, the dates, the portrait, and what happens with new books by this author.
- **Remove** forgets an author and their books. It keeps the files, unless you choose to delete them and type the name.
  Pausing, ignoring and removing need the role **Manager** or **Admin**.
- Select several authors to do any of this for all of them.

#### Finding and Getting Books

**Books** shows eBooks and audiobooks together, in the tabs **In library**, **Wanted** and **Everything**.

- **Filters** narrows the list by format, reading list, language, genre, rating, year and series. **Columns** chooses what
  the table shows, and saves the filters and columns together as a view, for you alone. The address of the page has all
  of it too, so you can bookmark it.
- **Get** on a book searches for it at once and downloads the best release, also when the book was skipped. For someone
  without the permission to manage books the button is called **Request**, and does the same.
- Select several books to get them, stop looking for them, mark them as in the library, put them on your reading list, mark them as read or remove them.
- Click a title for its details and downloads. **Choose a release** there lists everything that your providers have, and
  says why a release would not be taken. You can download it anyway, or block it for that book.
- **Edit details** changes the title, author, series and cover. With **Keep my changes** on, updates from the book sources
  leave the book alone.

**Wanted** shows when Bookbag last searched for each book and what it found. **Search for all now** puts every wanted
book that was never searched in line.

#### Searching for Many Books

Newznab and Torznab indexers allow a number of requests a day, and lock you out when you use more. So Bookbag searches
for the wanted books one at a time, day and night, and **Activity > Searches** shows how far it is:

- By itself, Bookbag uses at most 80% of the daily limit of each indexer. That includes a search for all, and more than
  10 books that someone asks for within 10 minutes. The rest is for people who want one book now.
- After a search, each book waits a random number of days, from 7 to 30. **Search for all now** doesn't change that. It
  only takes the books that Bookbag never searched for.
- After 2 searches in which the indexers had nothing suitable, a book is **Not being searched for**. It stays wanted, but
  Bookbag never searches for it by itself again. You can always search for it by hand, and an RSS feed can still bring
  it. A search doesn't count when an indexer was down or had no requests left.
- Many indexers say in their answers what the limit is and how much is used, also by other apps with the same key. For
  the others, enter the limit under **Change pace and limits**. Until you do, Bookbag assumes 100 requests a day.
- Some indexers have a separate limit for downloads. Bookbag keeps to 80% of that too.
- **Stop with books that were not found** marks every wanted book that was searched for without a result as Not being
  searched for, for example before a search for all. It first shows how many eBooks and audiobooks that are. Only admins
  can do this, and there is no way back into the automatic search.
- After an upgrade from a version without this queue, Bookbag waits with the books that the older version searched for
  and did not find, until an admin decides whether to search for them again. Older versions did not write down every
  search, so there can be fewer than you expect.
- **Pause** stops these searches until someone continues them. Searching for a book by hand still works.

An admin can change all of these numbers under **Change pace and limits**. The search interval in the settings decides
how often Bookbag looks for books that became wanted, and 0 switches off the searches that nobody asked for.

#### Managing Books
- **Wanted** - Books to search for. Some of them can be **Not being searched for**, see above
- **Have** - Books in your library
- **Ignored** - Books you don't want
- **Skipped** - Temporarily skipped

### User Accounts

When signing in is turned on, nothing except the sign-in page works without an account. The role of an account also
limits what it can do:

| Role | Can do |
|------|--------|
| **Read Only** | Browse |
| **Guest** | Browse and download, and keep a reading list |
| **Friend** | Also search, add books and authors, and change the status of books. Friends can't delete anything |
| **Manager** | Everything except the settings, the logs, user accounts and library updates |
| **Admin** | Everything |

**Signing in.** With **Stay signed in**, a browser stays signed in for 30 days. Without it, that ends when you close the
browser, or after a day. After 5 wrong passwords in an hour, Bookbag stops listening to that address for a while.

**Getting an account.** Someone can choose **Ask for an account** on the sign-in page. Admins see the question on Home and on
**Users**, where they add the person and get a link to send. Someone who forgot their password asks for a link the same way.
Bookbag keeps up to 20 questions, and doesn't send emails. To hide **Ask for an account**, turn off **People can ask for an account**
in **Settings → Sign-in and access**.

**Your profile** is in the menu under the first letter of your name. There you change your name, email, password and the
eBook type that you usually download, make an API key, copy the addresses for e-reader apps and feed readers, and sign out in
other browsers.

RSS readers can't sign in, so add `&user=` and your user ID to the address of the feed (`/rssFeed?type=eBook`).

### REST API

The API is available at `/api` with your API key:

```bash
# Get all authors
curl "http://localhost:5299/api?cmd=getIndex&apikey=YOUR_API_KEY"

# Get wanted books
curl "http://localhost:5299/api?cmd=getWanted&apikey=YOUR_API_KEY"

# Force book search
curl "http://localhost:5299/api?cmd=forceBookSearch&apikey=YOUR_API_KEY"

# Get specific author
curl "http://localhost:5299/api?cmd=getAuthor&id=AUTHOR_ID&apikey=YOUR_API_KEY"
```

The API key in the settings can use every command, and so can the key of an admin on their profile page. The key of
another user can only browse, and search, add or refresh books and authors if their account may do that too.

#### Common API Commands

| Command | Description |
|---------|-------------|
| `getIndex` | List all authors |
| `getAuthor` | Get author details |
| `getWanted` | List wanted books |
| `getSnatched` | List snatched books |
| `queueBook` | Add book to wanted |
| `forceBookSearch` | Trigger search |
| `forceProcess` | Run post-processor |
| `getLogs` | Get log entries |
| `getMetadataQueue` | List metadata lookups and why they are waiting (`&show=unfinished`, `problems`, `finished` or `all`) |
| `retryMetadataJob` | Try a lookup again, by `&id=` (admin key only) |
| `cancelMetadataJob` | Cancel a lookup, by `&id=` (admin key only) |
| `prioritizeMetadataJob` | Move a lookup to the front of the queue, by `&id=` (admin key only) |

### OPDS Catalog

BookBagOfHolding provides an OPDS catalog for e-reader apps:

- **URL:** `http://localhost:5299/opds`
- **Authentication:** Your Bookbag user name and password, when signing in is turned on. To use a separate name and
  password for e-readers instead, turn on **Use one name and password for the catalog** in **Settings →
  Sign-in and access**. If your reader can't send a
  password, it can't use the catalog while signing in is turned on

Compatible with apps like:
- Moon+ Reader
- FBReader
- Calibre
- KOReader

### Command Line Options

```
Usage: BookBagOfHolding.py [options]

Options:
  -d, --daemon       Run as background daemon (Linux/macOS)
  -q, --quiet        Suppress console output
  --debug            Enable debug logging
  --nolaunch         Don't open browser on startup
  --port PORT        Override HTTP port
  --datadir DIR      Set data directory
  --config FILE      Use alternate config file
  -p, --pidfile FILE Write process ID to file
  --loglevel LEVEL   Set debug verbosity (0-4)
  --reset-password USERNAME
                     Ask for a new password for this user, save it and exit
```

---

## Advanced Configuration

### Post-Processing

Configure automatic file organization under **Config → Processing**.

#### Filename Templates

Use these variables in your naming templates:

| Variable | Description |
|----------|-------------|
| `$Author` | Author name |
| `$Title` | Book title |
| `$Series` | Series name |
| `$SeriesNum` | Position in series |
| `$Year` | Publication year |
| `$ISBN` | ISBN number |

**Example folder structure:**
```
$Author/$Series/$Title
```
Results in: `Stephen King/The Dark Tower/The Gunslinger`

### Calibre Integration

BookBagOfHolding can integrate with Calibre for format conversion:

1. Install Calibre or use the Docker image (includes Calibre)
2. Enable in **Config → Processing → Calibre Integration**
3. Set your Calibre library path
4. Configure preferred output format

### Running as a Service

#### systemd (Linux)

```bash
# Copy the service file
sudo cp init/bookbagofholding.service /etc/systemd/system/

# Edit paths and user
sudo nano /etc/systemd/system/bookbagofholding.service

# Enable and start
sudo systemctl enable bookbagofholding
sudo systemctl start bookbagofholding
```

#### init.d (Legacy Linux)

```bash
sudo cp init/bookbagofholding.initd /etc/init.d/bookbagofholding
sudo chmod +x /etc/init.d/bookbagofholding
sudo update-rc.d bookbagofholding defaults
```

See [init/INSTALL.txt](init/INSTALL.txt) for detailed instructions.

---

## Contributing

We welcome contributions! Here's how to get started.

### Development Setup

1. **Fork and clone the repository**
   ```bash
   git clone https://github.com/YOUR_USERNAME/BookBagOfHolding.git
   cd BookBagOfHolding
   ```

2. **Create a virtual environment**
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   ```

3. **Install with development dependencies**
   ```bash
   pip install -e ".[dev]"
   ```

   To get the same library versions as the Docker image, install [uv](https://docs.astral.sh/uv/) and run
   `uv sync --extra dev` instead. The versions are in `uv.lock`. After you change the dependencies in
   `pyproject.toml`, run `uv lock` and commit both files.

4. **Run the test suite**
   ```bash
   python -m pytest bookbagofholding/unittests/
   ```

5. **Work on the new pages (optional)**

   They are in `frontend/`, and use Next.js, React and Tailwind CSS. Start Bookbag, and then:
   ```bash
   cd frontend
   npm ci
   npm run dev      # shows your changes at http://localhost:3000/home, with the data of Bookbag at port 5299
   npm test
   npm run build    # makes the files that Bookbag itself sends, in data/frontend
   ```
   Set `BOOKBAG_URL` if Bookbag has another address.

### Code Style

- Follow PEP 8 guidelines
- Use meaningful variable and function names
- Add docstrings to public functions
- Keep functions focused and concise

Run the linter before committing:
```bash
flake8 bookbagofholding/
```

### Testing

**All code changes must include tests.**

- Test files go in `bookbagofholding/unittests/`
- Name test files `test_<module>.py`
- Use pytest fixtures from `conftest.py`
- Mock external dependencies

```bash
# Run all tests
python -m pytest bookbagofholding/unittests/

# Run with coverage
python -m pytest bookbagofholding/unittests/ --cov=bookbagofholding

# Run specific test file
python -m pytest bookbagofholding/unittests/test_api.py

# Run tests matching pattern
python -m pytest -k "test_author"
```

Every pull request also runs two larger tests. The browser tests open every page and look for script errors, and the
Docker test builds the image, starts it and converts a book:

```bash
# Browser tests. Build the new pages first, or the tests for them are skipped
(cd frontend && npm ci && npm run build)
pip install -e ".[browser]" && playwright install chromium-headless-shell
python -m pytest browser_tests/

# Docker test
docker build -t bookbagofholding:test . && scripts/test_docker_image.sh bookbagofholding:test
```

### Pull Request Guidelines

1. **Create a feature branch**
   ```bash
   git checkout -b feature/your-feature-name
   ```

2. **Make your changes**
   - Write clean, documented code
   - Add or update tests
   - Ensure all tests pass

3. **Commit with clear messages**
   ```bash
   git commit -m "Add feature: description of what it does"
   ```

4. **Push and create PR**
   ```bash
   git push origin feature/your-feature-name
   ```

5. **In your PR description:**
   - Describe what the change does
   - Reference any related issues
   - Note any breaking changes

---

## Project Structure

```
BookBagOfHolding/
├── BookBagOfHolding.py          # Main entry point
├── bookbagofholding/            # Core application package
│   ├── __init__.py              # Global config and initialization
│   ├── webServe.py              # Web interface routes
│   ├── webStart.py              # CherryPy server setup
│   ├── api.py                   # REST API endpoints
│   ├── database.py              # SQLite database layer
│   ├── common.py                # Utilities and scheduler
│   │
│   ├── # Metadata Sources
│   ├── metadata/                # Book data sources (Hardcover, Open Library, Google Books)
│   ├── grsync.py                # Goodreads sync
│   │
│   ├── # Search & Providers
│   ├── searchbook.py            # Book search logic
│   ├── searchmag.py             # Magazine search
│   ├── providers.py             # Provider interface
│   ├── torrentparser.py         # Torrent site parsers
│   ├── directparser.py          # Direct download parsers
│   │
│   ├── # Download Clients
│   ├── sabnzbd.py, nzbget.py    # Usenet clients
│   ├── qbittorrent.py, ...      # Torrent clients
│   │
│   ├── # Library Management
│   ├── librarysync.py           # Library scanning
│   ├── postprocess.py           # Download processing
│   ├── calibre.py               # Calibre integration
│   │
│   └── unittests/               # Test suite
│
├── data/
│   ├── interfaces/modern/       # Web UI templates
│   ├── css/                     # Stylesheets
│   ├── js/                      # JavaScript
│   └── images/                  # UI assets
│
├── frontend/                    # The new pages (Next.js, React, Tailwind CSS)
├── docker/                      # Docker configuration
├── init/                        # Service init scripts
└── examples/                    # Example scripts
```

---

## Troubleshooting

### Common Issues

**Port already in use**
```bash
# Change port in config.ini or use --port flag
python BookBagOfHolding.py --port 5300
```

**Permission denied on library folders**
```bash
# Ensure the user running BookBagOfHolding has read/write access
chown -R $USER:$USER /path/to/books
```

**Docker: "Cannot write to the data directory: /config"**
- Set `PUID` and `PGID` to the user and group that own your config folder. Run `id` on the host to find them
- Older images could give `/config` to user 911 when a container was first created. Update to the latest image, or
  stop and start the same container once

**Forgotten password**
- Choose **Forgot your password?** on the sign-in page, and enter your user name and email. If they match, an admin sees your
  question on the **Users** page, and can make a link that works once, in the next 24 hours. Bookbag doesn't send it, so the
  admin has to give it to you
- If you are the only admin, set a new password on the computer that runs Bookbag. It can stay running:

  ```bash
  # Docker
  docker exec -it -u abc bookbagofholding /lsiopy/bin/python3 /app/bookbagofholding/BookBagOfHolding.py \
    --datadir /config --reset-password YOUR_USERNAME

  # Manual installation
  python BookBagOfHolding.py --datadir /path/to/data --reset-password YOUR_USERNAME
  ```
- A new password signs that user out everywhere

**Database locked errors**
- Ensure only one instance is running
- Check for zombie processes: `ps aux | grep BookBagOfHolding`

**Search not finding books**
- Verify your search providers are configured
- Check API keys are valid
- Look at **Settings → Logs**

### Logs

Logs are stored in your data directory:
- Default: `~/.bookbagofholding/logs/`
- In the web interface: **Settings → Logs**
- Debug mode: `python BookBagOfHolding.py --debug`

### Getting Help

- **GitHub Issues:** [Report bugs or request features](https://github.com/sd0408/BookBagOfHolding/issues)
- **Documentation:** [bookbagofholding.gitlab.io](https://bookbagofholding.gitlab.io/)

---

## License

BookBagOfHolding is released under the **GNU General Public License v3.0**.

This means:
- You can use, modify, and distribute this software
- Any modifications must also be released under GPL v3
- You must include the original license and copyright notice

See [LICENSE](LICENSE) for the full text.

---

## Acknowledgments

### LazyLibrarian

BookBagOfHolding is a fork of [LazyLibrarian](https://gitlab.com/LazyLibrarian/LazyLibrarian), an excellent open-source project that has served the book automation community for many years. We are deeply grateful to the LazyLibrarian developers and contributors whose work made this project possible.

This fork aims to modernize the codebase while preserving the core functionality that made LazyLibrarian so valuable to its users.

### Open Source Libraries

BookBagOfHolding also builds on the work of many other open-source projects:

- [CherryPy](https://cherrypy.dev/) - Web framework
- [Mako](https://www.makotemplates.org/) - Template engine
- [Next.js](https://nextjs.org/), [React](https://react.dev/), [Tailwind CSS](https://tailwindcss.com/) and [TanStack Query](https://tanstack.com/query) - The new pages
- [Bootstrap](https://getbootstrap.com/) - UI framework
- [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) - Fuzzy string matching
- [APScheduler](https://apscheduler.readthedocs.io/) - Job scheduling

---

**Happy Reading!**
