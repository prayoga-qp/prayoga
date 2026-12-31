# Wannier runs to import from the server (local installs)

Put a Wannier run's zips here - `<seed>_wannier_export.zip` ("Export for another server"), or `<seed>_wannier_run.zip`
with `<seed>_postw90_files.zip` - and an administrator imports them in Properties, Model, "Wannier run (zip)",
"From the server's folder", without uploading a few GB through the browser. The local stack
(deploy/docker-compose.local.yml) mounts this folder read-only at /srv/import in the api and worker containers
(PRAYOGA_IMPORT_DIR); another folder: set PRAYOGA_IMPORT_HOST_DIR in deploy/.env. Files are read in place and never
changed; only the imported run's files are kept in the user's storage. Nothing here is committed (.gitignore).
