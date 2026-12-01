-- Create scheduled notifications for agendas. Deleting an agenda removes its
-- reminders; claimed_at supports duplicate-safe cron dispatch.
CREATE TABLE reminder (
    reminder_id  INTEGER     GENERATED ALWAYS AS IDENTITY,
    reminder_typ VARCHAR(20) NOT NULL,
    scheduled_at TIMESTAMPTZ NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    agenda_id    INTEGER     NOT NULL,
    claimed_at   TIMESTAMPTZ,
    CONSTRAINT reminders_pk PRIMARY KEY (reminder_id),
    CONSTRAINT reminder_agenda_fk FOREIGN KEY (agenda_id)
        REFERENCES agenda (agenda_id) ON DELETE CASCADE
);

CREATE INDEX reminder_agenda_id_idx ON reminder (agenda_id);
CREATE INDEX reminder_due_unclaimed_idx
    ON reminder (scheduled_at)
    WHERE claimed_at IS NULL;
