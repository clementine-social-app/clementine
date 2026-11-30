-- Expand profiles for onboarding basics + about-you + interests.
-- Safe to re-run (IF NOT EXISTS).

ALTER TABLE profiles ADD COLUMN IF NOT EXISTS age INTEGER;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS gender TEXT;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS looking_for TEXT;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS intent_tags JSONB DEFAULT '[]'::jsonb;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS smoker TEXT;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS drinker TEXT;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS pets JSONB DEFAULT '[]'::jsonb;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS favorite_songs JSONB DEFAULT '[]'::jsonb;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS interests JSONB DEFAULT '[]'::jsonb;

UPDATE profiles SET intent_tags = '[]'::jsonb WHERE intent_tags IS NULL;
UPDATE profiles SET pets = '[]'::jsonb WHERE pets IS NULL;
UPDATE profiles SET favorite_songs = '[]'::jsonb WHERE favorite_songs IS NULL;
UPDATE profiles SET interests = '[]'::jsonb WHERE interests IS NULL;
