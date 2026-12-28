from __future__ import annotations

"""
db/sessions/archive_search.py — Zero-Migration Session Archive & FTS5 Search
==============================================================================
Read-only cross-domain archive search across `session_digests_fts`, bounded recent
`history_json` turns, `session_clues`, `lorebook`, `contacts`, `quests`, and `phone_messages`
while enforcing Fog-of-War visibility and participant-safe redaction hooks.
"""

import json
import logging
import re
from typing import Any, Callable

from ..core import ReadUnitOfWork

log = logging.getLogger("hikayat.db.archive_search")

_ARCHIVE_REF_TAG_RE = re.compile(r"</?ref\b[^>]*>", re.IGNORECASE)
_ARCHIVE_INTERNAL_TAG_RE = re.compile(
    r"\[(?:ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|CONSUMABLE_JSON|SECRET|GM_NOTE)[^\]]*\].*?(?=\n|$)",
    re.IGNORECASE,
)
_ARCHIVE_MAX_HISTORY_ENTRIES = 200


def _clean_archive_text(val: object) -> str:
    raw = str(val or "")
    if not raw:
        return ""
    cleaned = _ARCHIVE_REF_TAG_RE.sub("", raw)
    cleaned = _ARCHIVE_INTERNAL_TAG_RE.sub("", cleaned)
    return " ".join(cleaned.split()).strip()


def _extract_archive_snippet(
    text: str,
    query_folded: str,
    tokens: list[str],
    max_len: int = 160,
    *,
    precleaned: bool = False,
) -> str:
    clean = str(text or "") if precleaned else _clean_archive_text(text)
    if not clean:
        return ""
    if len(clean) <= max_len:
        return clean

    from mechanics.system.memory.tokenization import fold_diacritics

    folded = fold_diacritics(clean).lower()
    hit_idx = folded.find(query_folded)
    if hit_idx < 0:
        for tok in tokens:
            idx = folded.find(tok)
            if idx >= 0:
                hit_idx = idx
                break
    if hit_idx < 0:
        hit_idx = 0

    half = max_len // 2
    start = max(0, hit_idx - half)
    end = min(len(clean), start + max_len)
    if end == len(clean):
        start = max(0, end - max_len)

    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def _score_archive_match(
    fields: list[tuple[str, float]],
    query_folded: str,
    tokens: list[str],
    *,
    fts_bonus: float = 0.0,
    precleaned: bool = False,
) -> float:
    from mechanics.system.memory.tokenization import fold_diacritics

    best = 0.0
    combined_parts: list[str] = []
    for raw_text, weight in fields:
        clean = str(raw_text or "") if precleaned else _clean_archive_text(raw_text)
        if not clean:
            continue
        folded = fold_diacritics(clean).lower()
        combined_parts.append(folded)
        if query_folded and query_folded in folded:
            score = weight * 1.0
            if folded.startswith(query_folded):
                score += weight * 0.25
            best = max(best, score)
        elif tokens:
            matched_toks = sum(1 for tok in tokens if tok in folded)
            if matched_toks == len(tokens):
                best = max(best, weight * 0.72)

    if best <= 0.0 and tokens and len(combined_parts) > 1:
        combined = " ".join(combined_parts)
        if all(tok in combined for tok in tokens):
            best = 0.45

    if best <= 0.0 and fts_bonus > 0.0:
        best = fts_bonus
    elif best > 0.0 and fts_bonus > 0.0:
        best += fts_bonus
    return round(best, 4)


