CREATE TABLE public.notes (
    user_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users (id) ON DELETE CASCADE,
    passage_id text NOT NULL REFERENCES corpus.passages (id),
    body text NOT NULL CHECK (char_length(body) <= 4000 AND body ~ '[^[:space:]]'),
    PRIMARY KEY (user_id, passage_id)
);

CREATE INDEX notes_by_passage ON public.notes (passage_id);

ALTER TABLE public.notes ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.notes FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.notes TO authenticated;

CREATE POLICY notes_select_own ON public.notes FOR SELECT TO authenticated
    USING ((SELECT auth.uid()) = user_id);

CREATE POLICY notes_insert_own ON public.notes FOR INSERT TO authenticated
    WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY notes_update_own ON public.notes FOR UPDATE TO authenticated
    USING ((SELECT auth.uid()) = user_id)
    WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY notes_delete_own ON public.notes FOR DELETE TO authenticated
    USING ((SELECT auth.uid()) = user_id);
