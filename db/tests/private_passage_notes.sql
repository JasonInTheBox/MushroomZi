BEGIN;
SET LOCAL plpgsql.check_asserts = on;

INSERT INTO auth.users (id, email) VALUES
    ('33333333-3333-4333-8333-333333333333', 'note-owner@example.test'),
    ('44444444-4444-4444-8444-444444444444', 'note-other@example.test');

SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claims = '{"sub":"33333333-3333-4333-8333-333333333333","role":"authenticated"}';

INSERT INTO public.notes (passage_id, body) VALUES ('analects.14.28', 'First note');
INSERT INTO public.notes (user_id, passage_id, body) VALUES
    ('33333333-3333-4333-8333-333333333333', 'analects.14.28', 'Updated note')
ON CONFLICT (user_id, passage_id) DO UPDATE SET body = EXCLUDED.body;

DO $$
BEGIN
    ASSERT (SELECT user_id = auth.uid() AND body = 'Updated note' FROM public.notes), 'owner could not read the saved edit';

    BEGIN
        UPDATE public.notes SET user_id = '44444444-4444-4444-8444-444444444444';
        RAISE EXCEPTION 'note ownership could be transferred';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;

    BEGIN
        UPDATE public.notes SET body = E' \t\n';
        RAISE EXCEPTION 'blank note was accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    BEGIN
        UPDATE public.notes SET body = repeat('a', 4001);
        RAISE EXCEPTION 'oversized note was accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
END $$;

SET LOCAL request.jwt.claims = '{"sub":"44444444-4444-4444-8444-444444444444","role":"authenticated"}';

DO $$
BEGIN
    ASSERT NOT EXISTS (SELECT FROM public.notes), 'another reader could read the note';
    UPDATE public.notes SET body = 'Other edit';
    ASSERT NOT FOUND, 'another reader could edit the note';
    DELETE FROM public.notes;
    ASSERT NOT FOUND, 'another reader could delete the note';

    BEGIN
        INSERT INTO public.notes (user_id, passage_id, body)
        VALUES ('33333333-3333-4333-8333-333333333333', 'analects.14.28', 'Other note');
        RAISE EXCEPTION 'another reader could write as the owner';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;

INSERT INTO public.notes (passage_id, body) VALUES ('analects.14.28', 'Second reader note');
DO $$
BEGIN
    DELETE FROM public.notes WHERE passage_id = 'analects.14.28';
    ASSERT FOUND, 'reader could not delete their own note';
END $$;

SET LOCAL ROLE anon;
SET LOCAL request.jwt.claims = '{"role":"anon"}';
DO $$
BEGIN
    ASSERT NOT has_table_privilege(current_user, 'public.notes', 'SELECT, INSERT, UPDATE, DELETE'),
        'anonymous role has access to notes';
END $$;

RESET ROLE;
DELETE FROM auth.users WHERE id = '33333333-3333-4333-8333-333333333333';
DO $$
BEGIN
    ASSERT NOT EXISTS (SELECT FROM public.notes WHERE user_id = '33333333-3333-4333-8333-333333333333'),
        'account deletion left private notes behind';
END $$;

ROLLBACK;
SELECT 'Private passage note checks passed' AS result;
