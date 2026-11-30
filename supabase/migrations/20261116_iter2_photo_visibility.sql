-- Personal photo visibility: hidden (default) | blurred | public
ALTER TABLE photos ADD COLUMN IF NOT EXISTS visibility TEXT NOT NULL DEFAULT 'hidden';
ALTER TABLE photos DROP CONSTRAINT IF EXISTS photos_visibility_check;
ALTER TABLE photos ADD CONSTRAINT photos_visibility_check
  CHECK (visibility IN ('hidden', 'blurred', 'public'));

-- Personality/public photos should present as public by default.
UPDATE photos SET visibility = 'public' WHERE tier = 'public' AND visibility = 'hidden';
