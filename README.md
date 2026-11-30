<div align="center">

# 🍊 Clementine

### *Private Space. Your Name, Your Terms.*

---

### 🚀 **[LIVE APP DEMO](https://clementine.clementine-app.workers.dev/)** 🚀
#### 🔗 `https://clementine.clementine-app.workers.dev/`

[![Live App](https://img.shields.io/badge/Live%20Demo-https%3A%2F%2Fclementine.clementine--app.workers.dev%2F-ff9900?style=for-the-badge&logo=cloudflare&logoColor=white)](https://clementine.clementine-app.workers.dev/)
[![Cloudflare Workers](https://img.shields.io/badge/Cloudflare_Workers-Python-F38020?style=for-the-badge&logo=cloudflare&logoColor=white)](https://workers.cloudflare.com/)
[![Supabase](https://img.shields.io/badge/Database-Supabase_PostgreSQL-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)](https://supabase.com/)
[![Tailwind CSS](https://img.shields.io/badge/Styling-Tailwind_CSS-38BDF8?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)

---

</div>

<br />

## ✨ About Clementine

**Clementine** is an ultra-private, next-generation social discovery and connection platform. Designed from the ground up for safety, anonymity, and control, Clementine lets users explore matches, exchange media, and chat without compromising personal identity.

### 🌟 Key Features

- 🕶️ **Ghost Mode (Panic Toggle):** Instantly switch to a stealth state or hide sensitive data with one click.
- 🎭 **Dynamic Alias Management:** Create custom handles and aliases to maintain full control over your digital footprint.
- 🔥 **Discover Matches:** Advanced match recommendation system powered by intelligent discovery filters.
- 📸 **Private Photo Vault:** Secure media sharing with granular access controls and safety scanning.
- 💬 **Real-time Messaging:** Fast, reliable chat built on RPC database functions and lightweight real-time protocols.
- 🛡️ **Safety & Moderation:** Built-in reporting system, block lists, and automated content validation.
- ⚡ **Edge-Powered Performance:** Deployed globally on Cloudflare Workers with Python runtime for ultra-low latency.

---

## 🛠️ Tech Stack

| Tier | Technologies |
| :--- | :--- |
| **Backend Runtime** | Cloudflare Workers (Python Runtime / `wrangler`) |
| **Database & Auth** | Supabase PostgreSQL, Row-Level Security (RLS), Supabase Auth |
| **Frontend** | Vanilla JS (ES Modules), Tailwind CSS, Modern Responsive UI |
| **Storage & Edge** | Cloudflare KV / D1 / R2 Bindings |

---

## 📂 Project Architecture

```
clementine/
├── public/                # Static frontend assets & client scripts
│   ├── index.html         # Single Page Application root
│   ├── chat.js            # Real-time chat & UI handlers
│   ├── js/                # Modular client modules
│   │   ├── constants.js   # Global configuration & state
│   │   ├── discover-matches.js # Matching & discovery algorithms
│   │   └── photos.js      # Photo upload & privacy management
│   └── styles.css         # Theme styles (Ink & Peel colors)
├── src/                   # Python Backend (Cloudflare Worker)
│   ├── models/            # Data models & schemas
│   ├── routes/            # HTTP Endpoint Handlers
│   └── services/          # Business logic (Auth, Chat, Discovery, Safety)
├── supabase/              # Database Schemas & Migrations
│   ├── schema.sql         # Core database schema
│   └── migrations/        # SQL RPC functions & migration history
├── config/                # App properties & global constants
└── wrangler.jsonc         # Cloudflare Worker configuration & bindings
```

---

## 🚀 Local Development Setup

### Prerequisites

- **Node.js** v18+ and `npm`
- **Cloudflare Wrangler CLI** (`npm install -g wrangler`)
- **Python 3.10+** & **uv** package manager

### 1. Clone the repository

```bash
git clone https://github.com/clementine-social-app/clementine.git
cd clementine
```

### 2. Install dependencies

```bash
npm install
uv venv
uv sync
```

### 3. Configure Environment Variables

Copy `.dev.vars.example` to `.dev.vars` and add your Supabase credentials:

```bash
cp .dev.vars.example .dev.vars
```

### 4. Start Local Dev Server

```bash
npx wrangler dev
```

Visit `http://localhost:8787` (or the local URL printed in your terminal) to view the application locally.

---

## 🌐 Live Application Link

Embed or share the live application link anywhere:

👉 **[https://clementine.clementine-app.workers.dev/](https://clementine.clementine-app.workers.dev/)** 👈

---

## 📜 License

Distributed under the MIT License. See `LICENSE` for more information.

---

<div align="center">
  <sub>Built with ❤️ by the Clementine Team. Powered by Cloudflare Workers & Supabase.</sub>
</div>
