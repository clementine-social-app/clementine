# Project Vision & Architectural Blueprint: Clementine

## 1. Core Purpose & Target Demographic
Clementine is a privacy-first, mobile-friendly Progressive Web App (PWA) designed for the non-religious and atheist community in Jordan (`r/ExJordan` / `r/ExMarriageJo`).
- **Primary Problem:** Existing platforms and public subreddit threads carry high social risk, fear of outing, and the "empty room" hesitation where users avoid posting or interacting.
- **Core Value Proposition:** Psychological safety, granular identity control, consent-gated photo visibility, and community-vouched access—independent of subreddit moderators.

---

## 2. Locked-In Product Decisions
AI assistants and contributors MUST adhere to these domain rules when generating code:

1. **Zero-Leak Authentication:**
    - Standalone `username` + `password` authentication only. NO mandatory Google, Apple, Facebook, or phone-number OAuth links that tie accounts to real-world identities.
    - Passwords must be securely hashed (`argon2` or `bcrypt`). Sessions use HTTP-only cookies or short-lived JWTs.
2. **Explicit Identity Modes (`[Real Name]` vs. `[Alias]`):**
    - Everything on a profile is optional except basic account credentials and city/governorate.
    - If a user sets a name, they must explicitly declare whether it is their **Real Name** or an **Alias**.
    - Profiles render a clear badge (`[Alias]` vs. `[Real Name]`) so expectations are transparent.
    - **Smart Alias Generator:** A backend utility that takes a user's real name (e.g., *Raneem*) and suggests locally natural pseudonyms sharing phonetic patterns or initials without being directly traceable.
3. **Two-Tier Photo System ("The Match Wall"):**
    - **Public Photos:** Lifestyle, hobbies, aesthetics, pets—visible to everyone during discovery.
    - **Match-Wall Photos:** Personal/face photos—blurred by default during discovery. Unblurring requires **one-sided post-match consent** (a user grants access to their own Match-Wall photos independently per match).
    - Unblurred Match-Wall photos should render with a subtle dynamic watermark of the viewer's username to deter screenshots, and EXIF metadata must be stripped on upload.
4. **Community Vouching & Troll Defense (No Mod Dependency):**
    - Open registration for the initial seed wave (`< 50` users).
    - Automatically switches to **Invite-Only Mode** once the threshold is reached. Every verified user receives a limited pool of single-use invite codes (`inviter_id` tracked in DB for accountability).
5. **High-Stakes Safety Controls:**
    - **Ghost Mode:** A global one-tap toggle (`is_panic_mode = True` in DB) that immediately archives/hides the user from all discovery feeds, active match lists, and incoming messages until toggled off.
    - **One-Tap Nuke Block:** Permanently severs a match, revokes Match-Wall photo access, hides/deletes chat history visibility, and prevents both user IDs from ever seeing each other again.
6. **Discovery & Niche Profile Metadata:**
    - Mandatory **City/Governorate** badge (Amman, Irbid, Zarqa, Jerash, etc.) with **no hard geo-fencing** across Jordan.
    - Mandatory **Religious Background** (`'muslim'` | `'christian'`) with optional mutual background filter toggle ("Only match with people from my religious background?").
    - Niche tags: Relationship Intent (*Serious Relationship*, *Genuine Marriage*, *Lavender / Cover Marriage*, *Friends First*, *Casual / Hookup*), Family Status (*Out to family*, *Closeted / Double life*, *Living solo*, *Living with family*), and Lifestyle (*Smoker*, *Drinker*, *Kids preference*).
    - Unified single-card swipe/browse feed with a daily interaction cap to prevent doom-scrolling and maintain intentionality.

---

## 3. Tech Stack & Infrastructure ($0/Month Free Tier)
- **Backend Compute:** Python (FastAPI via `workers.asgi`) deployed on **Cloudflare Workers**.
- **Database, Storage & Realtime:** **Supabase** (External PostgreSQL via async `httpx` / PostgREST, Supabase Storage for Public/Private photo buckets, Supabase Realtime WebSockets for live chat).
- **Frontend Client:** Lightweight mobile-first PWA (HTML5 + Tailwind CSS + minimal vanilla JS / Alpine.js) hosted on **Cloudflare Pages** with a discreet PWA manifest.
- **Notifications (Post-MVP):** Discreet opt-in Telegram Bot API / burner email alerts (bypassing iOS Safari PWA home-screen push limitations).

---

## 4. Coding & Architecture Standards
- **Modular Separation:** Keep route handlers thin; isolate business logic into dedicated service modules (`auth_service.py`, `matching_service.py`, `safety_service.py`, `alias_service.py`).
- **Database First:** Never expose Supabase `service_role` keys to the frontend. All sensitive queries (especially Match-Wall signed URLs and Panic Mode filtering) must be enforced server-side in Python AND backed by Postgres Row-Level Security (RLS).
- **Testing:** Keep tests pragmatic and lightweight—focus on functional integration checks per iteration verifying auth, panic mode invisibility, mutual photo unlock rules, and block isolation.