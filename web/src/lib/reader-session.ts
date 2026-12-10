import { createClient, type Session, type SupabaseClient } from "@supabase/supabase-js";
import { useEffect, useState } from "react";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
export const readerAccountsEnabled = Boolean(url && key);
let client: SupabaseClient | undefined;

export function getReaderClient() {
    if (!url || !key) throw new Error("Reader accounts are disabled.");
    return client ??= createClient(url, key);
}

export function useReaderSession() {
    const [session, setSession] = useState<Session | null>();
    useEffect(() => {
        const { data } = getReaderClient().auth.onAuthStateChange((_event, current) => {
            setSession(current);
        });
        return () => data.subscription.unsubscribe();
    }, []);
    return session;
}
