# Iterative Development & Git Workflow Plan

## Git Branching & Merge Protocol
Every iteration follows a strict branch-and-verify cycle:
1. Create a feature branch from `main`: `git checkout -b iter-X-<short-name>`
2. Implement the iteration's backend endpoints, database migrations, and minimal UI views.
3. Run the **Functional Verification Checklist** for that iteration locally (`npx wrangler dev`).
4. Commit clean changes to the branch (`git commit -m "iter-X: <summary>"`).
5. Once verified and tweaked, merge into `main`:
   ```bash
   git checkout main
   git merge --no-ff iter-X-<short-name>
   git branch -d iter-X-<short-name>
   ```

## Iteration Roadmap

- **Iteration 0 (`iter-0-core-health`)**: Cloudflare Worker setup, Supabase database connection, and basic health checks.
- **Iteration 1 (`iter-1-profile-alias`)**: Anonymous authentication, profiles, and smart alias generator.
- **Iteration 2 (`iter-2-two-tier-photos`)**: Two-tier photo engine, EXIF stripping, and viewer dynamic watermarking.
- **Iteration 3 (`iter-3-discovery-engine`)**: Discovery feed, swipe logic, and daily swipe limits.
- **Iteration 4 (`iter-4-high-stakes-safety`)**: High-stakes safety controls (Panic Mode & One-Tap Nuke Block).
- **Iteration 5 (`iter-5-unified-profile-nav`)**: UI & Profile consolidation sprint. Unified full-profile endpoint (`GET /api/users/{target_user_id}/profile`), fixed non-moving bottom nav bar (`Discover`, `Matches`, `Me`), non-scrollable Discover viewport, clean Matches list, and unified Profile Detail Sheet with photo consent & Nuke & Block actions.
- **Iteration 6 (`iter-6-chat-pwa-deploy`)**: Realtime Chat & PWA Deploy.
- **Iteration 7 (`iter-7-photo-visibility-multi-upload`)**: Multi-file photo selection (`multiple` input), 3-mode personal photo visibility (`public`, `matches_only`, `blurred`) with `ⓘ` popover info modal, server-side photo resolution and carousel ordering, and frontend carousel rendering.
