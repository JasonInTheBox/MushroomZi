CREATE TABLE public.reading_progress (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    book_id text NOT NULL REFERENCES corpus.books (id),
    passage_id text NOT NULL REFERENCES corpus.passages (id),
    language text NOT NULL CHECK (language IN ('en', 'zh')),
    updated_at timestamptz NOT NULL,
    PRIMARY KEY (user_id, book_id)
);

CREATE INDEX reading_progress_by_book ON public.reading_progress (book_id);
CREATE INDEX reading_progress_by_passage ON public.reading_progress (passage_id);

ALTER TABLE public.reading_progress ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.reading_progress FROM PUBLIC, anon, authenticated;
GRANT SELECT ON public.reading_progress TO authenticated;

CREATE POLICY reading_progress_select_own ON public.reading_progress FOR SELECT TO authenticated
    USING ((SELECT auth.uid()) = user_id);

-- The browser can write its own progress without access to the private corpus schema.
CREATE FUNCTION public.record_reading_progress(p_user_id uuid, p_passage_id text, p_language text)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    reader_id uuid := auth.uid();
    passage_book text;
BEGIN
    IF reader_id IS NULL OR reader_id IS DISTINCT FROM p_user_id THEN
        RAISE EXCEPTION 'Reading progress requires the matching reader session' USING ERRCODE = '42501';
    END IF;

    SELECT chapter.book_id INTO passage_book
    FROM corpus.passages AS passage
    JOIN corpus.chapters AS chapter ON chapter.id = passage.chapter_id
    WHERE passage.id = p_passage_id AND passage.retired_at IS NULL;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Passage is unavailable' USING ERRCODE = '23503';
    END IF;

    INSERT INTO public.reading_progress AS progress (user_id, book_id, passage_id, language, updated_at)
    VALUES (reader_id, passage_book, p_passage_id, p_language, statement_timestamp())
    ON CONFLICT (user_id, book_id) DO UPDATE SET
        passage_id = EXCLUDED.passage_id,
        language = EXCLUDED.language,
        updated_at = EXCLUDED.updated_at
    WHERE progress.updated_at <= EXCLUDED.updated_at;
END;
$$;

REVOKE ALL ON FUNCTION public.record_reading_progress(uuid, text, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_reading_progress(uuid, text, text) TO authenticated;
