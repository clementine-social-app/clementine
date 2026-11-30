-- Clementine Iteration 2 — Storage buckets + lockdown policies
-- Run in the Supabase SQL Editor AFTER the core schema exists.
--
-- Manual dashboard alternative:
--   1. Storage → New bucket → `public-photos` → Public bucket = ON
--   2. Storage → New bucket → `match-wall-photos` → Public bucket = OFF
--   3. Remove any broad anon/authenticated write policies on these buckets.
--      Uploads and Match-Wall reads go through the Cloudflare Worker (service_role).

-- 1) Buckets
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES
  (
    'public-photos',
    'public-photos',
    TRUE,
    2097152,
    ARRAY['image/jpeg', 'image/jpg', 'image/webp', 'image/png']
  ),
  (
    'match-wall-photos',
    'match-wall-photos',
    FALSE,
    2097152,
    ARRAY['image/jpeg', 'image/jpg', 'image/webp', 'image/png']
  )
ON CONFLICT (id) DO UPDATE
SET
  public = EXCLUDED.public,
  file_size_limit = EXCLUDED.file_size_limit,
  allowed_mime_types = EXCLUDED.allowed_mime_types;

-- 2) Clean prior experiment policies (ignore if missing)
DROP POLICY IF EXISTS "anon read public-photos" ON storage.objects;
DROP POLICY IF EXISTS "anon write public-photos" ON storage.objects;
DROP POLICY IF EXISTS "authenticated read public-photos" ON storage.objects;
DROP POLICY IF EXISTS "authenticated write public-photos" ON storage.objects;
DROP POLICY IF EXISTS "anon read match-wall-photos" ON storage.objects;
DROP POLICY IF EXISTS "anon write match-wall-photos" ON storage.objects;
DROP POLICY IF EXISTS "authenticated read match-wall-photos" ON storage.objects;
DROP POLICY IF EXISTS "authenticated write match-wall-photos" ON storage.objects;
DROP POLICY IF EXISTS "public read public-photos objects" ON storage.objects;
DROP POLICY IF EXISTS "public_photos_public_read" ON storage.objects;
DROP POLICY IF EXISTS "deny_client_all_match_wall" ON storage.objects;

-- 3) public-photos: public SELECT for discovery.
--    No INSERT/UPDATE/DELETE policies for anon/authenticated → default deny.
--    service_role (Worker) bypasses RLS for uploads/deletes.
CREATE POLICY "public_photos_public_read"
ON storage.objects
FOR SELECT
TO public
USING (bucket_id = 'public-photos');

-- 4) match-wall-photos: intentionally NO client policies.
--    Default-deny for anon/authenticated. Worker mints short-lived signed URLs
--    only after mutual match consent (and panic/block checks).
