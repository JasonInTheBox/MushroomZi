BEGIN;
SET LOCAL plpgsql.check_asserts = on;

INSERT INTO auth.users (id, email) VALUES
    ('55555555-5555-4555-8555-555555555555', 'progress-owner@example.test'),
    ('66666666-6666-4666-8666-666666666666', 'progress-other@example.test');

SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claims = '{"sub":"55555555-5555-4555-8555-555555555555","role":"authenticated"}';
SELECT public.record_reading_progress(auth.uid(), 'analects.14.28', 'en');
SELECT public.record_reading_progress(auth.uid(), 'analects.14.29', 'zh');
SELECT public.record_reading_progress(auth.uid(), 'analects.07.01', 'en');

DO $$
BEGIN
    ASSERT (SELECT count(*) FROM public.reading_progress) = 2, 'expected one position per book';
    ASSERT (SELECT passage_id = 'analects.14.29' AND language = 'zh'
        FROM public.reading_progress WHERE book_id = 'analects.book.14'), 'book position did not update';
    ASSERT (SELECT passage_id FROM public.reading_progress ORDER BY updated_at DESC LIMIT 1)
        = 'analects.07.01', 'most recent book did not sort first';

    BEGIN
        PERFORM public.record_reading_progress(auth.uid(), 'analects.99.99', 'en');
        RAISE EXCEPTION 'unknown passage was accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    BEGIN
        PERFORM public.record_reading_progress(auth.uid(), 'analects.14.28', 'other');
        RAISE EXCEPTION 'unsupported language was accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
END $$;

SET LOCAL request.jwt.claims = '{"sub":"66666666-6666-4666-8666-666666666666","role":"authenticated"}';
DO $$
BEGIN
    ASSERT NOT EXISTS (SELECT FROM public.reading_progress), 'another reader could see saved positions';
    ASSERT NOT has_table_privilege(current_user, 'public.reading_progress', 'INSERT, UPDATE, DELETE'),
        'authenticated role can bypass the progress writer';

    BEGIN
        PERFORM public.record_reading_progress('55555555-5555-4555-8555-555555555555', 'analects.14.28', 'en');
        RAISE EXCEPTION 'another reader could write as the owner';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;
SELECT public.record_reading_progress(auth.uid(), 'analects.14.28', 'en');

SET LOCAL ROLE anon;
SET LOCAL request.jwt.claims = '{"role":"anon"}';
DO $$
BEGIN
    ASSERT NOT has_table_privilege(current_user, 'public.reading_progress', 'SELECT'), 'anonymous role can read progress';
    ASSERT NOT has_function_privilege(current_user, 'public.record_reading_progress(uuid,text,text)', 'EXECUTE'),
        'anonymous role can record progress';
END $$;

RESET ROLE;
DELETE FROM auth.users WHERE id = '55555555-5555-4555-8555-555555555555';
DO $$
BEGIN
    ASSERT (SELECT count(*) FROM public.reading_progress WHERE user_id = '66666666-6666-4666-8666-666666666666') = 1,
        'deleting one account affected the other';
    ASSERT NOT EXISTS (SELECT FROM public.reading_progress WHERE user_id = '55555555-5555-4555-8555-555555555555'),
        'account deletion left progress behind';
END $$;
ROLLBACK;
SELECT 'Private reading progress checks passed' AS result;
