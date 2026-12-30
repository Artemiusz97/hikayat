"""Scenario-skinned gift catalog across 7 themes (+ anomalous urban flavor).

Belongs here: pure Layer-2 themed gift tables and NSFW/child/tier filtering for
`item_type="Gift"` items matched by `affinity_engine._calculate_gift_affinity`.
Does not belong here: SQLite persistence, HTTP delivery, or shop shelf assembly.
"""
from __future__ import annotations

import copy
import json
from typing import Any

from content import scenario_data

_TIER_DEFAULT_QTY: dict[int, int] = {3: 3, 2: 2, 1: 1}


def _gift(
    name: str,
    tier: int,
    price: int,
    affinity_bonus: int,
    taste_tags: list[str],
    tags: list[str],
    description: str,
    *,
    requires_nsfw: bool = False,
) -> dict[str, Any]:
    clean_tier = max(1, min(3, int(tier)))
    entry: dict[str, Any] = {
        "name": name,
        "item_type": "Gift",
        "tier": clean_tier,
        "price": max(1, int(price)),
        "quantity": _TIER_DEFAULT_QTY[clean_tier],
        "taste_tags": list(taste_tags),
        "tags": list(tags),
        "purpose_tags": ["gift"],
        "social_affinity_bonus": max(1, int(affinity_bonus)),
        "description": description,
    }
    if requires_nsfw:
        entry["requires_nsfw"] = True
    return entry


