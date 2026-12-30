from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from typing import Any, Callable, Mapping, Sequence

def _migrate_narrative_pacing_values_v58(conn: sqlite3.Connection) -> None:
    """Safely backfills narrative_pacing='concise' from legacy verbosity values when both columns exist."""
    for tbl in ("user_settings", "sessions"):
        cols = {
            (r["name"] if isinstance(r, sqlite3.Row) else r[1])
            for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()
        }
        if "verbosity" in cols and "narrative_pacing" in cols:
            conn.execute(
                f"UPDATE {tbl} SET narrative_pacing = 'concise', verbosity = 'normal' "
                "WHERE LOWER(COALESCE(verbosity, '')) IN ('concise', 'direct')"
            )


def migrate_narration_overhaul_v83(conn: sqlite3.Connection) -> None:
    """Idempotently backfills v83 narration overhaul defaults and legacy pacing/dialogue aliases."""
    for tbl in ("user_settings", "sessions"):
        cols = {
            (r["name"] if isinstance(r, sqlite3.Row) else r[1])
            for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()
        }
        if "verbosity" in cols:
            conn.execute(
                f"UPDATE {tbl} SET verbosity = 'normal' "
                "WHERE LOWER(COALESCE(TRIM(verbosity), '')) = ''"
            )
        if "narrative_pacing" in cols:
            conn.execute(
                f"UPDATE {tbl} SET narrative_pacing = 'adaptive' "
                "WHERE LOWER(COALESCE(TRIM(narrative_pacing), '')) IN ('', 'balanced', 'default', 'standard')"
            )
            conn.execute(
                f"UPDATE {tbl} SET narrative_pacing = 'concise' "
                "WHERE LOWER(COALESCE(TRIM(narrative_pacing), '')) = 'direct'"
            )
        if "dialogue_mode" in cols:
            conn.execute(
                f"UPDATE {tbl} SET dialogue_mode = 'natural' "
                "WHERE LOWER(COALESCE(TRIM(dialogue_mode), '')) "
                "IN ('', 'adaptive', 'balanced', 'minimal', 'default', 'concise', 'atmospheric')"
            )