def search_session_archive(
    session_id: int,
    query: str,
    *,
    limit: int = 20,
    reveal_all: bool = False,
    quest_redactor: Callable[[dict[str, Any]], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Search indexed session digests (FTS5 BM25) plus history, clues, lorebook, contacts, quests, and DMs while respecting Fog of War."""
    from mechanics.social.relationships.relationships_engine import (
        collect_met_npc_names,
        is_npc_discovered_by_player,
        is_unlocked_contact,
    )
    from mechanics.system.memory.tokenization import fold_diacritics, sanitize_fts_query
    from .sessions_repo import get_session

    raw_query = str(query or "").strip()
    if len(raw_query) > 120:
        raw_query = raw_query[:120].strip()
    if not session_id or len(raw_query) < 2:
        return {"query": raw_query, "total": 0, "results": [], "grouped": {}}

    eff_limit = max(1, min(50, int(limit or 20)))
    query_folded = fold_diacritics(raw_query).lower()
    tokens = [tok for tok in query_folded.split() if tok]
    if not query_folded:
        return {"query": raw_query, "total": 0, "results": [], "grouped": {}}

    fts_query = sanitize_fts_query(raw_query)
    matches: list[dict[str, Any]] = []

    with ReadUnitOfWork() as conn:
        sess = get_session(session_id)
        if not sess:
            return {"query": raw_query, "total": 0, "results": [], "grouped": {}}

        char_id = sess.get("character_id")
        player_char_name = ""
        if char_id:
            char_row = conn.execute(
                "SELECT name FROM characters WHERE id = ?",
                (char_id,),
            ).fetchone()
            if char_row and char_row["name"]:
                player_char_name = str(char_row["name"])

        party_raw = sess.get("party_npcs") or []
        party_names: set[str] = set()
        for p in party_raw:
            p_name = p.get("name") if isinstance(p, dict) else p
            if isinstance(p_name, str) and p_name.strip():
                party_names.add(p_name.strip().lower())
        met_names = collect_met_npc_names(
            sess,
            party_npcs=party_raw if isinstance(party_raw, list) else [],
            player_char_name=player_char_name,
        )

        # Load contacts upfront so lorebook FOW checks & phone message labels reuse them cleanly.
        contact_rows = conn.execute(
            """SELECT id, npc_id, name, basic_info_json, relationship_score, track, emotional_tone, open_thread
               FROM contacts
               WHERE session_id = ?
               ORDER BY relationship_score DESC, id DESC""",
            (session_id,),
        ).fetchall()
        contacts_by_name: dict[str, dict[str, Any]] = {}
        contacts_by_npc_id: dict[str, dict[str, Any]] = {}
        parsed_contacts: list[dict[str, Any]] = []
        for row in contact_rows:
            c_dict = dict(row)
            c_name = str(c_dict.get("name") or "").strip()
            c_npc_id = str(c_dict.get("npc_id") or "").strip()
            if c_name:
                contacts_by_name[c_name.lower()] = c_dict
            if c_npc_id:
                contacts_by_npc_id[c_npc_id.lower()] = c_dict
            parsed_contacts.append(c_dict)

        # 1. FTS5 BM25 on session_digests_fts + enrichment from session_digests
        fts_ranks: dict[str, float] = {}
        if fts_query:
            try:
                fts_rows = conn.execute(
                    """SELECT bullet_text, bm25(session_digests_fts) AS rank_score
                       FROM session_digests_fts
                       WHERE session_id = ? AND session_digests_fts MATCH ?
                       ORDER BY rank_score ASC LIMIT 40""",
                    (session_id, fts_query),
                ).fetchall()
                for idx, frow in enumerate(fts_rows):
                    bt = str(frow["bullet_text"] or "").strip()
                    if bt and bt not in fts_ranks:
                        fts_ranks[bt] = 1.6 / (idx + 1)
            except Exception as exc:
                log.debug(f"Archive FTS5 match fallback triggered: {exc}")

        digest_rows = conn.execute(
            """SELECT id, turn_start, turn_end, summary_bullets_json, location_tag
               FROM session_digests
               WHERE session_id = ?
               ORDER BY turn_end DESC, id DESC
               LIMIT 100""",
            (session_id,),
        ).fetchall()
        matched_digest_bullets: set[str] = set()
        for drow in digest_rows:
            d_id = int(drow["id"])
            t_start = int(drow["turn_start"] or 0)
            t_end = int(drow["turn_end"] or t_start or 0)
            loc_tag = _clean_archive_text(drow["location_tag"])
            try:
                bullets = json.loads(drow["summary_bullets_json"] or "[]")
            except Exception:
                bullets = []
            if not isinstance(bullets, list):
                continue
            for b_idx, raw_bullet in enumerate(bullets):
                bullet = _clean_archive_text(raw_bullet)
                if not bullet:
                    continue
                fts_bonus = fts_ranks.get(str(raw_bullet or "").strip(), 0.0) or fts_ranks.get(bullet, 0.0)
                score = _score_archive_match(
                    [(bullet, 1.4), (loc_tag, 0.8)],
                    query_folded,
                    tokens,
                    fts_bonus=fts_bonus,
                    precleaned=True,
                )
                if score <= 0.0:
                    continue
                matched_digest_bullets.add(bullet)
                turn_label = f"T{t_start}–T{t_end}" if t_start and t_end and t_start != t_end else (f"T{t_end}" if t_end else "")
                title = f"{turn_label} • {loc_tag}" if (turn_label and loc_tag) else (turn_label or loc_tag or bullet[:60])
                matches.append({
                    "id": f"digest:{d_id}:{b_idx}",
                    "source_type": "digest",
                    "title": title,
                    "snippet": _extract_archive_snippet(bullet, query_folded, tokens, precleaned=True),
                    "turn_number": t_end or t_start or None,
                    "turn_start": t_start or None,
                    "turn_end": t_end or None,
                    "entity_name": None,
                    "score": score,
                    "jump_target": {
                        "kind": "history",
                        "turn_number": t_end or t_start or 1,
                        "query": raw_query,
                    },
                })

        for fts_bullet, fts_bonus in fts_ranks.items():
            clean_fb = _clean_archive_text(fts_bullet)
            if not clean_fb or clean_fb in matched_digest_bullets:
                continue
            matches.append({
                "id": f"digest:fts:{len(matches)}",
                "source_type": "digest",
                "title": clean_fb[:64],
                "snippet": _extract_archive_snippet(clean_fb, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": None,
                "score": round(fts_bonus + 0.5, 4),
                "jump_target": {"kind": "history", "turn_number": 1, "query": raw_query},
            })

        # 2. Raw turn history (`sessions.history_json`) — bounded tail (older turns indexed in FTS digests)
        history_list = sess.get("history") or []
        total_history = len(history_list)
        start_idx = max(0, total_history - _ARCHIVE_MAX_HISTORY_ENTRIES)
        action_turn = sum(
            1
            for prefix_entry in history_list[:start_idx]
            if not (isinstance(prefix_entry, dict) and prefix_entry.get("type") == "scene")
        )
        for h_idx in range(start_idx, total_history):
            entry = history_list[h_idx]
            if isinstance(entry, dict):
                is_scene = entry.get("type") == "scene"
                if not is_scene:
                    action_turn += 1
                turn_num = int(entry.get("turn_number") or entry.get("turn") or (0 if is_scene else action_turn))
                outcome_obj = entry.get("outcome") if isinstance(entry.get("outcome"), dict) else {}
                scene_title = _clean_archive_text(entry.get("scene_title") or outcome_obj.get("scene_title"))
                action_lbl = _clean_archive_text(entry.get("label") or entry.get("summary"))
                prose_text = " ".join(
                    part for part in (
                        _clean_archive_text(entry.get("outcome_narrative")),
                        _clean_archive_text(entry.get("next_narrative")),
                        _clean_archive_text(entry.get("narrative")),
                        _clean_archive_text(outcome_obj.get("outcome_narrative")),
                        _clean_archive_text(outcome_obj.get("next_narrative")),
                    )
                    if part
                )
            else:
                action_turn += 1
                turn_num = action_turn
                scene_title = ""
                action_lbl = ""
                prose_text = _clean_archive_text(entry)

            score = _score_archive_match(
                [(scene_title, 1.5), (action_lbl, 1.25), (prose_text, 1.0)],
                query_folded,
                tokens,
                precleaned=True,
            )
            if score <= 0.0:
                continue
            display_turn = turn_num if turn_num > 0 else (h_idx + 1)
            title = scene_title or action_lbl or f"Turn {display_turn}"
            snippet_src = prose_text or action_lbl or scene_title
            matches.append({
                "id": f"history:{h_idx}",
                "source_type": "history",
                "title": title,
                "snippet": _extract_archive_snippet(snippet_src, query_folded, tokens, precleaned=True),
                "turn_number": turn_num,
                "history_index": h_idx,
                "entity_name": None,
                "score": round(score + min(0.15, h_idx * 0.002), 4),
                "jump_target": {
                    "kind": "history",
                    "turn_number": turn_num,
                    "history_index": h_idx,
                    "query": raw_query,
                },
            })

        # 3. Session Clues (`session_clues`), respecting NPC discovery FOW
        clue_rows = conn.execute(
            """SELECT id, quest_id, chapter, title, lead_text, category, source_location, linked_npc, turn_created
               FROM session_clues
               WHERE session_id = ?
               ORDER BY turn_created DESC, id DESC""",
            (session_id,),
        ).fetchall()
        for crow in clue_rows:
            c_title = _clean_archive_text(crow["title"])
            c_lead = _clean_archive_text(crow["lead_text"])
            c_loc = _clean_archive_text(crow["source_location"])
            c_npc = _clean_archive_text(crow["linked_npc"])
            c_cat = _clean_archive_text(crow["category"])
            if not reveal_all and c_npc:
                clue_contact = contacts_by_name.get(c_npc.lower())
                if not is_npc_discovered_by_player(c_npc, clue_contact, met_names, party_names):
                    c_npc = ""
            clue_fields: list[tuple[str, float]] = [(c_title, 1.8), (c_lead, 1.2), (c_loc, 0.9), (c_cat, 0.7)]
            if c_npc:
                clue_fields.append((c_npc, 1.1))
            score = _score_archive_match(
                clue_fields,
                query_folded,
                tokens,
                precleaned=True,
            )
            if score <= 0.0:
                continue
            turn_created = int(crow["turn_created"] or 0) or None
            matches.append({
                "id": f"clue:{crow['id']}",
                "source_type": "clue",
                "title": c_title or c_lead[:60],
                "snippet": _extract_archive_snippet(c_lead or c_title, query_folded, tokens, precleaned=True),
                "turn_number": turn_created,
                "entity_name": c_npc or None,
                "score": score,
                "jump_target": {
                    "kind": "clue",
                    "clue_id": int(crow["id"]),
                    "quest_id": crow["quest_id"],
                },
            })

        # 4. Lorebook (`lorebook`), respecting FOW on person entities and skipping `_macro_world_state`
        lore_rows = conn.execute(
            """SELECT id, entity_type, name, description, faction, traits, motivation, mannerisms
               FROM lorebook
               WHERE session_id = ?
               ORDER BY id DESC""",
            (session_id,),
        ).fetchall()
        for lrow in lore_rows:
            ent_name = _clean_archive_text(lrow["name"])
            ent_type = str(lrow["entity_type"] or "").strip().lower()
            if not ent_name or ent_name == "_macro_world_state" or ent_name.startswith("_") or ent_type == "macro_world_state":
                continue

            if not reveal_all and ent_type in {"person", "npc", "character"}:
                contact_match = contacts_by_name.get(ent_name.lower())
                if not is_npc_discovered_by_player(ent_name, contact_match, met_names, party_names):
                    continue

            l_desc = _clean_archive_text(lrow["description"])
            l_faction = _clean_archive_text(lrow["faction"])
            fields: list[tuple[str, float]] = [(ent_name, 2.0), (l_desc, 1.1), (l_faction, 0.9)]
            if reveal_all:
                fields.extend([
                    (_clean_archive_text(lrow["traits"]), 0.8),
                    (_clean_archive_text(lrow["motivation"]), 0.7),
                    (_clean_archive_text(lrow["mannerisms"]), 0.7),
                ])

            score = _score_archive_match(fields, query_folded, tokens, precleaned=True)
            if score <= 0.0:
                continue
            matches.append({
                "id": f"lore:{lrow['id']}",
                "source_type": "lore",
                "title": ent_name,
                "snippet": _extract_archive_snippet(l_desc or l_faction or ent_name, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": ent_name,
                "score": score,
                "jump_target": {
                    "kind": "lore",
                    "name": ent_name,
                    "entity_type": ent_type,
                },
            })

        # 5. Contacts (`contacts`), strictly filtering unmet NPCs & private intimate/secret fields
        for c_dict in parsed_contacts:
            c_name = _clean_archive_text(c_dict.get("name"))
            if not c_name:
                continue
            if not reveal_all and not (
                is_unlocked_contact(
                    c_dict,
                    party_names=party_names,
                    met_in_story_names=met_names,
                    include_party=True,
                    preloaded_session=sess,
                    skip_session_lookup=True,
                )
                or is_npc_discovered_by_player(c_name, c_dict, met_names, party_names)
            ):
                continue

            try:
                basic_info = json.loads(c_dict.get("basic_info_json") or "{}")
            except Exception:
                basic_info = {}
            if not isinstance(basic_info, dict):
                basic_info = {}

            role_str = _clean_archive_text(
                basic_info.get("role") or basic_info.get("occupation") or basic_info.get("title") or ""
            )
            faction_str = _clean_archive_text(basic_info.get("faction") or basic_info.get("affiliation") or "")
            summary_str = _clean_archive_text(basic_info.get("description") or basic_info.get("summary") or "")
            open_thread = _clean_archive_text(c_dict.get("open_thread"))
            c_fields: list[tuple[str, float]] = [
                (c_name, 2.0),
                (role_str, 1.15),
                (faction_str, 0.95),
                (summary_str, 1.0),
                (open_thread, 1.05),
            ]
            score = _score_archive_match(c_fields, query_folded, tokens, precleaned=True)
            if score <= 0.0:
                continue

            snippet_src = summary_str or open_thread or " • ".join(p for p in (role_str, faction_str) if p) or c_name
            matches.append({
                "id": f"contact:{c_dict.get('id')}",
                "source_type": "contact",
                "title": c_name,
                "snippet": _extract_archive_snippet(snippet_src, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": c_name,
                "score": score,
                "jump_target": {
                    "kind": "contact",
                    "name": c_name,
                    "npc_id": str(c_dict.get("npc_id") or c_name),
                },
            })

        # 6. Quests (`quests`), omitting internal anomaly blueprints & redacting FOW secrets
        quest_rows = conn.execute(
            """SELECT id, quest_id, title, objective, status, is_story_quest, quest_notes, client_npc, client_location
               FROM quests
               WHERE session_id = ?
               ORDER BY id DESC""",
            (session_id,),
        ).fetchall()
        for qrow in quest_rows:
            q_dict = dict(qrow)
            q_status = str(q_dict.get("status") or "").strip().lower()
            if not reveal_all and q_status in {"hidden", "draft", "internal"}:
                continue
            if not reveal_all and quest_redactor is not None:
                try:
                    redacted = quest_redactor(q_dict)
                except Exception as exc:
                    log.debug(f"Archive quest redactor error: {exc}")
                    redacted = None
                if redacted is None:
                    continue
                q_dict = dict(redacted)

            q_title = _clean_archive_text(q_dict.get("title"))
            q_obj = _clean_archive_text(q_dict.get("objective"))
            q_notes = _clean_archive_text(q_dict.get("quest_notes")) if reveal_all else ""
            q_npc = _clean_archive_text(q_dict.get("client_npc"))
            q_loc = _clean_archive_text(q_dict.get("client_location")) if reveal_all else ""
            if not reveal_all and q_npc:
                q_contact = contacts_by_name.get(q_npc.lower())
                if not is_npc_discovered_by_player(q_npc, q_contact, met_names, party_names):
                    q_npc = ""

            q_fields: list[tuple[str, float]] = [(q_title, 1.8), (q_obj, 1.25)]
            if q_npc:
                q_fields.append((q_npc, 1.0))
            if reveal_all and q_notes:
                q_fields.append((q_notes, 1.0))
            if reveal_all and q_loc:
                q_fields.append((q_loc, 0.9))

            score = _score_archive_match(
                q_fields,
                query_folded,
                tokens,
                precleaned=True,
            )
            if score <= 0.0:
                continue
            q_snippet_src = q_obj or q_notes or q_title
            matches.append({
                "id": f"quest:{qrow['id']}",
                "source_type": "quest",
                "title": q_title or q_obj[:60],
                "snippet": _extract_archive_snippet(q_snippet_src, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": q_npc or None,
                "score": score,
                "jump_target": {
                    "kind": "quest",
                    "quest_id": str(q_dict.get("quest_id") or qrow["id"]),
                    "title": q_title,
                },
            })

        # 7. Phone DMs (`phone_messages`), failing closed for unlinked or unmet contacts
        msg_rows = conn.execute(
            """SELECT id, contact_npc_id, sender, message
               FROM phone_messages
               WHERE session_id = ?
               ORDER BY id DESC
               LIMIT 250""",
            (session_id,),
        ).fetchall()
        for mrow in msg_rows:
            m_sender = _clean_archive_text(mrow["sender"])
            m_body = _clean_archive_text(mrow["message"])
            c_nid = str(mrow["contact_npc_id"] or "").strip()
            linked_contact = contacts_by_npc_id.get(c_nid.lower()) or contacts_by_name.get(c_nid.lower())
            partner_name = _clean_archive_text((linked_contact or {}).get("name") or c_nid or m_sender)
            if not reveal_all:
                if not linked_contact:
                    continue
                if not (
                    is_unlocked_contact(
                        linked_contact,
                        party_names=party_names,
                        met_in_story_names=met_names,
                        include_party=True,
                        preloaded_session=sess,
                        skip_session_lookup=True,
                    )
                    or is_npc_discovered_by_player(partner_name, linked_contact, met_names, party_names)
                ):
                    continue

            score = _score_archive_match(
                [(partner_name, 1.4), (m_sender, 1.1), (m_body, 1.25)],
                query_folded,
                tokens,
                precleaned=True,
            )
            if score <= 0.0:
                continue
            matches.append({
                "id": f"message:{mrow['id']}",
                "source_type": "message",
                "title": partner_name or m_sender or "DM",
                "snippet": _extract_archive_snippet(m_body or m_sender, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": partner_name or None,
                "score": score,
                "jump_target": {
                    "kind": "message",
                    "contact_npc_id": c_nid or partner_name,
                    "message_id": int(mrow["id"]),
                },
            })

    matches.sort(
        key=lambda item: (
            -float(item.get("score") or 0.0),
            -(int(item.get("turn_number") or 0)),
            str(item.get("source_type") or ""),
            str(item.get("id") or ""),
        )
    )
    total = len(matches)
    capped = matches[:eff_limit]
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in capped:
        grouped.setdefault(item["source_type"], []).append(item)

    return {
        "query": raw_query,
        "total": total,
        "results": capped,
        "grouped": grouped,
    }
