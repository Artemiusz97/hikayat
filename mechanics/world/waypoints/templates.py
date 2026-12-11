from __future__ import annotations
"""
Waypoint templates and multi-stage fallback generators.
"""

import db

ARCHETYPE_WAYPOINT_TEMPLATES: dict[str, list[dict]] = {
    "escort": [
        {"stage_index": 1, "stage_label": "Rendezvous with your client at the meeting point", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Guide and protect your client through hazardous territory", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Safely deliver your client to the sanctuary destination", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "monster hunting": [
        {"stage_index": 1, "stage_label": "Track the creature's spoor and locate its territory", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Bypass local hazards and corner the beast at its lair", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Confront and eliminate the creature", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "extermination": [
        {"stage_index": 1, "stage_label": "Scout the infestation threshold and locate nesting signs", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Infiltrate the nesting grounds and destroy the spawn", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Eliminate the broodmaster and secure the perimeter", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "bounty hunting": [
        {"stage_index": 1, "stage_label": "Track the bounty target to their last known hideout", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Breach the hideout and cut off their escape routes", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Capture or neutralize the target", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "investigation": [
        {"stage_index": 1, "stage_label": "Inspect the scene and locate the initial leads", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Investigate anomalies and uncover the 3 key clues or evidence fragments", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Analyze the findings and secure the critical proof", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "infiltration": [
        {"stage_index": 1, "stage_label": "Scout the perimeter and identify an entry point", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Bypass security systems and slip into the inner sector", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Execute the objective inside and extract safely", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "rescue": [
        {"stage_index": 1, "stage_label": "Scout the perimeter to confirm where the captive is held", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Neutralize the guards and unlock the holding cell", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Extract the captive safely to a secure extraction point", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "gathering": [
        {"stage_index": 1, "stage_label": "Survey the resource harvest territory for rich veins", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Harvest the required rare materials from the site", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Secure and preserve the collected resources", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "alchemy": [
        {"stage_index": 1, "stage_label": "Survey the rare reagent source territory for fresh growth", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Harvest the volatile essential reagents", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Refine, brew, and stabilize the concoction at the alchemy station", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "allure": [
        {"stage_index": 1, "stage_label": "Engage your target at their usual social venue", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Engage the target and establish an intimate rapport", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Proceed with the decisive encounter", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "seduction": [
        {"stage_index": 1, "stage_label": "Approach your target at the social haunt", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Draw the target into a private setting and charm them", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Execute the seduction successfully", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "espionage": [
        {"stage_index": 1, "stage_label": "Infiltrate the intelligence contact site undetected", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Infiltrate the archives and extract the 3 classified intelligence fragments", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Retreat through the escape corridor without raising alarms", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "heist": [
        {"stage_index": 1, "stage_label": "Infiltrate the perimeter and identify vault security", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Disable the 3 security countermeasures and crack the vault", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Secure the payload and execute the escape plan", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "secret admirer": [
        {"stage_index": 1, "stage_label": "Rendezvous with the admirer to receive the discreet note and delivery instructions", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Infiltrate the recipient's location and slip the note into place undetected", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Return to the admirer or observe from the shadows to confirm the delivery", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "matchmaking": [
        {"stage_index": 1, "stage_label": "Meet with your client to learn about their crush and devise a plan", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Travel to the crush's location and orchestrate the romantic opportunity", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Facilitate their private conversation and secure a positive connection", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "romance": [
        {"stage_index": 1, "stage_label": "Meet with your contact to discuss the romantic endeavor", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Travel to the rendezvous point and prepare the romantic gesture", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Confront the moment and secure an intimate bond", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "courier": [
        {"stage_index": 1, "stage_label": "Collect the package or parcel from the sender at the pickup point", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Transport the goods safely through the area and locate the recipient", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Safely hand over the delivery and secure confirmation of receipt", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "delivery": [
        {"stage_index": 1, "stage_label": "Receive the items and delivery instructions from the client", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Navigate the route to the drop-off location and find the recipient", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Deliver the consignment safely into the recipient's hands", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "academic rescue": [
        {"stage_index": 1, "stage_label": "Meet with the struggling student to review the coursework crisis", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Relocate to the study grounds and conduct an intensive tutoring session", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Test comprehension with practice problems and finalize the study plan", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "academic": [
        {"stage_index": 1, "stage_label": "Consult with the instructor or peer regarding the academic task", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Analyze the research materials or missed syllabus coursework", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Complete and submit the finalized academic assignment", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "exam heist": [
        {"stage_index": 1, "stage_label": "Meet your co-conspirator to review the faculty layout and shift schedules", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Bypass hallway supervision and pick the lock to the examination archives", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Extract the test copies and deliver them safely to the drop point", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "gossip control": [
        {"stage_index": 1, "stage_label": "Gather details at the rumor's source on who is spreading it", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Confront the source or plant compelling counter-evidence to dispel the rumor", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Verify with your client that the gossip has subsided and reputation is restored", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "gossip": [
        {"stage_index": 1, "stage_label": "Eavesdrop on conversations at the local gathering spot to trace the rumor", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Uncover the secret truth or evidence behind the circulating rumors", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Report the verified findings back to your client", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "rumor": [
        {"stage_index": 1, "stage_label": "Follow up on the rumor lead at the designated meeting area", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Separate fact from fiction through investigation and inquiry", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Resolve the situation sparked by the rumors", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "club showdown": [
        {"stage_index": 1, "stage_label": "Rendezvous with the club representatives to assess the rival challenge", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Travel to the competition arena and represent the club in the showdown event", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Secure the decisive club victory and formalize the standing agreement", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "club": [
        {"stage_index": 1, "stage_label": "Discuss current club operations with members inside the club room", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Tackle the primary club dispute, challenge, or preparation", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Achieve the club objective and celebrate the milestone", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "campus infiltration": [
        {"stage_index": 1, "stage_label": "Scout campus security routes and check patrol blind spots near the wing", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Slip past hall monitors and security cameras into the restricted facility", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Complete the covert campus task and extract cleanly before detection", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "secure non-hostile anomalous entity": [
        {"stage_index": 1, "stage_label": "Scan the anomaly coordinates and observe the entity's temperament", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Encounter and contain the non-hostile anomalous entity alive without provoking or losing it", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Deliver the sealed containment unit to your client for vault intake", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "non-hostile": [
        {"stage_index": 1, "stage_label": "Scan the anomaly coordinates and observe the entity's temperament", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Encounter and contain the non-hostile anomalous entity alive without provoking or losing it", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Deliver the sealed containment unit to your client for vault intake", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "rift sealing": [
        {"stage_index": 1, "stage_label": "Inspect the dimensional access threshold and check rift readings", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Cross the threshold and stabilize or clear the rift core", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Return through the access point and confirm containment", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "off-world hunt": [
        {"stage_index": 1, "stage_label": "Plot a jump or transit via the starport toward the target sector", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Track and engage the quarry across the off-world sector", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Recover proof of completion and return via the orbital dock", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "abyssal purge": [
        {"stage_index": 1, "stage_label": "Probe the planar gate perimeter and survey abyssal manifestations", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Purge the hostile vanguard and break the planar anchor", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Escape back to the overworld gate before collapse", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "default": [
        {"stage_index": 1, "stage_label": "Survey the objective threshold and assess initial leads", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Investigate the site and overcome the local obstacle", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Complete and secure the objective", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
}


SCHOOL_ARCHETYPE_WAYPOINT_TEMPLATES: dict[str, list[dict]] = {
    "investigation": [
        {"stage_index": 1, "stage_label": "Inspect the disturbance site and gather initial traces", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Search for misplaced notes, discarded belongings, or witness clues", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Analyze the findings and identify who was behind the incident", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "infiltration": [
        {"stage_index": 1, "stage_label": "Check hall monitor schedules near the restricted wing", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Search quiet archives or student lockers for confidential records", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Secure the evidence and slip away before staff notice", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "diplomacy": [
        {"stage_index": 1, "stage_label": "Seek out key student witnesses and representatives", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "De-escalate tension and press for honest testimonies", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Negotiate a formal understanding or club cooperation agreement", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "academic": [
        {"stage_index": 1, "stage_label": "Consult with the instructor or study lead regarding the coursework issue", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Gather syllabus materials and review curriculum archives", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Complete the practical demonstration and submit the finalized work", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "gossip control": [
        {"stage_index": 1, "stage_label": "Trace the circulating rumors back to their campus origin", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Uncover counter-evidence or confront the student spreading rumors", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Dispel the rumors and restore your peer standing", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "club showdown": [
        {"stage_index": 1, "stage_label": "Rendezvous with club representatives to assess the rival challenge", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Represent the club in the showdown trial against your rivals", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Secure the decisive club victory and formalize terms", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "romance": [
        {"stage_index": 1, "stage_label": "Meet quietly at the rendezvous spot on campus", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Engage in genuine conversation and overcome awkward tension", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Share a meaningful moment and deepen your bond", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
}

CYBER_ARCHETYPE_WAYPOINT_TEMPLATES: dict[str, list[dict]] = {
    "investigation": [
        {"stage_index": 1, "stage_label": "Jack into the local subnet and scan for altered forensic logs", "target_location": "", "target_npc": "", "completion_trigger": "inspect_prop"},
        {"stage_index": 2, "stage_label": "Decrypt corrupted data shards and isolate biometric signatures", "target_location": "", "target_npc": "", "completion_trigger": "skill_check", "resource_target": 3},
        {"stage_index": 3, "stage_label": "Reconstruct the breach timeline and identify the operative", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "infiltration": [
        {"stage_index": 1, "stage_label": "Bypass perimeter ICE at the service conduit", "target_location": "", "target_npc": "", "completion_trigger": "action"},
        {"stage_index": 2, "stage_label": "Slice corporate lockouts and slip into the terminal core", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Extract the unencrypted datapad and sever the trace", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
    "diplomacy": [
        {"stage_index": 1, "stage_label": "Meet the fixer in the back booths of the neon lounge", "target_location": "", "target_npc": "", "completion_trigger": "talk_to_npc"},
        {"stage_index": 2, "stage_label": "Barter encrypted credentials and establish trust with the syndicate", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
        {"stage_index": 3, "stage_label": "Lock in the contract terms and receive the decryption key", "target_location": "", "target_npc": "", "completion_trigger": "skill_check"},
    ],
}

def get_archetype_fallback_waypoints(
    quest_type: str,
    target_location: str = "",
    target_npc: str = "",
    intermediate_location: str = "",
    final_location: str = "",
    scen_key: str = "",
) -> list[dict]:
    """Returns scenario-specialized 3-stage waypoint templates for a given quest archetype, supporting multi-location routing."""
    q_lower = (quest_type or "").lower().strip()
    template = None
    from mechanics.world.locations import is_school_scenario
    if is_school_scenario(scen_key):
        for key in SCHOOL_ARCHETYPE_WAYPOINT_TEMPLATES:
            if key in q_lower:
                template = SCHOOL_ARCHETYPE_WAYPOINT_TEMPLATES[key]
                break
        if template is None:
            template = SCHOOL_ARCHETYPE_WAYPOINT_TEMPLATES["investigation"]
    elif "cyber" in str(scen_key).lower():
        for key in CYBER_ARCHETYPE_WAYPOINT_TEMPLATES:
            if key in q_lower:
                template = CYBER_ARCHETYPE_WAYPOINT_TEMPLATES[key]
                break

    if template is None:
        for key in ARCHETYPE_WAYPOINT_TEMPLATES:
            if key in q_lower:
                template = ARCHETYPE_WAYPOINT_TEMPLATES[key]
                break
    if template is None:
        template = ARCHETYPE_WAYPOINT_TEMPLATES["default"]
    import copy
    result = copy.deepcopy(template)
    
    stage_locs = [
        target_location,
        intermediate_location or target_location,
        final_location or intermediate_location or target_location
    ]
    for idx, stage in enumerate(result):
        if not stage.get("target_location") and idx < len(stage_locs) and stage_locs[idx]:
            stage["target_location"] = stage_locs[idx]
        elif not stage.get("target_location") and target_location:
            stage["target_location"] = target_location
        if not stage.get("target_npc") and target_npc:
            stage["target_npc"] = target_npc
    return result


def _safe_resource_target(raw: object) -> int:
    """Coerces LLM-provided resource targets ("", None, "3 samples") to a non-negative int."""
    try:
        return max(0, int(str(raw or 0).strip().split()[0]))
    except (TypeError, ValueError, IndexError):
        return 0


def ensure_multi_stage_waypoints(
    waypoints: list[dict],
    default_loc: str = "",
    archetype: str = "default",
    secondary_loc: str = "",
    tertiary_loc: str = "",
    session_id: int = None,
    scen_key: str = None,
    client_npc: str = "",
    client_location: str = "",
    required_item: str = "",
) -> list[dict]:
    """Ensures a sub-objective has at least 3 progressive stages (Arrival/Travel -> Investigation/Barrier -> Action/Resolution).
    Prevents single-turn instant completions, enforces multi-location routing (>= 2 distinct locations),
    and tags target NPCs with live schedule tracking."""
    try:
        from mechanics.narrative.quests.blueprints import is_single_location_allowed
        if is_single_location_allowed(archetype):
            secondary_loc = default_loc
            tertiary_loc = default_loc
    except Exception:
        pass

    if session_id and not secondary_loc:
        try:
            sess_locs = db.get_session_locations(session_id)
            for sl in sess_locs:
                cand = f"{sl.get('zone_name')} ➔ {sl.get('primary_name')}"
                if cand and cand != default_loc and parse_zone_primary(cand) != parse_zone_primary(default_loc):
                    secondary_loc = cand
                    break
        except Exception:
            pass

    if not waypoints:
        fin_loc = client_location or tertiary_loc
        res = get_archetype_fallback_waypoints(
            archetype,
            target_location=default_loc,
            intermediate_location=secondary_loc,
            final_location=fin_loc,
            target_npc=client_npc if client_npc else "",
            scen_key=scen_key or ""
        )
        if client_npc and res:
            res[-1]["target_npc"] = client_npc
        if client_location and res:
            res[-1]["target_location"] = client_location
        for st in res:
            if st.get("target_npc"):
                st["follow_npc_schedule"] = 1
        if required_item and res:
            res[-1]["required_item"] = required_item
        return res

    validated = []
    for idx, wp in enumerate(waypoints, 1):
        if isinstance(wp, dict) and wp.get("stage_label"):
            target_loc = wp.get("target_location") or default_loc
            t_npc = str(wp.get("target_npc", "") or "")[:100]
            if not t_npc and session_id:
                try:
                    from .matching import resolve_waypoint_target_npc
                    t_npc = resolve_waypoint_target_npc(session_id, wp)[:100]
                except Exception:
                    pass
            validated.append({
                "stage_index": idx,
                "stage_label": str(wp.get("stage_label", ""))[:200],
                "target_location": str(target_loc)[:200],
                "target_npc": t_npc,
                "follow_npc_schedule": int(bool(wp.get("follow_npc_schedule", 1 if t_npc else 0))),
                "required_item": str(wp.get("required_item", "") or "")[:100],
                "completion_trigger": str(wp.get("completion_trigger", "skill_check" if idx > 1 else "action")),
                "resource_target": _safe_resource_target(wp.get("resource_target")) if any(k in str(wp.get("stage_label", "")).lower() for k in ("harvest", "gather", "collect", "fragments", "clues", "countermeasures", "destroy the spawn", "samples", "parts", "items", "ore", "herbs")) else 0,
            })

    if len(validated) == 1:
        single = validated[0]
        loc1 = single["target_location"] or default_loc
        loc2 = secondary_loc or loc1
        loc3 = tertiary_loc or loc2 or loc1
        zone, prim = parse_zone_primary(loc1) if loc1 else ("", "")
        place_name1 = prim or zone or "the objective area"
        _, prim2 = parse_zone_primary(loc2) if loc2 else ("", "")
        place_name2 = prim2 or place_name1

        stage1 = {
            "stage_index": 1,
            "stage_label": f"Inspect and scout {place_name1}",
            "target_location": loc1,
            "target_npc": single.get("target_npc", ""),
            "completion_trigger": "action",
            "resource_target": 0
        }
        stage2 = {
            "stage_index": 2,
            "stage_label": f"Investigate the site and overcome the local obstacle at {place_name2}",
            "target_location": loc2,
            "target_npc": single.get("target_npc", ""),
            "completion_trigger": "skill_check",
            "resource_target": 0
        }
        stage3 = {
            "stage_index": 3,
            "stage_label": single["stage_label"],
            "target_location": loc3,
            "target_npc": single.get("target_npc", ""),
            "completion_trigger": single.get("completion_trigger", "skill_check"),
            "resource_target": single.get("resource_target", 0)
        }
        validated = [stage1, stage2, stage3]

    elif len(validated) == 2:
        stage1 = validated[0]
        stage2 = validated[1]
        loc1 = stage1.get("target_location") or default_loc
        loc2 = stage2.get("target_location") or secondary_loc or loc1
        loc3 = tertiary_loc or loc2 or loc1
        zone, prim = parse_zone_primary(loc2) if loc2 else ("", "")
        place_name = prim or zone or "the site"

        arch_low = (archetype or "").lower()
        if any(k in arch_low for k in ("secret admirer", "matchmaking", "romance", "courier", "delivery")):
            stage2_label = f"Travel to {place_name} and discreetly locate the delivery destination"
        elif any(k in arch_low for k in ("academic", "study", "exam")):
            stage2_label = f"Gather study materials and review coursework at {place_name}"
        elif any(k in arch_low for k in ("gossip", "rumor")):
            stage2_label = f"Investigate active rumors and track leads at {place_name}"
        elif any(k in arch_low for k in ("club", "election", "campaign")):
            stage2_label = f"Rally peer support and prepare strategic arguments at {place_name}"
        elif any(k in arch_low for k in ("infiltration", "heist", "stealth")):
            stage2_label = f"Bypass security checkpoints and slip inside {place_name}"
        else:
            stage2_label = f"Investigate the site and overcome the local obstacle at {place_name}"

        expanded_stage2 = {
            "stage_index": 2,
            "stage_label": stage2_label,
            "target_location": loc2,
            "target_npc": stage1.get("target_npc", "") or stage2.get("target_npc", ""),
            "completion_trigger": "skill_check",
            "resource_target": 0
        }
        expanded_stage3 = {
            "stage_index": 3,
            "stage_label": stage2["stage_label"],
            "target_location": loc3,
            "target_npc": stage2.get("target_npc", ""),
            "completion_trigger": stage2.get("completion_trigger", "skill_check"),
            "resource_target": stage2.get("resource_target", 0)
        }
        validated = [stage1, expanded_stage2, expanded_stage3]

    # Post-validation: Multi-location distribution rule (>= 2 distinct locations)
    from mechanics.narrative.quests.blueprints import is_single_location_allowed, get_blueprint_for_archetype
    single_allowed = is_single_location_allowed(archetype)
    if not single_allowed and secondary_loc and len(validated) >= 2:
        distinct_locs = {v.get("target_location") for v in validated if v.get("target_location")}
        if len(distinct_locs) <= 1:
            validated[1]["target_location"] = secondary_loc
            if len(validated) >= 3:
                from mechanics.narrative.scene.dossier_compiler import is_safe_sanctuary_location
                is_safe_client = is_safe_sanctuary_location(client_location)
                is_combat_or_check = validated[2].get("completion_trigger") in ("skill_check", "combat", "action")
                if client_location and client_location != secondary_loc and not (is_safe_client and is_combat_or_check):
                    validated[2]["target_location"] = client_location
                elif tertiary_loc and tertiary_loc != secondary_loc and not is_safe_sanctuary_location(tertiary_loc):
                    validated[2]["target_location"] = tertiary_loc
                else:
                    validated[2]["target_location"] = default_loc

    # Post-validation: Client NPC, schedule tagging & time phase inference
    from mechanics.narrative.quests.blueprints import infer_valid_time_phases_for_stage
    bp_id = get_blueprint_for_archetype(archetype)
    total_st = len(validated)
    for st in validated:
        if st.get("target_npc"):
            if bp_id not in ("NEUTRALIZATION", "EXPLORATION_HAZARD", "SITE_DEFENSE_RITUAL") or st.get("stage_index") == total_st:
                st["follow_npc_schedule"] = 1
        if not st.get("valid_time_phases"):
            inferred_phases = infer_valid_time_phases_for_stage(
                blueprint_id=bp_id,
                archetype=archetype,
                stage_index=int(st.get("stage_index", 1)),
                total_stages=total_st,
                stage_label=str(st.get("stage_label", "")),
                scen_key=scen_key,
            )
            if inferred_phases:
                st["valid_time_phases"] = inferred_phases

    if client_npc and validated:
        final_st = validated[-1]
        final_st["target_npc"] = client_npc
        final_st["follow_npc_schedule"] = 1
        if client_location:
            final_st["target_location"] = client_location
        final_st["completion_trigger"] = "talk_to_npc"
        from mechanics.world.locations import format_clean_location_prose
        c_short = format_clean_location_prose(client_location, include_zone=False) if client_location else "the client"
        if not any(k in str(final_st.get("stage_label", "")).lower() for k in ("report", "deliver", "return", "hand in", "hand over", "collect reward", "inform")):
            final_st["stage_label"] = f"Report back to {client_npc} at {c_short}"

    if required_item and validated:
        if bp_id == "ACQUISITION":
            validated[-1]["required_item"] = required_item

    return validated


# ---------------------------------------------------------------- Location Matching


def parse_zone_primary(location_str: str) -> tuple[str, str]:
    if not location_str:
        return ("", "")
    delimiters = ["->", ">", "|"]
    parts = [location_str]
    # Handle arrow character separately to avoid encoding issues
    arrow = "\u2794"
    if arrow in location_str:
        parts = [p.strip() for p in location_str.split(arrow) if p.strip()]
    else:
        for d in delimiters:
            if d in location_str:
                parts = [p.strip() for p in location_str.split(d) if p.strip()]
                break
    if not parts:
        return ("", "")
    if len(parts) >= 3:
        p0 = parts[0].lower().strip()
        p1 = parts[1].lower().strip()
        p2 = parts[2].lower().strip()
        is_multi_room_building = (
            p1 == "main campus building"
            or any(k in p1 for k in (
                "wing", "complex", "commons", "promenade", "agency hq", "headquarters",
                "administration", "campus building", "athletics", "school grounds",
                "annex", "arts", "student union", "old campus", "abandoned",
                "hospital", "medical center", "theme park", "amusement",
                "grand temple", "eastern temple", "university",
            ))
        )
        is_prop_or_main = (
            p2 in ("main area", "area", "main", "")
            or any(k in p2 for k in ("desk", "table", "chair", "bench", "bed", "counter", "shelf", "shelves", "cabinet", "locker", "turnstile", "bleacher", "fountain", "tree", "podium", "window"))
        )
        if is_multi_room_building and not is_prop_or_main:
            return (p0, p2)
        return (p0, p1)
    if len(parts) == 2:
        return (parts[0].lower().strip(), parts[1].lower().strip())
    return ("", parts[0].lower().strip())


