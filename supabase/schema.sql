-- Clementine PostgreSQL Migration Schema (Iteration 0)
-- Optimized for Supabase & Cloudflare Workers backend via PostgREST service_role

-- Run safely in the Supabase SQL Editor for existing deployments.
ALTER TABLE IF EXISTS matches
    ADD COLUMN IF NOT EXISTS user_a_seen BOOLEAN DEFAULT FALSE NOT NULL,
    ADD COLUMN IF NOT EXISTS user_b_seen BOOLEAN DEFAULT FALSE NOT NULL;

ALTER TABLE IF EXISTS profiles
    ADD COLUMN IF NOT EXISTS religious_background TEXT,
    ADD COLUMN IF NOT EXISTS same_background_only BOOLEAN DEFAULT FALSE NOT NULL;

-- Enable UUID extension if required
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. USERS TABLE
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    invited_by UUID REFERENCES users(id) ON DELETE SET NULL,
    is_panic_mode BOOLEAN DEFAULT FALSE NOT NULL,
    is_banned BOOLEAN DEFAULT FALSE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW() NOT NULL
);

-- 2. PROFILES TABLE
CREATE TABLE IF NOT EXISTS profiles (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    display_name TEXT,
    is_alias BOOLEAN DEFAULT TRUE NOT NULL,
    city TEXT NOT NULL,
    age INTEGER,
    gender TEXT,
    looking_for TEXT,
    religious_background TEXT CHECK (religious_background IS NULL OR religious_background IN ('muslim_heritage', 'christian_heritage', 'other_heritage', 'prefer_not_to_say')),
    same_background_only BOOLEAN DEFAULT FALSE NOT NULL,
    looking_age_min INTEGER DEFAULT 18,
    looking_age_max INTEGER DEFAULT 50,
    intent_tags JSONB DEFAULT '[]'::jsonb NOT NULL,
    smoker TEXT,
    drinker TEXT,
    pets JSONB DEFAULT '[]'::jsonb NOT NULL,
    favorite_songs JSONB DEFAULT '[]'::jsonb NOT NULL,
    interests JSONB DEFAULT '[]'::jsonb NOT NULL,
    personal_photo_visibility TEXT DEFAULT 'blurred' CHECK (personal_photo_visibility IN ('public', 'matches_only', 'blurred')),
    -- Legacy columns kept for backward compatibility with Iteration 0 rows
    intent_tag TEXT,
    family_status TEXT,
    lifestyle_tags JSONB DEFAULT '{}'::jsonb NOT NULL,
    bio TEXT,
    updated_at TIMESTAMPTZ DEFAULT NOW() NOT NULL
);

-- Migrate legacy labels, then constrain family/cultural heritage values.
UPDATE profiles
SET religious_background = CASE religious_background
    WHEN 'muslim' THEN 'muslim_heritage'
    WHEN 'christian' THEN 'christian_heritage'
    ELSE religious_background
END
WHERE religious_background IN ('muslim', 'christian');

ALTER TABLE profiles DROP CONSTRAINT IF EXISTS profiles_religious_background_check;
ALTER TABLE profiles ADD CONSTRAINT profiles_religious_background_check
    CHECK (religious_background IS NULL OR religious_background IN ('muslim_heritage', 'christian_heritage', 'other_heritage', 'prefer_not_to_say'));

-- 3. PHOTOS TABLE
-- tier: public = personality/vibe photos; match_wall = personal photos
-- visibility (personal): hidden | blurred | public  (default hidden)
CREATE TABLE IF NOT EXISTS photos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    storage_path TEXT NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('public', 'match_wall')),
    visibility TEXT NOT NULL DEFAULT 'hidden'
        CHECK (visibility IN ('hidden', 'blurred', 'public')),
    position INT DEFAULT 0 NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW() NOT NULL
);

-- 4. INVITE CODES TABLE
CREATE TABLE IF NOT EXISTS invite_codes (
    code TEXT PRIMARY KEY,
    created_by UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    used_by UUID REFERENCES users(id) ON DELETE SET NULL,
    used_at TIMESTAMPTZ
);

-- 5. SWIPES TABLE
CREATE TABLE IF NOT EXISTS swipes (
    actor_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    direction TEXT NOT NULL CHECK (direction IN ('like', 'pass')),
    created_at TIMESTAMPTZ DEFAULT NOW() NOT NULL,
    PRIMARY KEY (actor_id, target_id)
);

-- 6. MATCHES TABLE
CREATE TABLE IF NOT EXISTS matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_a UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    user_b UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    user_a_photo_consent BOOLEAN DEFAULT FALSE NOT NULL,
    user_b_photo_consent BOOLEAN DEFAULT FALSE NOT NULL,
    user_a_seen BOOLEAN DEFAULT FALSE NOT NULL,
    user_b_seen BOOLEAN DEFAULT FALSE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW() NOT NULL,
    UNIQUE (user_a, user_b)
);

-- 7. MESSAGES TABLE
CREATE TABLE IF NOT EXISTS messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    match_id UUID NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    sender_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW() NOT NULL
);

-- 8. BLOCKS TABLE
CREATE TABLE IF NOT EXISTS blocks (
    blocker_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    blocked_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ DEFAULT NOW() NOT NULL,
    PRIMARY KEY (blocker_id, blocked_id)
);

-- 9. REPORTS TABLE
CREATE TABLE IF NOT EXISTS reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reporter_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reason_category TEXT NOT NULL,
    details TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW() NOT NULL
);

-- ROW LEVEL SECURITY (RLS)
-- Locking down direct unauthenticated/authenticated PostgREST access by default.
-- Server-side access uses Supabase service_role key which bypasses RLS.
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE photos ENABLE ROW LEVEL SECURITY;
ALTER TABLE invite_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE swipes ENABLE ROW LEVEL SECURITY;
ALTER TABLE matches ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE blocks ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports ENABLE ROW LEVEL SECURITY;

-- PERFORMANCE INDEXES
CREATE INDEX IF NOT EXISTS idx_users_is_panic_mode ON users(is_panic_mode);
CREATE INDEX IF NOT EXISTS idx_swipes_actor_created ON swipes(actor_id, created_at);
CREATE INDEX IF NOT EXISTS idx_matches_user_a ON matches(user_a);
CREATE INDEX IF NOT EXISTS idx_matches_user_b ON matches(user_b);
CREATE INDEX IF NOT EXISTS idx_messages_match_created ON messages(match_id, created_at);

-- Realtime chat: run once in the Supabase SQL Editor for an existing project.
-- Clients must subscribe with a `match_id=eq.<uuid>` filter. The app currently
-- uses its own JWTs, so anon Realtime cannot verify match membership in RLS.
ALTER PUBLICATION supabase_realtime ADD TABLE messages;
GRANT SELECT ON TABLE messages TO anon;
REVOKE INSERT, UPDATE, DELETE ON TABLE messages FROM anon, authenticated;
DROP POLICY IF EXISTS "anon_realtime_match_messages" ON messages;
CREATE POLICY "anon_realtime_match_messages" ON messages
    FOR SELECT TO anon
    USING (match_id IS NOT NULL);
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


