# 0011: File storage

## Context

The app stores uploaded documents, page images, extracted pictures and icons.

## Decision

- The files are in one folder on disk. `STORAGE_DIR` sets its location, and the default is `./storage`.
- The database stores paths relative to this folder. The JSON validation refuses paths that leave the folder.
- A source has the folder `sources/<sha256>/` with the original file and the page images. The deletion of a source deletes this folder.
- A PostgreSQL advisory lock for each hash makes uploads and deletions of the same document run one after the other. The folder is deleted only if no new upload added the source again.
- An [icon](0014-drawings.md) is the file `icons/<sha256>.svg`. The same content is stored only once.
- A file is deleted after the commit, so that a rollback cannot lose a file.
- The API finds an image from the ids in the request and the path in the database. It returns only files that are in the storage folder. If a page has no saved image, the API [draws it from the original file](0012-document-ingestion.md).
- The hash of a source is unique, so that the same document is stored only once.

## Consequences

- The folder can move without a change in the database.
- A backup must include the database and the folder.
- The deletion of a source deletes its folder, and the deletion of a subject deletes the icons that no other row uses. The deletion of other rows does not delete their files.
- More than one server needs a shared folder or a different storage.
