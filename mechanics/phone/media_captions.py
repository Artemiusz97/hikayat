from __future__ import annotations

import random
from typing import Sequence


def generate_npc_photo_caption(
    contact: dict,
    intent: str = "nsfw_photo",
    location: str = "",
    *,
    season: str = "",
    weather_archetype: str = "",
    active_festivals: Sequence[str] = (),
) -> str:
    """Fallback & template generator for NPC photo/video descriptions tailored to traits, weather, season, and festivals."""
    contact_name = contact.get("name", "Contact")
    traits = [str(t).lower() for t in (contact.get("unlocked_traits") or contact.get("basic_info", {}).get("traits") or [])]
    role = str(contact.get("basic_info", {}).get("role") or "").lower()

    is_athletic = any(t in traits or t in role for t in ("athletic", "sporty", "jock", "runner", "gym", "fitness", "swimmer", "captain"))
    is_studious = any(t in traits or t in role for t in ("studious", "bookworm", "intellectual", "scholar", "librarian", "academic", "class rep"))
    is_artistic = any(t in traits or t in role for t in ("artistic", "creative", "artist", "musician", "painter", "writer", "poet"))
    is_shy = any(t in traits or t in role for t in ("shy", "quiet", "reserved", "introvert", "timid", "modest"))
    is_confident = any(t in traits or t in role for t in ("confident", "bold", "outgoing", "popular", "charming", "flirtatious", "extrovert"))

    s_low = str(season or "").strip().lower()
    w_low = str(weather_archetype or "").strip().lower()
    is_rain = w_low in ("light_rain", "heavy_rain", "thunderstorm")
    is_snow = w_low in ("light_snow", "heavy_snow", "blizzard")
    is_fog = w_low == "fog"
    is_heat = w_low == "heatwave"
    fest_titles = [str(f).strip() for f in (active_festivals or ()) if str(f).strip()]
    fest_lbl = fest_titles[0] if fest_titles else ""

    if intent in ("video", "nsfw_video"):
        if "nsfw" in intent:
            captions = [
                f"A private, sultry 10-second video clip of {contact_name} lounging on soft bedsheets, smiling softly and running fingers through hair with a teasing glance",
                f"A short video clip of {contact_name} in relaxed silk loungewear, posing playfully in warm ambient lighting and blowing a gentle kiss to the camera",
                f"A candid video snapshot of {contact_name} catching golden hour light, spinning slowly with an alluring smile",
                f"A steamy 8-second video clip of {contact_name} by the bathroom mirror with damp hair, casting a sultry gaze over one bare shoulder"
            ]
        else:
            if fest_lbl:
                captions = [
                    f"A lively 6-second video clip of {contact_name} waving beside glowing {fest_lbl} lanterns and bustling stalls",
                    f"A cheerful video snippet of {contact_name} showing off the festive atmosphere of {fest_lbl} with a bright grin",
                ]
            elif is_rain:
                captions = [
                    f"A quiet 6-second video showing rain trickling down the glass beside {contact_name}, offering a relaxed smile from indoors",
                    f"A short video clip of {contact_name} shaking drops off a folded umbrella under a sheltered awning with a wry laugh",
                ]
            elif is_snow or s_low == "winter":
                captions = [
                    f"A short wintry clip of {contact_name} wrapped in a cozy scarf as crisp cold air mists around a cheerful smile",
                    f"A quiet 6-second video showing frost along the windowpane while {contact_name} warms both hands around a hot mug",
                ]
            elif is_athletic:
                track_weather = "under bright afternoon light" if not is_heat else "taking a shaded water break in the summer heat"
                captions = [
                    f"A quick 5-second video clip of {contact_name} catching their breath {track_weather}, wiping their brow and giving an energetic wave",
                    f"A high-energy clip of {contact_name} doing warm-up stretches, smiling cheerfully at the camera",
                ]
            elif is_studious:
                captions = [
                    f"A short clip of {contact_name} stirring a drink next to a tall stack of study notes, whispering a quiet greeting",
                    f"A quiet 6-second video of {contact_name} turning the page of a book in soft ambient light and smiling softly",
                ]
            elif is_artistic:
                scenery_note = (
                    "panning across drifting spring blossoms and sketching pads"
                    if s_low == "spring"
                    else (
                        "panning across vibrant autumn foliage and sketching pads"
                        if s_low == "autumn"
                        else "panning across mist-wrapped trees and sketching pads" if is_fog else "showing detailed courtyard sketches"
                    )
                )
                captions = [
                    f"A time-lapse snippet of {contact_name} sketching a detailed scene, turning to flash a paint-speckled grin",
                    f"A peaceful video clip {scenery_note} on a quiet bench",
                ]
            elif is_shy:
                captions = [
                    f"A short video clip of a friendly stray cat napping peacefully nearby, {contact_name}'s gentle laugh audible in the background",
                    f"A quick video of soft daylight filtering through tree canopies, {contact_name} offering a shy, brief wave at the edge of the frame"
                ]
            else:
                captions = [
                    f"A quick 5-second video clip showing {contact_name} waving cheerfully from {location or 'around town'}, smiling warmly",
                    f"A short, high-energy video snippet of {contact_name} laughing and showing off the lively surroundings",
                    f"A warm video message from {contact_name} smiling brightly into the lens and wishing you a great day"
                ]
        return random.choice(captions)

    if intent in ("photo", "photo_ask"):
        if fest_lbl:
            captions = [
                f"A festive candid selfie of {contact_name} framed by glowing {fest_lbl} decorations and cheerful crowd lights",
                f"A joyful snapshot of {contact_name} at {fest_lbl} holding a seasonal treat and smiling toward the camera",
            ]
        elif is_rain:
            captions = [
                f"A scenic shot of rain gently pattering against the window next to {contact_name}'s cozy indoor table",
                f"A candid snapshot of {contact_name} ducking under a sheltered awning with a compact umbrella and a playful grin",
            ]
        elif is_snow or s_low == "winter":
            captions = [
                f"A crisp winter selfie of {contact_name} tucked into a thick scarf with a warm drink against a frosty backdrop",
                f"A quiet snapshot of frost-rimmed windows and a steaming mug resting beside {contact_name}'s notes",
            ]
        elif is_fog:
            captions = [
                f"An atmospheric snapshot of {contact_name} framed against soft rolling mist along the walkway",
                f"A moody candid selfie of {contact_name} smiling gently through the quiet hazy air",
            ]
        elif is_athletic:
            sun_note = "in the shaded afternoon breeze" if not is_heat else "cooling down with a chilled bottle in the shade"
            captions = [
                f"A post-workout selfie of {contact_name} holding a water bottle {sun_note} with an energetic smile",
                f"A candid snapshot of {contact_name}'s running shoes, gym bag, and fitness tracker resting on the bench",
                f"A cheerful selfie of {contact_name} in athletic wear, hair tied back, giving a thumbs-up"
            ]
        elif is_studious:
            captions = [
                f"A cozy snapshot of {contact_name}'s study desk with neatly highlighted notes, reading glasses, and a warm drink",
                f"A candid library photo of {contact_name} peering over a towering stack of reference books with an amused, studious smile",
            ]
        elif is_artistic:
            art_scene = (
                "drifting spring petals"
                if s_low == "spring"
                else ("golden autumn leaves" if s_low == "autumn" else "soft natural light")
            )
            captions = [
                f"A photo of {contact_name}'s watercolor palette and an expressive sketch bathed in {art_scene}",
                f"A candid snapshot of {contact_name} with charcoal-dusted fingers, smiling up at the camera",
            ]
        elif is_shy:
            captions = [
                f"A close-up photo of a sweet calico cat curled up sleeping in a quiet sheltered corner",
                f"A shy over-the-shoulder snapshot of {contact_name} peeking from behind a collar with a gentle smile",
                f"A lovely picture of a warm cup of herbal tea and freshly baked pastry at a quiet corner table"
            ]
        elif is_confident:
            sky_note = "under soft overcast skies" if w_low in ("overcast", "partly_cloudy") else "out in the fresh air"
            captions = [
                f"A radiant, stylish selfie of {contact_name} smiling warmly into the lens {sky_note}",
                f"A playful mirror selfie of {contact_name} showing off today's outfit with a wink",
                f"A charming snapshot of {contact_name} leaning against the railing, eyes sparkling in the breeze"
            ]
        else:
            captions = [
                f"A relaxed selfie of {contact_name} at {location or 'a quiet spot'}, smiling warmly with a drink in hand",
                f"A casual over-the-shoulder snapshot of {contact_name} enjoying the fresh air and relaxed downtime",
                f"A candid snapshot of {contact_name} looking directly into the lens with a happy, radiant smile",
                f"A photo of today's delicious cafe lunch resting on a clean wooden table"
            ]
        return random.choice(captions)

    # nsfw_photo / spicy_ask
    captions = [
        f"A sultry bedroom mirror selfie of {contact_name} in an oversized button-down shirt unbuttoned halfway and slipping off bare shoulders",
        f"A candid bed snapshot of {contact_name} in a cropped baby tee pulled up playfully and relaxed loungewear slung low on the hips",
        f"A steamy bathroom selfie of {contact_name} with damp hair wrapped in a soft towel, casting an alluring glance into the camera",
        f"A warm-lit bedside photo of {contact_name} in an unzipped oversized hoodie teasing bare skin underneath, resting on one elbow",
        f"A daring top-down bed selfie of {contact_name} reclining completely nude with white sheets pulled tantalizingly low along the hips",
        f"A steamy mirror selfie of {contact_name} freshly stepped out of the shower, holding up a dropped towel with a flirtatious wink",
        f"A playful photo of {contact_name} in an off-the-shoulder knit sweater falling over bare thighs, smiling with bedroom eyes",
        f"An alluring silhouette snapshot of {contact_name} bathed in soft moonlight by the window, hands teasingly tracing bare collarbones",
    ]
    return random.choice(captions)