def _ensure_living_world_indexes_v55(conn: sqlite3.Connection) -> None:
    """Ensures Migration 55 covering indexes exist whenever target tables are present."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='social_ties' LIMIT 1").fetchone():
        conn.execute("CREATE INDEX IF NOT EXISTS idx_social_ties_sess_status ON social_ties(session_id, status)")
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='world_roster' LIMIT 1").fetchone():
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_world_roster_sess_nodes "
            "ON world_roster(session_id, staff_status, home_node_id, workplace_node_id, hangout_node_id)"
        )

def _migrate_zone_split_and_hidden_villages_v49(conn: sqlite3.Connection) -> int:
    """Idempotently splits `zone_eastern_sanctuary` from `zone_woods_reserve` and seeds hidden folklore villages on existing saves."""
    from mechanics.world.locations.spirit_realm.folklore_veil import backfill_zone_split_and_hidden_villages_v49
    return backfill_zone_split_and_hidden_villages_v49(conn)

def _migrate_anomalous_locations_integrity_v57(conn: sqlite3.Connection) -> int:
    """Idempotently repairs misparented nodes, edges, renamed rooms, and access drift."""
    from mechanics.world.anomalies.sites.lifecycle import backfill_anomalous_locations_integrity_v57
    return backfill_anomalous_locations_integrity_v57(conn)

def _migrate_outlaw_factions_v60(conn: sqlite3.Connection) -> int:
    """Idempotently backfills 10-wing Occult Cult & Clandestine Syndicate HQs and starter safehouses."""
    from mechanics.world.anomalies.sites.lifecycle import backfill_outlaw_faction_hqs_and_residences_v60
    return backfill_outlaw_faction_hqs_and_residences_v60(conn)


def _migrate_folklore_spirit_realm_v52(conn: sqlite3.Connection) -> int:
    """Idempotently backfills The Veiled Spirit Realm (`realm_veiled_spirit_world`), 4 Spirit zones, and portals."""
    from mechanics.world.locations.spirit_realm.folklore_spirit_realm_lifecycle import backfill_folklore_spirit_realm_v52
    return backfill_folklore_spirit_realm_v52(conn)


def _migrate_folklore_spirit_realm_v64(conn: sqlite3.Connection) -> int:
    """Idempotently backfills Spirit Realm v2 (Ghoul enclave, 3 frontiers, 4-Wing Night Market, procedural names, court rosters)."""
    from mechanics.world.locations.spirit_realm.folklore_spirit_realm_lifecycle import backfill_folklore_spirit_realm_v64
    return backfill_folklore_spirit_realm_v64(conn)

def _migrate_dynamic_social_overhaul_v50(conn: sqlite3.Connection) -> int:
    """Idempotently backfills contact_dossier_discoveries for kin, companions, romantic partners, and pre-v50 saves."""
    from ..social.social_pacing import backfill_exempt_and_legacy_contact_discoveries
    return backfill_exempt_and_legacy_contact_discoveries(conn, is_legacy_migration=True)

def _migrate_main_quest_bounty_overhaul_v51(conn: sqlite3.Connection) -> int:
    """Ensures v51 campaign_spines columns exist and strips legacy Story Quest deadlines while leaving mid-chapter quests intact."""
    cols = {
        (r["name"] if isinstance(r, sqlite3.Row) else r[1])
        for r in conn.execute("PRAGMA table_info(campaign_spines)").fetchall()
    }
    added = 0
    for col_name in ("hidden_bible_json", "ending_axes_json", "chronicle_tapestry_json"):
        if col_name not in cols:
            conn.execute(f"ALTER TABLE campaign_spines ADD COLUMN {col_name} TEXT NOT NULL DEFAULT '{{}}'")
            added += 1
    conn.execute(
        """UPDATE quests
           SET deadline_day = NULL, deadline_minute = NULL
           WHERE (is_story_quest = 1 OR LOWER(quest_type) IN ('story quest', 'main quest') OR quest_id LIKE 'SQ-%')
             AND (deadline_day IS NOT NULL OR deadline_minute IS NOT NULL)"""
    )
    conn.execute(
        """UPDATE quests
           SET is_story_quest = 1
           WHERE (is_story_quest = 0 OR is_story_quest IS NULL)
             AND (LOWER(quest_type) IN ('story quest', 'main quest') OR quest_id LIKE 'SQ-%')"""
    )
    return added

def _migrate_combat_evolution_v53(conn: sqlite3.Connection) -> int:
    """Idempotently normalizes status effects across characters, sessions, contacts,
    and adventure saves to StatusEffectInstance schemas, and ensures combat threat
    and telegraph columns are initialized."""
    from mechanics.combat.status_effects import normalize_status_effect

    count = 0

    # 1. Characters: normalize status_effects JSON
    try:
        char_rows = conn.execute("SELECT id, status_effects FROM characters").fetchall()
        for r in char_rows:
            cid = r["id"] if isinstance(r, sqlite3.Row) else r[0]
            raw_eff = r["status_effects"] if isinstance(r, sqlite3.Row) else r[1]
            if not raw_eff:
                continue
            try:
                parsed = json.loads(raw_eff) if isinstance(raw_eff, str) else raw_eff
                if isinstance(parsed, list) and any(isinstance(x, str) for x in parsed):
                    norm = [normalize_status_effect(x) for x in parsed]
                    conn.execute("UPDATE characters SET status_effects = ? WHERE id = ?", (json.dumps(norm), cid))
                    count += 1
            except Exception:
                pass
    except Exception as e:
        print(f"[migration 53] Warning normalizing characters: {e}")

    # 2. Sessions: normalize enemies and companions
    try:
        sess_rows = conn.execute(
            "SELECT id, nearby_enemies_json, party_npcs_json, temporary_companions_json FROM sessions"
        ).fetchall()
        for r in sess_rows:
            sid = r["id"] if isinstance(r, sqlite3.Row) else r[0]
            enemies_raw = r["nearby_enemies_json"] if isinstance(r, sqlite3.Row) else r[1]
            party_raw = r["party_npcs_json"] if isinstance(r, sqlite3.Row) else r[2]
            temp_raw = r["temporary_companions_json"] if isinstance(r, sqlite3.Row) else r[3]

            updated_fields = {}
            for col_name, raw_val in [
                ("nearby_enemies_json", enemies_raw),
                ("party_npcs_json", party_raw),
                ("temporary_companions_json", temp_raw),
            ]:
                if not raw_val:
                    continue
                try:
                    entities = json.loads(raw_val) if isinstance(raw_val, str) else raw_val
                    if isinstance(entities, list):
                        changed = False
                        for entity in entities:
                            if isinstance(entity, dict) and "status_effects" in entity:
                                cur = entity["status_effects"]
                                if isinstance(cur, list) and any(isinstance(x, str) for x in cur):
                                    entity["status_effects"] = [normalize_status_effect(x) for x in cur]
                                    changed = True
                        if changed:
                            updated_fields[col_name] = json.dumps(entities)
                except Exception:
                    pass

            if updated_fields:
                sets = ", ".join(f"{k} = ?" for k in updated_fields.keys())
                conn.execute(f"UPDATE sessions SET {sets} WHERE id = ?", (*updated_fields.values(), sid))
                count += 1
    except Exception as e:
        print(f"[migration 53] Warning normalizing sessions: {e}")

    # 3. Contacts: normalize basic_info_json['status_effects']
    try:
        contact_rows = conn.execute("SELECT id, basic_info_json FROM contacts").fetchall()
        for r in contact_rows:
            cid = r["id"] if isinstance(r, sqlite3.Row) else r[0]
            raw_b = r["basic_info_json"] if isinstance(r, sqlite3.Row) else r[1]
            if not raw_b:
                continue
            try:
                b_info = json.loads(raw_b) if isinstance(raw_b, str) else raw_b
                if isinstance(b_info, dict) and "status_effects" in b_info:
                    effs = b_info["status_effects"]
                    if isinstance(effs, list) and any(isinstance(x, str) for x in effs):
                        b_info["status_effects"] = [normalize_status_effect(x) for x in effs]
                        conn.execute("UPDATE contacts SET basic_info_json = ? WHERE id = ?", (json.dumps(b_info), cid))
                        count += 1
            except Exception:
                pass
    except Exception as e:
        print(f"[migration 53] Warning normalizing contacts: {e}")

    # 4. Adventure saves: normalize snapshot_data JSON
    try:
        has_saves = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='adventure_saves'").fetchone()
        if has_saves:
            save_rows = conn.execute("SELECT id, snapshot_data FROM adventure_saves").fetchall()
            for r in save_rows:
                sv_id = r["id"] if isinstance(r, sqlite3.Row) else r[0]
                snap_str = r["snapshot_data"] if isinstance(r, sqlite3.Row) else r[1]
                if not snap_str:
                    continue
                try:
                    snap = json.loads(snap_str) if isinstance(snap_str, str) else snap_str
                    if isinstance(snap, dict):
                        changed = False
                        # Normalize characters in snapshot (supports list under "characters",
                        # keyed dict {uid: char_dict}, or flat character dict under "character_state")
                        char_containers = []
                        if isinstance(snap.get("characters"), list):
                            char_containers.extend(snap["characters"])
                        cs_val = snap.get("character_state")
                        if isinstance(cs_val, dict):
                            if "status_effects" in cs_val:
                                char_containers.append(cs_val)
                            else:
                                char_containers.extend(
                                    v for v in cs_val.values() if isinstance(v, dict)
                                )
                        for ch in char_containers:
                            if isinstance(ch, dict) and "status_effects" in ch:
                                raw_cur = ch["status_effects"]
                                if isinstance(raw_cur, str):
                                    if raw_cur.strip():
                                        try:
                                            parsed_cur = json.loads(raw_cur)
                                        except Exception:
                                            parsed_cur = None
                                        if isinstance(parsed_cur, list) and any(isinstance(x, str) for x in parsed_cur):
                                            ch["status_effects"] = json.dumps(
                                                [normalize_status_effect(x) for x in parsed_cur]
                                            )
                                            changed = True
                                elif isinstance(raw_cur, list) and any(isinstance(x, str) for x in raw_cur):
                                    ch["status_effects"] = [normalize_status_effect(x) for x in raw_cur]
                                    changed = True
                        # Normalize session in snapshot
                        sess = snap.get("session")
                        if isinstance(sess, dict):
                            if "combat_threat_ledger_json" not in sess:
                                sess["combat_threat_ledger_json"] = "{}"
                                changed = True
                            if "combat_boss_telegraph_json" not in sess:
                                sess["combat_boss_telegraph_json"] = "{}"
                                changed = True
                            for k in ("nearby_enemies_json", "party_npcs_json", "temporary_companions_json"):
                                if k in sess:
                                    raw_ent = sess[k]
                                    if isinstance(raw_ent, str):
                                        if not raw_ent.strip():
                                            continue
                                        try:
                                            ents = json.loads(raw_ent)
                                        except Exception:
                                            continue
                                    else:
                                        ents = raw_ent
                                    if isinstance(ents, list):
                                        sub_changed = False
                                        for ent in ents:
                                            if isinstance(ent, dict) and "status_effects" in ent:
                                                cur = ent["status_effects"]
                                                if isinstance(cur, list) and any(isinstance(x, str) for x in cur):
                                                    ent["status_effects"] = [normalize_status_effect(x) for x in cur]
                                                    sub_changed = True
                                        if sub_changed:
                                            sess[k] = json.dumps(ents)
                                            changed = True
                        # Normalize child_tables.contacts[*].basic_info_json['status_effects']
                        child_tbls = snap.get("child_tables")
                        if isinstance(child_tbls, dict):
                            saved_contacts = child_tbls.get("contacts")
                            if isinstance(saved_contacts, list):
                                for ct in saved_contacts:
                                    if not isinstance(ct, dict):
                                        continue
                                    raw_cb = ct.get("basic_info_json")
                                    if isinstance(raw_cb, str):
                                        if not raw_cb.strip():
                                            continue
                                        try:
                                            cb_info = json.loads(raw_cb)
                                        except Exception:
                                            continue
                                        if isinstance(cb_info, dict) and "status_effects" in cb_info:
                                            ceffs = cb_info["status_effects"]
                                            if isinstance(ceffs, list) and any(isinstance(x, str) for x in ceffs):
                                                cb_info["status_effects"] = [normalize_status_effect(x) for x in ceffs]
                                                ct["basic_info_json"] = json.dumps(cb_info)
                                                changed = True
                                    elif isinstance(raw_cb, dict) and "status_effects" in raw_cb:
                                        ceffs = raw_cb["status_effects"]
                                        if isinstance(ceffs, list) and any(isinstance(x, str) for x in ceffs):
                                            raw_cb["status_effects"] = [normalize_status_effect(x) for x in ceffs]
                                            changed = True
                        if changed:
                            conn.execute("UPDATE adventure_saves SET snapshot_data = ? WHERE id = ?", (json.dumps(snap), sv_id))
                            count += 1
                except Exception:
                    pass
    except Exception as e:
        print(f"[migration 53] Warning normalizing adventure_saves: {e}")

    return count

def _backfill_session_anomaly_records_v45(conn: sqlite3.Connection) -> None:
    """Idempotently backfills `session_anomaly_records` from legacy `sessions.extra_json` and `quests.anomaly_blueprint_json` from `quest_notes`."""
    from ..dossiers import SESSION_ANOMALY_KEY_TO_RECORD_TYPE, sync_session_anomaly_records_from_extra

    now = time.time()
    s_rows = conn.execute("SELECT id, extra_json FROM sessions WHERE extra_json IS NOT NULL AND extra_json != ''").fetchall()
    for r in s_rows:
        sid = r["id"] if isinstance(r, sqlite3.Row) else r[0]
        raw_extra = (r["extra_json"] if isinstance(r, sqlite3.Row) else r[1]) or "{}"
        try:
            extra = json.loads(raw_extra) if isinstance(raw_extra, str) else dict(raw_extra or {})
        except Exception:
            continue
        if not isinstance(extra, dict):
            continue
        anom_patch = {k: extra[k] for k in SESSION_ANOMALY_KEY_TO_RECORD_TYPE if k in extra}
        if anom_patch:
            sync_session_anomaly_records_from_extra(sid, anom_patch, conn=conn)
            for k in SESSION_ANOMALY_KEY_TO_RECORD_TYPE:
                extra.pop(k, None)
            conn.execute(
                "UPDATE sessions SET extra_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(extra, default=str), now, sid),
            )

    try:
        from mechanics.world.anomalies.anomaly_engine import parse_blueprint_from_notes
    except Exception:
        parse_blueprint_from_notes = None

    if parse_blueprint_from_notes is not None:
        q_rows = conn.execute(
            """SELECT id, quest_notes, anomaly_blueprint_json
               FROM quests
               WHERE quest_notes LIKE '%anomaly_bp:%' OR quest_notes LIKE '%anomaly_blueprint:%'"""
        ).fetchall()
        for qr in q_rows:
            qid_pk = qr["id"] if isinstance(qr, sqlite3.Row) else qr[0]
            q_notes = (qr["quest_notes"] if isinstance(qr, sqlite3.Row) else qr[1]) or ""
            existing_bp_json = (qr["anomaly_blueprint_json"] if isinstance(qr, sqlite3.Row) else qr[2]) or ""
            if existing_bp_json.strip() not in ("", "{}"):
                continue
            bp = parse_blueprint_from_notes(q_notes)
            if isinstance(bp, dict) and bp:
                conn.execute(
                    "UPDATE quests SET anomaly_blueprint_json = ? WHERE id = ?",
                    (json.dumps(bp, separators=(",", ":"), ensure_ascii=True), qid_pk),
                )

def _backfill_campaign_spines_from_legacy_sessions(conn: sqlite3.Connection) -> None:
    """Seeds campaign_spines rows from legacy sessions.extra_json['world_ending_anomaly'] while preserving dossier_stage='legacy' on existing quests."""
    now = time.time()
    rows = conn.execute("SELECT id, scenario, extra_json FROM sessions").fetchall()
    for r in rows:
        sid = r["id"] if isinstance(r, sqlite3.Row) else r[0]
        scenario = (r["scenario"] if isinstance(r, sqlite3.Row) else r[1]) or "fantasy"
        raw_extra = (r["extra_json"] if isinstance(r, sqlite3.Row) else r[2]) or "{}"
        try:
            extra = json.loads(raw_extra) if isinstance(raw_extra, str) else dict(raw_extra or {})
        except Exception:
            extra = {}
        anomaly = extra.get("world_ending_anomaly") or extra.get("campaign_spine")
        if not isinstance(anomaly, dict) or not anomaly:
            continue
        mastermind = {
            "name": anomaly.get("entity_name") or anomaly.get("mastermind_name") or anomaly.get("title") or "Hidden Architect",
            "archetype": anomaly.get("archetype") or "calamity",
            "goal": anomaly.get("catastrophe_summary") or anomaly.get("goal") or "",
            "legacy_source": True,
        }
        chapters = anomaly.get("chapters") if isinstance(anomaly.get("chapters"), dict) else {}
        conn.execute(
            """INSERT OR IGNORE INTO campaign_spines (
                session_id, scenario, mastermind_profile_json, lieutenants_roster_json,
                chapters_blueprint_json, nemeses_json, climax_status, epilogue_status,
                state_events_json, created_at, updated_at
            ) VALUES (?, ?, ?, '[]', ?, '[]', 'pending', 'pending', '[]', ?, ?)""",
            (int(sid), str(scenario), json.dumps(mastermind), json.dumps(chapters), now, now),
        )

def _strip_legacy_session_fk_constraints(conn: sqlite3.Connection) -> None:
    """Removes legacy FOREIGN KEY(session_id) REFERENCES sessions(id) from normalized child tables
    so synthetic session_ids in unit tests and simulations match all other SESSION_CHILD_TABLES."""
    from .connection import is_in_uow

    if is_in_uow():
        raise RuntimeError(
            "Cannot run _strip_legacy_session_fk_constraints inside an active UnitOfWork or ReadUnitOfWork."
        )
    target_ddls = {
        "households": (
            """CREATE TABLE households__new (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id          INTEGER NOT NULL,
                household_key       TEXT NOT NULL,
                surname             TEXT NOT NULL,
                father_json         TEXT NOT NULL DEFAULT '{}',
                mother_json         TEXT NOT NULL DEFAULT '{}',
                narrative_siblings_json TEXT NOT NULL DEFAULT '[]',
                residence_location  TEXT DEFAULT '',
                created_at          REAL,
                updated_at          REAL,
                UNIQUE(session_id, household_key)
            )""",
            ["CREATE INDEX IF NOT EXISTS idx_households_session_surname ON households(session_id, surname)"],
        ),
        "intimate_events": (
            """CREATE TABLE intimate_events__new (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id          INTEGER NOT NULL,
                character_id        TEXT NOT NULL,
                partner_id          TEXT,
                partner_name        TEXT NOT NULL,
                partner_role        TEXT,
                turn_number         INTEGER DEFAULT 0,
                event_origin        TEXT DEFAULT 'past_history',
                act_type            TEXT NOT NULL,
                direction           TEXT NOT NULL,
                is_physical         BOOLEAN DEFAULT 1,
                count               INTEGER DEFAULT 1,
                climax_count        INTEGER DEFAULT 0,
                is_secret_affair    BOOLEAN DEFAULT 0,
                narrative_summary   TEXT,
                created_at          REAL
            )""",
            [
                "CREATE INDEX IF NOT EXISTS idx_intimate_events_char ON intimate_events(session_id, character_id, is_physical)",
                "CREATE INDEX IF NOT EXISTS idx_intimate_events_session_turn ON intimate_events(session_id, turn_number)",
            ],
        ),
        "commitments_ledger": (
            """CREATE TABLE commitments_ledger__new (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id          INTEGER NOT NULL,
                commitment_key      TEXT NOT NULL DEFAULT '',
                commitment_type     TEXT NOT NULL,
                source_entity       TEXT NOT NULL,
                target_entity       TEXT NOT NULL,
                participants_json   TEXT NOT NULL DEFAULT '[]',
                target_location     TEXT DEFAULT '',
                target_node_id      TEXT DEFAULT '',
                scheduled_day       INTEGER DEFAULT 1,
                end_day             INTEGER DEFAULT NULL,
                start_minute        INTEGER DEFAULT 0,
                end_minute          INTEGER DEFAULT 1439,
                deadline_turn       INTEGER DEFAULT NULL,
                status              TEXT DEFAULT 'active',
                origin              TEXT DEFAULT 'in_person',
                is_confidential     INTEGER DEFAULT 0,
                title               TEXT DEFAULT '',
                description         TEXT NOT NULL,
                metadata_json       TEXT DEFAULT '{}',
                turn_created        INTEGER NOT NULL DEFAULT 0,
                created_at          REAL DEFAULT 0,
                updated_at          REAL NOT NULL DEFAULT 0
            )""",
            [
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_commitments_session_key ON commitments_ledger(session_id, commitment_key) WHERE commitment_key != ''",
                "CREATE INDEX IF NOT EXISTS idx_commitments_session ON commitments_ledger(session_id, status)",
                "CREATE INDEX IF NOT EXISTS idx_commitments_time ON commitments_ledger(session_id, scheduled_day, start_minute, end_minute)",
                "CREATE INDEX IF NOT EXISTS idx_commitments_node ON commitments_ledger(session_id, target_node_id, status)",
            ],
        ),
        "actor_physical_states": (
            """CREATE TABLE actor_physical_states__new (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id          INTEGER NOT NULL,
                actor_name          TEXT NOT NULL,
                canonical_key       TEXT NOT NULL,
                actor_type          TEXT DEFAULT 'npc',
                posture             TEXT DEFAULT 'standing',
                posture_qualifier   TEXT DEFAULT '',
                relative_target     TEXT DEFAULT '',
                relative_relation   TEXT DEFAULT '',
                holding             TEXT DEFAULT 'Empty hands',
                stance              TEXT DEFAULT 'Neutral',
                tether_type         TEXT DEFAULT 'none',
                tether_partner      TEXT DEFAULT '',
                composure           TEXT DEFAULT 'composed',
                is_wet              INTEGER DEFAULT 0,
                is_bloodied         INTEGER DEFAULT 0,
                climax_count        INTEGER DEFAULT 0,
                in_refractory       INTEGER DEFAULT 0,
                canonical_outfit_json TEXT DEFAULT '{}',
                active_outfit_preset TEXT DEFAULT '',
                wardrobe_meta_json  TEXT DEFAULT '{}',
                created_at          REAL NOT NULL,
                updated_at          REAL NOT NULL,
                UNIQUE(session_id, canonical_key)
            )""",
            ["CREATE INDEX IF NOT EXISTS idx_actor_phys_lookup ON actor_physical_states(session_id, canonical_key)"],
        ),
        "actor_garments": (
            """CREATE TABLE actor_garments__new (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id          INTEGER NOT NULL,
                actor_key           TEXT NOT NULL,
                slot                TEXT NOT NULL,
                state               TEXT DEFAULT 'worn',
                item_name           TEXT DEFAULT '',
                layer_depth         INTEGER DEFAULT 2,
                updated_at          REAL NOT NULL,
                UNIQUE(session_id, actor_key, slot)
            )""",
            ["CREATE INDEX IF NOT EXISTS idx_actor_garments_actor ON actor_garments(session_id, actor_key)"],
        ),
    }
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' AND name IN ('households', 'intimate_events', 'commitments_ledger', 'actor_physical_states', 'actor_garments')"
    ).fetchall()
    to_rebuild = [r["name"] for r in rows if r["sql"] and "references sessions" in r["sql"].lower()]
    if not to_rebuild:
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for tbl in to_rebuild:
            ddl, idx_sqls = target_ddls[tbl]
            conn.execute(f"DROP TABLE IF EXISTS {tbl}__new")
            conn.execute(ddl)
            old_cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            new_cols = [r[1] for r in conn.execute(f"PRAGMA table_info({tbl}__new)").fetchall() if r[1] in old_cols]
            col_list = ", ".join(new_cols)
            conn.execute(f"INSERT INTO {tbl}__new ({col_list}) SELECT {col_list} FROM {tbl}")
            conn.execute(f"DROP TABLE {tbl}")
            conn.execute(f"ALTER TABLE {tbl}__new RENAME TO {tbl}")
            for idx_sql in idx_sqls:
                conn.execute(idx_sql)
        conn.commit()
    finally:
        conn.execute("PRAGMA foreign_keys = ON")

def _is_legacy_player_key_val(val: str) -> bool:
    v = str(val or "").strip().lower()
    return v in ("player", "you") or v.startswith("player:") or v.startswith("player_")

def _migrate_clean_cutover_v30(conn: sqlite3.Connection) -> None:
    """One-time startup normalization retiring runtime legacy shims and key aliases."""

    # 1. Backfill any remaining phone_appointments into commitments_ledger
    _migrate_phone_appointments_to_commitments(conn)

    # 2. Backfill commitments_ledger.end_day & deduplicate commitment_key before unique index
    conn.execute(
        """UPDATE commitments_ledger
           SET end_day = CASE WHEN end_minute < start_minute THEN scheduled_day + 1 ELSE scheduled_day END
           WHERE end_day IS NULL"""
    )
    conn.execute(
        """DELETE FROM commitments_ledger
           WHERE commitment_key != ''
             AND id NOT IN (
                 SELECT MAX(id) FROM commitments_ledger
                 WHERE commitment_key != ''
                 GROUP BY session_id, commitment_key
             )"""
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_commitments_session_key "
        "ON commitments_ledger(session_id, commitment_key) WHERE commitment_key != ''"
    )

    # 3. Canonicalize player keys in commitments_ledger
    conn.execute(
        "UPDATE commitments_ledger SET source_entity = 'player' "
        "WHERE LOWER(source_entity) IN ('you') OR LOWER(source_entity) LIKE 'player:%' OR LOWER(source_entity) LIKE 'player_%'"
    )
    conn.execute(
        "UPDATE commitments_ledger SET target_entity = 'player' "
        "WHERE LOWER(target_entity) IN ('you') OR LOWER(target_entity) LIKE 'player:%' OR LOWER(target_entity) LIKE 'player_%'"
    )

    # 4. Canonicalize player keys in social_persons (merge player:* / player_* into 'player')
    sp_rows = conn.execute(
        "SELECT id, session_id, person_key, display_name FROM social_persons "
        "WHERE LOWER(person_key) IN ('player', 'you') OR LOWER(person_key) LIKE 'player:%' OR LOWER(person_key) LIKE 'player_%'"
    ).fetchall()
    by_sess: dict[int, list[dict]] = {}
    for r in sp_rows:
        by_sess.setdefault(int(r["session_id"]), []).append(dict(r))
    now = time.time()
    for sid, plist in by_sess.items():
        best_display = "Player"
        for item in plist:
            dn = str(item.get("display_name") or "").strip()
            if dn and not _is_legacy_player_key_val(dn):
                best_display = dn
                break
        if best_display == "Player":
            char_row = conn.execute(
                "SELECT c.name FROM characters c JOIN sessions s ON (s.character_id = c.id OR c.active_session_id = s.id) WHERE s.id = ? LIMIT 1",
                (sid,),
            ).fetchone()
            if char_row and char_row["name"]:
                best_display = str(char_row["name"]).strip()
        conn.execute(
            "DELETE FROM social_persons WHERE session_id = ? AND person_key != 'player' "
            "AND (LOWER(person_key) IN ('you') OR LOWER(person_key) LIKE 'player:%' OR LOWER(person_key) LIKE 'player_%')",
            (sid,),
        )
        conn.execute(
            """INSERT INTO social_persons (session_id, person_key, display_name, origin, created_at, updated_at)
               VALUES (?, 'player', ?, 'player', ?, ?)
               ON CONFLICT(session_id, person_key) DO UPDATE SET display_name = excluded.display_name, updated_at = excluded.updated_at""",
            (sid, best_display, now, now),
        )

    # 5. Canonicalize player keys in social_ties (rewrite & deduplicate active ties)
    tie_rows = conn.execute(
        "SELECT * FROM social_ties "
        "WHERE LOWER(person_a_key) IN ('you') OR LOWER(person_a_key) LIKE 'player:%' OR LOWER(person_a_key) LIKE 'player_%' "
        "   OR LOWER(person_b_key) IN ('you') OR LOWER(person_b_key) LIKE 'player:%' OR LOWER(person_b_key) LIKE 'player_%'"
    ).fetchall()
    for tr in tie_rows:
        td = dict(tr)
        tid = td["id"]
        sid = td["session_id"]
        ak = "player" if _is_legacy_player_key_val(td["person_a_key"]) else td["person_a_key"]
        bk = "player" if _is_legacy_player_key_val(td["person_b_key"]) else td["person_b_key"]
        if ak == bk:
            conn.execute("DELETE FROM social_ties WHERE id = ?", (tid,))
            continue
        if not td.get("is_directed") and ak > bk:
            ak, bk = bk, ak
        if td.get("status") == "active":
            dup = conn.execute(
                "SELECT id FROM social_ties WHERE session_id = ? AND person_a_key = ? AND person_b_key = ? AND tie_type = ? AND status = 'active' AND id != ?",
                (sid, ak, bk, td["tie_type"], tid),
            ).fetchone()
            if dup:
                conn.execute("DELETE FROM social_ties WHERE id = ?", (tid,))
                continue
        conn.execute(
            "UPDATE social_ties SET person_a_key = ?, person_b_key = ? WHERE id = ?",
            (ak, bk, tid),
        )

    # 6. Canonicalize intimate_events player & numeric contact IDs
    conn.execute(
        "UPDATE intimate_events SET partner_id = 'player' "
        "WHERE partner_id IN ('0', 'you') OR LOWER(partner_id) LIKE 'player:%' OR LOWER(partner_id) LIKE 'player_%'"
    )
    ie_rows = conn.execute("SELECT id, session_id, character_id, partner_id FROM intimate_events").fetchall()
    for ier in ie_rows:
        cid_str = str(ier["character_id"] or "")
        pid_str = str(ier["partner_id"] or "")
        new_cid = cid_str
        new_pid = pid_str
        if cid_str.isdigit():
            crow = conn.execute("SELECT npc_id FROM contacts WHERE session_id = ? AND id = ?", (ier["session_id"], int(cid_str))).fetchone()
            if crow and crow["npc_id"]:
                new_cid = crow["npc_id"]
        if pid_str.isdigit() and pid_str != "0":
            prow = conn.execute("SELECT npc_id FROM contacts WHERE session_id = ? AND id = ?", (ier["session_id"], int(pid_str))).fetchone()
            if prow and prow["npc_id"]:
                new_pid = prow["npc_id"]
        if new_cid != cid_str or new_pid != pid_str:
            conn.execute("UPDATE intimate_events SET character_id = ?, partner_id = ? WHERE id = ?", (new_cid, new_pid, ier["id"]))

    # 7. Populate contacts.household_role accurately using full name matching
    hh_contacts = conn.execute(
        "SELECT c.id, c.name, h.father_json, h.mother_json FROM contacts c JOIN households h ON c.household_id = h.id"
    ).fetchall()
    for hc in hh_contacts:
        cname = re.sub(r"\s*\(née\s+[^)]+\)", "", str(hc["name"] or ""), flags=re.IGNORECASE).strip().lower()
        role_val = "child"
        try:
            f_obj = json.loads(hc["father_json"] or "{}")
            m_obj = json.loads(hc["mother_json"] or "{}")
            fname = re.sub(r"\s*\(née\s+[^)]+\)", "", str(f_obj.get("name") or ""), flags=re.IGNORECASE).strip().lower()
            mname = re.sub(r"\s*\(née\s+[^)]+\)", "", str(m_obj.get("name") or ""), flags=re.IGNORECASE).strip().lower()
            if fname and cname == fname:
                role_val = "father"
            elif mname and cname == mname:
                role_val = "mother"
        except Exception:
            pass
        conn.execute("UPDATE contacts SET household_role = ? WHERE id = ?", (role_val, hc["id"]))

    # 8. Migrate any remaining actor state from sessions.physical_state_json into actor_physical_states/actor_garments
    # and strip legacy "actors" key from sessions.physical_state_json (keeping only room-level scene metadata)
    try:
        import mechanics.characters.physical_state as ps
        sess_rows = conn.execute(
            "SELECT id, physical_state_json FROM sessions WHERE physical_state_json IS NOT NULL AND physical_state_json != '' AND physical_state_json != '{}'"
        ).fetchall()
        for sr in sess_rows:
            sid = int(sr["id"])
            try:
                p_data = json.loads(sr["physical_state_json"])
            except Exception:
                continue
            if not isinstance(p_data, dict):
                continue
            if p_data.get("actors"):
                cnt_r = conn.execute("SELECT COUNT(*) FROM actor_physical_states WHERE session_id = ?", (sid,)).fetchone()
                if not cnt_r or cnt_r[0] == 0:
                    ps.sync_state_dict_to_db(sid, p_data, conn=conn)
                scene_meta = {k: v for k, v in p_data.items() if k != "actors"}
                conn.execute(
                    "UPDATE sessions SET physical_state_json = ? WHERE id = ?",
                    (json.dumps(scene_meta), sid),
                )
    except Exception:
        pass

def _migrate_self_heal_main_area_and_roster_drift_v32(conn: sqlite3.Connection) -> None:
    """Self-heals legacy 'Main Area' location strings and drifted roster NPC gender/race across existing campaigns."""
    from mechanics.world.locations.hierarchy import (
        format_tiered_location_string,
        parse_tiered_location,
        resolve_default_sublocation,
    )

    # 1. Self-heal "Main Area" in sessions.current_location
    try:
        sess_rows = conn.execute("SELECT id, current_location FROM sessions WHERE current_location LIKE '%Main Area%'").fetchall()
        for sr in sess_rows:
            t1, t2, t3 = parse_tiered_location(sr["current_location"], session_id=sr["id"])
            new_loc = format_tiered_location_string(t1, t2, t3)
            if new_loc and new_loc != sr["current_location"]:
                conn.execute("UPDATE sessions SET current_location = ? WHERE id = ?", (new_loc, sr["id"]))
    except Exception:
        pass

    # 2. Self-heal "Main Area" in session_locations
    try:
        loc_rows = conn.execute(
            "SELECT id, session_id, zone_name, primary_name, sub_name FROM session_locations WHERE lower(sub_name) = 'main area'"
        ).fetchall()
        for lr in loc_rows:
            new_sub = resolve_default_sublocation(lr["primary_name"] or "", lr["zone_name"] or "", session_id=lr["session_id"])
            if new_sub and new_sub.strip().lower() != "main area":
                conn.execute(
                    "UPDATE session_locations SET sub_name = ? WHERE id = ?",
                    (new_sub, lr["id"]),
                )
    except Exception:
        pass

    # 3. Self-heal "Main Area" in world_nodes
    try:
        wn_rows = conn.execute(
            "SELECT id, session_id, parent_id, name FROM world_nodes WHERE lower(name) = 'main area'"
        ).fetchall()
        for wn in wn_rows:
            parent_name = ""
            if wn["parent_id"]:
                pr = conn.execute(
                    "SELECT name FROM world_nodes WHERE session_id = ? AND node_id = ?",
                    (wn["session_id"], wn["parent_id"]),
                ).fetchone()
                if pr:
                    parent_name = pr["name"] or ""
            new_name = resolve_default_sublocation(parent_name or "Facility", session_id=wn["session_id"])
            if new_name and new_name.strip().lower() != "main area":
                conn.execute("UPDATE world_nodes SET name = ? WHERE id = ?", (new_name, wn["id"]))
    except Exception:
        pass

    # 4. Self-heal drifted contacts & lorebook gender/race against canonical school_directory & anomalous_agent_roster
    try:
        sd_rows = conn.execute("SELECT session_id, name, gender, race FROM school_directory").fetchall()
        for sd in sd_rows:
            if not sd["name"]:
                continue
            sid = sd["session_id"]
            n_low = str(sd["name"]).strip().lower()
            c_gen = str(sd["gender"] or "").strip().lower()
            c_race = str(sd["race"] or "").strip()
            if c_gen and c_race:
                conn.execute(
                    "UPDATE contacts SET gender = ?, race = ? WHERE session_id = ? AND lower(name) = ?",
                    (c_gen, c_race, sid, n_low),
                )
                conn.execute(
                    "UPDATE lorebook SET gender = ?, race = ? WHERE session_id = ? AND lower(name) = ? AND lower(entity_type) = 'person'",
                    (c_gen, c_race, sid, n_low),
                )
    except Exception:
        pass

    try:
        s_rows = conn.execute(
            "SELECT id, extra_json FROM sessions WHERE extra_json LIKE '%anomalous_agent_roster%'"
        ).fetchall()
        for s_row in s_rows:
            sid = s_row["id"]
            try:
                extra_obj = json.loads(s_row["extra_json"] or "{}")
            except Exception:
                continue
            roster_entries = extra_obj.get("anomalous_agent_roster") if isinstance(extra_obj, dict) else None
            if not isinstance(roster_entries, list):
                continue
            for ar in roster_entries:
                if not isinstance(ar, dict) or not ar.get("name"):
                    continue
                n_low = str(ar["name"]).strip().lower()
                c_gen = str(ar.get("gender") or "").strip().lower()
                c_race = str(ar.get("race") or "").strip()
                if c_gen and c_race:
                    conn.execute(
                        "UPDATE contacts SET gender = ?, race = ? WHERE session_id = ? AND lower(name) = ?",
                        (c_gen, c_race, sid, n_low),
                    )
                    conn.execute(
                        "UPDATE lorebook SET gender = ?, race = ? WHERE session_id = ? AND lower(name) = ? AND lower(entity_type) = 'person'",
                        (c_gen, c_race, sid, n_low),
                    )
    except Exception:
        pass

def _migrate_phone_appointments_to_commitments(conn: sqlite3.Connection) -> int:
    """Migrates existing phone_appointments rows into the unified commitments_ledger table."""
    cursor = conn.cursor()
    tbl = cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='phone_appointments'").fetchone()
    if not tbl:
        return 0
    cols = {r[1] for r in cursor.execute("PRAGMA table_info(commitments_ledger)").fetchall()}
    has_end_day = "end_day" in cols
    rows = cursor.execute("SELECT * FROM phone_appointments").fetchall()
    migrated = 0
    now = time.time()
    for row in rows:
        d = dict(row)
        sess_id = d.get("session_id")
        npc_id = d.get("npc_id", "")
        npc_name = d.get("npc_name", "") or npc_id
        loc = d.get("rendezvous_location", "")
        node_id = d.get("target_node_id", "") or ""
        created_min = d.get("created_minute", 0) or 0
        expiry_min = d.get("expiry_minute", 0) or (created_min + 45 if created_min else 1439)
        created_at = d.get("created_at") or now
        status = d.get("status", "pending")
        if status in ("stood_up", "missed"):
            status = "flaked"

        c_key = f"rendezvous_{sess_id}_{npc_id}_{int(created_at)}"
        existing = cursor.execute(
            "SELECT id FROM commitments_ledger WHERE session_id=? AND commitment_key=?",
            (sess_id, c_key)
        ).fetchone()
        if existing:
            continue

        participants = [
            {"person_key": "player", "role": "organizer", "status": "active"},
            {"person_key": npc_id, "npc_id": npc_id, "name": npc_name, "role": "participant", "status": status}
        ]
        meta = {
            "reminder_sent": bool(d.get("reminder_sent", 0)),
            "legacy_phone_appt_id": d.get("id"),
        }
        day = (created_min // 1440) + 1 if created_min > 0 else 1
        end_day = (expiry_min // 1440) + 1 if expiry_min > 0 else day
        start_m = created_min % 1440 if created_min > 0 else 0
        end_m = expiry_min % 1440 if expiry_min > 0 else 1439
        if end_m < start_m and end_day <= day:
            end_day = day + 1
        title = f"Meetup with {npc_name}"
        desc = d.get("topic") or f"Rendezvous at {loc}"

        if has_end_day:
            cursor.execute(
                """INSERT INTO commitments_ledger (
                    session_id, commitment_key, commitment_type, source_entity, target_entity,
                    participants_json, target_location, target_node_id, scheduled_day, end_day,
                    start_minute, end_minute, deadline_turn, status, origin,
                    is_confidential, title, description, metadata_json, turn_created,
                    created_at, updated_at
                ) VALUES (?, ?, 'rendezvous', 'player', ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, 0, ?, ?)""",
                (
                    sess_id, c_key, npc_id, json.dumps(participants), loc, node_id,
                    day, end_day, start_m, end_m, status, d.get("origin") or "phone_dm",
                    d.get("is_confidential", 0), title, desc, json.dumps(meta),
                    created_at, created_at
                )
            )
        else:
            cursor.execute(
                """INSERT INTO commitments_ledger (
                    session_id, commitment_key, commitment_type, source_entity, target_entity,
                    participants_json, target_location, target_node_id, scheduled_day,
                    start_minute, end_minute, deadline_turn, status, origin,
                    is_confidential, title, description, metadata_json, turn_created,
                    created_at, updated_at
                ) VALUES (?, ?, 'rendezvous', 'player', ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, 0, ?, ?)""",
                (
                    sess_id, c_key, npc_id, json.dumps(participants), loc, node_id,
                    day, start_m, end_m, status, d.get("origin") or "phone_dm",
                    d.get("is_confidential", 0), title, desc, json.dumps(meta),
                    created_at, created_at
                )
            )
        migrated += 1
    return migrated

def _migrate_contacts_intimacy_profiles(conn: sqlite3.Connection) -> int:
    """
    Migrates existing contacts:
    1. Extracts intimacy attributes from appearance_json into intimate_profile_json.
    2. Backfills pre-game backstory rows into intimate_events table.
    3. Backfills gameplay milestone rows into intimate_events table from intimate_memories_json.
    4. Computes deterministic tracks and caches them in intimate_profile_json['tracks'].
    5. Cleans up appearance_json so it only contains physical traits.
    """
    import hashlib
    from mechanics.intimacy.ledger import (
        record_intimate_event,
        compute_intimate_tracks_from_ledger,
    )
    from mechanics.intimacy.generation import (
        generate_past_intimate_history,
        persist_generated_past_history
    )
    from mechanics.intimacy.formatting import is_romantic_milestone_str

    rows = conn.execute("SELECT * FROM contacts").fetchall()
    migrated_count = 0

    for r in rows:
        d = dict(r)
        sess_id = d["session_id"]
        char_ref = str(d.get("npc_id") or d["id"])
        c_name = d.get("name") or "Unknown"
        c_gender = d.get("gender") or ""
        c_race = d.get("race") or "human"

        try:
            app = json.loads(d.get("appearance_json") or "{}")
        except Exception:
            app = {}

        try:
            prof = json.loads(d.get("intimate_profile_json") or "{}")
        except Exception:
            prof = {}

        try:
            mems = json.loads(d.get("intimate_memories_json") or "[]")
        except Exception:
            mems = []

        intimate_keys = (
            "sensitive_spots", "turn_ons", "turn_offs", "fetishes", "desires_and_kinks",
            "combined_turn_ons", "act_likes", "act_dislikes", "favorite_acts", "disliked_acts",
            "intimate_demeanor", "intimate_dynamic", "erotic_openness", "undergarments",
            "bra", "underwear", "predetermined_intercourse", "had_first_time_with_player",
            "intercourse_experience", "oral_experience", "manual_experience", "anal_experience",
            "intimate_revealed", "intercourse_revealed", "oral_revealed", "manual_revealed",
            "anal_revealed", "sensitive_spots_revealed", "turn_ons_revealed", "turn_offs_revealed",
            "fetishes_revealed", "act_preferences_revealed", "underwear_revealed",
            "demeanor_revealed", "dynamic_revealed", "openness_revealed", "all_revealed"
        )

        # Read experience & openness before modifying app
        cur_i = prof.get("intercourse_experience") or app.get("intercourse_experience") or "virgin"
        cur_o = prof.get("oral_experience") or app.get("oral_experience") or "inexperienced"
        cur_m = prof.get("manual_experience") or app.get("manual_experience") or "inexperienced"
        cur_a = prof.get("anal_experience") or app.get("anal_experience") or "inexperienced"
        openness = prof.get("erotic_openness") or prof.get("openness") or app.get("erotic_openness") or app.get("openness") or "moderate"

        for k in intimate_keys:
            if k in app and k not in prof:
                prof[k] = app[k]
        if "erotic_openness" not in prof and app.get("openness") not in (None, ""):
            prof["erotic_openness"] = app["openness"]

        disc_flags = prof.get("disclosure_flags", {})
        for k in intimate_keys:
            if k.endswith("_revealed"):
                disc_flags[k] = bool(prof.get(k, False))
        prof["disclosure_flags"] = disc_flags

        if "undergarments" not in prof or not isinstance(prof.get("undergarments"), dict):
            if prof.get("bra") or prof.get("underwear"):
                prof["undergarments"] = {
                    "bra": prof.get("bra", ""),
                    "underwear": prof.get("underwear", "")
                }

        # Gather any legacy past history memories
        past_memories = [m for m in mems if isinstance(m, str) and m.strip().startswith("Past History:")]
        if not past_memories and app.get("past_intimate_history"):
            past_memories.append(str(app.get("past_intimate_history")))
        if isinstance(app.get("past_intimate_entries"), list):
            for pe in app["past_intimate_entries"]:
                if pe and pe not in past_memories:
                    past_memories.append(str(pe))

        # Clean physical appearance dict
        for k in intimate_keys:
            app.pop(k, None)
        for k in ("intercourse_experience", "oral_experience", "manual_experience", "anal_experience",
                  "past_intimate_history", "past_intimate_entries", "intimate_memories"):
            app.pop(k, None)

        # Check existing events
        ev_count = conn.execute(
            "SELECT COUNT(*) as cnt FROM intimate_events WHERE session_id = ? AND character_id = ?",
            (sess_id, char_ref)
        ).fetchone()
        has_events = ev_count and ev_count["cnt"] > 0

        if not has_events:
            events_created = 0
            if past_memories:
                from mechanics.intimacy.ledger import parse_past_history_entry_to_events
                for pm in past_memories:
                    parsed_evs = parse_past_history_entry_to_events(pm, char_gender=c_gender)
                    for pev in parsed_evs:
                        record_intimate_event(
                            session_id=sess_id,
                            character_id=char_ref,
                            partner_name=pev.get("partner_name", "Past Partner"),
                            act_type=pev.get("act_type", "intercourse"),
                            direction=pev.get("direction", "mutual"),
                            partner_id=None,
                            partner_role=pev.get("partner_role", "Former Classmate"),
                            turn_number=0,
                            event_origin="past_history",
                            is_physical=bool(pev.get("is_physical", True)),
                            count=pev.get("count", 1),
                            climax_count=0,
                            is_secret_affair=bool(pev.get("is_secret_affair", False)),
                            narrative_summary=pm,
                            character_gender=c_gender,
                            conn=conn
                        )
                        events_created += 1

            seed_str = f"{c_name}_{c_race}_{sess_id}".encode("utf-8")
            h_val = int(hashlib.md5(seed_str).hexdigest(), 16)

            if events_created == 0 and (cur_i == "non_virgin" or cur_o != "inexperienced" or cur_m != "inexperienced" or cur_a != "inexperienced"):
                past_hist = generate_past_intimate_history(
                    hash_val=h_val,
                    race=c_race,
                    gender=c_gender,
                    openness=openness,
                    intercourse=cur_i,
                    oral=cur_o,
                    manual=cur_m,
                    anal=cur_a
                )
                if past_hist:
                    persist_generated_past_history(
                        session_id=sess_id,
                        character_id=char_ref,
                        history_dict=past_hist,
                        character_gender=c_gender,
                        conn=conn
                    )

            # Backfill any gameplay milestone memories
            for m in mems:
                m_str = str(m).strip() if m else ""
                if not m_str or m_str.startswith("Past History:"):
                    continue
                if is_romantic_milestone_str(m_str):
                    low = m_str.lower()
                    act = "kiss"
                    dirn = "mutual"
                    if "intercourse" in low or "intimate night" in low:
                        act = "intercourse"
                    elif "oral" in low:
                        act = "oral"
                        dirn = "receive" if "received" in low else ("give" if "provided" in low or "performed" in low else "mutual")
                    elif "manual" in low or "handjob" in low or "fingered" in low:
                        act = "manual"
                        dirn = "receive" if "received" in low else ("give" if "stimulated" in low or "gave" in low else "mutual")
                    elif "anal" in low:
                        act = "anal"
                        dirn = "receive" if "received" in low else "give"
                    elif "confess" in low:
                        act = "confession"
                    elif "date" in low:
                        act = "date"

                    record_intimate_event(
                        session_id=sess_id,
                        character_id=char_ref,
                        partner_name="Player",
                        act_type=act,
                        direction=dirn,
                        partner_id="player",
                        partner_role="Player",
                        turn_number=1,
                        event_origin="gameplay",
                        is_physical=(act in ("intercourse", "oral", "manual", "anal", "kiss")),
                        narrative_summary=m_str,
                        character_gender=c_gender,
                        partner_gender="unknown",
                        conn=conn
                    )

        ev_rows = conn.execute(
            "SELECT * FROM intimate_events WHERE session_id = ? AND character_id = ? AND is_physical = 1",
            (sess_id, char_ref)
        ).fetchall()
        tracks = compute_intimate_tracks_from_ledger([dict(er) for er in ev_rows])
        prof["tracks"] = tracks

        conn.execute(
            """UPDATE contacts
               SET appearance_json = ?, intimate_profile_json = ?
               WHERE id = ?""",
            (json.dumps(app), json.dumps(prof), d["id"])
        )
        migrated_count += 1

    return migrated_count


def _migrate_world_edges_propagation_v65(
    conn: sqlite3.Connection,
    session_id: int | None = None,
    *,
    only_null_or_empty: bool = False,
) -> int:
    """Idempotently backfills `sound_transmission` and `has_sightline` on `world_edges` from `edge_type`."""
    has_tbl = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='world_edges' LIMIT 1"
    ).fetchone()
    if not has_tbl:
        return 0
    cols = {
        (r["name"] if isinstance(r, sqlite3.Row) else r[1])
        for r in conn.execute("PRAGMA table_info(world_edges)").fetchall()
    }
    if "sound_transmission" not in cols or "has_sightline" not in cols:
        return 0

    norm_expr = "LOWER(REPLACE(REPLACE(TRIM(COALESCE(edge_type, '')), '-', '_'), ' ', '_'))"
    unset_expr = (
        "(sound_transmission IS NULL OR TRIM(sound_transmission) = '' OR has_sightline IS NULL)"
        if only_null_or_empty
        else (
            "(sound_transmission IS NULL OR TRIM(sound_transmission) = '' "
            "OR (LOWER(TRIM(sound_transmission)) = 'muffled' AND COALESCE(has_sightline, 0) = 0))"
        )
    )
    sess_clause = " AND session_id = ?" if session_id is not None else ""
    sess_params: tuple[int, ...] = (int(session_id),) if session_id is not None else ()

    blocked_types = (
        "'portal','planar_portal','dimensional_rift','ftl_jump','shuttle_route',"
        "'leyline_spirit_passage','transit_hub','transit','cross_zone',"
        "'soundproof','soundproof_door','airlock','blast_door'"
    )
    open_sight_types = "'archway','courtyard','pathway','glass_partition','glass','open_arch'"
    open_blind_types = "'hallway','internal','stairs','stairwell','corridor'"

    updated = 0
    cur = conn.execute(
        f"""UPDATE world_edges
            SET sound_transmission = 'blocked', has_sightline = 0
            WHERE {unset_expr}
              AND ({norm_expr} IN ({blocked_types})
                   OR {norm_expr} LIKE '%portal%'
                   OR {norm_expr} LIKE '%rift%'
                   OR {norm_expr} LIKE '%soundproof%'
                   OR {norm_expr} LIKE '%leyline%'
                   OR {norm_expr} LIKE '%transit_hub%')
              {sess_clause}""",
        sess_params,
    )
    updated += int(cur.rowcount or 0)

    cur = conn.execute(
        f"""UPDATE world_edges
            SET sound_transmission = 'open', has_sightline = 1
            WHERE {unset_expr}
              AND {norm_expr} IN ({open_sight_types})
              {sess_clause}""",
        sess_params,
    )
    updated += int(cur.rowcount or 0)

    cur = conn.execute(
        f"""UPDATE world_edges
            SET sound_transmission = 'open', has_sightline = 0
            WHERE {unset_expr}
              AND {norm_expr} IN ({open_blind_types})
              {sess_clause}""",
        sess_params,
    )
    updated += int(cur.rowcount or 0)

    cur = conn.execute(
        f"""UPDATE world_edges
            SET sound_transmission = CASE
                    WHEN LOWER(TRIM(COALESCE(sound_transmission, ''))) IN ('open', 'muffled', 'blocked')
                        THEN LOWER(TRIM(sound_transmission))
                    ELSE 'muffled'
                END,
                has_sightline = COALESCE(has_sightline, 0)
            WHERE (sound_transmission IS NULL
                   OR TRIM(sound_transmission) = ''
                   OR LOWER(TRIM(sound_transmission)) NOT IN ('open', 'muffled', 'blocked')
                   OR has_sightline IS NULL)
              {sess_clause}""",
        sess_params,
    )
    updated += int(cur.rowcount or 0)
    return updated


def _migrate_web_only_v4_cleanup_v66(conn: sqlite3.Connection) -> dict[str, int]:
    """Idempotently drop Discord-era tables (`discord_users`, `session_locks`) and columns (`channel_id`, `choices_style`, `combat_ui_style`)."""
    stats = {"tables_dropped": 0, "columns_dropped": 0}
    for tbl in ("discord_users", "session_locks"):
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
            (tbl,),
        ).fetchone()
        conn.execute(f"DROP TABLE IF EXISTS {tbl}")
        if exists is not None:
            stats["tables_dropped"] += 1

    drop_cols_by_table = {
        "sessions": ("channel_id", "choices_style", "combat_ui_style"),
        "user_settings": ("choices_style", "combat_ui_style"),
    }
    for tbl, drop_cols in drop_cols_by_table.items():
        cols = {
            (r["name"] if isinstance(r, sqlite3.Row) else r[1])
            for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()
        }
        for col in drop_cols:
            if col in cols:
                conn.execute(f"ALTER TABLE {tbl} DROP COLUMN {col}")
                stats["columns_dropped"] += 1
    return stats


def _migrate_drop_result_display_v67(conn: sqlite3.Connection) -> dict[str, int]:
    """Idempotently drop retired Discord-era `result_display` column from `sessions` and `user_settings`."""
    from .connection import is_in_uow

    if is_in_uow():
        raise RuntimeError("Cannot run _migrate_drop_result_display_v67 inside a UnitOfWork.")
    stats = {"columns_dropped": 0}
    for tbl in ("sessions", "user_settings"):
        cols = {
            (r["name"] if isinstance(r, sqlite3.Row) else r[1])
            for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()
        }
        if "result_display" in cols:
            conn.execute(f"ALTER TABLE {tbl} DROP COLUMN result_display")
            stats["columns_dropped"] += 1
    return stats


def _migrate_upgrade_legacy_arrival_triggers_v70(
    conn: sqlite3.Connection,
    session_id: int | None = None,
) -> dict[str, int]:
    """Idempotently upgrades legacy 'arrival' waypoint triggers to interactive triggers in DB rows and dossiers."""
    stats = {"waypoints_upgraded": 0, "dossiers_upgraded": 0}
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quest_waypoints' LIMIT 1").fetchone():
        if session_id is not None:
            cur_wp = conn.execute(
                """UPDATE quest_waypoints
                   SET completion_trigger = CASE
                       WHEN TRIM(COALESCE(target_npc, '')) != '' THEN 'talk_to_npc'
                       ELSE 'action'
                   END
                   WHERE session_id = ?
                     AND LOWER(COALESCE(completion_trigger, '')) = 'arrival'
                     AND LOWER(COALESCE(status, '')) IN ('active', 'locked')""",
                (int(session_id),),
            )
        else:
            cur_wp = conn.execute(
                """UPDATE quest_waypoints
                   SET completion_trigger = CASE
                       WHEN TRIM(COALESCE(target_npc, '')) != '' THEN 'talk_to_npc'
                       ELSE 'action'
                   END
                   WHERE LOWER(COALESCE(completion_trigger, '')) = 'arrival'
                     AND LOWER(COALESCE(status, '')) IN ('active', 'locked')"""
            )
        stats["waypoints_upgraded"] = int(cur_wp.rowcount or 0)

    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quest_dossiers' LIMIT 1").fetchone():
        if session_id is not None:
            d_rows = conn.execute(
                "SELECT id, climax_spec_json FROM quest_dossiers WHERE session_id = ? AND climax_spec_json LIKE '%arrival%'",
                (int(session_id),),
            ).fetchall()
        else:
            d_rows = conn.execute(
                "SELECT id, climax_spec_json FROM quest_dossiers WHERE climax_spec_json LIKE '%arrival%'"
            ).fetchall()
        for dr in d_rows:
            did = dr["id"] if isinstance(dr, sqlite3.Row) else dr[0]
            raw_clx = dr["climax_spec_json"] if isinstance(dr, sqlite3.Row) else dr[1]
            if not raw_clx:
                continue
            try:
                clx = json.loads(raw_clx) if isinstance(raw_clx, str) else raw_clx
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if not isinstance(clx, dict):
                continue
            changed = False
            for st in (clx.get("main_stages") or []):
                if isinstance(st, dict) and str(st.get("completion_trigger") or "").strip().lower() == "arrival":
                    st["completion_trigger"] = "talk_to_npc" if str(st.get("target_npc") or "").strip() else "action"
                    changed = True
            if changed:
                conn.execute(
                    "UPDATE quest_dossiers SET climax_spec_json = ? WHERE id = ?",
                    (json.dumps(clx, ensure_ascii=False), did),
                )
                stats["dossiers_upgraded"] += 1
    return stats


_INV_ENVELOPE_PREFIXES: tuple[str, ...] = (
    "[ITEM_JSON]",
    "[GEAR_JSON]",
    "[CONSUMABLE_JSON]",
    "[SPELLBOOK_JSON]",
)


def _parse_inv_effect_envelope(raw_effect: Any) -> tuple[str, dict[str, Any] | None]:
    text = str(raw_effect or "")
    stripped = text.strip()
    for prefix in _INV_ENVELOPE_PREFIXES:
        if stripped.startswith(prefix):
            payload = stripped[len(prefix):].strip()
            try:
                loaded = json.loads(payload)
                if isinstance(loaded, dict):
                    return prefix, loaded
            except (TypeError, ValueError, json.JSONDecodeError):
                return prefix, None
            return prefix, None
    return "", None


def _row_val(row: Any, col: str, idx: int, default: Any = None) -> Any:
    if isinstance(row, sqlite3.Row):
        return row[col] if col in row.keys() else default
    if isinstance(row, Mapping):
        return row.get(col, default)
    return row[idx] if idx < len(row) else default


def _remap_and_deduplicate_inventory_rows(
    rows: Sequence[Mapping[str, Any]],
    resolve_context_fn: Callable[[Mapping[str, Any]], tuple[str, str, bool]],
) -> list[dict[str, Any]]:
    """Remap legacy/canonical inventory rows to 18 slots and deduplicate collisions (highest id wins)."""
    from mechanics.items.equipment.slots import migrate_legacy_slot_for_item

    remapped: list[dict[str, Any]] = []
    for list_idx, raw_row in enumerate(rows):
        row = dict(raw_row)
        scenario, gender, is_child = resolve_context_fn(row)
        orig_equipped = 1 if row.get("equipped") else 0
        db_slot = str(row.get("slot") or "").strip()
        raw_effect = str(row.get("effect") or "")
        prefix, env = _parse_inv_effect_envelope(raw_effect)

        new_slot: str | None = None
        new_equipped = 0
        env_slot_target: str | None = None
        env_keep_target = False

        if orig_equipped:
            probe = dict(row)
            probe.pop("effect", None)
            probe.pop("metadata", None)
            if db_slot:
                meta_copy = dict(env) if env is not None else {}
                meta_copy["slot"] = db_slot
                probe["slot"] = db_slot
                probe["metadata"] = meta_copy
            elif env is not None:
                probe["metadata"] = dict(env)
            migrated_slot, keep_equipped = migrate_legacy_slot_for_item(
                probe,
                scenario=scenario,
                gender=gender,
                is_child=is_child,
            )
            env_slot_target, env_keep_target = migrated_slot, keep_equipped
            if keep_equipped and migrated_slot:
                new_slot = migrated_slot
                new_equipped = 1
        elif env is not None:
            uprobe = dict(row)
            uprobe.pop("effect", None)
            uprobe.pop("metadata", None)
            uprobe["equipped"] = 0
            uprobe["metadata"] = dict(env)
            env_slot_target, env_keep_target = migrate_legacy_slot_for_item(
                uprobe,
                scenario=scenario,
                gender=gender,
                is_child=is_child,
            )

        new_effect = raw_effect
        effect_changed = False
        if env is not None:
            env_new = dict(env)
            raw_env_slot = str(env.get("slot") or "").strip()
            raw_env_itype = str(env.get("item_type") or "").strip()
            is_legacy_outer = (
                raw_env_slot.lower() == "outerwear"
                or raw_env_itype.lower() == "outerwear"
                or db_slot.lower() == "outerwear"
            )
            is_legacy_lingerie = (
                raw_env_slot.lower() == "lingerie"
                or db_slot.lower() == "lingerie"
                or (raw_env_itype.lower() == "lingerie" and raw_env_slot in ("", "Lingerie"))
            )
            if env_slot_target:
                env_new["slot"] = env_slot_target
                if is_legacy_outer and raw_env_itype.lower() in ("", "outerwear"):
                    env_new["item_type"] = "Clothing"
                if is_legacy_lingerie and env_slot_target == "Accessory 1":
                    env_new["item_type"] = "Accessory"
            elif not env_keep_target and (
                is_legacy_lingerie
                and raw_env_slot.lower() not in ("bra", "underwear")
            ):
                env_new["slot"] = ""
            if env_new != env:
                new_effect = f"{prefix}{json.dumps(env_new, separators=(',', ':'))}"
                effect_changed = True

        raw_id = row.get("id") if row.get("id") is not None else row.get("_orig_inventory_id")
        try:
            sort_id = int(raw_id) if raw_id is not None else -1
        except (TypeError, ValueError):
            sort_id = -1

        remapped.append({
            "row": row,
            "list_idx": list_idx,
            "sort_id": sort_id,
            "orig_equipped": orig_equipped,
            "orig_slot": db_slot if db_slot else None,
            "new_equipped": new_equipped,
            "new_slot": new_slot,
            "new_effect": new_effect,
            "effect_changed": effect_changed,
            "deduped": False,
        })

    # Deduplicate equipped collisions deterministically: highest id (tie-break: later list index) wins
    winners: dict[tuple[str, int, str], dict[str, Any]] = {}
    for entry in remapped:
        if not entry["new_equipped"] or not entry["new_slot"]:
            continue
        row = entry["row"]
        cid = row.get("character_id")
        uid = row.get("user_id")
        if cid is not None:
            owner_key = ("char", int(cid), str(entry["new_slot"]))
        elif uid is not None:
            owner_key = ("user", int(uid), str(entry["new_slot"]))
        else:
            continue
        rank = (entry["sort_id"], entry["list_idx"])
        prev = winners.get(owner_key)
        if prev is None:
            winners[owner_key] = entry
        else:
            prev_rank = (prev["sort_id"], prev["list_idx"])
            if rank > prev_rank:
                prev["new_equipped"] = 0
                prev["new_slot"] = None
                prev["deduped"] = True
                winners[owner_key] = entry
            else:
                entry["new_equipped"] = 0
                entry["new_slot"] = None
                entry["deduped"] = True

    return remapped


def _migrate_equipment_slots_v71(conn: sqlite3.Connection) -> dict[str, int]:
    """Idempotently backfill legacy inventory slots to the 18-slot roster and deduplicate collisions."""
    from mechanics.characters.rosters.origin_mode import is_child_player_profile

    stats = {"rows_scanned": 0, "slots_updated": 0, "deduped": 0, "effects_updated": 0}
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory' LIMIT 1").fetchone():
        return stats

    inv_cols = [
        str(_row_val(r, "name", 1, ""))
        for r in conn.execute("PRAGMA table_info(inventory)").fetchall()
    ]
    if not inv_cols or "id" not in inv_cols or "slot" not in inv_cols or "equipped" not in inv_cols:
        return stats

    select_cols = [c for c in ("id", "user_id", "character_id", "name", "item_type", "equipped", "effect", "slot") if c in inv_cols]
    raw_rows = conn.execute(f"SELECT {', '.join(select_cols)} FROM inventory ORDER BY id ASC").fetchall()
    if not raw_rows:
        return stats

    dict_rows: list[dict[str, Any]] = []
    for r in raw_rows:
        dict_rows.append({col: _row_val(r, col, idx) for idx, col in enumerate(select_cols)})
    stats["rows_scanned"] = len(dict_rows)

    chars_by_id: dict[int, dict[str, Any]] = {}
    active_char_by_uid: dict[int, dict[str, Any]] = {}
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='characters' LIMIT 1").fetchone():
        c_cols_all = {
            str(_row_val(r, "name", 1, ""))
            for r in conn.execute("PRAGMA table_info(characters)").fetchall()
        }
        c_cols = [c for c in ("id", "user_id", "is_active", "scenario", "gender", "active_session_id", "age_group", "appearance_json") if c in c_cols_all]
        if "id" in c_cols:
            for cr in conn.execute(f"SELECT {', '.join(c_cols)} FROM characters ORDER BY id ASC").fetchall():
                c_dict = {col: _row_val(cr, col, idx) for idx, col in enumerate(c_cols)}
                cid = c_dict.get("id")
                uid = c_dict.get("user_id")
                if cid is not None:
                    chars_by_id[int(cid)] = c_dict
                if uid is not None:
                    prev_c = active_char_by_uid.get(int(uid))
                    if prev_c is None or bool(c_dict.get("is_active")) or not bool(prev_c.get("is_active")):
                        active_char_by_uid[int(uid)] = c_dict

    sessions_by_id: dict[int, dict[str, Any]] = {}
    latest_session_by_char: dict[int, dict[str, Any]] = {}
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions' LIMIT 1").fetchone():
        s_cols_all = {
            str(_row_val(r, "name", 1, ""))
            for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
        }
        s_cols = [c for c in ("id", "character_id", "scenario", "status", "extra_json") if c in s_cols_all]
        if "id" in s_cols:
            for sr in conn.execute(f"SELECT {', '.join(s_cols)} FROM sessions ORDER BY id ASC").fetchall():
                s_raw = {col: _row_val(sr, col, idx) for idx, col in enumerate(s_cols)}
                s_dict = dict(s_raw)
                raw_extra = s_raw.get("extra_json")
                if isinstance(raw_extra, str) and raw_extra.strip().startswith("{"):
                    try:
                        ex = json.loads(raw_extra)
                        if isinstance(ex, dict):
                            for ek, ev in ex.items():
                                s_dict.setdefault(ek, ev)
                    except (TypeError, ValueError, json.JSONDecodeError):
                        pass
                sid = s_dict.get("id")
                if sid is not None:
                    sessions_by_id[int(sid)] = s_dict
                s_cid = s_dict.get("character_id")
                if s_cid is not None:
                    prev_s = latest_session_by_char.get(int(s_cid))
                    s_active = str(s_dict.get("status") or "").lower() in ("active", "waiting")
                    prev_active = bool(prev_s and str(prev_s.get("status") or "").lower() in ("active", "waiting"))
                    if prev_s is None or s_active or not prev_active:
                        latest_session_by_char[int(s_cid)] = s_dict

    def _resolve_ctx(row: Mapping[str, Any]) -> tuple[str, str, bool]:
        cid = row.get("character_id")
        uid = row.get("user_id")
        c_dict = chars_by_id.get(int(cid)) if cid is not None else None
        if c_dict is None and uid is not None:
            c_dict = active_char_by_uid.get(int(uid))
        c_dict = c_dict or {}
        s_dict: dict[str, Any] = {}
        active_sid = c_dict.get("active_session_id")
        if active_sid is not None and int(active_sid) in sessions_by_id:
            s_dict = sessions_by_id[int(active_sid)]
        elif c_dict.get("id") is not None and int(c_dict["id"]) in latest_session_by_char:
            s_dict = latest_session_by_char[int(c_dict["id"])]
        scen = str(s_dict.get("scenario") or c_dict.get("scenario") or "fantasy")
        gender = str(c_dict.get("gender") or "")
        is_child = is_child_player_profile(s_dict, c_dict)
        return scen, gender, is_child

    remapped = _remap_and_deduplicate_inventory_rows(dict_rows, _resolve_ctx)

    # Pass 1: unequip losers & disallowed rows (frees slots before winners move)
    winners_to_move: list[dict[str, Any]] = []
    effect_only_updates: list[dict[str, Any]] = []
    for entry in remapped:
        row_id = int(entry["row"]["id"])
        orig_eq = entry["orig_equipped"]
        orig_slot = entry["orig_slot"]
        new_eq = entry["new_equipped"]
        new_slot = entry["new_slot"]
        eff_changed = entry["effect_changed"]

        if entry["deduped"]:
            stats["deduped"] += 1

        if new_eq == 0:
            if orig_eq != 0 or orig_slot is not None:
                if eff_changed:
                    conn.execute(
                        "UPDATE inventory SET equipped = 0, slot = NULL, effect = ? WHERE id = ?",
                        (entry["new_effect"], row_id),
                    )
                    stats["effects_updated"] += 1
                else:
                    conn.execute(
                        "UPDATE inventory SET equipped = 0, slot = NULL WHERE id = ?",
                        (row_id,),
                    )
                stats["slots_updated"] += 1
            elif eff_changed:
                effect_only_updates.append(entry)
        else:
            if orig_eq != 1 or orig_slot != new_slot:
                winners_to_move.append(entry)
            elif eff_changed:
                effect_only_updates.append(entry)

    # Pass 2: stage winners that are already equipped in a different slot through NULL
    # (prevents IntegrityError if re-run when idx_inventory_char_equipped_slot already exists)
    for entry in winners_to_move:
        if entry["orig_equipped"] == 1 and entry["orig_slot"] is not None:
            conn.execute("UPDATE inventory SET slot = NULL WHERE id = ?", (int(entry["row"]["id"]),))

    # Pass 3: place winners into canonical slots
    for entry in winners_to_move:
        row_id = int(entry["row"]["id"])
        if entry["effect_changed"]:
            conn.execute(
                "UPDATE inventory SET equipped = 1, slot = ?, effect = ? WHERE id = ?",
                (entry["new_slot"], entry["new_effect"], row_id),
            )
            stats["effects_updated"] += 1
        else:
            conn.execute(
                "UPDATE inventory SET equipped = 1, slot = ? WHERE id = ?",
                (entry["new_slot"], row_id),
            )
        stats["slots_updated"] += 1

    # Pass 4: effect-only envelope updates (e.g. unequipped bag items)
    for entry in effect_only_updates:
        conn.execute(
            "UPDATE inventory SET effect = ? WHERE id = ?",
            (entry["new_effect"], int(entry["row"]["id"])),
        )
        stats["effects_updated"] += 1

    return stats


_V77_UNIT_EXACT_IDS: frozenset[str] = frozenset({
    "sub_agency_res_unit",
    "sub_walkup_studio",
    "sub_temple_res_cell",
    "sub_tenement_studio",
    "sub_container_bunk",
    "sub_vault_bunker",
})
_V77_UNIT_PREFIXES: tuple[str, ...] = ("sub_agency_unit_", "sub_temple_cell_")
_V77_UNIT_EXCLUDED_IDS: frozenset[str] = frozenset({
    "sub_synd_res_studio",
    "sub_cult_res_cell",
})
_V77_VALID_SOUND: frozenset[str] = frozenset({"open", "muffled", "blocked"})
_V77_MAX_ROOM_DEPTH: int = 3


def _v77_parse_state_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
    return {}


def _v77_room_depth_below_facility(nid: str, nodes_by_id: dict[str, dict[str, Any]]) -> int:
    node = nodes_by_id.get(nid)
    if not node or str(node.get("node_type") or "").upper() != "ROOM":
        return 0
    depth = 1
    visited: set[str] = {nid}
    cur = node
    while True:
        pid = str(cur.get("parent_id") or "").strip()
        if not pid or pid in visited:
            break
        visited.add(pid)
        p_node = nodes_by_id.get(pid)
        if not p_node or str(p_node.get("node_type") or "").upper() != "ROOM":
            break
        depth += 1
        cur = p_node
    return depth


def _v77_max_room_subtree_height(nid: str, children_by_parent: dict[str, list[str]]) -> int:
    max_h = 0
    stack: list[tuple[str, int, set[str]]] = [(nid, 0, {nid})]
    while stack:
        cur_id, h, path = stack.pop()
        if h > max_h:
            max_h = h
        for child_id in children_by_parent.get(cur_id, ()):
            if child_id in path:
                continue
            stack.append((child_id, h + 1, path | {child_id}))
    return max_h


def _v77_would_create_cycle(nid: str, target_parent_id: str, nodes_by_id: dict[str, dict[str, Any]]) -> bool:
    visited: set[str] = {nid}
    cur_id = target_parent_id
    while cur_id:
        if cur_id in visited:
            return True
        visited.add(cur_id)
        cur_node = nodes_by_id.get(cur_id)
        if not cur_node:
            break
        cur_id = str(cur_node.get("parent_id") or "").strip()
    return False


def migrate_recursive_room_trees_v77(
    conn: sqlite3.Connection,
    session_id: int | None = None,
) -> int:
    """Idempotently promotes valid state_json.parent_sub_id pointers to world_nodes.parent_id,
    strips parent_sub_id from state_json, ensures 1m bidirectional edges, and backfills space_role."""
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='world_nodes' LIMIT 1"
    ).fetchone():
        return 0
    wn_cols = {
        str(_row_val(r, "name", 1, ""))
        for r in conn.execute("PRAGMA table_info(world_nodes)").fetchall()
    }
    if not {"session_id", "node_id", "parent_id", "node_type", "state_json"}.issubset(wn_cols):
        return 0
    has_space_role = "space_role" in wn_cols
    has_is_enclosed = "is_enclosed" in wn_cols
    has_privacy_level = "privacy_level" in wn_cols

    has_edges = bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='world_edges' LIMIT 1"
        ).fetchone()
    )
    edge_cols: set[str] = set()
    if has_edges:
        edge_cols = {
            str(_row_val(r, "name", 1, ""))
            for r in conn.execute("PRAGMA table_info(world_edges)").fetchall()
        }
    has_edge_prop = has_edges and {"sound_transmission", "has_sightline"}.issubset(edge_cols)

    select_parts = ["session_id", "node_id", "parent_id", "node_type", "state_json"]
    if has_is_enclosed:
        select_parts.append("is_enclosed")
    if has_privacy_level:
        select_parts.append("privacy_level")
    if has_space_role:
        select_parts.append("space_role")

    if session_id is not None:
        rows = conn.execute(
            f"SELECT {', '.join(select_parts)} FROM world_nodes WHERE session_id = ? ORDER BY id ASC",
            (int(session_id),),
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT {', '.join(select_parts)} FROM world_nodes ORDER BY session_id ASC, id ASC"
        ).fetchall()
    if not rows:
        return 0

    by_session: dict[int, dict[str, dict[str, Any]]] = {}
    states_by_session: dict[int, dict[str, dict[str, Any]]] = {}
    for r in rows:
        item = {col: _row_val(r, col, idx) for idx, col in enumerate(select_parts)}
        sid = int(item["session_id"])
        nid = str(item["node_id"] or "").strip()
        if not nid:
            continue
        by_session.setdefault(sid, {})[nid] = item
        states_by_session.setdefault(sid, {})[nid] = _v77_parse_state_dict(item.get("state_json"))

    now_ts = time.time()
    changed = 0

    for sid, nodes_by_id in by_session.items():
        states_by_id = states_by_session[sid]
        children_by_parent: dict[str, list[str]] = {}
        for nid, node in nodes_by_id.items():
            if str(node.get("node_type") or "").upper() != "ROOM":
                continue
            pid = str(node.get("parent_id") or "").strip()
            if pid:
                children_by_parent.setdefault(pid, []).append(nid)

        # Pass 1: Promote valid state_json.parent_sub_id -> real parent_id and ensure 1m edges
        for nid, node in nodes_by_id.items():
            if str(node.get("node_type") or "").upper() != "ROOM":
                continue
            st = states_by_id[nid]
            target_parent = str(st.get("parent_sub_id") or "").strip()
            if not target_parent:
                continue
            if target_parent == nid:
                continue
            p_node = nodes_by_id.get(target_parent)
            if not p_node or str(p_node.get("node_type") or "").upper() != "ROOM":
                continue
            old_parent = str(node.get("parent_id") or "").strip()
            if old_parent != target_parent:
                if _v77_would_create_cycle(nid, target_parent, nodes_by_id):
                    continue
                target_depth = _v77_room_depth_below_facility(target_parent, nodes_by_id)
                subtree_h = _v77_max_room_subtree_height(nid, children_by_parent)
                if target_depth + 1 + subtree_h > _V77_MAX_ROOM_DEPTH:
                    continue
                if old_parent and old_parent in children_by_parent:
                    children_by_parent[old_parent] = [
                        c for c in children_by_parent[old_parent] if c != nid
                    ]
                children_by_parent.setdefault(target_parent, []).append(nid)
                node["parent_id"] = target_parent

            st.pop("parent_sub_id", None)
            conn.execute(
                "UPDATE world_nodes SET parent_id = ?, state_json = ? WHERE session_id = ? AND node_id = ?",
                (target_parent, json.dumps(st), sid, nid),
            )
            changed += 1

            if has_edges:
                raw_enc = node.get("is_enclosed") if has_is_enclosed else 1
                is_enc = int(raw_enc if raw_enc is not None else 1)
                raw_priv = str(
                    (node.get("privacy_level") if has_privacy_level else "")
                    or st.get("privacy_level")
                    or ""
                ).strip().lower()
                is_alcove_edge = (is_enc == 0) and (bool(st.get("is_discreet")) or raw_priv == "semi_private")
                edge_type = "alcove_threshold" if is_alcove_edge else "door"
                raw_st_sound = str(st.get("sound_transmission") or "").strip().lower()
                sound_tx = (
                    raw_st_sound
                    if raw_st_sound in _V77_VALID_SOUND
                    else ("open" if is_alcove_edge else "muffled")
                )
                for src, dst in ((target_parent, nid), (nid, target_parent)):
                    exists = conn.execute(
                        "SELECT 1 FROM world_edges WHERE session_id = ? AND from_node_id = ? AND to_node_id = ? LIMIT 1",
                        (sid, src, dst),
                    ).fetchone()
                    if exists:
                        continue
                    if has_edge_prop:
                        conn.execute(
                            """INSERT OR IGNORE INTO world_edges
                               (session_id, from_node_id, to_node_id, travel_minutes, edge_type,
                                is_bidirectional, created_at, sound_transmission, has_sightline)
                               VALUES (?, ?, ?, 1, ?, 1, ?, ?, 0)""",
                            (sid, src, dst, edge_type, now_ts, sound_tx),
                        )
                    else:
                        conn.execute(
                            """INSERT OR IGNORE INTO world_edges
                               (session_id, from_node_id, to_node_id, travel_minutes, edge_type,
                                is_bidirectional, created_at)
                               VALUES (?, ?, ?, 1, ?, 1, ?)""",
                            (sid, src, dst, edge_type, now_ts),
                        )

        # Pass 2: Backfill space_role for ROOM rows currently set to default 'room'
        if not has_space_role:
            continue
        for nid, node in nodes_by_id.items():
            if str(node.get("node_type") or "").upper() != "ROOM":
                continue
            cur_role = str(node.get("space_role") or "room").strip().lower()
            if cur_role and cur_role != "room":
                continue
            st = states_by_id[nid]
            st_role = str(st.get("space_role") or "").strip().lower()
            new_role = "room"
            if st_role == "wing":
                new_role = "wing"
            elif (
                nid not in _V77_UNIT_EXCLUDED_IDS
                and (
                    nid in _V77_UNIT_EXACT_IDS
                    or (nid.startswith(_V77_UNIT_PREFIXES) and "__" not in nid)
                    or bool(str(st.get("unit_template_id") or "").strip())
                )
            ):
                new_role = "unit"
            else:
                raw_enc = node.get("is_enclosed") if has_is_enclosed else 1
                is_enc = int(raw_enc if raw_enc is not None else 1)
                raw_priv = str(
                    (node.get("privacy_level") if has_privacy_level else "")
                    or st.get("privacy_level")
                    or ""
                ).strip().lower()
                if is_enc == 0 and (bool(st.get("is_discreet")) or raw_priv == "semi_private"):
                    parent_node = nodes_by_id.get(str(node.get("parent_id") or "").strip())
                    if parent_node and str(parent_node.get("node_type") or "").upper() == "ROOM":
                        new_role = "alcove"
            if new_role != "room":
                conn.execute(
                    "UPDATE world_nodes SET space_role = ? WHERE session_id = ? AND node_id = ?",
                    (new_role, sid, nid),
                )
                node["space_role"] = new_role
                changed += 1

    return changed


_migrate_recursive_room_trees_v77 = migrate_recursive_room_trees_v77


def _migrate_drop_multiplayer_coop_v85(conn: sqlite3.Connection) -> dict[str, int]:
    """Idempotently drop retired co-op `session_members` table, indexes, and 7 `sessions` co-op columns."""
    from .connection import is_in_uow

    if is_in_uow():
        raise RuntimeError("Cannot run _migrate_drop_multiplayer_coop_v85 inside a UnitOfWork.")
    stats = {"tables_dropped": 0, "columns_dropped": 0, "sessions_normalized": 0}

    has_session_members = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='session_members' LIMIT 1"
        ).fetchone()
        is not None
    )
    if has_session_members:
        cur_bf = conn.execute(
            """UPDATE sessions
               SET host_user_id = (
                   SELECT sm.user_id FROM session_members sm
                   WHERE sm.session_id = sessions.id
                   ORDER BY COALESCE(sm.joined_at, 0) ASC, sm.user_id ASC
                   LIMIT 1
               )
               WHERE host_user_id IS NULL
                 AND EXISTS (
                     SELECT 1 FROM session_members sm WHERE sm.session_id = sessions.id
                 )"""
        )
        stats["sessions_normalized"] += int(cur_bf.rowcount or 0)

    cur_wait = conn.execute(
        "UPDATE sessions SET status = 'active' WHERE LOWER(COALESCE(status, '')) = 'waiting'"
    )
    stats["sessions_normalized"] += int(cur_wait.rowcount or 0)

    conn.execute("DROP INDEX IF EXISTS idx_sessions_invite_code")
    conn.execute("DROP INDEX IF EXISTS idx_session_members_user")
    if has_session_members:
        conn.execute("DROP TABLE IF EXISTS session_members")
        stats["tables_dropped"] += 1

    s_cols = {
        str(_row_val(r, "name", 1, ""))
        for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
    }
    for col in (
        "mode",
        "capacity",
        "turn_order",
        "current_turn_index",
        "pending_picks_json",
        "invite_code",
        "is_public",
    ):
        if col in s_cols:
            conn.execute(f"ALTER TABLE sessions DROP COLUMN {col}")
            stats["columns_dropped"] += 1
    return stats


_V78_TARGET_SCENARIOS: frozenset[str] = frozenset({
    "anomalous_incursions",
    "urban_anomalies",
    "anomalous_high_school",
    "high_school_drama",
})
_V78_STATIC_MERGE_KEYS: tuple[str, ...] = (
    "allow_parent_service",
    "unit_template_id",
    "sound_transmission",
    "has_sightline",
    "is_entrance",
)
_V78_SEED_META_KEYS: tuple[str, ...] = (
    "privacy_level",
    "access_tier",
    "is_discreet",
    "is_private_intimate",
    "is_enclosed",
    "is_entrance",
    "gender_restriction",
    "grade_exclusive",
    "suite_fee",
    "nsfw_only",
    "is_hidden",
    "discovered",
    "veil_village_key",
    "veil_token_item",
    "is_anomalous",
    "is_faction_hq",
    "is_minor_club_hq",
    "has_bounty_board",
    "has_merchant_shop",
    "is_transit_hub",
    "club_tier",
    "faction_name",
    "sound_transmission",
    "has_sightline",
    "allow_parent_service",
)
_V78_MEGA_COMPLEX_IDS: frozenset[str] = frozenset({
    "loc_agency_hq",
    "loc_private_hq_1",
    "loc_private_hq_2",
    "loc_cult_sanctum_hq",
    "loc_clandestine_syndicate_hq",
    "loc_general_hospital",
    "loc_theme_park",
    "loc_eastern_temple",
    "loc_botanical_zoo",
})
_V78_OLD_PARK_THICKET_NAME = "Overgrown Willow Thicket & Secluded Bench"
_V78_NEW_PARK_THICKET_NAME = "Overgrown Bamboo & Hedgerow Thicket"


def _v78_normalize_scenario(raw: Any) -> str:
    return str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")


def _v78_table_cols(conn: sqlite3.Connection, table_name: str) -> set[str]:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (table_name,),
    ).fetchone()
    if not exists:
        return set()
    return {
        str(_row_val(r, "name", 1, ""))
        for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    }


def _v78_iter_seed_facilities(payload: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    zones: list[Any] = []
    if isinstance(payload.get("realms"), list):
        for realm in payload["realms"]:
            if isinstance(realm, Mapping) and isinstance(realm.get("zones"), list):
                zones.extend(realm["zones"])
    elif isinstance(payload.get("zones"), list):
        zones.extend(payload["zones"])
    for zone in zones:
        if not isinstance(zone, Mapping):
            continue
        zid = str(zone.get("id") or "").strip()
        for fac in zone.get("primary_locations") or []:
            if isinstance(fac, dict) and str(fac.get("id") or "").strip():
                out.append((zid, fac))
    return out


def _v78_flatten_and_order_subs(
    fac_id: str,
    fac_name: str,
    raw_subs: list[dict[str, Any]],
) -> tuple[list[tuple[str, dict[str, Any], str | None]], dict[str, str | None]]:
    """Flattens recursive seed sub_locations matching graph_seeder.py depth ordering."""
    from mechanics.world.locations.seeds import slugify_location as _slugify

    flat_entries: list[tuple[str, dict[str, Any], str | None]] = []

    def _flatten(items: list[dict[str, Any]], parent_sub_id: str | None) -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            item_copy = {k: v for k, v in item.items() if k != "sub_locations"}
            item_id = str(
                item_copy.get("id")
                or f"sub_{_slugify(fac_name)}_{_slugify(item_copy.get('name', 'room'))}"
            ).strip()
            item_copy["id"] = item_id
            nested_parent = parent_sub_id or (str(item_copy.get("parent_sub_id") or "").strip() or None)
            flat_entries.append((item_id, item_copy, nested_parent))
            nested_children = item.get("sub_locations")
            if isinstance(nested_children, list) and nested_children:
                _flatten(nested_children, item_id)

    _flatten(raw_subs, None)

    known_ids = {sid_item for sid_item, _, _ in flat_entries}
    resolved_parent: dict[str, str | None] = {}
    order_map: dict[str, int] = {}
    for idx, (s_id, _, raw_p) in enumerate(flat_entries):
        order_map.setdefault(s_id, idx)
        resolved_parent[s_id] = raw_p if (raw_p and raw_p in known_ids and raw_p != s_id) else None

    depth_map: dict[str, int] = {}

    def _depth(target_id: str) -> int:
        if target_id in depth_map:
            return depth_map[target_id]
        visiting: set[str] = set()
        chain: list[str] = []
        cur = target_id
        while cur and cur not in depth_map and cur not in visiting:
            visiting.add(cur)
            chain.append(cur)
            cur = resolved_parent.get(cur) or ""
        base = depth_map.get(cur, 0) if cur else 0
        for step_id in reversed(chain):
            base += 1
            depth_map[step_id] = base
        return depth_map.get(target_id, 1)

    for s_id, _, _ in flat_entries:
        _depth(s_id)

    ordered = sorted(flat_entries, key=lambda item: (depth_map[item[0]], order_map[item[0]]))
    return ordered, resolved_parent


def _v78_build_npc_hint_rows(
    conn: sqlite3.Connection,
    sid: int,
    nid: str,
    st: dict[str, Any],
    *,
    roster_cols: set[str],
    contact_cols: set[str],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Reads matching world_roster and contacts rows strictly on the passed conn."""
    owner_id = str(st.get("owner_npc_id") or "").strip()
    owner_name = str(st.get("owner_npc_name") or "").strip()
    roster_row: dict[str, Any] | None = None
    contact_row: dict[str, Any] | None = None

    if {"session_id", "npc_id", "name"}.issubset(roster_cols):
        r_select = [c for c in ("npc_id", "name", "role", "home_node_id", "basic_info_json") if c in roster_cols]
        r_sql = f"SELECT {', '.join(r_select)} FROM world_roster WHERE session_id = ? "
        found = None
        if "home_node_id" in roster_cols:
            found = conn.execute(r_sql + "AND home_node_id = ? LIMIT 1", (sid, nid)).fetchone()
        if found is None and owner_id:
            found = conn.execute(r_sql + "AND lower(npc_id) = lower(?) LIMIT 1", (sid, owner_id)).fetchone()
        if found is None and owner_name:
            found = conn.execute(r_sql + "AND lower(name) = lower(?) LIMIT 1", (sid, owner_name)).fetchone()
        if found is not None:
            roster_row = {col: _row_val(found, col, idx) for idx, col in enumerate(r_select)}

    if {"session_id", "npc_id", "name"}.issubset(contact_cols):
        c_select = [c for c in ("npc_id", "name", "basic_info_json", "relations_json") if c in contact_cols]
        c_sql = f"SELECT {', '.join(c_select)} FROM contacts WHERE session_id = ? "
        c_found = None
        if owner_id:
            c_found = conn.execute(c_sql + "AND lower(npc_id) = lower(?) LIMIT 1", (sid, owner_id)).fetchone()
        if c_found is None and roster_row and roster_row.get("npc_id"):
            c_found = conn.execute(c_sql + "AND lower(npc_id) = lower(?) LIMIT 1", (sid, str(roster_row["npc_id"]))).fetchone()
        if c_found is None and owner_name:
            c_found = conn.execute(c_sql + "AND lower(name) = lower(?) LIMIT 1", (sid, owner_name)).fetchone()
        if c_found is not None:
            contact_row = {col: _row_val(c_found, col, idx) for idx, col in enumerate(c_select)}
            if "relations_json" in contact_row and not contact_row.get("relations"):
                parsed_rel = _v77_parse_state_dict(contact_row.get("relations_json"))
                if parsed_rel:
                    contact_row["relations"] = parsed_rel

    if roster_row is None and contact_row is None and nid.startswith("sub_npc_res_hh_"):
        roster_row = {"shared_residence_group": nid[len("sub_npc_res_hh_"):]}

    return roster_row, contact_row


