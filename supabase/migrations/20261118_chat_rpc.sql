-- Chat fast path: authorize + read/write in a single PostgREST round-trip.
-- Run once in the Supabase SQL Editor. The Worker falls back to multi-query
-- mode if these functions are missing, so applying this is safe at any time.
--
-- Errors use PostgREST custom codes so the HTTP status maps directly:
--   PT403 -> 403 Forbidden, PT404 -> 404 Not Found.

CREATE OR REPLACE FUNCTION public.chat_assert_member(p_match_id uuid, p_user_id uuid)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    m matches%ROWTYPE;
    partner uuid;
BEGIN
    SELECT * INTO m FROM matches WHERE id = p_match_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Match not found' USING ERRCODE = 'PT404';
    END IF;
    IF p_user_id NOT IN (m.user_a, m.user_b) THEN
        RAISE EXCEPTION 'Not a member of this match' USING ERRCODE = 'PT403';
    END IF;

    partner := CASE WHEN p_user_id = m.user_a THEN m.user_b ELSE m.user_a END;

    IF EXISTS (
        SELECT 1 FROM users
        WHERE id IN (m.user_a, m.user_b) AND (is_panic_mode OR is_banned)
    ) OR EXISTS (
        SELECT 1 FROM blocks
        WHERE (blocker_id = p_user_id AND blocked_id = partner)
           OR (blocker_id = partner AND blocked_id = p_user_id)
    ) THEN
        RAISE EXCEPTION 'Chat is unavailable' USING ERRCODE = 'PT403';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION public.chat_send_message(p_match_id uuid, p_user_id uuid, p_content text)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    row_out messages%ROWTYPE;
BEGIN
    PERFORM chat_assert_member(p_match_id, p_user_id);
    INSERT INTO messages (match_id, sender_id, content)
    VALUES (p_match_id, p_user_id, p_content)
    RETURNING * INTO row_out;

    UPDATE matches
    SET user_a_seen = CASE WHEN user_a = p_user_id THEN user_a_seen ELSE FALSE END,
        user_b_seen = CASE WHEN user_b = p_user_id THEN user_b_seen ELSE FALSE END
    WHERE id = p_match_id;

    RETURN jsonb_build_object(
        'id', row_out.id,
        'match_id', row_out.match_id,
        'sender_id', row_out.sender_id,
        'content', row_out.content,
        'created_at', row_out.created_at
    );
END;
$$;

CREATE OR REPLACE FUNCTION public.chat_list_messages(
    p_match_id uuid,
    p_user_id uuid,
    p_limit integer DEFAULT 50,
    p_after timestamptz DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    PERFORM chat_assert_member(p_match_id, p_user_id);

    UPDATE matches
    SET user_a_seen = CASE WHEN user_a = p_user_id THEN TRUE ELSE user_a_seen END,
        user_b_seen = CASE WHEN user_b = p_user_id THEN TRUE ELSE user_b_seen END
    WHERE id = p_match_id;

    RETURN COALESCE((
        SELECT jsonb_agg(to_jsonb(t) ORDER BY t.created_at, t.id)
        FROM (
            SELECT id, match_id, sender_id, content, created_at
            FROM messages
            WHERE match_id = p_match_id
              AND (p_after IS NULL OR created_at >= p_after)
            ORDER BY created_at DESC, id DESC
            LIMIT LEAST(GREATEST(p_limit, 1), 50)
        ) t
    ), '[]'::jsonb);
END;
$$;

-- Only the Worker (service_role) may call these; user_id is supplied by the
-- server from the verified JWT, never by the browser.
REVOKE ALL ON FUNCTION public.chat_assert_member(uuid, uuid) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.chat_send_message(uuid, uuid, text) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.chat_list_messages(uuid, uuid, integer, timestamptz) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.chat_assert_member(uuid, uuid) TO service_role;
GRANT EXECUTE ON FUNCTION public.chat_send_message(uuid, uuid, text) TO service_role;
GRANT EXECUTE ON FUNCTION public.chat_list_messages(uuid, uuid, integer, timestamptz) TO service_role;
