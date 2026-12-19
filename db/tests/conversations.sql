BEGIN;
SET LOCAL client_encoding = 'UTF8';
SET LOCAL plpgsql.check_asserts = on;

INSERT INTO auth.users (id, email) VALUES
    ('11111111-1111-4111-8111-111111111111', 'conv-owner@example.test'),
    ('22222222-2222-4222-8222-222222222222', 'conv-other@example.test');

INSERT INTO public.conversations (id, user_id, lease_version) VALUES
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', '11111111-1111-4111-8111-111111111111', 1),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', '22222222-2222-4222-8222-222222222222', 1);

INSERT INTO public.messages (conversation_id, turn_id, sequence, role, status, body, request_hash) VALUES
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', '10000000-0000-4000-8000-000000000001', 1, 'user', 'committed', 'What is ren?', 'hash-1'),
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', '10000000-0000-4000-8000-000000000001', 2, 'assistant', 'answered', 'Grounded reply.', NULL),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', '20000000-0000-4000-8000-000000000001', 1, 'user', 'committed', 'Other user question', 'hash-2');

-- Server-side uniqueness constraints reject duplicate sequence or duplicate (turn_id, role).
DO $$
BEGIN
    BEGIN
        INSERT INTO public.messages (conversation_id, turn_id, sequence, role, status, body)
        VALUES ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', '10000000-0000-4000-8000-000000000002', 1, 'user', 'committed', 'dup seq');
        RAISE EXCEPTION 'duplicate sequence was accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;

    BEGIN
        INSERT INTO public.messages (conversation_id, turn_id, sequence, role, status, body)
        VALUES ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', '10000000-0000-4000-8000-000000000001', 3, 'user', 'committed', 'dup turn role');
        RAISE EXCEPTION 'duplicate turn/role was accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
END $$;

-- Authenticated owner can read only their own conversation and messages, and cannot write directly.
SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claims = '{"sub":"11111111-1111-4111-8111-111111111111","role":"authenticated"}';
DO $$
BEGIN
    ASSERT (SELECT count(*) FROM public.conversations) = 1, 'owner did not see exactly their own conversation';
    ASSERT (SELECT count(*) FROM public.messages) = 2, 'owner did not see exactly their own messages';

    BEGIN
        INSERT INTO public.conversations (user_id) VALUES ('11111111-1111-4111-8111-111111111111');
        RAISE EXCEPTION 'authenticated client inserted directly into conversations';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;

    BEGIN
        INSERT INTO public.messages (conversation_id, turn_id, sequence, role, status, body)
        VALUES ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', '10000000-0000-4000-8000-000000000009', 9, 'user', 'committed', 'forged');
        RAISE EXCEPTION 'authenticated client inserted directly into messages';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;

-- Second user sees only their own conversation and messages.
SET LOCAL request.jwt.claims = '{"sub":"22222222-2222-4222-8222-222222222222","role":"authenticated"}';
DO $$
BEGIN
    ASSERT (SELECT count(*) FROM public.conversations) = 1, 'second user saw wrong conversation count';
    ASSERT (SELECT count(*) FROM public.messages) = 1, 'second user saw wrong message count';
END $$;

-- Anonymous role is denied completely.
SET LOCAL ROLE anon;
SET LOCAL request.jwt.claims = '{"role":"anon"}';
DO $$
BEGIN
    BEGIN
        PERFORM 1 FROM public.conversations;
        RAISE EXCEPTION 'anon read conversations';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        PERFORM 1 FROM public.messages;
        RAISE EXCEPTION 'anon read messages';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;

-- Soft deletion immediately hides conversation and its messages from the owner.
RESET ROLE;
UPDATE public.conversations SET deleted_at = now() WHERE id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';

SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claims = '{"sub":"11111111-1111-4111-8111-111111111111","role":"authenticated"}';
DO $$
BEGIN
    ASSERT (SELECT count(*) FROM public.conversations) = 0, 'soft-deleted conversation remained visible';
    ASSERT (SELECT count(*) FROM public.messages) = 0, 'messages of soft-deleted conversation remained visible';
END $$;

-- Deleting a user cascades to conversations and messages.
RESET ROLE;
DELETE FROM auth.users WHERE id = '11111111-1111-4111-8111-111111111111';
DO $$
BEGIN
    ASSERT NOT EXISTS (SELECT FROM public.conversations WHERE user_id = '11111111-1111-4111-8111-111111111111'),
        'account deletion left conversations behind';
    ASSERT NOT EXISTS (SELECT FROM public.messages WHERE conversation_id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'),
        'account deletion left messages behind';
END $$;

ROLLBACK;
SELECT 'Conversation checks passed' AS result;
