-- Create Web Push subscriptions (no user link; no login in MVP).
CREATE TABLE push_subscription (
    subscription_id INTEGER     GENERATED ALWAYS AS IDENTITY,
    endpoint        TEXT        NOT NULL,
    p256dh          TEXT        NOT NULL,
    auth            TEXT        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT push_subscription_pk PRIMARY KEY (subscription_id)
);
