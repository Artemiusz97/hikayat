# Hikayat (v4.8.2) — Self-Hosted AI Tabletop RPG

[![Version](https://img.shields.io/badge/version-4.8.2-blue.svg)](releases/CHANGELOG-v4.8.2.md)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![React 18](https://img.shields.io/badge/react-18.2-61dafb.svg)](web/)

**Hikayat** is a self-hosted, browser-based tabletop RPG that pairs a deterministic Python simulation engine with any OpenAI-compatible language model (cloud APIs such as OpenAI, OpenRouter, or Groq, or local servers such as Ollama and llama.cpp).

Instead of running an RPG entirely inside a chat prompt, Hikayat separates simulation from storytelling. A relational SQLite database and Python rules engine own your character sheet, inventory, world map, NPC schedules, combat math, stealth detection, relationships, and quests. On each turn, you either choose from dynamically generated actions or type whatever you want to attempt; the engine resolves the rules, dice checks, and state changes first, then hands the verified outcome to the language model to write the scene and character dialogue.

It runs locally in your browser as an installable Progressive Web App (PWA) for solo campaigns or synchronized co-op multiplayer, with optional scene illustration generation via local Stable Diffusion / Forge or cloud image APIs.

---

## How Hikayat Compares to Typical AI RPGs

Most AI RPGs and roleplay frontends treat the language model's context window as both narrator and game master—relying on prompt instructions, lorebooks, or free-form stat blocks to keep the story coherent. Hikayat instead constrains the language model to prose and dialogue on top of a deterministic game engine:

| Aspect | Typical Prompt-Driven AI RPGs | Hikayat |
| :--- | :--- | :--- |
| **Rules & Dice Checks** | The LLM improvises outcomes, fudges rolls, or forgets HP, stamina, and item limits. | A deterministic Python engine resolves intent, SPECIAL skill checks, combat math, cooldowns, and inventory mutations before narration begins. |
| **Geography & Travel** | Locations exist only as prose; room layouts contradict earlier turns and travel distance is hand-waved. | World topology is stored in a structured relational map; travel runs shortest-path routing to enforce transit time, stamina, fares, curfews, and locked doors. |
| **NPC Continuity** | Characters speak when they are not in the room, vanish mid-scene, or get reinvented on every visit. | Persistent NPCs follow daily work, hangout, and sleep routines; a presence check restricts dialogue strictly to characters physically in the scene. |
| **Information & Secrecy** | Either every NPC telepathically knows everything you did, or past actions leave no lasting trace. | Witnesses log observed events, rumors propagate across social ties, and server-side fog of war hides undiscovered secrets and schedules from both the UI and the narrator. |
| **Long-Term Memory** | Campaigns degrade once conversation history overflows the model's context window. | Authoritative state lives in SQLite rather than raw chat transcripts, backed by compacted chapter digests, full-text search, and semantic retrieval. |
| **Combat & Stealth** | Fights and sneaking depend on persuasive prompting rather than consistent mechanics. | Dedicated turn-based combat (telegraphed moves, armor thresholds) and per-NPC stealth alertness state machines govern encounters. |
| **Turn Safety & Saves** | A stalled generation or duplicate submit can corrupt story state and break branching saves. | Multi-step turn updates execute inside atomic SQLite transactions with rollback on failure, idempotent retries, checkpoints, and portable save exports. |

---

## Unique System & Backend Implementations

### 1. Multi-Phase Simulation-Before-Narration Pipeline
Every turn runs through a deterministic server-side pipeline before the narrator LLM is called: free-text player intent is classified, SPECIAL skill checks and combat/stealth/economy/quest rules are resolved, and the verified outcome is locked into an immutable turn record. Only then does the language model narrate what happened, followed by a sanitizer that strips raw stats, dice thresholds, and internal markup so game math never leaks into prose.

### 2. Closed-World NPC Roster & Deterministic Presence Resolution
Characters belong to a persistent SQLite roster seeded lazily on demand rather than hallucinated on the fly. Before each turn, a deterministic presence resolver evaluates party companions, circadian work and sleep routines, scheduled commitments, quest pins, and private-residence access rules—passing the narrator the exact cast physically in the room so off-screen characters cannot chime in.

### 3. Recursive Spatial Graph, Discreet Alcoves & Breadcrumb World Atlas
Geography is modeled across four macro tiers (*Realm → Zone → Facility → Room*) with true recursive `ROOM` containment trees up to depth 3 (*Unit/Wing → Room → Alcove*), multi-room residential unit templates, unenclosed discreet alcoves with isolated scene casts and 1-hop threshold acoustics/sightlines, unit-gated fog of war, downward-only access inheritance, and persistent per-campaign `world_seed` stability. Traveling across the map runs Dijkstra's shortest-path algorithm with entrance auto-landing, companion living-room parking, bedroom sleep auto-walk, and role-aware eviction—surfaced in a streamlined **breadcrumb drill-down World Atlas** with icon-only tooltipped badges, quick filters, room-grouped NPC presence popovers, collapsible quest drawers, and dashed alcove outline trees across all 5 languages.

### 4. Epistemic State Tracking & Server-Side Fog of War
Hikayat explicitly tracks *who knows what* in normalized tables. Characters who witness an action record it, rumors spread across social connections and decay over time, and NPC statements can be checked for contradictions against what they could actually know. Undiscovered schedules, secrets, occult omens, and unvisited locations are filtered out server-side before reaching either the browser UI or the narrator prompt.

### 5. Hybrid Long-Term Memory (Relational State + FTS5 + Vector Compaction)
Because authoritative world state—inventory, quests, relationships, clues, and events—lives in normalized SQLite tables instead of chat logs alone, long campaigns stay consistent even far past a model's context window. Older turns are deterministically compacted into chapter digests indexed with multilingual full-text search (FTS5) and semantic embeddings, keeping prompt sizes tight while supporting fog-of-war-gated search across past turns, clues, lore, contacts, quests, and messages.

### 6. Transactional Persistence, Idempotency & Resilient Multi-Model LLM Transport
Multi-step turn mutations execute inside atomic SQLite transactions with clean rollback on failure, rolling checkpoints, manual save slots, and validated `.hikayat.json` campaign exports that safely remap relational child records across branches. Mutating requests use HTTP idempotency keys to guard against duplicate submissions. On the model side, the LLM transport layer handles dual-mode streaming with split time-to-first-token and idle-stall timeouts, reasoning-token (`<think>`) suppression, automatic fallback model cascades, lightweight utility-model offloading for background generation, and optional separate endpoint routing for mature scenarios.

---

## Unique Gameplay Features

### 1. Free-Form Actions Backed by SPECIAL RPG Mechanics
Combine natural free-text actions or context-aware scene choices with a 7-attribute **SPECIAL** character system (*Strength, Perception, Endurance, Charisma, Intelligence, Agility, Luck*), 18 scenario-aware equipment slots, and zero-turn scene examination. Attributes mechanically govern carry capacity, examination insight, XP scaling, evasion, critical hits, and merchant pricing, while individual skill-check breakdowns remain inspectable on demand without cluttering the story.

### 2. Tactical Turn-Based Combat with Dynamic Initiative, Unified Math & Living World Bridges
Combat runs through a deterministic interleaved initiative round engine with symmetric damage math, Fallout-style flat Damage Threshold (DT) paired with percentage Damage Resistance (DR), canonical status effects, hybrid DoTs, boss telegraphs, and pre-LLM terminal resolution with scenario-aware extraction and structured post-combat reports. The **Unified Tactical Card Deck** organizes Attack, Magic/Abilities, Tactics, inline Quick-Belt Items (`+100 INIT`), and Scene actions alongside fog-of-war matchup pills, while three Living World combat bridges connect companions, room cover/garment wear, caseboard intel, witnesses, threat clocks, PeerPulse buzz, and school medical excuses directly to every fight.

### 3. Rule-Driven Stealth & Per-NPC Alert Escalation
Entering stealth adapts scene options toward sneaking, distractions, pickpocketing, and ambushes. Armor weight, room lighting, cover, companion footsteps, weather, and risky actions feed into an individual alert state machine for every nearby NPC (*Unaware → Suspicious → Searching → Detected*), rewarding careful positioning and timing.

### 4. Living Calendar, Dynamic Weather, Festivals & Physical Continuity
Time progresses across a configurable 4-season calendar with seasonal daylight curves, multi-day weather forecasts, seasonal festivals, veiled occult omens, and NPC birthdays. Weather and schedules shape play directly (with configurable *Cozy*, *Balanced*, or *Harsh* mechanical intensity): shops close off-shift, private residences stay gated until you are invited, storms shift combat and stealth stakes, and a physical-state and layered-garment engine tracks posture, held items, restraints, thermal comfort, duo umbrella sharing, and contextual NPC wardrobes (including wearable gifts you give them).

### 5. Social Energy, Personalities, Multi-Track Relationships & In-Game Smartphone
NPC bonds evolve independently across platonic, professional, rivalry, and romantic tracks alongside family households, social hierarchy, persistent gift ownership, a **33-trait temperament & quirk roster**, **14 hobbies**, **Veil-aware conversation topics**, and **seasonal/weather/festival tastes**. Live conversations track **Social Energy**, **Vibe**, borrowed-time departures, topic steering, and **3-tier venue privacy** with contextual relocation nudges—paired with a **color-coded Action Panel**, dialogue category filter chips, and an opt-in visual social meter (`show_social_meter`, hidden by default for immersion). Witnesses remember what they saw and spread rumors through local circles—letting you persuade, hush, confront, or catch characters in lies. Contemporary and urban campaigns include an in-game smartphone featuring direct messages (sharing the unified Social Energy system), a local social feed, planner, bounties, and storefronts.

### 6. Structured Quests, In-World Agency, Caseboards & Ticking Threat Clocks
Beyond open-ended sandboxing, Hikayat drives campaigns with structured quest arcs, presence- and location-gated in-world quest resolution choices (confront, accuse, turn in, betray, or dispose of MacGuffins directly in play), forensic caseboards for organizing clues and suspects, bounty boards (including time-limited seasonal contracts), and ticking threat clocks that advance regional consequences if crises go unchecked—preventing long-running stories from stalling out.

### 7. Genre-Adaptive Worlds & Native 5-Language Play
Choose from **21 scenario presets** spanning fantasy, dark fantasy, isekai, sci-fi, cyberpunk, steampunk, slice-of-life, high school drama, post-apocalyptic survival, and urban supernatural settings—with currencies, classes, and setting-appropriate systems adapting automatically. Play and switch cleanly across **English, Polish, Malay, German, and Simplified Chinese**, with customizable narrative pacing and prose style.

### 8. Synchronized Co-Op, Storybook Exports & Scene-Grounded Artwork
Play solo or run synchronized co-op campaigns via shareable invite links or public lobbies—locally, or remotely over Cloudflare Tunnel or Tailscale. Export campaigns as portable saves or **Markdown, illustrated HTML, and EPUB3 storybooks** (readable offline in the installable PWA), and optionally generate scene illustrations grounded automatically in the present cast, their current outfits, lighting, and weather.

---

## How to Play

1. **Start a Session**: Sign in or register a local account (or jump straight in as a guest and upgrade later), or open a shared invite link or public lobby to join a co-op campaign.
2. **Create Your Character**: Customize your character's identity, build, and starting appearance, then allocate points across the 7 **SPECIAL** attributes:
   * **Strength (STR)**: Melee damage and carry capacity.
   * **Perception (PER)**: Ranged accuracy, environmental awareness, examination detail, and spotting clues.
   * **Endurance (END)**: Maximum HP, minor MP, stamina, and innate damage resilience.
   * **Charisma (CHA)**: Social skill checks, NPC disposition, and merchant pricing.
   * **Intelligence (INT)**: Maximum MP, magic effectiveness, tactical options, and XP gain.
   * **Agility (AGI)**: Evasion, turn initiative, and stealth movement.
   * **Luck (LUK)**: Critical hit chances, rare loot discovery, and hazard avoidance.
3. **Choose a World**: Launch into any of the **21 scenario presets**—from fantasy, dark fantasy, isekai, sci-fi, cyberpunk, and steampunk to slice-of-life, high school drama, post-apocalyptic survival, and urban supernatural campaigns.

---

## Project Architecture

Hikayat follows a strict 4-layer architecture (**Static Content & Catalogs → Deterministic Mechanics → Persistence & Turn Orchestration → Web Delivery**). For a detailed module-by-module index, see [`DIRECTORY_MAP.md`](DIRECTORY_MAP.md).

```text
hikayat/
├── api/                # FastAPI REST & WebSocket delivery layer and authentication
├── bin/                # Optional remote-tunnel helpers (Cloudflare Tunnel, Tailscale, etc.)
├── content/            # Static JSON game catalogs (scenarios, locations, items, lore) and loaders
├── data/               # Runtime SQLite database, backups, and generated scene artwork
├── db/                 # SQLite persistence layer (sessions, saves, characters, world, social, quests)
├── game_engine/        # Core turn pipeline, NPC stage management, state reducers, quests, and prompts
├── launchers/          # Windows helper scripts for shared or Tailscale remote play
├── llm_client/         # OpenAI-compatible streaming/batch client, fallback cascades, and response parsing
├── localization/       # 5-language Python localization dictionaries (en, pl, ms, de, zh)
├── mechanics/          # Deterministic simulation modules (combat, stealth, world/calendar, social, economy, items, magic, phone)
├── media/              # Optional scene image generation client and context-aware prompt composer
├── models/             # Pydantic schemas for LLM outputs and structured game state
├── releases/           # Version changelogs and release notes
├── scripts/            # Maintenance utilities
├── services/           # Headless application services (turn orchestration, inspection, storybook export, idempotency)
├── web/                # React 18 Progressive Web App (pre-built production bundle in web/dist/)
├── config.py           # Environment configuration loader
├── server.py           # FastAPI web server, WebSocket host, and offline admin CLI entry point
├── run_web.bat         # Windows one-click launcher
├── requirements.txt    # Python dependencies
└── .env.example        # Environment configuration template
```

---

## Setup & Installation

### 1. Prerequisites
* **Python 3.11+**
* **An OpenAI-compatible LLM endpoint** — either a cloud API key (OpenAI, OpenRouter, Groq, etc.) or a local inference server (such as Ollama or llama.cpp)
* **Node.js 18+** *(optional — only needed if you want to modify or rebuild the React frontend)*

### 2. Backend Setup
```bash
# Clone the repository
git clone https://github.com/Artemiusz97/hikayat.git
cd hikayat

# Create and activate a Python virtual environment
python -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Create your configuration file
cp .env.example .env
```

Edit `.env` with your `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL`. Optional settings in `.env.example` let you configure fallback models, a lightweight utility model, a separate endpoint for mature scenarios, image generation (local Stable Diffusion / Forge or cloud API), and remote-access auth secrets.

### 3. Running Hikayat
The frontend is already pre-built in `web/dist/`, so the application runs out of the box:

```bash
python server.py
```

* On Windows, you can also double-click `run_web.bat`.
* Pass `--no-browser` (or set `HIKAYAT_NO_BROWSER=1`) to prevent auto-opening a browser tab.
* For remote co-op play, run `python server.py --share` (defaults to Cloudflare Tunnel; supports `--share-provider tailscale` and other providers, with Windows shortcuts in `launchers/`).

### 4. Rebuilding the Frontend *(Optional)*
Only required if you are developing or customizing the React UI (`npm run dev` proxies API requests to `server.py`):

```bash
cd web
npm install
npm run lint
npm run build   # or: npm run dev
cd ..
```

### 5. Offline Account Administration
For self-hosted instances, you can manage local user accounts directly against the SQLite database:

```bash
python server.py --reset-password <username> --new-password <password>
python server.py --set-admin <username>
python server.py --revoke-admin <username>
```

---

## License & Versioning

Hikayat follows [Semantic Versioning (SemVer 2.0.0)](https://semver.org/spec/v2.0.0.html). For release notes and version history, see [`releases/CHANGELOG.md`](releases/CHANGELOG.md).
