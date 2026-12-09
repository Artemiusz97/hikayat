# Hikayat (v4.3.0) — Living AI Tabletop RPG & Web Application

[![Version](https://img.shields.io/badge/version-4.3.0-blue.svg)](releases/CHANGELOG-v4.3.0.md)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![React 18](https://img.shields.io/badge/react-18.2-61dafb.svg)](web/)

Hikayat is a text-based role-playing game (RPG) where an AI language model generates the story and dialogue, while a deterministic Python game engine calculates the actual rules, rolls, and state changes. It runs as an installable, self-hosted Progressive Web Application (PWA) in your browser—supporting both solo campaigns and one-click co-op multiplayer.

---

## 🛠️ What Makes Hikayat Different

### 1. Deterministic Simulation Before AI Narration
* **The problem with typical AI RPGs**: Language models fudge dice rolls, arbitrarily invent HP or inventory changes, and let persuasive prompts break game rules.
* **How Hikayat solves it**: Every turn runs through a 5-phase deterministic Python engine first—resolving intent, SPECIAL skill checks, Fallout-style Armor DT/DR, cooldowns, stamina, item charges, and quest progression. Only after locking the exact outcome into an immutable turn snapshot does Hikayat ask the LLM to narrate what happened, scrubbing raw numbers and internal tags so stats never leak into prose.

### 2. Closed-World Persistent NPC Roster & 6-Tier Presence Resolution
* **The problem with typical AI RPGs**: "Phantom NPCs" speak when they are not in the room, disappear mid-conversation, or turn into throwaway characters regenerated on every visit.
* **How Hikayat solves it**: Every character belongs to a persistent closed-world SQLite roster (seeded lazily on demand). Before each turn, a 6-tier presence resolver checks party companions, circadian work/sleep schedules, active commitments, quest pins, and private-residence access rules so the AI can only write dialogue for characters physically present in the scene.

### 3. Structured 4-Tier World Graph, Floorplans & Dijkstra Pathfinding
* **The problem with typical AI RPGs**: Geography exists only as loose prose, allowing impossible teleportation or contradicting room layouts two turns later.
* **How Hikayat solves it**: World topology is modeled in SQLite across a 4-tier relational graph (*Realm ➔ Zone ➔ Facility ➔ Room*) with explicit connections, structured floorplans, room anchors/prop cover, 1-hop acoustic/sightline propagation, access tiers, curfews, temporal scaling, and dimensional communication boundaries. Travel executes Dijkstra’s shortest-path algorithm to enforce transit time, stamina, fares, and locked barriers deterministically.

### 4. Epistemic Asymmetry & Server-Side Fog-of-War
* **The problem with typical AI RPGs**: Either every NPC telepathically knows everything the player has done, or characters never hear rumors or react to past actions.
* **How Hikayat solves it**: Hikayat explicitly tracks *who knows what* in normalized tables. Witnesses log observed events, rumors decay or spread one hop across social ties over time, NPC alibis are checked for contradictions, and server-side Fog-of-War withholds undiscovered schedules, secrets, and locations from both the UI and the narrator until genuinely learned.

### 5. Physical Continuity, Garment Layering & Posture State Machine
* **The problem with typical AI RPGs**: Characters juggle impossible combinations of gear, change outfits randomly between paragraphs, or ignore physical constraints like restraints.
* **How Hikayat solves it**: A dedicated physical-state engine tracks posture, held items, restraints/tethers, 12 equipment slots, layered garments, and contextual NPC wardrobes (*Duty, Casual, Sleepwear*, and activity presets)—enforcing physical constraints mechanically and grounding both prose and optional scene artwork.

### 6. Mathematical Stealth & Per-NPC Alert State Machine
* **The problem with typical AI RPGs**: Sneaking depends entirely on prompt luck rather than consistent rules for sound, visibility, or escalation.
* **How Hikayat solves it**: Each NPC runs an explicit alert state machine (`UNAWARE` ➔ `SUSPICIOUS` ➔ `SEARCHING` ➔ `DETECTED`). Noise and detection math factor in armor weight, companion footsteps, lighting, room cover, and action loudness, automatically syncing stealth and distraction choices whenever stealth posture is toggled.

### 7. Hybrid Long-Term Memory (Normalized SQLite + Full-Session FTS5 + Vector Compaction)
* **The problem with typical AI RPGs**: Long campaigns collapse once chat transcripts overflow the model's context window—forgetting quests, inventory, or relationships while burning tokens on raw history.
* **How Hikayat solves it**: Authoritative world state lives in normalized SQLite tables rather than chat logs alone. Older turns are deterministically compacted into chapter digests indexed with multilingual FTS5 and semantic embeddings, keeping prompt budgets tight while enabling instant fog-of-war-gated full-session archive search (`GET /api/search/{session_id}`) across digests, history, clues, lorebook entries, contacts, quests, and phone messages.

### 8. Atomic Turn Transactions, Idempotency & Validated Portable Saves
* **The problem with typical AI RPGs**: A stalled generation, double-click, or bad turn leaves story state half-mutated, and rewinding or exporting campaigns risks corrupted data.
* **How Hikayat solves it**: Multi-step turn mutations execute inside atomic SQLite Units of Work backed by a write-invalidated transaction read cache, column-pruned metadata reads, and a declarative 44-table session lifecycle registry (`53` schema tables, `11` global tables). Bounded LRU+TTL HTTP `Idempotency-Key` deduplication protects turn, commerce, contract, realty, and save endpoints against retries; canonical length/slot validators (`mechanics/system/text_bounds.py`) enforce bounds consistently across REST, WebSocket, and React forms; failed turns roll back cleanly; and `50` manual slots, `10` rolling auto-checkpoints, and validated `.hikayat.json` bundles remap child records safely across branches.

### 9. Dual-Mode Streaming, Isolated React Rendering & Concurrency Supervision
* **The problem with typical AI RPGs**: Local or reasoning models stall on structured JSON streaming, leak `<think>` blocks into prose, waste expensive tokens on utility tasks, or stutter the entire UI on every streamed token.
* **How Hikayat solves it**: Live narration streams through a dual-mode sentinel/JSON extractor with split Time-To-First-Token and idle stall timers, Chain-of-Thought suppression, fallback cascades, lightweight utility-model offloading, optional isolated mature-model routing, and 5-language database-backed pronoun grounding. On the runtime side, `TaskSupervisor` tracks background tasks, bounded outbound WebSocket queues enforce backpressure, `StreamingContext` isolates live token updates from the main React session tree, and `/api/telemetry` surfaces per-turn timing waterfalls.

### 10. Headless Single-Engine Web Architecture, Local Accounts & Offline PWA
* **The problem with typical AI RPGs**: Games trap state in UI glue, rely on third-party chat bots, or expose local tools unsafely when shared over a tunnel.
* **How Hikayat solves it**: Turn execution, state reducers, and zero-turn inspection run headlessly behind one FastAPI service layer with fast in-process lock coordination (`db/core/locks.py`)—powering the React 18 SPA over REST and WebSockets. Built-in `scrypt` local accounts (plus instant guest play with upgrade support), `token_version` HMAC revocation, Invite-Only or Public co-op lobbies (`?join=<code>`), Share-Mode rate limits and security gates, a network-first PWA Service Worker (`/sw.js`) with IndexedDB Offline Chronicle Reader, and Cloudflare Tunnel / private Tailscale support make solo or remote co-op play self-contained.

---

## 🎮 Gameplay Features

### 1. Hybrid Action Loop, Hotkeys, `Ctrl+K` Omnibar & Living Hypertext Prose
* **What it looks like**: Pick up to `40` context-aware choices with optional `Action Lenses` (*All, Quest, Social, Room & Props, Travel*), type custom actions with session-persisted drafts & 15-entry recall, press `1–9` / `/` / `Shift+R` / `M` / `E` / `P` / `I` / `C` / `H` / `K` / `W` / `F` / `?` (toggleable in Settings), launch the **Command Palette (`Ctrl+K`)** to jump anywhere or search your campaign archive, or open **Examine (`0 Turns`)** from the persistent dock.
* **How it plays**: Free-text inputs resolve into deterministic mechanics and dice rolls. Clicking any skill-check outcome opens an interactive **Check Breakdown Popover** showing `base_stat + bonuses vs DC` along a segmented fail/crit strip, while CJK-safe discovery-gated `<ref>` hypertext prose links open read-only Entity Quick-Peek cards. Out of combat, **Zen Focus (`F`)** hides desktop side rails for distraction-free reading, and **Turn History (`H`)** filters by *All*, *Skill Checks*, *Crits*, or *Failures*.

### 2. Turn-Based Tactical Combat with Telegraphed Moves, Armor DT/DR & Auto-Loot
* **What it looks like**: A structured 7-slot battle menu (*Attack, Defend, Magic/Skills, Item, Flee, Tactician, Switch Target*) with toggleable enemy HP bars and intent badges.
* **How it plays**: Enemies telegraph upcoming attacks so you can time blocks, dodges, counters, or interrupts against Fallout-style flat Damage Threshold (DT) and percentage Damage Resistance (DR). Defeating foes deterministically deposits auto-loot directly into your inventory so rewards are never lost to narration gaps.

### 3. Deep Character Creation, SPECIAL Progression & 12-Slot Loadouts
* **What it looks like**: Full character sheets with 7 **SPECIAL** attributes, customizable age groups (including `teen`), demographics, stature, physique traits, 12 dedicated equipment slots (*Head, Armor, Top, Bottom, Weapon, Shield, Gloves, Shoes, 4 Accessories*), and a **Quick Belt**.
* **How it plays**: Attributes mechanically shape carry weight, examine insight detail, XP scaling, evasion, crits, and haggling discounts. A 5-mode consumable classifier automatically separates instant out-of-combat quick-use healing/buffs from turn-consuming meals, drinks, gifts, and covert items.

### 4. Living World Clock, 4-Season Calendar, Festivals, Dynamic Weather & Circadian NPC Routines
* **What it looks like**: Split top-left HUD pills displaying the season/date badge, `12h`/`24h` daylight clock, active weather, and thermal comfort condition chips, paired with an interactive **Calendar Modal (`K`)** (with expandable Day Detail inspection for festivals, occult omens, and NPC birthdays), **Weather & 7-Day Forecast Modal (`W`)**, draggable **24-Hour Analog Clock Dial** for skipping time, seasonal Settings controls (`Cozy` / `Balanced` / `Harsh` intensity + `14`/`21`/`28`-day cycle), ambient backdrop weather particles, and progressive Contacts & Acquaintances cards.
* **How it plays**: Time advances realistically across a configurable `14`/`21`/`28`-day **4-Season Calendar** with seasonal sunrise/sunset daylight curves and 4-period daily weather forecasts (respecting indoor shelter and temporal-stasis/Spirit Realm bounds). Multi-layer **Seasonal Festivals**, veiled **Occult Omens**, and deterministic **NPC Birthdays** reshape town life with seasonal merchant/SchoolMart stalls, Omikuji fortune draws, festive gift bonuses, festival bounties, **Seasonal Apex Contracts**, thermal comfort & duo umbrella sharing, weather-scaled combat/stealth stakes, and smartphone birthday/festival reactivity. Persistent NPCs follow weekly work shifts, hangout habits, and sleep schedules—shops close when staff are off duty, private homes stay gated until you are invited, and NPCs swap outfits naturally across seasons and contexts (including wearable gifts you give them).

### 5. Multi-Track Relationships, Social Hierarchy, Households & Docked Smartphone
* **What it looks like**: Rich NPC dossiers tracking relationship tracks, family trees, discovered preferences, shared memories, cultural deference standing, and an **8-app In-Game Smartphone** (*Home, DMs, Feed, Photos, Planner, Shop, Bounties, Realty*) with cursor-paginated DM/gossip timelines that docks split-screen on desktop/ultrawide alongside live DM/gossip toasts.
* **How it plays**: Bonds evolve independently across platonic, professional, rivalry, and romantic tracks with persistent gift ownership and milestone unlocks. Witnesses remember what they saw—rumors spread across local social circles, NPCs can be caught in lies, honorifics and formal dialogue decks react to social hierarchy, and you can confront, persuade, or hush witnesses instead of playing in a memoryless sandbox.

### 6. Interactive World Map, Real Travel & Multi-Realm Exploration
* **What it looks like**: A native `<dialog>` **World Map** displaying connected regions, facilities, sub-rooms with expandable known-NPC presence badges, access badges, active quest markers, and realm gateways.
* **How it plays**: Moving between places calculates real transit time, stamina, and travel fares while enforcing locked doors, curfews, and Fog-of-War discovery—extending seamlessly from neighborhood rooms up to alternate planes, starships, and distant worlds depending on your campaign.

### 7. True Stealth & Infiltration Mechanics
* **What it looks like**: A one-click Stealth toggle with live per-NPC alert status and stealth-adapted action choices.
* **How it plays**: Toggling stealth dynamically swaps scene options toward sneaking, distractions, pickpocketing, or ambushes. Armor noise, lighting, cover anchors, companions, and risky actions shift individual guard alert levels from *Unaware* to *Detected*, rewarding careful positioning and timing.

### 8. Structured Quests, Forensic Caseboards & Ticking Threat Clocks
* **What it looks like**: Dedicated Quest Log (with validated optional objectives and localized effect badges), Bounty Board, and Forensic Dossier views tracking active objectives, clues, suspects, and regional crises.
* **How it plays**: Investigations, bounties, infiltration jobs, and survival arcs run on structured quest engines backed by 6-segment **Threat Clocks** and Chapter Plans—preventing quests from stalling out, advancing world consequences if threats go unchecked, and tying witnesses and clues together cleanly.

### 9. 15 OKLCH Themes, Web Audio/TTS, Storybooks, Co-Op Invites & Offline PWA
* **What it looks like**: A React 18 Web SPA featuring **15 grouped OKLCH themes** across *Scenarios* (8), *Signature* (3: *Liquid Crystal, Obsidian Fluid, Pimped Out*), and *Seasonal* (4: *Sakura, Halloween, Christmas, Chinese New Year*) with viewport-locked SVG surface patterns, ambient/pointer-interactive canvas particles across seasonal themes (sakura blossom trails & pollen, cozy Christmas sparkles, spectral Halloween bats/wisps, Chinese New Year sky lanterns & firework sparks) plus Midas perimeter glints and an ambient weather particle overlay toggle, frosted Acrylic blur modes (*Full, Translucent, Solid*), opacity & `70%–130%` text scaling, drop-in custom fonts, 12 time-of-day backdrops, 11 phone wallpapers, and dedicated Settings tabs (*Preferences, Interface, Audio, Narration, Shortcuts, Language, Account, Others, Telemetry*).
* **How it plays**: Hear tactile Web Audio UI & check SFX or listen hands-free with sentence-chunked Web Speech narration (*"Play All from Here"*). Play solo or co-op via one-click `?join=<code>` invite links or Public Lobbies (including remote play via Cloudflare Tunnel or Tailscale), save across `50` manual slots + `10` rolling auto-checkpoints, export portable `.hikayat.json` campaigns or **Markdown / print-ready Illustrated HTML / EPUB3 storybooks**, browse saved chronicles offline in the installable **PWA**, rewind turns cleanly, and optionally generate SDXL scene illustrations grounded in present characters, attire, seasonal climate, and lighting.

### 10. Genre-Adaptive Worlds, Narrative Pacing & 5-Language Play
* **What it looks like**: **21 playable scenario presets** paired with dedicated **Narrative Pacing** (*Concise, Balanced, Novelistic*), **Prose Style** (*Standard, Vivid, Noir, Witty, Shakespearean, Brainrot*), and instant language switching across all `2,645` synchronized UI keys.
* **How it plays**: Play across Fantasy, Dark Fantasy, Isekai, Sci-Fi, Cyberpunk, Steampunk, High School Drama, Slice of Life, Post-Apocalypse, and Urban Supernatural worlds—with native currencies, classes, and setting-appropriate systems adapting automatically—in **English, Polish, Malay, German, or Simplified Chinese**.

---

## 🕹️ How to Play

### Accounts, Co-Op & Character Creation
1. Sign in, register a local **Account** (or jump straight in as a **Guest** and upgrade to a full account anytime in Settings), or open a shared `?join=<code>` link / browse **Public Lobbies** for synchronized co-op.
2. Open the **Character Creator** modal in the Web UI (customizing age group, demographics, stature, physique, and starting appearance).
3. Distribute points across the 7 core **SPECIAL** attributes:
   * **Strength (STR)**: Melee damage and inventory weight limit (+3 slots per point).
   * **Perception (PER)**: Ranged accuracy, environmental awareness, examine insight detail, and spotting clues.
   * **Endurance (END)**: Maximum Health (HP), Mana (MP), and innate damage threshold.
   * **Charisma (CHA)**: Social skill checks, NPC disposition, and merchant/SchoolMart discounts.
   * **Intelligence (INT)**: Magic strength, tactical options, and XP gain multiplier (+6% XP per point).
   * **Agility (AGI)**: Evasion, turn initiative, and stealth movement.
   * **Luck (LUK)**: Critical hit chances, finding rare loot, and avoiding hazards.
4. Start the adventure across **21 scenario presets** (*Fantasy, Dark Fantasy, Isekai, Sci-Fi, Cyberpunk, Steampunk, High School Drama, Slice of Life, Nuclear Post-Apocalypse, Anomalous Incursions*, and *Anomalous High School* variants).

---

## 📂 Project Architecture

Hikayat follows a strict 4-layer architecture (Static Data & Catalogs ➔ Deterministic Mechanics ➔ Persistence & Turn Orchestration ➔ Delivery Adapters). See [`DIRECTORY_MAP.md`](DIRECTORY_MAP.md) for the full domain-to-module index.

```text
hikayat/
├── api/                        # Modular FastAPI delivery layer (deps.py, security.py, routes/ with adventure/, codex_phone/, auth_characters, contracts, encyclopedia, fonts, inventory_merchant, realty, settings_ws, world_events)
├── bin/                        # Auxiliary network & tunnel utilities (tunnel.py for Cloudflare, Tailscale, etc.)
├── content/                    # Static JSON catalogs (json/{campaigns,characters,locations,lore,narrative,world}/), typed Python loaders (data_paths.py, scenario_data.py, scenario_variants.py, character_data.py), and namegen/
├── data/                       # Runtime SQLite DB (data/hikayat.db), backups (data/backups/), and generated artwork (data/generated_images/)
├── db/                         # Domain-organized SQLite persistence packages (core/ with registry.py & locks.py, sessions/ with archive_search.py & saves.py, characters/, world/, social/, quests/, dossiers/)
├── game_engine/                # Core turn orchestration (turn/, npcs/ with stage_manager/, state/ with reducers/ & social/, quests/ with quest_engine/, prompts/, text/, choices_cleaner/)
├── launchers/                  # Secondary Windows launchers (run_web_share.bat, run_web_tailscale.bat)
├── llm_client/                 # Modular LLM streaming/batch transport, capability detection, response parsing & cascade state
├── localization/               # 5-language Python localization dictionaries (en, pl, ms, de, zh)
├── mechanics/                  # Domain-specific deterministic simulation packages
│   ├── characters/             # Genealogy, persona, physical state (physical_state/), dynamic NPC wardrobes (wardrobe/), personality traits (traits/), and rosters/
│   ├── combat/                 # Combat formulas, telegraphs, enemy blueprints, encounter lifecycle & post-combat reconciliation
│   ├── economy/                # Unified merchant package (merchant/), Online Store & SchoolMart
│   ├── intimacy/               # Appearance/anatomy reaction engine & modular excitement package (intimate_excitement/)
│   ├── items/                  # Weapons, Fallout-style Armor DT/DR, 5-mode consumables & gear generation
│   ├── magic/                  # Spells (spells/, incl. Spirit Court perks & summons) and entity pacts (pacts/)
│   ├── narrative/              # Quest engines, bounty & dossier engines (incl. festival bounties & Seasonal Apex Contracts), chapter plans, zero-turn examine snapshots & intent parser
│   ├── phone/                  # In-game smartphone, PeerPulse gossip feed, DMs, grounding, festival/birthday reactivity & media captions
│   ├── social/                 # Relationships & affinity (relationships/), factions & cultural deference hierarchy (factions/ & factions/hierarchy/), epistemic witnesses/rumors (epistemic/), and conversation pacing (conversation/)
│   ├── stealth/                # Mathematical alert state machine, noise formulas & toggle sync
│   ├── system/                 # Skill checks, time engine, commitments, calendar & seasonal context bridges, concurrency locks, input sanitizer, canonical text/slot bounds (text_bounds.py) & memory compaction (memory/)
│   └── world/                  # 4-tier multi-realm graph (locations/realms/), custom 4-season calendar, festivals, birthdays, thermal comfort, seasonal modifiers & multi-period weather (calendar/), Dijkstra pathfinding, 1-hop propagation, anomalous sites, waypoints, schedules, presence & realty
├── media/                      # SDXL/Illustrious scene image client (image_client.py) & prompt composer (image_prompt_composer.py)
├── models/                     # Centralized Pydantic schemas & state models (llm_schemas.py, trackers.py, world_events.py)
├── releases/                   # Version changelogs & clean portable release archives
├── scripts/                    # Session cleanup utilities (`cleanup_stale_sessions.py`) & development maintenance helpers
├── services/                   # Decoupled headless services (turn/ package, turn_service.py, examine_service.py, anomalous_containment_service.py, storybook_export.py, task_supervisor.py, idempotency.py, crash_capture.py)
├── web/                        # React 18 Progressive Web Application (Vite, Tailwind, ESLint 9, i18n, Motion)
│   ├── dist/                   # Pre-built JS/CSS/HTML production bundle (served directly by FastAPI)
│   ├── public/                 # Single-source-of-truth static media & PWA assets (12 .webp backdrops, 11 .webp phone wallpapers, manifest.webmanifest, sw.js, icons)
│   ├── eslint.config.js        # Flat ESLint 9 configuration (React, Hooks & UI layout hygiene rules)
│   ├── vite.config.js          # Vite build (copyPublicDir: false) & dev/preview proxy config
│   └── src/                    # Modular views/, constants/ (inputBounds.js), context/StreamingContext.jsx, hooks/, components/{ActionPanel,Common,Modals/{embarkation,settings,worldMap},Phone,Sidebar/{character,codex,contacts,outcome,quests},StoryFeed}/, theme/ (15 OKLCH themes & viewportPatternSync.js), utils/ & 5-language locales/ (2,645 keys)
├── DIRECTORY_MAP.md            # Domain-to-module architecture navigation index
├── config.py                   # Central configuration, deferred secret validation & test-mode isolation
├── server.py                   # FastAPI Web, WebSocket, PWA & Offline Admin CLI server entry point
├── run_web.bat                 # Windows one-click launcher
├── requirements.txt            # Python dependencies
└── .env.example                # Environment configuration template (DB_PATH=data/hikayat.db)
```

---

## 🚀 Setup & Installation

### 1. Prerequisites
* Python 3.11+
* Node.js 18+ *(only needed if rebuilding the React frontend from source)*
* An API key for any OpenAI-compatible LLM endpoint *(or a local OpenAI-compatible server)*

### 2. Backend Setup
```bash
# Clone the repository
git clone https://github.com/Artemiusz97/hikayat.git
cd hikayat

# Create and activate Python virtual environment
python -m venv venv
source venv/bin/activate       # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
# Edit .env with your LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, and optional HIKAYAT_AUTH_SECRET / HIKAYAT_INVITE_CODE
```

### 3. Frontend Setup (Pre-built in `web/dist/` + `web/public/`)
The web application's compiled JS/CSS/HTML bundle is already pre-built in `web/dist/`, and `server.py` serves static backdrops, wallpapers, `manifest.webmanifest`, `sw.js`, and favicons directly from `web/public/` (without duplicating them into `web/dist/`), so it runs out-of-the-box when you launch `server.py`. If you wish to rebuild or develop the frontend with hot reload (`npm run dev` proxying to `server.py`):
```bash
cd web
npm install
npm run lint
npm run build   # or: npm run dev
cd ..
```

### 4. Running Hikayat
* **Launch Web Server**:
  ```bash
  python server.py
  # Auto-opens your browser locally (pass --no-browser or set HIKAYAT_NO_BROWSER=1 to disable)
  # Public tunnel / Tailscale remote play: python server.py --share [--share-provider cloudflare|tailscale]
  # On Windows: run_web.bat (see launchers/ for public share or private Tailscale modes)
  ```
* **Offline Account Administration** *(run locally against `hikayat.db` while managing a self-hosted instance)*:
  ```bash
  python server.py --reset-password <username> --new-password <password>
  python server.py --set-admin <username>
  python server.py --revoke-admin <username>
  ```

---

## 📄 License & Versioning
Hikayat adheres to [Semantic Versioning (SemVer 2.0.0)](https://semver.org/spec/v2.0.0.html). For release notes and historical milestones, view [`releases/CHANGELOG.md`](releases/CHANGELOG.md).
