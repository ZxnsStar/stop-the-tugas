-- Create the shared course table.
CREATE TABLE course (
    course_id   INTEGER      GENERATED ALWAYS AS IDENTITY,
    course_code VARCHAR(20)  NOT NULL,
    course_name VARCHAR(100) NOT NULL,
    CONSTRAINT course_pk PRIMARY KEY (course_id),
    CONSTRAINT course_course_code_un UNIQUE (course_code)
);
