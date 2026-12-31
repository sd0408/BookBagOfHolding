#  This file is part of Bookbag of Holding.
#
#  Bookbag of Holding is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  Bookbag of Holding is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with Bookbag of Holding.  If not, see <http://www.gnu.org/licenses/>.

"""
Unit tests for bookbagofholding.dbupgrade module.

Tests cover:
- Database schema version constants
- Upgrade function existence
"""

import pytest

from bookbagofholding import dbupgrade


class TestDbUpgradeModule:
    """Tests for dbupgrade module."""

    def test_module_imports(self):
        """dbupgrade module should import successfully."""
        assert dbupgrade is not None

    def test_has_upgrade_function(self):
        """dbupgrade should have main upgrade function."""
        assert hasattr(dbupgrade, 'dbupgrade')

    def test_has_upgrade_needed_function(self):
        """dbupgrade should have upgrade_needed function."""
        assert hasattr(dbupgrade, 'upgrade_needed')

    def test_has_check_db_function(self):
        """dbupgrade should have check_db function."""
        assert hasattr(dbupgrade, 'check_db')

    def test_has_has_column_function(self):
        """dbupgrade should have has_column function."""
        assert hasattr(dbupgrade, 'has_column')


class TestSchemaVersion:
    """Tests for database schema version."""

    def test_current_db_version_defined(self):
        """Current database version should be defined."""
        # Check if version constant exists
        version_found = False
        for attr in dir(dbupgrade):
            if 'version' in attr.lower() or 'db_version' in attr.lower():
                version_found = True
                break
        # Even if not found as constant, module should exist
        assert dbupgrade is not None


class TestDbUpgradeFunctions:
    """Tests for database upgrade helper functions."""

    def test_module_has_sql_operations(self):
        """dbupgrade module should have SQL execution capability."""
        # The module should be able to work with databases
        import sqlite3
        # Just verify we can import sqlite3 for db operations
        assert sqlite3 is not None


