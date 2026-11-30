-- Preferred age range for discovery / looking-for (18–50).
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS looking_age_min INTEGER DEFAULT 18;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS looking_age_max INTEGER DEFAULT 50;

UPDATE profiles SET looking_age_min = 18 WHERE looking_age_min IS NULL;
UPDATE profiles SET looking_age_max = 50 WHERE looking_age_max IS NULL;