_GIFT_TABLES: dict[str, list[dict[str, Any]]] = {
    "fantasy": [
        _gift("Pressed Wildflower Keepsake", 3, 24, 1, ["floral", "sweet", "gentle"], ["gift", "floral", "romantic", "keepsake"], "Delicate meadow blossoms sealed under polished amber resin."),
        _gift("Carved Songbird Whistle", 3, 28, 1, ["music", "rustic", "craft"], ["gift", "artisan", "whimsical", "woodcraft"], "Hand-whittled lindenwood whistle tuned to a bright morning trill."),
        _gift("Honeyed Lavender Sachet", 3, 32, 2, ["floral", "comfort", "sweet"], ["gift", "aromatherapy", "cozy", "ribbon"], "Embroidered linen pouch scented with dried hillside lavender and beeswax."),
        _gift("Beeswax Taper & Brass Holder", 2, 74, 3, ["warm", "artisan", "comfort"], ["gift", "warm", "home", "cozy"], "Warm amber beeswax candle resting inside a filigree travel saucer."),
        _gift("Silver Moon-Phase Brooch", 2, 88, 3, ["silver", "elegant", "mystic"], ["gift", "jewelry", "silver", "refined"], "Hammered sterling clasp etched with waxing and waning lunar arcs."),
        _gift("Illuminated Folk Ballad Folio", 2, 102, 4, ["lore", "music", "scholarly"], ["gift", "books", "art", "keepsake"], "Gilt-edged parchment chapbook inked with borderland ballads and woodcuts."),
        _gift("Clockwork Silver Music Box", 1, 285, 5, ["music", "luxury", "nostalgic"], ["gift", "luxury", "jewelry", "keepsake"], "Jeweled mechanical casket that chimes a crystalline waltz when opened."),
        _gift("Starlit Silk Shawl", 1, 315, 6, ["luxury", "soft", "elegant"], ["gift", "luxury", "silk", "romantic"], "Feather-light spun silk woven with faint silver-thread constellations."),
        _gift("Velvet Ambergris Perfume Phial", 2, 125, 4, ["intimate", "floral", "luxury"], ["gift", "intimate", "seductive", "luxury"], "Cut-glass atomizer holding warm spiced musk blended for close evenings.", requires_nsfw=True),
    ],
    "high_school": [
        _gift("Pastel Plush Mascot Keychain", 3, 24, 1, ["cute", "soft", "sweet"], ["gift", "cute", "plush", "campus"], "Huggable stitched mascot charm tied with a neat satin ribbon."),
        _gift("Limited Gel Pen & Sticker Pack", 3, 20, 1, ["study", "cute", "creative"], ["gift", "stationery", "art", "campus"], "Smooth metallic gel pens paired with seasonal foil planner stickers."),
        _gift("Pressed-Clover Acrylic Bookmark", 3, 26, 2, ["gentle", "nature", "study"], ["gift", "books", "lucky", "keepsake"], "Clear laminated clover bookmark braided with a pastel silk tassel."),
        _gift("Artisanal Lavender Scented Candle", 2, 72, 3, ["floral", "comfort", "cozy"], ["gift", "aromatherapy", "home", "cozy"], "Hand-poured glass jar candle with calming floral and vanilla notes."),
        _gift("Boxed Matcha Macaron Assortment", 2, 68, 3, ["sweet", "bakery", "tea"], ["gift", "sweet", "bakery", "shareable"], "Twelve crisp bakery macarons packed inside a ribboned patisserie box."),
        _gift("Signed Live-Tour Photo Book", 2, 96, 4, ["music", "pop", "collectible"], ["gift", "music", "collectible", "media"], "Glossy concert souvenir anthology complete with an embossed ticket sleeve."),
        _gift("Handcrafted Silver Music Box", 1, 265, 5, ["music", "nostalgic", "luxury"], ["gift", "luxury", "keepsake", "romantic"], "Delicate silver music box tuned to a sunlit rooftop melody."),
        _gift("Engraved Fountain Pen Set", 1, 240, 5, ["study", "elegant", "luxury"], ["gift", "stationery", "luxury", "refined"], "Weighted lacquer fountain pen presented in a velvet-lined cedar case."),
        _gift("Midnight Rose Body Mist Gift Box", 2, 118, 4, ["intimate", "floral", "sweet"], ["gift", "intimate", "romantic", "fragrance"], "Discreet ribboned duo of soft rosewater mist and silky hand cream.", requires_nsfw=True),
    ],
    "modern": [
        _gift("Mini Ceramic Mug & Coaster", 3, 22, 1, ["coffee", "comfort", "minimal"], ["gift", "home", "coffee", "cozy"], "Speckled stoneware mug paired with a cork-backed geometric coaster."),
        _gift("Single-Origin Chocolate Bar Trio", 3, 26, 2, ["sweet", "luxury", "savory"], ["gift", "sweet", "artisan", "shareable"], "Small-batch dark, sea-salt, and roasted hazelnut craft chocolate bars."),
        _gift("Potted Desk Succulent", 3, 28, 1, ["nature", "calm", "home"], ["gift", "nature", "home", "cozy"], "Low-maintenance rosette succulent nestled in a matte terracotta pot."),
        _gift("Artisanal Scented Soy Candle", 2, 75, 3, ["comfort", "floral", "warm"], ["gift", "aromatherapy", "home", "cozy"], "Clean-burning soy candle layered with cedarwood, bergamot, and amber."),
        _gift("Cashmere-Blend Scarf", 2, 98, 3, ["warm", "elegant", "soft"], ["gift", "fashion", "warm", "romantic"], "Soft woven neutral scarf presented in a pressed linen gift bag."),
        _gift("Vinyl Acoustic EP Edition", 2, 86, 4, ["music", "nostalgic", "artisan"], ["gift", "music", "collectible", "media"], "Heavyweight translucent vinyl pressing with liner notes and sleeve art."),
        _gift("Minimalist Mechanical Wristwatch", 1, 295, 5, ["luxury", "elegant", "classic"], ["gift", "luxury", "jewelry", "refined"], "Sapphire-glass dress watch with brushed steel lugs and stitched strap."),
        _gift("Signature Niche Eau de Parfum", 1, 310, 6, ["luxury", "floral", "elegant"], ["gift", "luxury", "fragrance", "romantic"], "Numbered apothecary flacon of warm sandalwood, iris, and white tea."),
        _gift("Silk Blindfold & Massage Oil Trio", 2, 132, 4, ["intimate", "luxury", "soft"], ["gift", "intimate", "seductive", "luxury"], "Discreet charcoal gift box containing satin silk and scented botanical oil.", requires_nsfw=True),
    ],
    "anomalous_incursions": [
        _gift("Lucky Shrine Enamel Pin", 3, 25, 1, ["lucky", "cute", "urban"], ["gift", "lucky", "keepsake", "campus"], "Glossy vermilion fox-and-lantern lapel pin blessed for safe commutes."),
        _gift("Yuzu Hinoki Hand Cream", 3, 28, 2, ["citrus", "comfort", "warm"], ["gift", "skincare", "cozy", "aromatic"], "Pocket tin of crisp yuzu and cedarwood balm for dry late-night shifts."),
        _gift("Specialty Drip Coffee Pack", 3, 30, 1, ["coffee", "caffeine", "artisan"], ["gift", "coffee", "practical", "comfort"], "Six single-origin pour-over sachets roasted by a quiet backstreet cafe."),
        _gift("Washi Incense & Slate Tray", 2, 76, 3, ["calm", "herbal", "mystic"], ["gift", "aromatherapy", "shrine", "cozy"], "Smokeless sandalwood incense cones paired with a river-slate burner."),
        _gift("Hand-Painted Chochin Desk Lamp", 2, 94, 3, ["warm", "artisan", "nostalgic"], ["gift", "home", "festival", "art"], "Warm paper lantern lamp trimmed in matte brass for quiet evenings."),
        _gift("Silver Omamori Keepsake Case", 2, 108, 4, ["silver", "mystic", "elegant"], ["gift", "jewelry", "lucky", "keepsake"], "Brushed silver locket proportioned to protect a folded paper charm."),
        _gift("Artisan Tea Ceremony Box", 1, 270, 5, ["tea", "luxury", "calm"], ["gift", "luxury", "tea", "artisan"], "Lacquer paulownia chest holding ceremonial gyokuro and a handmade chawan."),
        _gift("Star-Alloy Chronometer Locket", 1, 325, 6, ["luxury", "elegant", "mystic"], ["gift", "luxury", "jewelry", "refined"], "Precision pocket pendant engraved with protective twilight star charts."),
        _gift("Crimson Camellia Silk Set", 2, 136, 4, ["intimate", "luxury", "floral"], ["gift", "intimate", "seductive", "luxury"], "Velvet-wrapped midnight silk ribbons paired with warm camellia skin oil.", requires_nsfw=True),
    ],
    "cyberpunk": [
        _gift("Holographic Vinyl Sticker Pack", 3, 22, 1, ["neon", "cute", "street"], ["gift", "street", "collectible", "art"], "Iridescent street-tag holo stickers popular across mid-tier arcades."),
        _gift("Synth-Citrus Aroma Clip", 3, 26, 1, ["citrus", "clean", "tech"], ["gift", "tech", "aromatic", "practical"], "Tiny anodized diffuser that keeps stale apartment air bright and sharp."),
        _gift("Vintage Cassette Mix-Chip", 3, 34, 2, ["music", "nostalgic", "neon"], ["gift", "music", "media", "collectible"], "Lo-fi synth anthology loaded onto a brushed chrome data cassette."),
        _gift("Chromatic Ambient Light Bar", 2, 82, 3, ["neon", "calm", "tech"], ["gift", "home", "tech", "cozy"], "Slim frosted glass lamp tuned to gentle sunset and rain gradients."),
        _gift("Hand-Stitched Synth-Leather Strap", 2, 92, 3, ["craft", "street", "elegant"], ["gift", "fashion", "artisan", "tech"], "Precision braided deck sling reinforced with matte titanium snaps."),
        _gift("Pre-Crash Real Coffee Beans", 2, 110, 4, ["coffee", "luxury", "artisan"], ["gift", "coffee", "luxury", "rare"], "Vacuum-sealed half-pound tin of genuine shade-grown mountain beans."),
        _gift("Antique Analog Vinyl Turntable", 1, 305, 5, ["music", "luxury", "nostalgic"], ["gift", "luxury", "music", "collectible"], "Restored chrome belt-drive deck with warm amber needle illumination."),
        _gift("Genuine Silk Neo-Kyoto Scarf", 1, 330, 6, ["luxury", "soft", "elegant"], ["gift", "luxury", "silk", "romantic"], "Zero-synth mulberry silk hand-dyed in indigo and metallic crimson."),
        _gift("Sensory Synth-Musk Atomizer", 2, 140, 4, ["intimate", "neon", "luxury"], ["gift", "intimate", "seductive", "luxury"], "Frosted vial releasing warm ambergris and electric ozone skin notes.", requires_nsfw=True),
    ],
    "sci_fi": [
        _gift("Zero-G Hydroponic Mint Tin", 3, 24, 1, ["fresh", "herbal", "nature"], ["gift", "nature", "sweet", "practical"], "Tiny pressurized tin of real station-grown mint leaves and lozenges."),
        _gift("Constellation Acrylic Prism", 3, 30, 1, ["starlight", "calm", "science"], ["gift", "keepsake", "art", "cozy"], "Laser-etched optical cube projecting nearby sector star lanes."),
        _gift("Orbital Postcard Sketch Folio", 3, 26, 2, ["art", "nostalgic", "travel"], ["gift", "art", "books", "keepsake"], "Illustrated shuttle postcards capturing ring-city dawns and nebula ports."),
        _gift("Bioluminescent Terrarium Pod", 2, 84, 3, ["nature", "calm", "tech"], ["gift", "nature", "home", "cozy"], "Self-watering glass habitat glowing softly with calm blue colony moss."),
        _gift("Brushed Titanium Tea Infuser", 2, 95, 3, ["tea", "elegant", "practical"], ["gift", "tea", "tech", "refined"], "Thermal-regulated travel steep cylinder milled to zero-leak tolerances."),
        _gift("Nebula Resin Acoustic Chime", 2, 108, 4, ["music", "starlight", "mystic"], ["gift", "music", "art", "luxury"], "Suspended harmonic glass chime that resonates gently in cabin airflow."),
        _gift("Real Terran Rosewood Compass", 1, 290, 5, ["luxury", "nostalgic", "classic"], ["gift", "luxury", "keepsake", "collectible"], "Authentic gimbaled brass compass housed in heirloom Terran rosewood."),
        _gift("Starlight Diamond Pendant", 1, 340, 6, ["luxury", "starlight", "elegant"], ["gift", "luxury", "jewelry", "romantic"], "Lab-grown crystalline pendant holding trapped micro-luminescent flecks."),
        _gift("Zero-G Velvet Botanical Oil", 2, 138, 4, ["intimate", "luxury", "warm"], ["gift", "intimate", "seductive", "luxury"], "Discreet gravity-sealed warming oil infused with rare orbital orchid.", requires_nsfw=True),
    ],
    "steampunk": [
        _gift("Stamped Brass Pocket Compass", 3, 26, 1, ["brass", "travel", "craft"], ["gift", "craft", "travel", "keepsake"], "Oil-damped pocket dial etched with neat compass roses."),
        _gift("Pressed Botanical Tea Tin", 3, 28, 2, ["tea", "floral", "warm"], ["gift", "tea", "artisan", "cozy"], "Embossed copper caddy stuffed with bergamot, rosehip, and black tea."),
        _gift("Leather-Bound Sketch Notebook", 3, 30, 1, ["art", "scholarly", "craft"], ["gift", "stationery", "books", "art"], "Heavy cotton-rag pages sewn into oiled chestnut calfskin covers."),
        _gift("Clockwork Automaton Songbird", 2, 86, 3, ["music", "brass", "whimsical"], ["gift", "craft", "music", "keepsake"], "Wind-up gilded robin that hops briefly and trills three bright bars."),
        _gift("Filigree Amber Opera Glasses", 2, 102, 3, ["elegant", "brass", "luxury"], ["gift", "fashion", "refined", "theater"], "Compact mother-of-pearl binoculars mounted on a collapsible brass grip."),
        _gift("Illuminated Airship Chart Folio", 2, 98, 4, ["travel", "lore", "scholarly"], ["gift", "books", "travel", "art"], "Hand-tinted wind-current atlas bound with waxed linen cord."),
        _gift("Grand Jeweled Chronometer", 1, 300, 5, ["luxury", "brass", "classic"], ["gift", "luxury", "jewelry", "refined"], "Exposed-escapement gold pocket watch chiming cleanly on the quarter-hour."),
        _gift("Imperial Velvet Opera Cloak Pin", 1, 320, 6, ["luxury", "elegant", "romantic"], ["gift", "luxury", "jewelry", "fashion"], "Garnet-set brass clasp linking a cascade of fine crimson silk tassels."),
        _gift("Mayfair Rosewater Velvet Casket", 2, 130, 4, ["intimate", "floral", "luxury"], ["gift", "intimate", "seductive", "luxury"], "Laced parlour box holding warm bergamot oil and velvet wrist ribbons.", requires_nsfw=True),
    ],
    "post_apocalypse": [
        _gift("Polished Bottlecap Wind Chime", 3, 20, 1, ["rustic", "music", "craft"], ["gift", "craft", "music", "home"], "Hand-flattened tin caps strung on copper wire that sing in dry wind."),
        _gift("Tin of Pre-War Peach Drops", 3, 26, 2, ["sweet", "nostalgic", "rare"], ["gift", "sweet", "rare", "comfort"], "Unopened vintage candy tin wrapped tightly in faded wax paper."),
        _gift("Patched Woolen Knit Scarf", 3, 28, 1, ["warm", "comfort", "soft"], ["gift", "warm", "cozy", "craft"], "Carefully mended winter scarf washed clean with wild sage soap."),
        _gift("Refurbished Crank Music Box", 2, 78, 3, ["music", "nostalgic", "craft"], ["gift", "music", "keepsake", "rare"], "Scrap-welded brass cylinder restored to play a gentle pre-war lullaby."),
        _gift("Intact Polaroid Frame & Film", 2, 92, 4, ["nostalgic", "art", "rare"], ["gift", "art", "keepsake", "rare"], "Sealed metallic packet of surviving instant exposures inside a brass frame."),
        _gift("Clean-Glass Solar Lantern", 2, 84, 3, ["warm", "practical", "home"], ["gift", "home", "practical", "cozy"], "Warm amber bulb wired to a sturdy salvaged photovoltaic cell."),
        _gift("Mint Pre-War Silver Locket", 1, 260, 5, ["luxury", "nostalgic", "silver"], ["gift", "luxury", "jewelry", "romantic"], "Tarnish-free oval pendant discovered intact inside a sealed vault drawer."),
        _gift("Pristine Vinyl Symphony Box", 1, 285, 6, ["music", "luxury", "rare"], ["gift", "luxury", "music", "collectible"], "Undamaged three-record concert anthology preserved in lined canvas."),
        _gift("Saved Pre-War Silk & Amber Oil", 2, 128, 4, ["intimate", "luxury", "soft"], ["gift", "intimate", "seductive", "rare"], "Rare unbroken glass oil vial tucked alongside clean salvaged satin ribbon.", requires_nsfw=True),
    ],
}


