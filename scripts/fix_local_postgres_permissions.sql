\set ON_ERROR_STOP on

BEGIN;

DO $$
BEGIN
    IF current_database() <> 'care_hms_db' THEN
        RAISE EXCEPTION 'This repair must run against care_hms_db';
    END IF;
END
$$;

GRANT USAGE, CREATE ON SCHEMA public TO hospital_user;

-- Migrations must own existing tables to change their definitions.
-- Changing table ownership also transfers its owned sequences.
DO $$
DECLARE
    item record;
BEGIN
    FOR item IN
        SELECT tablename FROM pg_tables
        WHERE schemaname = 'public' AND tableowner = 'postgres'
    LOOP
        EXECUTE format('ALTER TABLE public.%I OWNER TO hospital_user', item.tablename);
    END LOOP;

    FOR item IN
        SELECT sequencename FROM pg_sequences
        WHERE schemaname = 'public' AND sequenceowner = 'postgres'
    LOOP
        EXECUTE format('ALTER SEQUENCE public.%I OWNER TO hospital_user', item.sequencename);
    END LOOP;
END
$$;

COMMIT;
