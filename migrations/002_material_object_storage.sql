-- Replace Neon BYTEA material storage with an S3-compatible object endpoint.
-- This removes old material rows and their file bytes; back up the database
-- first if any material data must be retained.
DELETE FROM material;

ALTER TABLE material
    DROP COLUMN file_data,
    ADD COLUMN file_pth TEXT NOT NULL;
