CREATE TABLE public.bookmarks (
    user_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users (id) ON DELETE CASCADE,
    passage_id text NOT NULL REFERENCES corpus.passages (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, passage_id)
);

CREATE INDEX bookmarks_by_passage ON public.bookmarks (passage_id);

ALTER TABLE public.bookmarks ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.bookmarks FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, DELETE ON public.bookmarks TO authenticated;

CREATE POLICY bookmarks_select_own ON public.bookmarks FOR SELECT TO authenticated
    USING ((SELECT auth.uid()) = user_id);

CREATE POLICY bookmarks_insert_own ON public.bookmarks FOR INSERT TO authenticated
    WITH CHECK ((SELECT auth.uid()) = user_id);

CREATE POLICY bookmarks_delete_own ON public.bookmarks FOR DELETE TO authenticated
    USING ((SELECT auth.uid()) = user_id);