def reconcile_three_scenario_room_trees_v78(
    conn: sqlite3.Connection,
    session_id: int | None = None,
) -> dict[str, int]:
    """
    Zero-DDL Migration v78: Idempotently reconciles static room trees, wings, alcoves,
    newly authored bathrooms/kitchens/patios, edges, unlocked NPC residence units, and
    session location cursors for the three target scenarios strictly on the passed conn.
    """
    from collections import deque

    from content.data_paths import load_locations_seed_catalog
    from mechanics.world.locations.graph_seeder import (
        get_facility_contextual_sublocations,
        infer_access_tier,
        infer_curfew_window,
        infer_is_enclosed,
        infer_is_transit_hub,
        infer_node_privacy,
        is_entrance_sublocation,
    )
    from mechanics.world.locations.realms.hierarchy import format_tiered_location_in_memory
    from mechanics.world.locations.realty_catalog import (
        EXCLUDED_MULTI_ROOM_UNIT_IDS,
        resolve_single_room_unit_template_id,
    )
    from mechanics.world.locations.residence_fog import select_npc_residence_unit_template
    from mechanics.world.locations.room_tree import (
        MAX_ROOM_TREE_DEPTH,
        VALID_SPACE_ROLES,
        resolve_landing_node_id,
    )
    from mechanics.world.locations.unit_templates import ensure_unit_interior_materialized
    from ..world.world_repo import normalize_edge_propagation

    stats: dict[str, int] = {
        "nodes_inserted": 0,
        "nodes_updated": 0,
        "edges_inserted": 0,
        "edges_deleted": 0,
        "units_upgraded": 0,
        "sessions_healed": 0,
    }

    sess_cols = _v78_table_cols(conn, "sessions")
    wn_cols = _v78_table_cols(conn, "world_nodes")
    we_cols = _v78_table_cols(conn, "world_edges")
    if not {"id", "scenario", "current_node_id", "current_location"}.issubset(sess_cols):
        return stats
    if not {
        "session_id", "node_id", "parent_id", "name", "node_type", "category",
        "privacy_level", "is_enclosed", "is_transit_hub", "access_tier",
        "curfew_start_min", "curfew_end_min", "atmosphere", "is_dynamic",
        "state_json", "created_at", "space_role", "created_turn",
    }.issubset(wn_cols):
        return stats
    if not {
        "session_id", "from_node_id", "to_node_id", "travel_minutes", "edge_type",
        "is_bidirectional", "is_locked", "lock_key_item", "skill_check_type",
        "skill_check_dc", "created_at", "sound_transmission", "has_sightline",
    }.issubset(we_cols):
        return stats

    roster_cols = _v78_table_cols(conn, "world_roster")
    contact_cols = _v78_table_cols(conn, "contacts")

    if session_id is not None:
        sess_rows = conn.execute(
            "SELECT id, scenario, current_node_id, current_location FROM sessions WHERE id = ?",
            (int(session_id),),
        ).fetchall()
    else:
        sess_rows = conn.execute(
            "SELECT id, scenario, current_node_id, current_location FROM sessions ORDER BY id ASC"
        ).fetchall()
    if not sess_rows:
        return stats

    seed_catalog = load_locations_seed_catalog()
    now_ts = time.time()

    wn_select_cols = (
        "node_id", "parent_id", "name", "node_type", "category", "privacy_level",
        "is_enclosed", "is_transit_hub", "access_tier", "curfew_start_min",
        "curfew_end_min", "atmosphere", "is_dynamic", "state_json", "space_role",
        "created_turn",
    )

    for s_row in sess_rows:
        sid = int(_row_val(s_row, "id", 0))
        scen_norm = _v78_normalize_scenario(_row_val(s_row, "scenario", 1, ""))
        if scen_norm not in _V78_TARGET_SCENARIOS:
            continue
        seed_payload = seed_catalog.get(scen_norm)
        if not isinstance(seed_payload, Mapping):
            continue

        node_rows = conn.execute(
            f"SELECT {', '.join(wn_select_cols)} FROM world_nodes WHERE session_id = ? ORDER BY id ASC",
            (sid,),
        ).fetchall()
        if not node_rows:
            continue

        nodes_by_id: dict[str, dict[str, Any]] = {}
        children_by_parent: dict[str, list[str]] = {}
        for nr in node_rows:
            nd = {col: _row_val(nr, col, idx) for idx, col in enumerate(wn_select_cols)}
            nid = str(nd.get("node_id") or "").strip()
            if not nid:
                continue
            nodes_by_id[nid] = nd
            if str(nd.get("node_type") or "").upper() == "ROOM":
                pid = str(nd.get("parent_id") or "").strip()
                if pid:
                    children_by_parent.setdefault(pid, []).append(nid)

        edge_rows = conn.execute(
            "SELECT from_node_id, to_node_id FROM world_edges WHERE session_id = ?",
            (sid,),
        ).fetchall()
        edge_pairs: set[tuple[str, str]] = {
            (str(_row_val(er, "from_node_id", 0, "")), str(_row_val(er, "to_node_id", 1, "")))
            for er in edge_rows
        }
        adj: dict[str, set[str]] = {}
        for u_e, v_e in edge_pairs:
            if u_e and v_e:
                adj.setdefault(u_e, set()).add(v_e)

        def _ensure_edge(
            u: str,
            v: str,
            *,
            travel_minutes: int = 1,
            edge_type: str = "door",
            is_bidirectional: int = 1,
            is_locked: int = 0,
            lock_key_item: str = "",
            skill_check_type: str = "",
            skill_check_dc: int = 0,
            sound_transmission: str | None = None,
            has_sightline: int | bool | None = None,
        ) -> None:
            if u not in nodes_by_id or v not in nodes_by_id or u == v:
                return
            eff_sound, eff_sight = normalize_edge_propagation(
                edge_type, sound_transmission, has_sightline
            )
            bidir_flag = 1 if int(is_bidirectional) else 0
            directions = ((u, v), (v, u)) if bidir_flag else ((u, v),)
            for src, dst in directions:
                if (src, dst) in edge_pairs:
                    continue
                conn.execute(
                    """INSERT OR IGNORE INTO world_edges
                       (session_id, from_node_id, to_node_id, travel_minutes, edge_type,
                        is_bidirectional, is_locked, lock_key_item, skill_check_type,
                        skill_check_dc, created_at, sound_transmission, has_sightline)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        sid,
                        src,
                        dst,
                        max(1, int(travel_minutes or 1)),
                        str(edge_type or "door"),
                        bidir_flag,
                        1 if int(is_locked) else 0,
                        str(lock_key_item or ""),
                        str(skill_check_type or ""),
                        int(skill_check_dc or 0),
                        now_ts,
                        eff_sound,
                        eff_sight,
                    ),
                )
                edge_pairs.add((src, dst))
                adj.setdefault(src, set()).add(dst)
                stats["edges_inserted"] += 1

        # Steps 2-4: Additive insert, non-destructive re-parent/static metadata merge, and edge reconciliation
        for seed_zone_id, primary in _v78_iter_seed_facilities(seed_payload):
            fac_id = str(primary.get("id") or "").strip()
            fac_node = nodes_by_id.get(fac_id)
            if not fac_node:
                continue
            if str(fac_node.get("node_type") or "").upper() != "FACILITY":
                continue
            if int(fac_node.get("is_dynamic") or 0) != 0:
                continue

            fac_name = str(fac_node.get("name") or primary.get("name") or fac_id)
            fac_state = _v78_parse_state_dict(fac_node.get("state_json"))
            fac_revealed = (
                fac_state.get("is_hidden") is False
                or fac_state.get("discovered") is True
                or fac_state.get("deed_owned") is True
            )
            zone_id = str(fac_node.get("parent_id") or seed_zone_id or "").strip()
            p_category = str(fac_node.get("category") or "public")
            p_privacy = str(fac_node.get("privacy_level") or "public")
            p_access = str(fac_node.get("access_tier") or "open")
            p_enclosed = int(fac_node.get("is_enclosed") if fac_node.get("is_enclosed") is not None else 1)
            p_curfew_start = fac_node.get("curfew_start_min")
            p_curfew_end = fac_node.get("curfew_end_min")

            raw_subs = primary.get("sub_locations") or []
            if not isinstance(raw_subs, list) or not raw_subs:
                continue
            subs = get_facility_contextual_sublocations(fac_name, raw_subs)
            ordered_entries, resolved_parent_sub = _v78_flatten_and_order_subs(fac_id, fac_name, subs)

            room_access_map: dict[str, str] = {}
            room_curfew_map: dict[str, tuple[int | None, int | None]] = {}
            room_role_map: dict[str, str] = {}
            room_sound_map: dict[str, str | None] = {}
            room_sight_map: dict[str, int | None] = {}
            room_locked_map: dict[str, bool] = {}
            touched_rooms: set[str] = set()
            entrance_node_id = ""
            seed_room_ids: list[str] = []

            for s_id, sub, _ in ordered_entries:
                p_sub_parent = resolved_parent_sub.get(s_id)
                raw_sub_name = str(sub.get("name") or "Main Area")
                explicit_role = str(sub.get("space_role") or "").strip().lower()
                inferred_unit_tpl = (
                    ""
                    if s_id in EXCLUDED_MULTI_ROOM_UNIT_IDS
                    else str(sub.get("unit_template_id") or resolve_single_room_unit_template_id(s_id) or "").strip()
                )
                if explicit_role in VALID_SPACE_ROLES:
                    s_space_role = explicit_role
                elif inferred_unit_tpl:
                    s_space_role = "unit"
                else:
                    s_space_role = "room"

                is_child_or_discreet = (
                    bool(p_sub_parent)
                    or s_space_role == "alcove"
                    or sub.get("privacy_level") in ("private", "semi_private")
                )
                if (sub.get("is_entrance") or is_entrance_sublocation(raw_sub_name)) and not entrance_node_id and not is_child_or_discreet:
                    entrance_node_id = s_id

                s_seed_meta = {k: sub[k] for k in _V78_SEED_META_KEYS if k in sub}
                if "privacy_level" in s_seed_meta:
                    norm_p = str(s_seed_meta["privacy_level"] or "").strip().lower()
                    if norm_p:
                        s_seed_meta["privacy_level"] = norm_p
                    else:
                        s_seed_meta.pop("privacy_level", None)
                if "access_tier" in s_seed_meta:
                    norm_a = str(s_seed_meta["access_tier"] or "").strip().lower()
                    if norm_a:
                        s_seed_meta["access_tier"] = norm_a
                    else:
                        s_seed_meta.pop("access_tier", None)
                if s_space_role != "room" or "space_role" in sub:
                    s_seed_meta["space_role"] = s_space_role
                if inferred_unit_tpl:
                    s_seed_meta["unit_template_id"] = inferred_unit_tpl

                raw_sound = str(sub.get("sound_transmission") or "").strip().lower()
                s_sound: str | None = raw_sound if raw_sound in _V77_VALID_SOUND else None
                s_sight: int | None = None
                if "has_sightline" in sub and sub["has_sightline"] is not None:
                    s_sight = int(bool(sub["has_sightline"]))

                if s_space_role == "alcove":
                    s_seed_meta.setdefault("is_discreet", True)
                    s_seed_meta.setdefault("privacy_level", "semi_private")
                    if s_sound is None:
                        n_low = raw_sub_name.lower()
                        s_sound = "muffled" if any(k in n_low for k in ("curtain", "booth", "screen")) else "open"
                    s_seed_meta["sound_transmission"] = s_sound
                    if s_sight is None:
                        s_sight = 0
                    if isinstance(sub.get("props"), list) and sub["props"]:
                        s_seed_meta["props"] = [str(pr) for pr in sub["props"] if pr]
                elif p_sub_parent and isinstance(sub.get("props"), list) and sub["props"]:
                    s_seed_meta["props"] = [str(pr) for pr in sub["props"] if pr]

                if "is_enclosed" in sub and sub["is_enclosed"] is not None:
                    s_seed_meta["is_enclosed"] = sub["is_enclosed"]
                if sub.get("is_hidden"):
                    if fac_revealed:
                        s_seed_meta["is_hidden"] = False
                        s_seed_meta["discovered"] = True
                        if fac_state.get("deed_owned") is True:
                            s_seed_meta["deed_owned"] = True
                            s_seed_meta["unlocked_permanent"] = True
                    else:
                        s_seed_meta["started_hidden"] = True

                s_effective_meta = {
                    **s_seed_meta,
                    "is_anomalous": bool(s_seed_meta.get("is_anomalous") or fac_state.get("is_anomalous")),
                }
                s_privacy = infer_node_privacy("ROOM", s_id, raw_sub_name, explicit_meta=s_seed_meta) or p_privacy
                s_access = infer_access_tier(
                    "ROOM", zone_id, s_id, raw_sub_name, p_category,
                    sub.get("access_tier", ""), explicit_meta=s_effective_meta,
                )
                if s_access == "open" and not s_effective_meta["is_anomalous"]:
                    p_sub_acc = room_access_map.get(p_sub_parent) if p_sub_parent else None
                    if p_sub_acc in ("restricted", "private"):
                        s_access = p_sub_acc
                    elif p_access in ("restricted", "private"):
                        s_access = p_access

                s_curfew_start, s_curfew_end = infer_curfew_window(
                    "ROOM", zone_id, s_id, raw_sub_name, p_category,
                    sub.get("curfew_start_min"), sub.get("curfew_end_min"),
                )
                if s_curfew_start is None and p_sub_parent and p_sub_parent in room_curfew_map:
                    s_curfew_start, s_curfew_end = room_curfew_map[p_sub_parent]
                if s_curfew_start is None and p_curfew_start is not None and not fac_id.startswith("bld_school_") and fac_id not in (
                    "loc_agency_hq", "loc_private_hq_1", "loc_private_hq_2",
                    "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq",
                ):
                    s_curfew_start, s_curfew_end = p_curfew_start, p_curfew_end

                if "is_enclosed" in s_seed_meta and s_seed_meta["is_enclosed"] is not None:
                    s_enclosed = int(bool(s_seed_meta["is_enclosed"]))
                elif s_space_role == "alcove":
                    s_enclosed = 0
                    s_seed_meta["is_enclosed"] = 0
                elif fac_id.startswith("bld_school_") or fac_id in _V78_MEGA_COMPLEX_IDS:
                    s_enclosed = infer_is_enclosed("ROOM", s_id, raw_sub_name, explicit_meta=s_seed_meta)
                else:
                    r_enc = infer_is_enclosed("ROOM", s_id, raw_sub_name, explicit_meta=s_seed_meta)
                    if r_enc == 0:
                        s_enclosed = 0
                    elif any(k in f"{s_id} {raw_sub_name}".lower() for k in ("cabin interior", "boathouse", "storage shed", "changing cabanas", "underpass")):
                        s_enclosed = 1
                    else:
                        s_enclosed = p_enclosed

                s_transit = infer_is_transit_hub("ROOM", zone_id, s_id, raw_sub_name, explicit_meta=s_seed_meta)
                room_access_map[s_id] = s_access
                room_curfew_map[s_id] = (s_curfew_start, s_curfew_end)
                room_role_map[s_id] = s_space_role
                room_sound_map[s_id] = s_sound
                room_sight_map[s_id] = s_sight
                room_locked_map[s_id] = bool(sub.get("is_locked", False))
                seed_room_ids.append(s_id)

                target_parent = p_sub_parent if (p_sub_parent and p_sub_parent in nodes_by_id) else fac_id
                existing = nodes_by_id.get(s_id)

                if existing is None:
                    sensory = str(sub.get("sensory") or sub.get("atmosphere") or "").strip()
                    state_str = json.dumps(s_seed_meta) if s_seed_meta else "{}"
                    conn.execute(
                        """INSERT OR IGNORE INTO world_nodes
                           (session_id, node_id, parent_id, name, node_type, category,
                            privacy_level, is_enclosed, is_transit_hub, access_tier,
                            curfew_start_min, curfew_end_min, atmosphere, is_dynamic,
                            state_json, created_at, space_role, created_turn)
                           VALUES (?, ?, ?, ?, 'ROOM', ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 0)""",
                        (
                            sid, s_id, target_parent, raw_sub_name, p_category,
                            s_privacy, s_enclosed, s_transit, s_access,
                            s_curfew_start, s_curfew_end, sensory,
                            state_str, now_ts, s_space_role,
                        ),
                    )
                    nodes_by_id[s_id] = {
                        "node_id": s_id,
                        "parent_id": target_parent,
                        "name": raw_sub_name,
                        "node_type": "ROOM",
                        "category": p_category,
                        "privacy_level": s_privacy,
                        "is_enclosed": s_enclosed,
                        "is_transit_hub": s_transit,
                        "access_tier": s_access,
                        "curfew_start_min": s_curfew_start,
                        "curfew_end_min": s_curfew_end,
                        "atmosphere": sensory,
                        "is_dynamic": 0,
                        "state_json": state_str,
                        "space_role": s_space_role,
                        "created_turn": 0,
                    }
                    children_by_parent.setdefault(target_parent, []).append(s_id)
                    touched_rooms.add(s_id)
                    stats["nodes_inserted"] += 1
                    continue

                # Never touch dynamic user/runtime nodes or non-ROOM records
                if int(existing.get("is_dynamic") or 0) != 0:
                    continue
                if str(existing.get("node_type") or "").upper() != "ROOM":
                    continue

                old_parent = str(existing.get("parent_id") or "").strip()
                new_parent = old_parent
                if target_parent and target_parent != old_parent and target_parent != s_id:
                    parent_node = nodes_by_id.get(target_parent)
                    if parent_node is not None and not _v77_would_create_cycle(s_id, target_parent, nodes_by_id):
                        target_depth = (
                            _v77_room_depth_below_facility(target_parent, nodes_by_id)
                            if str(parent_node.get("node_type") or "").upper() == "ROOM"
                            else 0
                        )
                        subtree_h = _v77_max_room_subtree_height(s_id, children_by_parent)
                        if target_depth + 1 + subtree_h <= MAX_ROOM_TREE_DEPTH:
                            new_parent = target_parent

                old_role = str(existing.get("space_role") or "room").strip().lower() or "room"
                old_enc = int(existing.get("is_enclosed") if existing.get("is_enclosed") is not None else 1)
                old_priv = str(existing.get("privacy_level") or "").strip().lower()
                old_access = str(existing.get("access_tier") or "").strip().lower()
                seed_priv = str(sub.get("privacy_level") or "").strip().lower()
                seed_access = str(sub.get("access_tier") or "").strip().lower()
                new_priv = seed_priv if seed_priv else old_priv
                new_access = seed_access if seed_access else old_access
                old_name = str(existing.get("name") or "")
                new_name = old_name
                if (
                    scen_norm == "high_school_drama"
                    and s_id == "sub_park_thicket"
                    and old_name.strip() == _V78_OLD_PARK_THICKET_NAME
                ):
                    new_name = _V78_NEW_PARK_THICKET_NAME

                old_st = _v77_parse_state_dict(existing.get("state_json"))
                new_st = dict(old_st)
                if "parent_sub_id" in new_st and p_sub_parent and new_parent == p_sub_parent:
                    new_st.pop("parent_sub_id", None)
                for m_key in _V78_STATIC_MERGE_KEYS:
                    if m_key in s_seed_meta:
                        new_st[m_key] = s_seed_meta[m_key]
                if seed_priv:
                    new_st["privacy_level"] = seed_priv
                if seed_access:
                    new_st["access_tier"] = seed_access
                if s_space_role != "room" or "space_role" in old_st or "space_role" in sub:
                    new_st["space_role"] = s_space_role
                if s_space_role == "alcove":
                    new_st.setdefault("is_discreet", True)
                if "suite_fee" in sub:
                    new_st.setdefault("suite_fee", sub["suite_fee"])

                if (
                    new_parent != old_parent
                    or s_space_role != old_role
                    or s_enclosed != old_enc
                    or new_priv != old_priv
                    or new_access != old_access
                    or new_name != old_name
                    or new_st != old_st
                ):
                    new_state_str = json.dumps(new_st)
                    conn.execute(
                        """UPDATE world_nodes
                           SET parent_id = ?, space_role = ?, is_enclosed = ?,
                               privacy_level = ?, access_tier = ?, name = ?, state_json = ?
                           WHERE session_id = ? AND node_id = ?""",
                        (new_parent, s_space_role, s_enclosed, new_priv, new_access, new_name, new_state_str, sid, s_id),
                    )
                    if new_parent != old_parent:
                        if old_parent in children_by_parent:
                            children_by_parent[old_parent] = [c for c in children_by_parent[old_parent] if c != s_id]
                        children_by_parent.setdefault(new_parent, []).append(s_id)
                        touched_rooms.add(s_id)
                    existing["parent_id"] = new_parent
                    existing["space_role"] = s_space_role
                    existing["is_enclosed"] = s_enclosed
                    existing["privacy_level"] = new_priv
                    existing["access_tier"] = new_access
                    existing["name"] = new_name
                    existing["state_json"] = new_state_str
                    stats["nodes_updated"] += 1

            # Resolve facility entrance node (prefer explicit non-child room)
            present_seed_rooms = [rid for rid in seed_room_ids if rid in nodes_by_id]
            if not entrance_node_id or entrance_node_id not in nodes_by_id:
                non_child = [
                    rid for rid in present_seed_rooms
                    if not resolved_parent_sub.get(rid) and room_role_map.get(rid) != "alcove"
                ]
                entrance_node_id = non_child[0] if non_child else (present_seed_rooms[0] if present_seed_rooms else "")
            if entrance_node_id:
                _ensure_edge(fac_id, entrance_node_id, travel_minutes=1, edge_type="door")

            # Wire missing seed room_edges (preserving any existing runtime edges/locks)
            for re_spec in primary.get("room_edges") or []:
                if not isinstance(re_spec, dict):
                    continue
                u = str(re_spec.get("from") or "").strip()
                v = str(re_spec.get("to") or "").strip()
                if u in nodes_by_id and v in nodes_by_id and u != v:
                    raw_locked = re_spec.get("is_locked")
                    is_lk = (1 if room_locked_map.get(v) else 0) if raw_locked is None else (1 if int(raw_locked) else 0)
                    chk_type = str(re_spec.get("skill_check_type") or "") or ("AGI" if is_lk else "")
                    chk_dc = int(re_spec.get("skill_check_dc") or 0) or (12 if is_lk else 0)
                    _ensure_edge(
                        u,
                        v,
                        travel_minutes=int(re_spec.get("travel_minutes", 2) or 2),
                        edge_type=str(re_spec.get("edge_type") or "door"),
                        is_bidirectional=int(re_spec.get("is_bidirectional", 1)),
                        is_locked=is_lk,
                        lock_key_item=str(re_spec.get("lock_key_item") or ""),
                        skill_check_type=chk_type,
                        skill_check_dc=chk_dc,
                        sound_transmission=re_spec.get("sound_transmission"),
                        has_sightline=re_spec.get("has_sightline"),
                    )

            def _child_edge_args(child_id: str) -> dict[str, Any]:
                if room_role_map.get(child_id) == "alcove":
                    return {
                        "travel_minutes": 1,
                        "edge_type": "alcove_threshold",
                        "sound_transmission": room_sound_map.get(child_id) or "open",
                        "has_sightline": 0 if room_sight_map.get(child_id) is None else room_sight_map[child_id],
                    }
                return {
                    "travel_minutes": 1,
                    "edge_type": "door",
                    "sound_transmission": room_sound_map.get(child_id),
                    "has_sightline": room_sight_map.get(child_id),
                }

            # Ensure bidirectional parent edge for every nested room/alcove & newly inserted/re-parented node
            for s_id in present_seed_rooms:
                if s_id == entrance_node_id:
                    continue
                p_sub = resolved_parent_sub.get(s_id)
                if (
                    p_sub
                    and p_sub in nodes_by_id
                    and p_sub != s_id
                    and str(nodes_by_id[s_id].get("parent_id") or "") == p_sub
                ):
                    if s_id in touched_rooms or ((p_sub, s_id) not in edge_pairs and (s_id, p_sub) not in edge_pairs):
                        ekw = _child_edge_args(s_id)
                        _ensure_edge(p_sub, s_id, **ekw)

            # Remove stale pre-branch v57 foyer-to-loft shortcut once loft is nested under auditorium stage
            if (
                fac_id == "loc_drama_club_facility"
                and "loc_backstage_loft" in nodes_by_id
                and "loc_drama_foyer" in nodes_by_id
                and "loc_auditorium_stage" in nodes_by_id
                and str(nodes_by_id["loc_backstage_loft"].get("parent_id") or "") == "loc_auditorium_stage"
            ):
                cur_del = conn.execute(
                    """DELETE FROM world_edges
                       WHERE session_id = ?
                         AND (
                             (from_node_id = 'loc_drama_foyer' AND to_node_id = 'loc_backstage_loft')
                             OR (from_node_id = 'loc_backstage_loft' AND to_node_id = 'loc_drama_foyer')
                         )""",
                    (sid,),
                )
                deleted_cnt = int(cur_del.rowcount or 0)
                if deleted_cnt > 0:
                    edge_pairs.discard(("loc_drama_foyer", "loc_backstage_loft"))
                    edge_pairs.discard(("loc_backstage_loft", "loc_drama_foyer"))
                    if "loc_drama_foyer" in adj:
                        adj["loc_drama_foyer"].discard("loc_backstage_loft")
                    if "loc_backstage_loft" in adj:
                        adj["loc_backstage_loft"].discard("loc_drama_foyer")
                    stats["edges_deleted"] += deleted_cnt

            # Ensure BFS reachability from entrance_node_id (wires newly added wings & top-level rooms)
            corridor_hub = str(primary.get("corridor_hub") or "").strip()
            if corridor_hub in nodes_by_id and entrance_node_id and corridor_hub != entrance_node_id:
                _ensure_edge(entrance_node_id, corridor_hub, travel_minutes=1, edge_type="hallway")

            if entrance_node_id and entrance_node_id in nodes_by_id:
                room_set = set(present_seed_rooms)

                def _bfs(start: str) -> set[str]:
                    seen: set[str] = {start}
                    q: deque[str] = deque([start])
                    while q:
                        cur_n = q.popleft()
                        for nb in adj.get(cur_n, ()):
                            if nb in room_set and nb not in seen:
                                seen.add(nb)
                                q.append(nb)
                    return seen

                reached = _bfs(entrance_node_id)
                fallback_hub = corridor_hub if (corridor_hub in reached and corridor_hub in room_set) else entrance_node_id
                for r_id in present_seed_rooms:
                    if r_id in reached:
                        continue
                    p_sub = resolved_parent_sub.get(r_id)
                    if (
                        p_sub
                        and p_sub in reached
                        and p_sub in nodes_by_id
                        and str(nodes_by_id[r_id].get("parent_id") or "") == p_sub
                    ):
                        _ensure_edge(p_sub, r_id, **_child_edge_args(r_id))
                    elif room_role_map.get(r_id) == "alcove":
                        _ensure_edge(fallback_hub, r_id, **_child_edge_args(r_id))
                    else:
                        _ensure_edge(fallback_hub, r_id, travel_minutes=2, edge_type="door")
                    reached = _bfs(entrance_node_id)
                    if corridor_hub in reached and corridor_hub in room_set:
                        fallback_hub = corridor_hub

        # Step 5: Upgrade unlocked single-room sub_npc_res_* homes to role-aware units (created_turn=0)
        for nid in list(nodes_by_id):
            if not nid.startswith("sub_npc_res_") or "__" in nid:
                continue
            node = nodes_by_id[nid]
            if str(node.get("node_type") or "").upper() != "ROOM":
                continue
            cur_role = str(node.get("space_role") or "room").strip().lower() or "room"
            st = _v77_parse_state_dict(node.get("state_json"))
            has_children = any(
                str(n.get("node_type") or "").upper() == "ROOM"
                for n in (nodes_by_id.get(cid) for cid in children_by_parent.get(nid, ()))
                if n is not None
            )
            if cur_role != "room" or st.get("unit_materialized") is True or has_children:
                continue
            roster_row, contact_row = _v78_build_npc_hint_rows(
                conn, sid, nid, st, roster_cols=roster_cols, contact_cols=contact_cols
            )
            tpl_id = str(st.get("unit_template_id") or "").strip() or select_npc_residence_unit_template(
                roster_row, contact_row, scen_norm
            )
            st["space_role"] = "unit"
            st["unit_template_id"] = tpl_id
            st_json = json.dumps(st)
            conn.execute(
                "UPDATE world_nodes SET space_role = 'unit', state_json = ? WHERE session_id = ? AND node_id = ?",
                (st_json, sid, nid),
            )
            node["space_role"] = "unit"
            node["state_json"] = st_json
            ensure_unit_interior_materialized(sid, nid, turn_number=0, conn=conn)
            refreshed = conn.execute(
                f"SELECT {', '.join(wn_select_cols)} FROM world_nodes WHERE session_id = ? AND (node_id = ? OR parent_id = ? OR node_id LIKE ?)",
                (sid, nid, nid, f"{nid}__%"),
            ).fetchall()
            for rr in refreshed:
                rnd = {col: _row_val(rr, col, idx) for idx, col in enumerate(wn_select_cols)}
                rnid = str(rnd.get("node_id") or "").strip()
                if rnid:
                    is_new = rnid not in nodes_by_id
                    nodes_by_id[rnid] = rnd
                    if is_new and str(rnd.get("node_type") or "").upper() == "ROOM":
                        rpid = str(rnd.get("parent_id") or "").strip()
                        if rpid:
                            children_by_parent.setdefault(rpid, []).append(rnid)
            stats["units_upgraded"] += 1

        # Step 6: Heal sessions.current_node_id & sessions.current_location
        cur_nid = str(_row_val(s_row, "current_node_id", 2, "") or "").strip()
        cur_loc = str(_row_val(s_row, "current_location", 3, "") or "")
        if cur_nid and cur_nid in nodes_by_id:
            resolved_nid = resolve_landing_node_id(cur_nid, nodes_by_id)
            resolved_loc = format_tiered_location_in_memory(resolved_nid, nodes_by_id, session_id=sid)
            if resolved_nid != cur_nid or (resolved_loc and resolved_loc != cur_loc):
                conn.execute(
                    "UPDATE sessions SET current_node_id = ?, current_location = ? WHERE id = ?",
                    (resolved_nid, resolved_loc or cur_loc, sid),
                )
                stats["sessions_healed"] += 1

    return stats


def _v78_parse_state_dict(raw: Any) -> dict[str, Any]:
    return _v77_parse_state_dict(raw)


def migrate_int_weighted_mp_v79(conn: sqlite3.Connection) -> int:
    """Idempotently backfills characters.max_mp = derive_mp(end_, int_) and preserves MP ratio."""
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='characters' LIMIT 1"
    ).fetchone():
        return 0
    char_cols = {
        str(_row_val(r, "name", 1, ""))
        for r in conn.execute("PRAGMA table_info(characters)").fetchall()
    }
    if not {"id", "end_", "int_", "mp", "max_mp"}.issubset(char_cols):
        return 0

    from content.character_data import derive_mp

    rows = conn.execute(
        "SELECT id, end_, int_, mp, max_mp FROM characters ORDER BY id ASC"
    ).fetchall()
    if not rows:
        return 0

    updated = 0
    for r in rows:
        cid = int(_row_val(r, "id", 0))
        raw_end = _row_val(r, "end_", 1)
        raw_int = _row_val(r, "int_", 2)
        end_val = int(raw_end) if raw_end is not None else 1
        int_val = int(raw_int) if raw_int is not None else 1
        new_max = derive_mp(end_val, int_val)

        raw_old_mp = _row_val(r, "mp", 3)
        raw_old_max = _row_val(r, "max_mp", 4)
        if raw_old_max is None:
            new_mp = (
                new_max
                if raw_old_mp is None
                else max(0, min(new_max, int(raw_old_mp)))
            )
        else:
            old_max = int(raw_old_max)
            old_mp = int(raw_old_mp) if raw_old_mp is not None else old_max
            if old_max == new_max and raw_old_mp is not None and 0 <= old_mp <= new_max:
                continue
            new_mp = max(0, min(new_max, round(old_mp * new_max / max(1, old_max))))

        if (
            raw_old_max is None
            or raw_old_mp is None
            or int(raw_old_max) != new_max
            or int(raw_old_mp) != new_mp
        ):
            conn.execute(
                "UPDATE characters SET max_mp = ?, mp = ? WHERE id = ?",
                (new_max, new_mp, cid),
            )
            updated += 1
    return updated


def migrate_unified_vitals_and_xp_v81(conn: sqlite3.Connection) -> int:
    """Zero-DDL Migration v81: recalibrates characters' max_hp/max_mp to unified Level+END/INT
    curves while preserving current HP/MP %, and proportionally rescales stored XP onto the brisk
    Level 1-50 curve. Callers must gate execution via `schema_migrations` version 81 so XP is
    never double-rescaled on subsequent boots."""
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='characters' LIMIT 1"
    ).fetchone():
        return 0
    char_cols = {
        str(_row_val(r, "name", 1, ""))
        for r in conn.execute("PRAGMA table_info(characters)").fetchall()
    }
    if not {"id", "end_", "int_", "hp", "max_hp"}.issubset(char_cols):
        return 0

    from mechanics.attributes import MAX_LEVEL, derive_hp, derive_mp, xp_needed_for_level

    has_level = "level" in char_cols
    has_mp = {"mp", "max_mp"}.issubset(char_cols)
    has_xp = "xp" in char_cols

    select_cols = ["id", "end_", "int_", "hp", "max_hp"]
    if has_level:
        select_cols.append("level")
    if has_mp:
        select_cols.extend(["mp", "max_mp"])
    if has_xp:
        select_cols.append("xp")

    rows = conn.execute(
        f"SELECT {', '.join(select_cols)} FROM characters ORDER BY id ASC"
    ).fetchall()
    if not rows:
        return 0

    def _safe_int(val: Any, default: int | None = None) -> int | None:
        if val is None or isinstance(val, bool):
            return default
        if isinstance(val, int):
            return val
        if isinstance(val, float):
            try:
                return int(val)
            except (ValueError, OverflowError):
                return default
        s_val = str(val).strip()
        if not s_val:
            return default
        try:
            return int(s_val)
        except ValueError:
            try:
                return int(float(s_val))
            except (TypeError, ValueError, OverflowError):
                return default

    col_idx = {col: idx for idx, col in enumerate(select_cols)}
    updated = 0
    for r in rows:
        try:
            cid = _safe_int(_row_val(r, "id", col_idx["id"]))
            if cid is None:
                logging.getLogger(__name__).warning("[migration 81] Skipping character row with invalid id")
                continue
            raw_end = _row_val(r, "end_", col_idx["end_"])
            raw_int = _row_val(r, "int_", col_idx["int_"])
            raw_level = _row_val(r, "level", col_idx["level"]) if has_level else 1

            end_val = max(1, _safe_int(raw_end, 1) or 1)
            int_val = max(1, _safe_int(raw_int, 1) or 1)
            level_val = max(1, _safe_int(raw_level, 1) or 1)

            new_max_hp = derive_hp(end_val, level_val)
            raw_old_hp = _row_val(r, "hp", col_idx["hp"])
            raw_old_max_hp = _row_val(r, "max_hp", col_idx["max_hp"])
            old_hp_parsed = _safe_int(raw_old_hp, None)
            old_max_hp_parsed = _safe_int(raw_old_max_hp, None)
            if old_hp_parsed is None:
                new_hp = new_max_hp
            else:
                old_hp = max(0, old_hp_parsed)
                if old_max_hp_parsed is None:
                    new_hp = max(1 if old_hp > 0 else 0, min(new_max_hp, old_hp))
                else:
                    old_max_hp = max(1, old_max_hp_parsed)
                    new_hp = max(
                        1 if old_hp > 0 else 0,
                        min(new_max_hp, round((old_hp / old_max_hp) * new_max_hp)),
                    )

            set_parts: list[str] = ["hp = ?", "max_hp = ?"]
            params: list[Any] = [new_hp, new_max_hp]
            changed = (
                old_hp_parsed is None
                or old_max_hp_parsed is None
                or old_hp_parsed != new_hp
                or old_max_hp_parsed != new_max_hp
            )

            if has_mp:
                new_max_mp = derive_mp(end_val, int_val, level_val)
                raw_old_mp = _row_val(r, "mp", col_idx["mp"])
                raw_old_max_mp = _row_val(r, "max_mp", col_idx["max_mp"])
                old_mp_parsed = _safe_int(raw_old_mp, None)
                old_max_mp_parsed = _safe_int(raw_old_max_mp, None)
                old_max_mp = max(0, old_max_mp_parsed) if old_max_mp_parsed is not None else 0
                if old_max_mp == 0:
                    new_mp = new_max_mp
                else:
                    old_mp = max(0, old_mp_parsed) if old_mp_parsed is not None else old_max_mp
                    new_mp = max(0, min(new_max_mp, round((old_mp / old_max_mp) * new_max_mp)))
                set_parts.extend(["mp = ?", "max_mp = ?"])
                params.extend([new_mp, new_max_mp])
                if (
                    old_mp_parsed is None
                    or old_max_mp_parsed is None
                    or old_mp_parsed != new_mp
                    or old_max_mp_parsed != new_max_mp
                ):
                    changed = True

            if has_xp:
                raw_old_xp = _row_val(r, "xp", col_idx["xp"])
                old_xp_parsed = _safe_int(raw_old_xp, None)
                old_xp = max(0, old_xp_parsed) if old_xp_parsed is not None else 0
                if level_val >= MAX_LEVEL:
                    new_xp = 0
                else:
                    old_needed = max(1, level_val * 100)
                    new_needed = xp_needed_for_level(level_val)
                    new_xp = max(0, min(new_needed - 1, round((old_xp / old_needed) * new_needed)))
                set_parts.append("xp = ?")
                params.append(new_xp)
                if old_xp_parsed is None or old_xp_parsed != new_xp:
                    changed = True

            if changed:
                params.append(cid)
                conn.execute(
                    f"UPDATE characters SET {', '.join(set_parts)} WHERE id = ?",
                    tuple(params),
                )
                updated += 1
        except (TypeError, ValueError) as exc:
            logging.getLogger(__name__).warning("[migration 81] Skipping dirty character row: %s", exc)
            continue
    return updated
