-- Migration: Iteration 7 - Add 3-mode personal_photo_visibility to profiles table
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS personal_photo_visibility TEXT DEFAULT 'blurred' CHECK (personal_photo_visibility IN ('public', 'matches_only', 'blurred'));
