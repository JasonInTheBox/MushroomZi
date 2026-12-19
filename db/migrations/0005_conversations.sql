CREATE TABLE public.conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users (id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    active_turn_id uuid,
    lease_until timestamptz,
    lease_version bigint NOT NULL DEFAULT 0 CHECK (lease_version >= 0)
);

CREATE INDEX conversations_by_owner_updated
    ON public.conversations (user_id, updated_at DESC, id DESC)
    WHERE deleted_at IS NULL;

CREATE TABLE public.messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES public.conversations (id) ON DELETE CASCADE,
    turn_id uuid NOT NULL,
    sequence integer NOT NULL CHECK (sequence > 0),
    role text NOT NULL CHECK (role IN ('user', 'assistant')),
    status text NOT NULL CHECK (status IN ('committed', 'answered', 'insufficient_evidence', 'failed')),
    body text,
    request_hash text,
    citations jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, sequence),
    UNIQUE (conversation_id, turn_id, role)
);

CREATE INDEX messages_by_conversation_turn
    ON public.messages (conversation_id, turn_id);

ALTER TABLE public.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.messages ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.conversations FROM PUBLIC, anon, authenticated;
REVOKE ALL ON public.messages FROM PUBLIC, anon, authenticated;

-- Conversation writes stay server-controlled; authenticated readers may only read their own non-deleted threads.
GRANT SELECT ON public.conversations TO authenticated;
GRANT SELECT ON public.messages TO authenticated;

CREATE POLICY conversations_select_own ON public.conversations FOR SELECT TO authenticated
    USING ((SELECT auth.uid()) = user_id AND deleted_at IS NULL);

CREATE POLICY messages_select_own ON public.messages FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.conversations c
            WHERE c.id = conversation_id
              AND c.user_id = (SELECT auth.uid())
              AND c.deleted_at IS NULL
        )
    );