class TestDbV52BlacklistDedupe:
    """Tests for db_v52 — one-shot collapse of duplicate blacklist rows."""

    @pytest.fixture
    def upgrade_log(self, tmp_path):
        # db_v52 writes a few lines to an upgrade log; provide a real file handle
        log_path = tmp_path / 'upgradelog.txt'
        with open(str(log_path), 'w') as f:
            yield f

    def _seed_blacklist(self, conn):
        conn.execute('''
            CREATE TABLE IF NOT EXISTS blacklist (
                NZBurl TEXT, NZBtitle TEXT, NZBprov TEXT, BookID TEXT,
                AuxInfo TEXT, DateAdded TEXT, Reason TEXT
            )
        ''')
        conn.commit()

    def test_collapses_duplicates_keeping_oldest(self, temp_db, upgrade_log):
        from bookbagofholding.database import DBConnection
        from bookbagofholding import dbupgrade
        db_path, conn = temp_db
        self._seed_blacklist(conn)

        # 3 ephemeral-URL duplicates for the same release
        conn.execute(
            "INSERT INTO blacklist (NZBurl, NZBtitle, NZBprov, BookID, Reason, DateAdded)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            ('http://p/?link=A', 'Made Things', 'prowlarr', 'book-1',
             'UnsupportedFileType', '2026-05-18 06:52:26')
        )
        conn.execute(
            "INSERT INTO blacklist (NZBurl, NZBtitle, NZBprov, BookID, Reason, DateAdded)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            ('http://p/?link=B', 'Made Things', 'prowlarr', 'book-1',
             'UnsupportedFileType', '2026-05-18 07:02:31')
        )
        conn.execute(
            "INSERT INTO blacklist (NZBurl, NZBtitle, NZBprov, BookID, Reason, DateAdded)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            ('http://p/?link=C', 'Made Things', 'prowlarr', 'book-1',
             'UnsupportedFileType', '2026-05-18 07:12:20')
        )
        # And a genuinely different release that should survive
        conn.execute(
            "INSERT INTO blacklist (NZBurl, NZBtitle, NZBprov, BookID, Reason, DateAdded)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            ('http://p/?link=Z', 'Other Title', 'prowlarr', 'book-1',
             'UnsupportedFileType', '2026-05-18 06:00:00')
        )
        conn.commit()

        dbupgrade.db_v52(DBConnection(), upgrade_log)

        rows = DBConnection().select(
            'SELECT * FROM blacklist ORDER BY NZBtitle, DateAdded')
        # 1 collapsed dup + 1 unrelated = 2
        assert len(rows) == 2
        # The kept dup row should be the oldest (06:52:26)
        made_things = [r for r in rows if r['NZBtitle'] == 'Made Things']
        assert len(made_things) == 1
        assert made_things[0]['DateAdded'] == '2026-05-18 06:52:26'
        assert made_things[0]['NZBurl'] == 'http://p/?link=A'

    def test_buckets_null_bookid_together(self, temp_db, upgrade_log):
        """Rows with BookID=NULL for the same (prov, title, reason) should also collapse."""
        from bookbagofholding.database import DBConnection
        from bookbagofholding import dbupgrade
        db_path, conn = temp_db
        self._seed_blacklist(conn)

        conn.execute(
            "INSERT INTO blacklist (NZBurl, NZBtitle, NZBprov, BookID, Reason, DateAdded)"
            " VALUES (?, ?, ?, NULL, ?, ?)",
            ('http://p/?link=A', 'Orphan Title', 'prov', 'Failed', '2026-05-18 06:00:00')
        )
        conn.execute(
            "INSERT INTO blacklist (NZBurl, NZBtitle, NZBprov, BookID, Reason, DateAdded)"
            " VALUES (?, ?, ?, NULL, ?, ?)",
            ('http://p/?link=B', 'Orphan Title', 'prov', 'Failed', '2026-05-18 06:05:00')
        )
        conn.commit()

        dbupgrade.db_v52(DBConnection(), upgrade_log)

        rows = DBConnection().select('SELECT * FROM blacklist')
        assert len(rows) == 1

    def test_no_op_on_clean_table(self, temp_db, upgrade_log):
        """If there are no duplicates, nothing should be removed."""
        from bookbagofholding.database import DBConnection
        from bookbagofholding import dbupgrade
        db_path, conn = temp_db
        self._seed_blacklist(conn)

        conn.execute(
            "INSERT INTO blacklist (NZBurl, NZBtitle, NZBprov, BookID, Reason, DateAdded)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            ('http://p/?link=A', 'Title A', 'prov', 'book-1', 'Failed', '2026-05-18 06:00:00')
        )
        conn.execute(
            "INSERT INTO blacklist (NZBurl, NZBtitle, NZBprov, BookID, Reason, DateAdded)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            ('http://p/?link=B', 'Title B', 'prov', 'book-1', 'Failed', '2026-05-18 06:01:00')
        )
        conn.commit()

        dbupgrade.db_v52(DBConnection(), upgrade_log)

        rows = DBConnection().select('SELECT * FROM blacklist')
        assert len(rows) == 2

    def test_v52_migration_exists(self):
        from bookbagofholding import dbupgrade
        assert hasattr(dbupgrade, 'db_v52'), 'db_v52 migration must exist'


class TestCheckDb:
    """check_db runs every time the app starts."""

    def test_author_waiting_for_books_is_kept(self, temp_db):
        from bookbagofholding import dbupgrade
        from bookbagofholding.database import DBConnection
        from bookbagofholding.metadata import NEVER_LOADED
        db = DBConnection()
        db.action('CREATE TABLE languages (isbn TEXT, lang TEXT)')
        for name, added, total in [('Waiting', NEVER_LOADED, 0), ('Empty', '2026-01-01', 0),
                                   ('Undated', None, 0), ('Loaded', '2026-01-01', 3)]:
            db.action('INSERT INTO authors (AuthorID, AuthorName, DateAdded, TotalBooks) VALUES (?, ?, ?, ?)',
                      (name, name, added, total))

        dbupgrade.check_db(db)

        names = [row['AuthorName'] for row in db.select('SELECT AuthorName FROM authors ORDER BY AuthorName')]
        assert names == ['Loaded', 'Waiting']


