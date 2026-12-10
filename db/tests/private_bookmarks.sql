BEGIN;
SET LOCAL client_encoding = 'UTF8';
SET LOCAL plpgsql.check_asserts = on;

INSERT INTO auth.users (id, email) VALUES
    ('11111111-1111-4111-8111-111111111111', 'bookmark-owner@example.test'),
    ('22222222-2222-4222-8222-222222222222', 'bookmark-other@example.test');

INSERT INTO corpus.books (id, work_id, number, title)
VALUES ('analects.book.14', 'analects', 14, '{"chinese":"憲問"}')
ON CONFLICT (id) DO NOTHING;
INSERT INTO corpus.chapters (id, book_id, number)
VALUES ('analects.book.14.main', 'analects.book.14', 1)
ON CONFLICT (id) DO NOTHING;
INSERT INTO corpus.passages (id, chapter_id, number, themes)
VALUES ('analects.14.28', 'analects.book.14.main', 28, '{}')
ON CONFLICT (id) DO NOTHING;

SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claims = '{"sub":"11111111-1111-4111-8111-111111111111","role":"authenticated"}';

INSERT INTO public.bookmarks (passage_id) VALUES ('analects.14.28');
DO $$
BEGIN
    ASSERT (SELECT user_id = auth.uid() FROM public.bookmarks WHERE passage_id = 'analects.14.28'),
        'the bookmark defaults to the signed-in owner and is visible to them';

    BEGIN
        INSERT INTO public.bookmarks (passage_id) VALUES ('analects.14.28');
        RAISE EXCEPTION 'a duplicate owner/passage pair was accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;

    BEGIN
        INSERT INTO public.bookmarks (passage_id) VALUES ('analects.99.99');
        RAISE EXCEPTION 'a nonexistent passage was accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    BEGIN
        INSERT INTO public.bookmarks (user_id, passage_id)
        VALUES ('22222222-2222-4222-8222-222222222222', 'analects.14.28');
        RAISE EXCEPTION 'one reader created a bookmark for another';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;

    BEGIN
        UPDATE public.bookmarks SET user_id = '22222222-2222-4222-8222-222222222222';
        RAISE EXCEPTION 'an existing bookmark was reassigned';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;

    BEGIN
        PERFORM 1 FROM corpus.passage_content;
        RAISE EXCEPTION 'bookmarks granted access to the private corpus';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;

SET LOCAL request.jwt.claims = '{"sub":"22222222-2222-4222-8222-222222222222","role":"authenticated"}';
DO $$
BEGIN
    ASSERT NOT EXISTS (SELECT FROM public.bookmarks), 'the second reader saw the first reader’s bookmark';
    DELETE FROM public.bookmarks WHERE passage_id = 'analects.14.28';
    ASSERT NOT FOUND, 'the second reader deleted the first reader’s bookmark';

    INSERT INTO public.bookmarks (passage_id) VALUES ('analects.14.28');
    ASSERT (SELECT count(*) FROM public.bookmarks) = 1, 'each reader can save the same passage independently';
    DELETE FROM public.bookmarks WHERE passage_id = 'analects.14.28';
    ASSERT FOUND, 'the second reader could not delete their own bookmark';
END $$;

SET LOCAL request.jwt.claims = '{"sub":"11111111-1111-4111-8111-111111111111","role":"authenticated"}';
DO $$
BEGIN
    ASSERT (SELECT count(*) FROM public.bookmarks) = 1, 'the first reader’s bookmark was changed';
    DELETE FROM public.bookmarks WHERE passage_id = 'analects.14.28';
    ASSERT FOUND, 'the first reader could not delete their own bookmark';
    INSERT INTO public.bookmarks (passage_id) VALUES ('analects.14.28');
END $$;

SET LOCAL ROLE anon;
SET LOCAL request.jwt.claims = '{"role":"anon"}';
DO $$
BEGIN
    BEGIN
        PERFORM 1 FROM public.bookmarks;
        RAISE EXCEPTION 'anonymous bookmark reads were allowed';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        INSERT INTO public.bookmarks (user_id, passage_id)
        VALUES ('11111111-1111-4111-8111-111111111111', 'analects.14.28');
        RAISE EXCEPTION 'an anonymous visitor created a bookmark';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;

RESET ROLE;
DELETE FROM auth.users WHERE id = '11111111-1111-4111-8111-111111111111';
DO $$
BEGIN
    ASSERT NOT EXISTS (SELECT FROM public.bookmarks WHERE user_id = '11111111-1111-4111-8111-111111111111'),
        'removing an account left its bookmarks behind';
END $$;
ROLLBACK;
SELECT 'Private bookmark checks passed' AS result;