def generate_player_casual_photo(location: str = "") -> dict:
    """Generates a randomized casual photo/video from the player to send to an NPC contact."""
    category = random.choice(["selfie", "scenery", "object"])
    loc_str = location or "around campus"

    if category == "selfie":
        captions = [
            f"A casual, relaxed selfie under the shade of the courtyard trees, giving a warm easy smile",
            f"A quick mirror selfie while taking a breather, looking directly into the lens with a friendly grin",
            f"An over-the-shoulder selfie catching the natural golden hour light at {loc_str}",
            f"A cheerful candid selfie holding up a peace sign with a relaxed smile"
        ]
    elif category == "scenery":
        captions = [
            f"A scenic photo of golden sunlight reflecting off the fountain waters and stone pathways at {loc_str}",
            f"A tranquil view of the campus skyline and drifting clouds from the terrace railing",
            f"A beautiful snapshot of the tree-lined campus walkway bathed in warm afternoon shadows",
            f"A serene photo looking out the high windows at the quiet gardens outside"
        ]
    else:  # object
        captions = [
            f"A photo of a steaming cup of artisan coffee and a freshly baked pastry from the local cafe",
            f"A picture of a friendly campus cat curled up sleeping peacefully in a patch of sunlight",
            f"A photo of an interesting vintage book and notebook spread out on a wooden study table",
            f"A snapshot of delicious snacks and a refreshing drink picked up while out and about"
        ]

    chosen_caption = random.choice(captions)
    return {
        "media_type": "photo",
        "category": category,
        "caption": chosen_caption,
        "display_text": f"[Attached Photo: {chosen_caption}]"
    }