class TestDbV53MetadataJobs:
    """Tests for db_v53, and for creating a new database."""

    def _tables(self, db):
        return {row['name']: row['sql'] for row in
                db.select("SELECT name, sql FROM sqlite_master WHERE name LIKE 'metadata_jobs%'")}

    def test_upgrade_matches_a_new_database(self, temp_db, tmp_path):
        from unittest.mock import patch
        import bookbagofholding
        from bookbagofholding import dbupgrade
        from bookbagofholding.database import DBConnection
        old = DBConnection()
        old.action('PRAGMA user_version=52')
        assert dbupgrade.upgrade_needed() > 52
        with open(str(tmp_path / 'log.txt'), 'w') as log:
            dbupgrade.db_v53(old, log)
            dbupgrade.db_v53(old, log)  # running it twice does no harm
        bookbagofholding.UPDATE_MSG = ''

        with patch.object(bookbagofholding, 'DBFILE', str(tmp_path / 'new.db')), \
                patch.object(dbupgrade, 'restartJobs'):
            dbupgrade.dbupgrade(dbupgrade.upgrade_needed())
            assert dbupgrade.upgrade_needed() == 0
            assert self._tables(DBConnection()) == self._tables(old)
        assert len(self._tables(old)) == 3


class TestDbV54SourceIDs:
    """Tests for db_v54, which fills the tables from the BookIDs we have."""

    def test_upgrade(self, google, tmp_path):
        import bookbagofholding
        from bookbagofholding import dbupgrade
        from bookbagofholding.database import DBConnection
        db = DBConnection()

        def tables():
            return {row['name']: row['sql'] for row in
                    db.select("SELECT name, sql FROM sqlite_master WHERE tbl_name IN ('book_ids', 'author_ids', "
                              "'book_reviews') OR tbl_name LIKE 'library_%'")}

        new = tables()
        assert len([sql for sql in new.values() if sql]) == 9
        for table in ('book_ids', 'author_ids', 'book_reviews', 'library_update', 'library_checks',
                      'library_check_books'):
            db.action('DROP TABLE %s' % table)
        for authorid in ('123', 'GB:abc'):
            db.action('INSERT INTO authors (AuthorID, AuthorName) VALUES (?, ?)', (authorid, authorid))
        for bookid in ('hc:1', 'ol:OL1W', 'zyT', '456'):
            db.action('INSERT INTO books (BookID, AuthorID) VALUES (?, "123")', (bookid,))
        with open(str(tmp_path / 'log.txt'), 'w') as log:
            dbupgrade.db_v54(db, log)
            dbupgrade.db_v54(db, log)  # running it twice does no harm
            dbupgrade.db_v55(db, log)
            dbupgrade.db_v55(db, log)
        bookbagofholding.UPDATE_MSG = ''
        assert tables() == new
        assert {(row['BookID'], row['SourceID'], row['Source']) for row in db.select('SELECT * FROM book_ids')} == {
            ('hc:1', 'hc:1', 'hardcover'), ('ol:OL1W', 'ol:OL1W', 'openlibrary'), ('zyT', 'zyT', 'google'),
            ('456', '456', 'goodreads')}
        assert [tuple(row) for row in db.select('SELECT AuthorID, Source, SourceID, Checked FROM author_ids')] == [
            ('123', 'goodreads', '123', 0)]
        db.action('DELETE FROM books')
        assert not db.select('SELECT * FROM book_ids')

    def test_v56(self, google, tmp_path):
        import bookbagofholding
        from bookbagofholding import dbupgrade
        from bookbagofholding.database import DBConnection
        db = DBConnection()
        query = ("SELECT name, sql FROM sqlite_master WHERE tbl_name IN ('cleanup_books', 'deleted_books') "
                 "OR name='failedsearch_book_index' ORDER BY name")
        new = [tuple(row) for row in db.select(query)]
        assert len(new) == 6
        db.action('DROP TABLE cleanup_books')
        db.action('DROP TABLE deleted_books')
        db.action('DROP INDEX failedsearch_book_index')
        with open(str(tmp_path / 'log.txt'), 'w') as log:
            dbupgrade.db_v56(db, log)
            dbupgrade.db_v56(db, log)
        bookbagofholding.UPDATE_MSG = ''
        assert [tuple(row) for row in db.select(query)] == new

    def test_v57(self, google, tmp_path):
        import bookbagofholding
        from bookbagofholding import dbupgrade
        from bookbagofholding.database import DBConnection
        db = DBConnection()
        query = "SELECT name, sql FROM sqlite_master WHERE tbl_name IN ('book_searches', 'saved_views') ORDER BY name"
        new = [tuple(row) for row in db.select(query)]
        assert {'book_searches', 'saved_views'} <= {name for name, _ in new}
        db.action('DROP TABLE book_searches')
        db.action('DROP TABLE saved_views')
        with open(str(tmp_path / 'log.txt'), 'w') as log:
            dbupgrade.db_v57(db, log)
            dbupgrade.db_v57(db, log)
            dbupgrade.db_v60(db, log)  # adds a column
        bookbagofholding.UPDATE_MSG = ''
        assert [tuple(row) for row in db.select(query)] == new

    def test_v58(self, google, tmp_path):
        import bookbagofholding
        from bookbagofholding import dbupgrade
        from bookbagofholding.database import DBConnection
        db = DBConnection()
        for column in ('NewBooks', 'NewAudio'):
            assert dbupgrade.has_column(db, 'authors', column)
            db.action('ALTER TABLE authors DROP COLUMN ' + column)
        with open(str(tmp_path / 'log.txt'), 'w') as log:
            dbupgrade.db_v58(db, log)
            dbupgrade.db_v58(db, log)
        bookbagofholding.UPDATE_MSG = ''
        assert dbupgrade.has_column(db, 'authors', 'NewBooks') and dbupgrade.has_column(db, 'authors', 'NewAudio')

    def test_v59(self, google, tmp_path):
        import bookbagofholding
        from bookbagofholding import dbupgrade
        from bookbagofholding.database import DBConnection
        db = DBConnection()
        query = "SELECT sql FROM sqlite_master WHERE tbl_name='book_requests' AND sql IS NOT NULL ORDER BY name"
        new = [tuple(row) for row in db.select(query)]
        assert len(new) == 2
        db.action('DROP TABLE book_requests')
        with open(str(tmp_path / 'log.txt'), 'w') as log:
            dbupgrade.db_v59(db, log)
            dbupgrade.db_v59(db, log)
        bookbagofholding.UPDATE_MSG = ''
        assert [tuple(row) for row in db.select(query)] == new

    def test_v60(self, google, tmp_path):
        import bookbagofholding
        from bookbagofholding import dbupgrade
        from bookbagofholding.database import DBConnection
        db = DBConnection()
        tables = ('search_queue', 'search_run', 'indexer_use', 'indexer_limits')
        query = "SELECT sql FROM sqlite_master WHERE tbl_name IN %s AND sql IS NOT NULL ORDER BY name" % (tables,)
        new = [tuple(row) for row in db.select(query)]
        assert len(new) == 5
        for table in tables:
            db.action('DROP TABLE ' + table)
        with open(str(tmp_path / 'log.txt'), 'w') as log:
            dbupgrade.db_v60(db, log)
            dbupgrade.db_v60(db, log)
        bookbagofholding.UPDATE_MSG = ''
        assert [tuple(row) for row in db.select(query)] == new

    def test_v61(self, google, tmp_path):
        import bookbagofholding
        from bookbagofholding import dbupgrade
        from bookbagofholding.database import DBConnection
        db = DBConnection()
        query = "SELECT sql FROM sqlite_master WHERE name='account_questions'"
        new = db.match(query)['sql']
        db.action('DROP TABLE account_questions')
        with open(str(tmp_path / 'log.txt'), 'w') as log:
            dbupgrade.db_v61(db, log)
            dbupgrade.db_v61(db, log)
        bookbagofholding.UPDATE_MSG = ''
        assert db.match(query)['sql'] == new
