<div align="center">

<img src="web/public/icon-512.png" alt="Hikayat" width="84" />

# Hikayat (v0.5.1)

**A real RPG engine owns the world. Your LLM writes the story.**

[![Version](https://img.shields.io/badge/version-0.5.1-blue.svg)](releases/CHANGELOG-v0.5.1.md)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-3776ab.svg)](https://www.python.org/)
[![React 18 PWA](https://img.shields.io/badge/react-18.2%20PWA-61dafb.svg)](web/)
[![BYO LLM](https://img.shields.io/badge/LLM-OpenAI%20%7C%20OpenRouter%20%7C%20Ollama%20%7C%20llama.cpp-7c3aed.svg)](#60-second-quickstart)
[![5 Languages](https://img.shields.io/badge/languages-EN%20%C2%B7%20PL%20%C2%B7%20MS%20%C2%B7%20DE%20%C2%B7%20ZH-10b981.svg)](#five-pillars-of-rpg-depth)

[Why It's Different](#why-hikayat-plays-differently) · [See It In Action](#see-it-in-action) · [Five Pillars](#five-pillars-of-rpg-depth) · [60-Second Quickstart](#60-second-quickstart) · [Architecture](#project-architecture) · [Changelog](releases/CHANGELOG-v0.5.1.md)

<br />

<img src="docs/images/main-play-cockpit.webp" alt="Hikayat Main Play Cockpit" width="100%" />

<sub><em>Main Play Cockpit — Quests &amp; Truth Graph on the left, zero-stat-leak prose with an amber Pyrrhic Success check in the center, 4-column Smart Choices below, and live cast tracking on the right.</em></sub>

</div>

---

## Why Hikayat Plays Differently

Most AI text RPGs run inside a chat prompt: the language model acts as narrator, rulebook, map, inventory ledger, and memory all at once—so HP drifts, rooms contradict themselves, off-screen characters chime in, and stories fall apart once context overflows. **Hikayat flips that model.** A deterministic Python engine and relational SQLite database own the simulation, while your LLM focuses strictly on vivid prose and character dialogue.

```mermaid
flowchart LR
    A["Player Action / Free Text"] --> B["1. Intent & Rules Engine"]
    B --> C["2. World & Cast Lock"]
    C --> D["3. Beat & Choice Directors"]
    D --> E["4. Your LLM Narrates"]
    E --> F["5. Atomic Commit & Sanitizer"]
```

> **One Turn Under the Hood** — *From the screenshot above:*
> 1. **You attempt a risky move:** *"Slip behind the brazier to inspect the dockbroker's ledger."*
> 2. **Engine resolves math first:** `PER` difference-curve check lands in the opt-in **Pyrrhic Success** band — you read the forged Berth transfer, *at a cost*. Scene Friction rises, a witness reacts, and Unified Heat ticks `+1`.
> 3. **World & Cast stay locked:** Only characters physically inside the `Common Room` (`Lyra Ashvale`, `Bram Holloway`) enter the narrator's stage; `Marn Kestrel` stays inside the curtained alcove across a 1-hop sightline.
> 4. **Beat & Choice Directors guide the prose:** Your LLM receives a structured outcome and zero-digit qualitative cues, writes literary prose free of raw stats or JSON tags, and the Choice Director emits reactive, anti-repeated choices for the next beat.
> 5. **Atomic commit:** Inventory, witness memory, quests, and turn snapshots commit together inside a single SQLite `UnitOfWork` — roll back cleanly anytime.

| Aspect | Typical Prompt-Driven AI RPGs | Hikayat |
| :--- | :--- | :--- |
| **Rules, Checks & Stakes** | The LLM improvises outcomes, fudges rolls, or forgets HP, MP, and item limits. | Deterministic `Body`/`Mind`/`Fate` difference-curve checks with optional amber **Pyrrhic Success** (*succeed at a cost*) and Scene Friction resolve before narration begins. |
| **Combat & Bestiary** | Fights rely on persuasive prompting instead of consistent tactical stakes. | Interleaved initiative rounds, flat DT + % DR armor math, telegraphed moves, Living World bridges, and a **117-species dual-layer Bestiary** with Fog-of-War discovery. |
| **Geography & Travel** | Locations live only in prose; room layouts contradict earlier turns. | 4-tier relational world graph with recursive `ROOM` trees, unenclosed discreet alcoves, Dijkstra shortest-path travel, curfews, and locked doors. |
| **NPC Personas & Presence** | Characters talk from across town, vanish mid-scene, or get reinvented on every visit. | Closed-world roster with circadian schedules, 33 traits, 14 hobbies, layered wardrobes, **3-stage Fog-of-War Core Attributes**, and strict room-presence checks. |
| **Secrecy & Spatial Economy** | Everyone telepathically knows everything; shops share one flat prompt list. | Witnesses log observed events, rumors spread and decay, and normalized **spatial storefronts** track patronage tiers, Pyrrhic haggling, buyback, bulk trade, and cursed relics. |
| **Long-Term Memory** | Campaigns decay once chat history exceeds the context window. | Authoritative SQLite tables own state, backed by compacted chapter digests, multilingual FTS5 search, and semantic vector retrieval. |
| **Prose Quality & Choices** | Repetitive filler choices, leaked numbers, and flat pacing. | Layer-2 `TurnBeatProfile` Narration Director, zero-stat-leak sanitizer, and story-first `choice_director` with anti-repeat and bystander filtering. |
| **Safety, Saves & Exports** | A stalled call corrupts state; you are locked into one frontend. | Atomic SQLite transactions, turn rollback, 50 manual saves + 10 autosaves, portable `.hikayat.json` exports, and offline **Markdown, HTML, and EPUB3 storybooks**. |

---

## See It In Action

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/main-menu-dashboard.webp" alt="Hikayat Campaign Dashboard" /><br />
      <sub><strong>Campaign Dashboard &amp; Character Hub</strong> — Self-hosted solo hub with active character summary, save slots, Offline Chronicle Reader, theme/backdrop switchers, and 5-language UI.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/embarkation-wizard.webp" alt="Hikayat Embarkation Wizard" /><br />
      <sub><strong>Embarkation Wizard</strong> — Choose from 21 scenario presets and curated <em>Living Starting Hooks</em> tagged by Open Hub, High-Stakes, Delve, and Live Skirmish.</sub>
    </td>
  </tr>
</table>

<div align="center">

<img src="docs/images/npc-persona-cockpit.webp" alt="Hikayat Deep NPC Persona and Fog-of-War Dossier" width="100%" />

<sub><strong>Deep NPC Persona &amp; Stage-1 Fog-of-War Dossier</strong> — Every named NPC persists in SQLite with multi-track relations, masked <code>???</code> Core Attributes that unlock through rapport or examination, mannerisms, appearance, routines, and wardrobes.</sub>

</div>

---

## Five Pillars of RPG Depth

### 1. Four-Pillar Buildcraft
- **Unified Core Attributes (`Body` / `Mind` / `Fate`):** 7 SPECIAL attributes with 21 progression breakpoints, 7 player-only Tier-11 Apex capstones, difference-curve checks, milestone XP, and safe-hub respec.
- **18 Equipment Slots & Workshops:** Scenario-aware gear across weapons, armor, clothing, undergarments, and accessories with 4×4 tier tables, 57 curated affixes, branching `E3` passives, universal elemental reactions, and reversible 1–3 slot physical/magical workshops.
- **Magic & Spellcraft:** 6 Arcane Arts (`71+13` streamlined spells), `Snap` / `Standard` / `Overcast` cast modes, `1/1/2` role runes, Workshop Spellcraft, out-of-combat casting, Resonance Scan, and Anomalous Medium loops.
- **Consumables Schema v2:** Archetype registry with 7-genre skins, Quick-Belt pinning, slotted out-of-combat buffs, 2-stage alcohol, share/gift flows, thermal/fatigue shields, and throwable combat utilities.

### 2. Tactical Combat, 117-Species Bestiary & Rule-Driven Stealth
- **Interleaved Initiative Combat:** Unified symmetric damage math, Fallout-style flat **DT** + percentage **DR**, canonical status effects, hybrid DoTs, boss telegraphs, and pre-LLM terminal resolution with structured post-combat reports.
- **Dual-Layer Bestiary & Procedural Enemies:** **117 species** across 10 genre families, 14 lineages, 10 tactical roles, 24 affixes, and 28 coordinated packs—with procedural name grammars, WYSIWYG loot extraction, `npc_capable` bidirectional roster bridging, and Fog-of-War Bestiary progression (*Sighted → Analyzed → Mastered*).
- **Living World Bridges & Stealth:** Companions, room cover, garment wear, caseboard intel, witnesses, threat clocks, and school excuses connect directly to encounters. Stealth tracks per-NPC alertness (*Unaware → Suspicious → Searching → Detected*) using armor weight, lighting, weather, and cover.

### 3. Fail-Forward Storytelling, Truth Graph Quests & Smart Choices
- **Narration Director (`TurnBeatProfile`):** Layer-2 beat director, unified narration contract, overlap/off-quote guards, dual-field history digests, and zero-stat-leak sanitization tuned for `normal`, `adaptive`, and `natural` prose defaults.
- **Pyrrhic Success & Scene Friction:** Opt-in amber fail-forward outcomes (*succeed at a cost*), creativity-aware custom action classification, unified hazard damage math, and ticking threat-clock consequences.
- **Smart Reactive Choices:** Pure Layer-2 `choice_director` with story-first ordering, anti-repeat tracking, bystander labels, post-exit suppression, and `Z3 CHOICE FOCUS` cues.
- **Truth Graph Quest Engine v2:** Venue-slot-anchored Situation Compiler, Unified Heat (`0/6`), forensic Caseboards, Dynamic Prologues (with skip toggle), GM Story Director payoffs, walk-back-free debriefs, and **Living Starting Hooks**.

### 4. Living World, Spatial Storefronts & Deep NPC Personas
- **Recursive 4-Tier World & Calendar:** *Realm → Zone → Facility → Room* trees (depth 3) with discreet unenclosed alcoves, unit-gated fog of war, 4-season calendar, daylight curves, multi-day weather forecasts, festivals, occult omens, NPC birthdays, and configurable *Cozy / Balanced / Harsh* intensity.
- **Spatial Storefronts & Economy (`session_shops`):** Node-level storefront authority, patronage tiers, Pyrrhic haggling, cursed-relic gating, buyback, bulk trade (up to 50 items), closed-shop peeking, Fog-of-War merchant hints, and full-catalog online shopping (`online_general` / `SchoolMart`).
- **Social Engine & In-Game Smartphone:** 33-trait temperament/quirk roster, 14 hobbies, Veil-aware topics, seasonal/festival tastes, **Social Energy & Vibe**, borrowed-time departures, 3-tier venue privacy with relocation nudges, multi-track relationships, layered wardrobes, epistemic rumor propagation, and an in-game smartphone (DMs, local feed, planner, bounties, storefronts).

### 5. Bring Your Own LLM, 21 Worlds & 5 Languages
- **Model-Agnostic Transport:** Works with any OpenAI-compatible endpoint (cloud or local) with split TTFT/idle-stall streaming timeouts, `<think>` reasoning-token suppression, fallback cascades, lightweight utility-model offloading, and optional mature-scenario routing.
- **Solo-First Installable PWA:** Runs locally in your browser with optional remote self-hosting over Cloudflare Tunnel or Tailscale, optional SDXL/Forge or cloud scene artwork, and offline **Markdown, illustrated HTML, and EPUB3** storybook exports.
- **Native 5-Language Play:** **`4,417` synchronized UI keys** across **English (`en`), Polish (`pl`), Malay (`ms`), German (`de`), and Simplified Chinese (`zh`)**.

<details>
<summary><strong>Explore all 21 Scenario Presets</strong></summary>

- **Fantasy & Isekai:** `fantasy`, `dark_fantasy`, `isekai_fantasy`, `nsfw_isekai_fantasy`
- **Sci-Fi, Punk & Survival:** `sci_fi`, `cyberpunk`, `steampunk`, `nuclear_post_apocalypse`
- **Slice of Life & High School:** `slice_of_life`, `high_school_drama`, `nsfw_high_school_drama`, `furry_high_school_drama`, `nsfw_furry_high_school_drama`
- **Anomalous Incursions:** `anomalous_incursions`, `nsfw_gore_anomalous_incursions`, `furry_anomalous_incursions`, `nsfw_furry_gore_anomalous_incursions`
- **Anomalous High School:** `anomalous_high_school`, `nsfw_gore_anomalous_high_school`, `furry_anomalous_high_school`, `nsfw_furry_gore_anomalous_high_school`

Each preset automatically adapts currencies, classes, rosters, merchant catalogs, and setting rules.

</details>

<details>
<summary><strong>Core Attributes (Body / Mind / Fate) Reference</strong></summary>

| Pillar | Stat | Governs |
| :--- | :--- | :--- |
| **Body** | **STR** (Strength) | Melee damage and carry capacity (with `STR 4/10` bonuses). |
| **Body** | **AGI** (Agility) | Evasion, turn initiative, finesse follow-ups, and stealth movement. |
| **Body** | **END** (Endurance) | Maximum HP, minor MP, stamina, and innate damage resilience. |
| **Mind** | **INT** (Intelligence) | Maximum MP, magic power, tactical options, and XP gain (`INT 11` magic DR capstone). |
| **Mind** | **PER** (Perception) | Ranged accuracy, examine insight, clue detection, and `PER 11` hidden-stature sensing. |
| **Mind** | **CHA** (Charisma) | Social skill checks, disposition, and in-person/`SchoolMart` merchant pricing. |
| **Fate** | **LUK** (Luck) | Critical hit chances, rare loot discovery, and hazard avoidance. |

</details>

<details>
<summary><strong>Persistence, Memory & Multi-Model Transport Internals</strong></summary>

- **SQLite Schema (`user_version = 85`):** Multi-step turn mutations, save/load remapping, and turn rollbacks execute inside atomic `UnitOfWork()` closures with rolling checkpoints, 50 manual saves + 10 autosaves, and validated `.hikayat.json` exports.
- **Hybrid Retrieval:** Compacts older turns into dual-field chapter digests indexed with multilingual FTS5 and semantic embeddings—fog-of-war gated across turns, clues, lore, contacts, quests, and messages.
- **HTTP Safety:** Mutating requests carry `Idempotency-Key` guards against duplicate submits; session/user endpoints enforce `api/security.py` scope checks.
- **Solo-First Architecture (v0.5.1):** Co-op lobby/join/kick/leave routes and multiplayer state were retired in Migration `v85` so local solo campaigns and self-hosted multi-user instances stay lean and reliable.

</details>

---

## 60-Second Quickstart

**Prerequisites:** **Python 3.11+** and any OpenAI-compatible LLM endpoint (cloud API key or local server). *Node.js 18+ is only needed if you edit or rebuild the React frontend.*

```bash
# 1. Clone and enter the repository
git clone https://github.com/Artemiusz97/hikayat.git
cd hikayat

# 2. Create a virtual environment and install Python dependencies
python -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 3. Copy and edit your environment config
cp .env.example .env

# 4. Run Hikayat (frontend is pre-built in web/dist/)
python server.py
```

*On Windows, you can also double-click `run_web.bat`. Pass `--no-browser` (or set `HIKAYAT_NO_BROWSER=1`) to skip auto-opening a tab.*

### Supported LLM Providers

Set `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` in `.env`:

| Provider | Example `LLM_BASE_URL` | Notes |
| :--- | :--- | :--- |
| **OpenAI** | `https://api.openai.com/v1` | Default endpoint template. |
| **OpenRouter** | `https://openrouter.ai/api/v1` | Easy multi-model & fallback cascades. |
| **Groq** | `https://api.groq.com/openai/v1` | Fast cloud inference. |
| **Ollama (Local)** | `http://localhost:11434/v1` | Fully offline local play (`LLM_API_KEY=ollama`). |
| **llama.cpp / vLLM** | `http://localhost:8080/v1` | Local OpenAI-compatible servers. |

Optional `.env` settings configure `LLM_FALLBACK_MODELS`, `LLM_UTILITY_MODEL`, separate NSFW routing, local Stable Diffusion / Forge or cloud image generation, and auth secrets.

<details>
<summary><strong>Remote Self-Hosting, Frontend Rebuild & Offline Admin CLI</strong></summary>

#### Remote Self-Hosting (Phone, Tablet, or Multi-User)
```bash
python server.py --share                       # Cloudflare Tunnel (default)
python server.py --share --share-provider tailscale
```
Windows helper shortcuts live in `launchers/`.

#### Rebuilding the React Frontend *(Optional)*
```bash
cd web
npm install
npm run lint
npm run build   # or: npm run dev (proxies API calls to server.py)
cd ..
```

#### Offline Account Administration
```bash
python server.py --reset-password <username> --new-password <password>
python server.py --set-admin <username>
python server.py --revoke-admin <username>
```

</details>

---

## Project Architecture

Hikayat enforces a strict 4-layer dependency architecture: **Static Data & Catalogs (`content/`, `localization/`) → Deterministic Mechanics (`mechanics/`) → Persistence & Turn Orchestration (`db/`, `game_engine/`, `services/`) → Delivery Adapters (`api/`, `web/src/`)**. See [`DIRECTORY_MAP.md`](DIRECTORY_MAP.md) for the complete module-by-module index.

<details>
<summary><strong>Repository Directory Tree</strong></summary>

```text
hikayat/
├── api/                # FastAPI REST & WebSocket delivery layer and authentication
├── bin/                # Optional remote-tunnel helpers (Cloudflare Tunnel, Tailscale)
├── content/            # Static JSON game catalogs (scenarios, locations, enemies, items, lore) & loaders
├── data/               # Runtime SQLite database, backups, and generated scene artwork
├── db/                 # SQLite persistence layer (sessions, saves, characters, world, social, quests, dossiers)
├── docs/images/        # README showcase screenshots
├── game_engine/        # Turn pipeline, NPC stage manager, state reducers, quests, prompts & choice cleaner
├── launchers/          # Windows helper scripts for shared or Tailscale remote play
├── llm_client/         # OpenAI-compatible streaming/batch client, fallback cascades & parsing
├── localization/       # 5-language Python localization dictionaries (en, pl, ms, de, zh)
├── mechanics/          # Deterministic simulation modules (attributes, combat, enemies, items, magic, world, social, economy, stealth, phone)
├── media/              # Optional scene image generation client and prompt composer
├── models/             # Pydantic schemas for LLM outputs and structured game state
├── releases/           # Version changelogs and release notes
├── scripts/            # Maintenance and release packaging utilities
├── services/           # Headless application services (turn orchestration, examine, crash capture)
├── web/                # React 18 Progressive Web App (pre-built production bundle in web/dist/)
├── config.py           # Environment configuration loader & APP_VERSION
├── server.py           # FastAPI web server, WebSocket host & offline admin CLI entry point
├── run_web.bat         # Windows one-click launcher
├── requirements.txt    # Python dependencies
└── .env.example        # Environment configuration template
```

</details>

---

## Versioning & Changelog

Hikayat uses **pre-1.0 Semantic Versioning (`0.Y.Z`)** while under active development — `1.0.0` is reserved for when the game is considered feature-complete.

- Latest release notes: [`releases/CHANGELOG-v0.5.1.md`](releases/CHANGELOG-v0.5.1.md)
- Full version history & versioning rules: [`releases/CHANGELOG.md`](releases/CHANGELOG.md)