def generate_player_spicy_photo(char: dict) -> dict:
    """Generates a randomized intimate/spicy photo from the player to send to an NPC contact."""
    gender = (char.get("gender") or "neutral").lower() if char else "neutral"

    if "f" in gender:
        subtypes = [
            ("lingerie", "A bedroom mirror selfie wearing delicate lace lingerie, glancing back over bare shoulders with a teasing smile"),
            ("towel", "A steamy post-shower vanity selfie wrapped in a loosely tucked towel, damp hair resting against bare collarbones"),
            ("shirt", "A bedroom bed selfie wearing an unbuttoned oversized dress shirt slipping off bare shoulders, biting lip playfully"),
            ("risque", "Lounging across tangled sheets in a cropped tank top pulled up teasingly and unbuttoned low-rise denim shorts"),
            ("nude", "A daring high-angle bed selfie lying completely nude across tangled silk sheets with strategic shadows draped low along the hips")
        ]
    elif "m" in gender:
        subtypes = [
            ("boxers", "A bold mirror selfie showing off a defined, toned physique in low-slung boxer-briefs, smiling playfully into the camera"),
            ("towel", "Fresh out of the shower with damp hair, a dark towel slung dangerously low on the hips, smirking confidently at the camera"),
            ("unbuttoned", "Laying relaxed across the bed with an unbuttoned linen shirt exposing chest and abs, giving a teasing wink"),
            ("sweatpants", "Leaning back against the headboard in relaxed sweatpants sitting low on the waist, casting an intense sultry gaze"),
            ("nude", "A daring bed selfie reclining completely bare with white sheets pulled teasingly low across the hips, smirking into the lens")
        ]
    else:
        subtypes = [
            ("loungewear", "An alluring mirror selfie showing bare skin and a teasing, sultry glance under soft ambient bedroom lighting"),
            ("towel", "A steamy post-shower mirror selfie wrapped in a plush towel, hair still damp, offering a flirtatious wink"),
            ("robe", "Relaxing across tangled sheets in loosely tied silk loungewear slipping open, smirking playfully at the camera"),
            ("nude", "A daring high-angle bed selfie lounging across tangled sheets with bare skin bathed in soft golden ambient lighting")
        ]

    subtype, caption = random.choice(subtypes)
    return {
        "media_type": "nsfw_photo",
        "subtype": subtype,
        "caption": caption,
        "display_text": f"[Attached Intimate Photo: {caption}]"
    }


def generate_player_photo_caption(char: dict, intent: str = "nsfw_photo", location: str = "") -> str:
    """Generate dynamic photo captions for the player (backwards-compatible wrapper)."""
    if intent == "photo":
        return generate_player_casual_photo(location)["caption"]
    return generate_player_spicy_photo(char)["caption"]
