"""Export a consistent snapshot of a project GeoPackage."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


def export_project_archive(database_path, archive_path):
    database = Path(database_path).absolute()
    archive = Path(archive_path).absolute()
    if archive.resolve() == database.resolve():
        raise ValueError('Choose a ZIP destination different from the project database.')

    # Stage beside the destination so a completed archive can replace it atomically.
    with TemporaryDirectory(prefix='.idragra-share-', dir=archive.parent) as temp_dir:
        snapshot = Path(temp_dir) / 'snapshot.gpkg'
        staged_zip = Path(temp_dir) / 'project.zip'
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as source, \
                closing(sqlite3.connect(snapshot)) as target:
            source.backup(target)

        with ZipFile(staged_zip, 'w', compression=ZIP_DEFLATED) as output:
            output.write(snapshot, arcname=database.name)
        os.replace(staged_zip, archive)