def _resolve_gift_theme(scen_key: str) -> str:
    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        return "anomalous_incursions"
    if scenario_data.is_school_scenario(scen_key):
        return "high_school"
    k = str(scen_key or "").strip().lower()
    tags = {str(t).strip().lower() for t in scenario_data.get_scenario_tags(scen_key)}
    if "cyberpunk" in tags or "cyberpunk" in k:
        return "cyberpunk"
    if "space" in tags or any(tok in k for tok in ("sci_fi", "scifi", "space")):
        return "sci_fi"
    if "steampunk" in tags or "steampunk" in k:
        return "steampunk"
    if "post_apocalypse" in tags or "apocalypse" in k:
        return "post_apocalypse"
    if tags & {"fantasy", "isekai"}:
        return "fantasy"
    return "modern"


def _build_gift_envelope(raw: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(raw)
    meta: dict[str, Any] = {
        "name": out["name"],
        "item_type": "Gift",
        "tier": int(out["tier"]),
        "taste_tags": list(out["taste_tags"]),
        "tags": list(out["tags"]),
        "purpose_tags": list(out["purpose_tags"]),
        "social_affinity_bonus": int(out["social_affinity_bonus"]),
        "description": out["description"],
    }
    if out.get("requires_nsfw"):
        meta["requires_nsfw"] = True
    out["metadata"] = meta
    out["effect"] = f"[ITEM_JSON]{json.dumps(meta)}"
    return out


def get_themed_gifts(
    scen_key: str,
    *,
    allow_nsfw: bool = False,
    is_child: bool = False,
    max_tier: int = 3,
) -> list[dict[str, Any]]:
    """Return scenario-themed canonical gifts with `1 <= tier <= max_tier`.

    Note: Hikayat uses Tier 1 for luxury/rare keepsakes, Tier 2 for artisanal gifts,
    and Tier 3 for everyday/budget gifts. Passing `max_tier=3` includes all 3 tiers.
    """
    theme = _resolve_gift_theme(scen_key)
    ceiling = max(1, min(3, int(max_tier or 3)))
    nsfw_ok = bool(allow_nsfw) and not bool(is_child)
    gifts: list[dict[str, Any]] = []
    for spec in _GIFT_TABLES.get(theme, _GIFT_TABLES["modern"]):
        if spec.get("requires_nsfw") and not nsfw_ok:
            continue
        if int(spec["tier"]) > ceiling:
            continue
        gifts.append(_build_gift_envelope(spec))
    return gifts


__all__ = ["get_themed_gifts"]
