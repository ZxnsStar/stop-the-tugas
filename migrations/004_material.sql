-- Create material metadata; PDF objects live in S3-compatible object storage.
CREATE TABLE material (
    material_id INTEGER      GENERATED ALWAYS AS IDENTITY,
    title       VARCHAR(200) NOT NULL,
    file_nm     VARCHAR(255) NOT NULL,
    file_pth    TEXT         NOT NULL,
    file_sz     INTEGER      NOT NULL,
    mime_type   VARCHAR(100) NOT NULL,
    uploaded_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
    course_id   INTEGER      NOT NULL,
    creator     VARCHAR(100) NOT NULL,
    CONSTRAINT material_pk PRIMARY KEY (material_id),
    CONSTRAINT material_course_fk FOREIGN KEY (course_id)
        REFERENCES course (course_id),
    CONSTRAINT material_file_sz_ck CHECK (file_sz > 0 AND file_sz <= 10485760),
    CONSTRAINT material_mime_type_ck CHECK (mime_type = 'application/pdf')
);

CREATE INDEX material_course_id_idx ON material (course_id);
