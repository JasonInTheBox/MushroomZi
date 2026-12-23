-- Deletion used to only set deleted_at. Remove those transcripts, since their readers asked for deletion.
-- Apply after deploying the API that deletes rows; an older API would keep creating hidden ones.
DELETE FROM public.conversations WHERE deleted_at IS NOT NULL;
