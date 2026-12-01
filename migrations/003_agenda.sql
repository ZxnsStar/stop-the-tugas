-- Create assignments (TUGAS) and class schedules (KULIAH).
CREATE TABLE agenda (
    agenda_id     INTEGER      GENERATED ALWAYS AS IDENTITY,
    title         VARCHAR(200) NOT NULL,
    agenda_typ    VARCHAR(20)  NOT NULL,
    description   TEXT,
    start_dttm    TIMESTAMPTZ,
    end_dttm      TIMESTAMPTZ,
    deadline_dttm TIMESTAMPTZ,
    class_loc     VARCHAR(100),
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    course_id     INTEGER,
    creator       VARCHAR(100) NOT NULL,
    CONSTRAINT agenda_pk PRIMARY KEY (agenda_id),
    CONSTRAINT agenda_course_fk FOREIGN KEY (course_id)
        REFERENCES course (course_id),
    CONSTRAINT agenda_agenda_typ_ck CHECK (agenda_typ IN ('TUGAS', 'KULIAH')),
    CONSTRAINT agenda_end_after_start_ck
        CHECK (start_dttm IS NULL OR end_dttm IS NULL OR end_dttm >= start_dttm)
);

CREATE INDEX agenda_course_id_idx ON agenda (course_id);
CREATE INDEX agenda_start_dttm_idx ON agenda (start_dttm);
CREATE INDEX agenda_deadline_dttm_idx ON agenda (deadline_dttm);
