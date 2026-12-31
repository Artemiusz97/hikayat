from __future__ import annotations

from mechanics.characters.persona.core import (
    EYE_COLORS, HAIR_COLORS, HAIR_LENGTHS, HAIR_STYLES,
    STATURE_TIERS, STATURES,
    PHYSIQUE_TIERS, PHYSIQUES,
    STATURE_INCOMPATIBLE_PHYSIQUES, GENDER_INCOMPATIBLE_PHYSIQUES,
    BREAST_SIZES, PENIS_SIZES,
    DIVERSE_BEASTFOLK_COATS, DIVERSE_BEASTFOLK_SCALES, DIVERSE_BEASTFOLK_EYES, COLOR_FAMILIES,
    SPECIES_TEMPLATES, DIVERSE_FEMALE_HAIR_STYLES, DIVERSE_MALE_HAIR_STYLES,
    DIVERSE_HAIR_LENGTHS_FEMALE, DIVERSE_HAIR_LENGTHS_MALE,
    PHYSIQUE_FEMALE_TEMPLATES, PHYSIQUE_MALE_TEMPLATES,
    normalize_physique, heal_physique_for_context,
    UNDERGARMENT_COLOR_PALETTES,
    FEMALE_BRA_STYLES_PRUDE, FEMALE_BRA_STYLES_MODERATE, FEMALE_BRA_STYLES_BOLD,
    FEMALE_UNDERWEAR_STYLES_PRUDE, FEMALE_UNDERWEAR_STYLES_MODERATE, FEMALE_UNDERWEAR_STYLES_BOLD,
    MALE_UNDERWEAR_STYLES_PRUDE, MALE_UNDERWEAR_STYLES_MODERATE, MALE_UNDERWEAR_STYLES_BOLD,
    TRAIT_TEMPLATES, MANNERISM_TEMPLATES,
    IMMUTABLE_PHYSICAL_APPEARANCE_KEYS,
    PREFERENCE_KEYWORDS, DISLIKE_KEYWORDS, LIKE_KEYWORDS
)

STATURE_WEIGHTS_MINIATURE = {
    'miniature': 1.0,
    'short': 0.0,
    'below_average': 0.0,
    'average': 0.0,
    'tall': 0.0,
    'towering': 0.0
}

# Male Stature Distributions
STATURE_WEIGHTS_MALE_STANDARD = {
    'miniature': 0.0,
    'short': 0.05,
    'below_average': 0.15,
    'average': 0.50,
    'tall': 0.25,
    'towering': 0.05
}

STATURE_WEIGHTS_MALE_LARGE_BEASTFOLK = {
    'miniature': 0.0,
    'short': 0.01,
    'below_average': 0.04,
    'average': 0.25,
    'tall': 0.45,
    'towering': 0.25
}

STATURE_WEIGHTS_MALE_SMALL_BEASTFOLK = {
    'miniature': 0.0,
    'short': 0.10,
    'below_average': 0.30,
    'average': 0.43,
    'tall': 0.15,
    'towering': 0.02
}

STATURE_WEIGHTS_MALE_TINY_BEASTFOLK = {
    'miniature': 0.0,
    'short': 0.34,
    'below_average': 0.45,
    'average': 0.15,
    'tall': 0.05,
    'towering': 0.01
}

# Female Stature Distributions
STATURE_WEIGHTS_FEMALE_STANDARD = {
    'miniature': 0.0,
    'short': 0.10,
    'below_average': 0.34,
    'average': 0.45,
    'tall': 0.10,
    'towering': 0.01
}

STATURE_WEIGHTS_FEMALE_LARGE_BEASTFOLK = {
    'miniature': 0.0,
    'short': 0.01,
    'below_average': 0.14,
    'average': 0.55,
    'tall': 0.20,
    'towering': 0.10
}

STATURE_WEIGHTS_FEMALE_SMALL_BEASTFOLK = {
    'miniature': 0.0,
    'short': 0.15,
    'below_average': 0.45,
    'average': 0.34,
    'tall': 0.05,
    'towering': 0.01
}

STATURE_WEIGHTS_FEMALE_TINY_BEASTFOLK = {
    'miniature': 0.0,
    'short': 0.55,
    'below_average': 0.35,
    'average': 0.07,
    'tall': 0.02,
    'towering': 0.01
}

# Backwards compatibility aliases
STATURE_WEIGHTS_STANDARD = STATURE_WEIGHTS_MALE_STANDARD
STATURE_WEIGHTS_LARGE_BEASTFOLK = STATURE_WEIGHTS_MALE_LARGE_BEASTFOLK
STATURE_WEIGHTS_SMALL_BEASTFOLK = STATURE_WEIGHTS_MALE_SMALL_BEASTFOLK
STATURE_WEIGHTS_TINY_BEASTFOLK = STATURE_WEIGHTS_MALE_TINY_BEASTFOLK

STATURE_WEIGHTS_MALE_TALL_GRACEFUL = {
    'miniature': 0.0,
    'short': 0.02,
    'below_average': 0.08,
    'average': 0.40,
    'tall': 0.38,
    'towering': 0.12,
}

STATURE_WEIGHTS_FEMALE_TALL_GRACEFUL = {
    'miniature': 0.0,
    'short': 0.04,
    'below_average': 0.16,
    'average': 0.45,
    'tall': 0.28,
    'towering': 0.07,
}

STATURE_WEIGHTS_TALL_GRACEFUL = STATURE_WEIGHTS_MALE_TALL_GRACEFUL

STATURE_RANK_MAP = {
    'miniature': 1,
    'short': 2,
    'below_average': 3,
    'average': 4,
    'tall': 5,
    'towering': 6,
}

PROTAGONIST_STATURE_SPATIAL_FLAIR = {
    'miniature': 'Standing at miniature fantasy scale, they weave cleanly through tight quarters and look up sharply when locking eyes with taller figures.',
    'short': 'Compact and nimble-footed, they tilt their chin upward to meet taller gazes and fit effortlessly beneath a taller partner\'s reach.',
    'below_average': 'Slightly shorter than average with quick, natural poise, angles of eye contact and shoulder reach subtly tilt upward beside taller figures.',
    'average': 'Balanced at an everyday height that meets most humanoids cleanly eye-to-eye and shoulder-to-shoulder.',
    'tall': 'Long-limbed and statuesque, their gaze naturally angles slightly downward in conversation and their stride carries easy reach.',
    'towering': 'Imposingly tall with broad spatial presence, they duck slightly beneath low lintels, cast an unmistakable silhouette in close quarters, and look steeply down in contact.',
}

ASSET_SIZE_TIERS = ('flat', 'small', 'average', 'large', 'huge')

FEMALE_ASSET_TEXTURES = (
    'Perky',
    'Firm',
    'Supple',
    'Teardrop',
    'Plush',
    'Pillowy',
    'Bouncy',
    'Delicate',
    'Sensitive',
)

MALE_ASSET_TEXTURES = (
    'Firm',
    'Veined',
    'Smooth',
    'Thick',
    'Heavy',
    'Curved',
    'Tapered',
    'Sensitive',
)

FEMALE_ASSET_TEXTURE_TEMPLATES = list(FEMALE_ASSET_TEXTURES)
MALE_ASSET_TEXTURE_TEMPLATES = list(MALE_ASSET_TEXTURES)

FEMALE_TIER_INCOMPATIBLE_TEXTURES = {
    'flat': {'Plush', 'Pillowy', 'Bouncy', 'Teardrop'},
    'small': {'Plush', 'Pillowy', 'Bouncy'},
    'average': set(),
    'large': {'Delicate'},
    'huge': {'Delicate'},
}

MALE_TIER_INCOMPATIBLE_TEXTURES = {
    'flat': {'Heavy', 'Thick'},
    'small': {'Heavy', 'Thick'},
    'average': set(),
    'large': set(),
    'huge': {'Tapered'},
}

TIER_INCOMPATIBLE_TEXTURES = {
    tier: FEMALE_TIER_INCOMPATIBLE_TEXTURES[tier] | MALE_TIER_INCOMPATIBLE_TEXTURES[tier]
    for tier in ASSET_SIZE_TIERS
}

ASSET_TEXTURE_LEGACY_MAP_FEMALE = {
    'perky & high-set': 'Perky',
    'pillowy soft & yielding': 'Pillowy',
    'firm & toned': 'Firm',
    'smooth & supple': 'Supple',
    'warm & supple': 'Supple',
    'heavy & plush': 'Plush',
    'bouncy & sensitive': 'Bouncy',
    'tender & delicate': 'Delicate',
    'shapely teardrop': 'Teardrop',
    'compact & dense': 'Firm',
    'sensitive & responsive': 'Sensitive',
    'soft & downy chest fur': 'Supple',
    'silky fur-rimmed': 'Supple',
    'velvety underbelly down': 'Plush',
    'fluffy plush-accented': 'Plush',
    'silky warm with smooth micro-scales': 'Supple',
    'supple with shimmering scale borders': 'Supple',
    'sleek & supple drake-contour': 'Firm',
    'serpentine smooth with fine scales': 'Supple',
    'downy feather-lined': 'Delicate',
    'light & buoyant': 'Perky',
    'velvety plumage accents': 'Supple',
    'glistening & ultra-smooth': 'Supple',
    'soft scaled flank accents': 'Supple',
}

ASSET_TEXTURE_LEGACY_MAP_MALE = {
    'veined & firm': 'Veined',
    'smooth & heavy': 'Heavy',
    'toned & athletic': 'Firm',
    'warm & pulsing': 'Sensitive',
    'slender & ultra-sensitive': 'Sensitive',
    'dense & formidable': 'Thick',
    'balanced & firm': 'Firm',
    'soft fur-ringed base': 'Smooth',
    'sleek scaled base & firm': 'Firm',
    'sturdy draconic build': 'Thick',
    'silky fur-dusted & resilient': 'Firm',
}

SPECIES_TEXTURE_AFFINITIES = {
    'furred': ['Supple', 'Plush', 'Perky', 'Sensitive', 'Smooth', 'Firm'],
    'scaled': ['Firm', 'Supple', 'Veined', 'Thick', 'Heavy'],
    'feathered': ['Perky', 'Delicate', 'Supple', 'Smooth', 'Tapered'],
    'aquatic': ['Supple', 'Smooth', 'Sensitive', 'Curved'],
    'fever_warm': ['Sensitive', 'Supple', 'Plush', 'Veined', 'Curved', 'Heavy'],
    'porcelain_silky': ['Perky', 'Supple', 'Delicate', 'Sensitive', 'Smooth', 'Tapered'],
    'bio_synthetic': ['Firm', 'Perky', 'Supple', 'Smooth', 'Curved'],
    'athletic': ['Firm', 'Perky', 'Veined'],
    'voluptuous': ['Pillowy', 'Plush', 'Bouncy', 'Heavy', 'Thick'],
}

SPECIES_SURFACE_KEYS = (
    'furred',
    'scaled',
    'feathered',
    'aquatic',
    'fever_warm',
    'porcelain_silky',
    'bio_synthetic',
    'natural',
)

SPECIES_SURFACE_PROFILES = {
    'furred': {
        'key': 'furred',
        'label': 'Downy Fur',
        'female_prose': 'Soft, velvety underbelly fur rims their curves, parting warm skin under probing fingers and trembling cleanly against light strokes.',
        'male_prose': 'Fine, silky fur frames their lower belly and base, framing warm bare skin with a plush, downy contrast to every stroke.',
    },
    'scaled': {
        'key': 'scaled',
        'label': 'Micro-Scales',
        'female_prose': 'Iridescent micro-scales trace their ribs and underside like satin armor, warming rapidly as flushed skin radiates heat beneath smooth edges.',
        'male_prose': 'Sleek, satin-smooth micro-scale borders frame the base cleanly, flushing with radiant warmth as blood rushes beneath the skin.',
    },
    'feathered': {
        'key': 'feathered',
        'label': 'Downy Plumage',
        'female_prose': 'Delicate wisps of chest down ruffle along their collarbone and cleavage, puffing softly whenever flustered warmth steals their breath.',
        'male_prose': 'Soft, fine plumage accents frame their hipbones and lower belly, rustling faintly against nervous heat and eager proximity.',
    },
    'aquatic': {
        'key': 'aquatic',
        'label': 'Glistening Skin',
        'female_prose': 'Silky-slick, moisture-kissed skin gleams softly in dim light, gliding effortlessly and frictionless beneath slow palms.',
        'male_prose': 'Naturally glistening, frictionless skin shimmers with warm damp smoothness that slides effortlessly in a tight grip.',
    },
    'fever_warm': {
        'key': 'fever_warm',
        'label': 'Fever-Warm Skin',
        'female_prose': 'Their chest radiates a sultry, feverish body heat that warms chill palms on contact and deepens rapidly into a dark blush.',
        'male_prose': 'They radiate an intense, fever-warm pulse straight into every gripping palm and warm breath, heavy with simmered heat.',
    },
    'porcelain_silky': {
        'key': 'porcelain_silky',
        'label': 'Porcelain-Silky Skin',
        'female_prose': 'Fine-grained, porcelain-silky skin flushes pale rose at the lightest trace of fingertips, exquisitely smooth from collarbone to curve.',
        'male_prose': 'Fine-grained, porcelain-smooth skin carries an aristocratic silkiness that flushes visibly pink with rising arousal.',
    },
    'bio_synthetic': {
        'key': 'bio_synthetic',
        'label': 'Bio-Synthetic Skin',
        'female_prose': 'Lifelike bio-synthetic dermis warms steadily at sub-dermal contact points, pulsing faintly beneath hairline seams with calibrated haptics.',
        'male_prose': 'Precision bio-synthetic skin maintains a rich vascular warmth, registering every caress across fine haptic seams with steady pressure.',
    },
    'natural': {
        'key': 'natural',
        'label': '',
        'female_prose': '',
        'male_prose': '',
    },
}

FEMALE_TEXTURE_NARRATIVE_FLAIR = {
    'Perky': 'High-set and lively, holding a taut upward tilt even braless; they bounce lightly at brisk steps and tighten briskly under teasing fingertips.',
    'Firm': 'Dense, sculpted muscle-toned resilience beneath smooth skin; palms meet proud springy resistance that holds its silhouette cleanly without flattening.',
    'Supple': 'Balanced, elastic softness that molds smoothly to a cupping hand without sagging, swaying in a slow, graceful rhythm with every breath.',
    'Teardrop': 'Tapered top sloping cleanly into a lush, full base; soft fabric drapes and hugs the curved lower swell while swaying subtly at each stride.',
    'Plush': 'Generously cushioned and rich to squeeze, bulging warmly between parted fingers and straining softly against fitted seams when confined.',
    'Pillowy': 'Deep, cloud-like yielding softness that sinks endlessly into slow palms, bulging and spilling luxuriously with every shift in posture.',
    'Bouncy': 'Loose, supple weight primed for visible motion; every step, gasp, or thrust sends ripples trembling through thin tops and bare cleavage.',
    'Delicate': 'Featherlight, compact contours framed by fragile curves; ribs and collarbones sit close, magnifying light kisses and gentle cupping.',
    'Sensitive': 'Thinned, electricity-charged skin with tight nipples that stiffen instantaneously at cool air, fabric friction, or a single damp breath.',
}

REAR_SIZE_TIERS = ('flat', 'small', 'average', 'large', 'huge')

REAR_SIZE_LABELS = {
    'flat': 'Flat',
    'small': 'Compact',
    'average': 'Shapely',
    'large': 'Plump',
    'huge': 'Bountiful',
}

REAR_ASSET_TEXTURES = (
    'Firm',
    'Taut',
    'Supple',
    'Rounded',
    'Plush',
    'Jiggly',
)

REAR_TIER_INCOMPATIBLE_TEXTURES = {
    'flat': {'Plush', 'Jiggly'},
    'small': {'Plush', 'Jiggly'},
    'average': set(),
    'large': {'Taut'},
    'huge': {'Taut'},
}

REAR_TEXTURE_SYNONYMS = {
    'firm': 'Firm',
    'sculpted': 'Firm',
    'toned': 'Taut',
    'tight': 'Taut',
    'taut': 'Taut',
    'athletic': 'Firm',
    'supple': 'Supple',
    'soft': 'Supple',
    'smooth': 'Supple',
    'warm': 'Supple',
    'velvety': 'Supple',
    'silky': 'Supple',
    'rounded': 'Rounded',
    'round': 'Rounded',
    'curvy': 'Rounded',
    'full': 'Rounded',
    'peach': 'Rounded',
    'plush': 'Plush',
    'pillowy': 'Plush',
    'cushiony': 'Plush',
    'heavy': 'Plush',
    'jiggly': 'Jiggly',
    'bouncy': 'Jiggly',
    'wobbly': 'Jiggly',
    'yielding': 'Plush',
}

REAR_TEXTURE_NARRATIVE_FLAIR = {
    'Firm': 'Dense, sculpted resilience beneath smooth skin; hands meet coiled strength and proud lift that holds its curve even through sharp movement.',
    'Taut': 'Compact, high-set tightness with crisp contours that hug tailored hems closely and resist spreading under a sudden, sharp squeeze.',
    'Supple': 'Balanced, elastic softness with an effortless peach-curved drape in fitted trousers and warm, smooth give beneath an unhurried palm.',
    'Rounded': 'Full, curving contour swelling generously from waist to thigh crease, filling seams smoothly and inviting wide, lingering grips.',
    'Plush': 'Lush, deeply cushioned softness that parts easily under pressing fingers, spilling warmly over an embrace and straining tight waistbands.',
    'Jiggly': 'Generous, lively mass rippling visibly with every brisk step or rhythmic thrust, quivering long after a playful slap or shifting weight.',
}

HEIGHT_PREFERENCE_KEYS = (
    'taller_partner',
    'shorter_partner',
)

PHYSIQUE_PREFERENCE_KEYS = (
    'physique_slim',
    'physique_athletic',
    'physique_muscular',
    'physique_voluptuous',
    'physique_stocky',
    'physique_chubby',
)

GENERAL_BODY_PREFERENCE_KEYS = HEIGHT_PREFERENCE_KEYS + PHYSIQUE_PREFERENCE_KEYS

INTIMATE_BODY_PREFERENCE_KEYS = (
    'smaller_bb',
    'bigger_bb',
    'smaller_ass',
    'bigger_ass',
)

BODY_PREFERENCE_KEYS = INTIMATE_BODY_PREFERENCE_KEYS + GENERAL_BODY_PREFERENCE_KEYS

PP_PENETRATIVE_MULTIPLIERS = {
    'flat': 0.75,
    'small': 0.85,
    'average': 1.00,
    'large': 1.15,
    'huge': 1.25,
}

BODY_PREF_AMBIENT_LIKE_MULT = 1.15
BODY_PREF_TARGETED_LIKE_MULT = 1.25
BODY_PREF_AMBIENT_DISLIKE_MULT = 0.85
BODY_PREF_TARGETED_DISLIKE_MULT = 0.80
HEIGHT_PREF_MOD_LIKE_MULT = 1.10
HEIGHT_PREF_STRONG_LIKE_MULT = 1.18
HEIGHT_PREF_MOD_DISLIKE_MULT = 0.90
HEIGHT_PREF_STRONG_DISLIKE_MULT = 0.85
HEIGHT_PREF_MOD_LIKE_DC = -1
HEIGHT_PREF_STRONG_LIKE_DC = -2
HEIGHT_PREF_DISLIKE_DC = 1
PHYSIQUE_PREF_LIKE_DC = -1
PHYSIQUE_PREF_DISLIKE_DC = 1
PHYSIQUE_PREF_LIKE_MULT = 1.12
PHYSIQUE_PREF_DISLIKE_MULT = 0.88
ANATOMY_COMBINED_MULT_MIN = 0.65
ANATOMY_COMBINED_MULT_MAX = 1.50
HUGE_PP_ENTRY_EXCITEMENT_THRESHOLD = 35

OPENNESS_FETISH_CHANCE = {
    'prude': 0.10,
    'moderate': 0.22,
    'bold': 0.35,
    'shameless': 0.60,
}

from mechanics.intimacy.preferences.catalog import (
    derive_legacy_act_preference_registry,
    derive_legacy_conflict_maps,
    derive_legacy_desire_and_kink_registry,
    derive_legacy_turn_off_items,
    derive_legacy_turn_off_registry,
    INTIMATE_PREFERENCE_CATALOG,
)

_LEGACY_CONFLICT_MAPS = derive_legacy_conflict_maps()

SOFT_ROMANTIC_FETISH_ITEMS = _LEGACY_CONFLICT_MAPS["SOFT_ROMANTIC_FETISH_ITEMS"]

MODERATE_EXCLUDED_FETISH_ITEMS = _LEGACY_CONFLICT_MAPS["MODERATE_EXCLUDED_FETISH_ITEMS"]

FEMALE_EXCLUDED_ACT_IDS = _LEGACY_CONFLICT_MAPS["FEMALE_EXCLUDED_ACT_IDS"]
PRUDE_VIRGIN_EXCLUDED_ACT_IDS = _LEGACY_CONFLICT_MAPS["PRUDE_VIRGIN_EXCLUDED_ACT_IDS"]

TURN_OFF_VS_ACT_LIKE_CONFLICTS = _LEGACY_CONFLICT_MAPS["TURN_OFF_VS_ACT_LIKE_CONFLICTS"]

TURN_OFF_VS_FETISH_CONFLICTS = _LEGACY_CONFLICT_MAPS["TURN_OFF_VS_FETISH_CONFLICTS"]

MUTUALLY_EXCLUSIVE_ACT_LIKE_PAIRS = _LEGACY_CONFLICT_MAPS["MUTUALLY_EXCLUSIVE_ACT_LIKE_PAIRS"]

SHORT_ANATOMY_SPOT_WORDS = frozenset({'ear', 'hip', 'rib', 'jaw', 'lip', 'paw', 'fin'})

ACT_ID_TO_EXPERIENCE_TRACK = _LEGACY_CONFLICT_MAPS["ACT_ID_TO_EXPERIENCE_TRACK"]

COMBINED_INTIMATE_MULT_MIN = 0.60
COMBINED_INTIMATE_MULT_MAX = 2.00
AROUSED_STACK_MAX = 4
AROUSED_STACK_DURATION = 4
AROUSED_STACK_BONUS_PER_STACK = 0.15
EXPLICIT_FINISHER_THRESHOLD = 85
PARTNER_VORACIOUS_PLAYER_MULT = 1.10
DESIRE_EXCITEMENT_MULT = 1.15
KINK_EXCITEMENT_MULT = 1.25
CURIOUS_FIRST_EXCITEMENT_MULT = 1.10
CRIT_SUCCESS_EXCITEMENT_MULT = 1.20
ACT_LIKE_EXCITEMENT_MULT = 1.15
ACT_DISLIKE_EXCITEMENT_MULT = 0.75
GIVING_SERVICE_PLAYER_MULT = 1.15
GIVING_SERVICE_NPC_BONUS = 6
GIVING_SERVICE_NPC_CAP = 75
FOREPLAY_SPOT_WARMUP_BONUS = 6
FOREPLAY_SPOT_WARMUP_CAP = 45
TURN_OFF_EXCITEMENT_DROP = 15
MAX_PREFERENCE_DC_PENALTY = 6

DESIRE_AND_KINK_REGISTRY = derive_legacy_desire_and_kink_registry()

MALE_TEXTURE_NARRATIVE_FLAIR = {
    'Firm': 'Taut, dense rigidity that meets palms like spring-steel muscle, pulsing cleanly against tight fabric without flexing away under pressure.',
    'Veined': 'Ridged along its underside and flanks by raised, heat-throbbing veins that swell visibly against bare palms and trace distinct relief inside a grip.',
    'Smooth': 'Sleek, clean lines uninterrupted by heavy ridges; glides seamlessly between slick fingers or tight warmth with effortless friction.',
    'Thick': 'Substantial girth that forces fingers apart and stretches tight closures wide, pressing solidly from base to crown on every stroke.',
    'Heavy': 'Noticeable, pendulous mass that hangs low and swings slowly when freed, thudding with satisfying weight against warm thighs or stomach.',
    'Curved': 'Distinct natural upward arc angled to sweep firmly against shallow internal curves, bulging conspicuously along tight trousers.',
    'Tapered': 'Streamlined silhouette subtly narrower toward the crown, allowing easy initial parting and slick, gradual gliding straight to the hilt.',
    'Sensitive': 'Flush with heat-reactive nerve endings; every wet kiss, slow thumb swipe, or teasing squeeze triggers an immediate, shuddering pulse.',
}

PHYSIQUE_NARRATIVE_FLAIR = {
    'Slim': {
        'female': {
            'presence': 'Svelte, narrow-waisted silhouette with long, fine-boned limbs; tailored hems, belts, and loose cloaks drape effortlessly over slim collarbones and light steps.',
            'embrace': 'Fingers bridge easily around a lithe waist and slim ribs, emphasizing warm, featherlight responsiveness tucked close.',
        },
        'male': {
            'presence': 'Lean, narrow-framed silhouette with wire-light agility; fitted coats and tunics hang cleanly off trim shoulders while movement stays noiseless and swift.',
            'embrace': 'Lean flanks, slim hips, and crisp rib lines press close with wiry warmth and brisk responsiveness under wandering hands.',
        },
        'neutral': {
            'presence': 'Lithe, trim silhouette with fine bone lines and fluid grace; garments hang cleanly without bulk as every step stays light and nimble.',
            'embrace': 'Narrow ribs and a streamlined waist yield effortlessly inside curving arms, emphasizing nimble warmth.',
        },
    },
    'Average': {
        'female': {
            'presence': 'Balanced, natural proportions with soft symmetry across waist, hips, and shoulders; everyday attire fits with understated, comfortable poise.',
            'embrace': 'Natural, unhurried contours settle easily into an embrace, trading theatrical extremes for cozy, familiar body heat.',
        },
        'male': {
            'presence': 'Evenly proportioned frame with balanced shoulders and steady stride; everyday jackets and gear sit naturally without looking sparse or bulky.',
            'embrace': 'Solid, unpretentious proportions meet an embrace at comfortable symmetry with steady, approachable warmth.',
        },
        'neutral': {
            'presence': 'Proportionate, everyday build with balanced limbs and relaxed posture; clothes drape evenly through casual or brisk movement.',
            'embrace': 'Familiar, balanced contours press warmly against a partner without straining or receding.',
        },
    },
    'Athletic': {
        'female': {
            'presence': 'Toned, poised runner-and-duelist frame with sculpted calves, clean waist-to-shoulder taper, and springy posture; fitted sleeves hug lean, defined arms.',
            'embrace': 'Firm flanks, taut stomach, and resilient muscle beneath warm skin flex smoothly in response to gripping hands.',
        },
        'male': {
            'presence': 'Trim, corded swimmer-and-fighter build with defined forearms, V-tapered back, and coiled grace; shirts pull lightly across active shoulders on sharp turns.',
            'embrace': 'Taut core, wired forearms, and sculpted ridges shift with springy tension when pulled flush chest-to-chest.',
        },
        'neutral': {
            'presence': 'Lithesome, conditioned frame with crisp posture and economical, quick-footed stride; garments skim sleek muscle during motion.',
            'embrace': 'Conditioned resilience and firm contours answer every touch with agile, reactive tone.',
        },
    },
    'Muscular': {
        'male': {
            'presence': 'Thickly muscled, imposing frame with broad shoulders, corded neck, and rolling triceps that crowd tailored seams; every step carries heavy, unhurried authority.',
            'embrace': 'Hard pectoral planes, thick biceps, and iron-solid flanks feel immovable and furnace-warm when locked in close contact.',
        },
        'female': {
            'presence': 'Powerfully conditioned silhouette with bold shoulders, chiseled arms, and commanding stance that fills armor straps and coats with unmistakable strength.',
            'embrace': 'Dense, sculpted muscle across back and thighs imparts gripping strength and radiating heat against a partner.',
        },
        'neutral': {
            'presence': 'Heavy-muscled build with broad upper-body presence and seams pulled taut across dense shoulders and back.',
            'embrace': 'Solid, thick-corded muscle and deep core heat surround a partner with overpowering physical anchor.',
        },
    },
    'Voluptuous': {
        'female': {
            'presence': 'Lush hourglass sweep of full hips, soft thighs, and pinched waist that strains tailored buttons and sways with slow, magnetic rhythm at every step.',
            'embrace': 'Plush, intoxicating curves and warm, heavy thighs cushion an embrace deeply, spilling softly between tightening palms.',
        },
        'male': {
            'presence': 'Full, curving lower-body sweep and broad hip line carrying lush softness beneath draped fabric.',
            'embrace': 'Deep, soft curves yield luxuriantly beneath gripping palms with lingering body heat.',
        },
        'neutral': {
            'presence': 'Abundantly curved silhouette with generous lower swell and slow, alluring sway beneath fitted waistlines.',
            'embrace': 'Lush, cushioned contours mold deeply into holding arms with enveloping softness and heat.',
        },
    },
    'Stocky': {
        'male': {
            'presence': 'Thick-set, barrel-chested build with squared jaw, thick wrists, and broad trunk planted like stone; heavy boots and coats sit squarely on a sturdy frame.',
            'embrace': 'Broad ribcage, thick shoulders, and grounded weight wrap around a partner like a warm, unshakeable wall.',
        },
        'female': {
            'presence': 'Compact, solid-hipped and strong-framed build with sturdy limbs and grounded center of balance; tunics and aprons sit firmly across a durable silhouette.',
            'embrace': 'Sturdy hips, thick warm thighs, and compact strength press back with cozy, steadfast solidity in close holds.',
        },
        'neutral': {
            'presence': 'Broad-trunked, grounded build with sturdy joints and thick, enduring stance that refuses to be jostled.',
            'embrace': 'Compact density and reassuring physical weight anchor an embrace with steady warmth.',
        },
    },
    'Chubby': {
        'female': {
            'presence': 'Generously soft, rounded curves across belly, upper arms, and plush thighs; belted dresses dimple gently over cozy fullness with unhurried, cushioning movement.',
            'embrace': 'Pillowy, yielding softness and cozy body heat invite hands to sink into round hips and warm, plush flanks.',
        },
        'male': {
            'presence': 'Broad, full-bodied build with rounded midsection, hefty arms, and relaxed posture; vests and loose shirts settle comfortably across warm, generous bulk.',
            'embrace': 'Generous, heavy cushioning radiates oven-warm comfort, molding softly whenever a partner leans or climbs close.',
        },
        'neutral': {
            'presence': 'Rounded, full-bodied silhouette with gentle, soft lines across waist and limbs; loose fabric drapes in easy folds.',
            'embrace': 'Warm, deeply cushioned softness envelops touch with comforting weight and relaxed heat.',
        },
    },
}

VALID_MILESTONE_EVENTS = {'oral_receive', 'manual_receive', 'kiss', 'oral_give', 'oral_mutual', 'date', 'first_kiss', 'manual_give', 'manual_mutual', 'anal_give', 'anal_receive', 'anal_mutual', 'anal', 'affection', 'none', 'intercourse', 'confession'}
NSFW_SCENARIOS = {'nsfw_high_school_drama'}
INTIMATE_DEMEANOR_IDS: tuple[str, ...] = (
    'witty',
    'tender',
    'composed',
    'ardent',
    'candid',
    'bashful',
    'sultry',
)
INTIMATE_DEMEANOR_LABELS: dict[str, str] = {
    'witty': 'Witty — Lighthearted banter, quick smiles, and warm humor between touches',
    'tender': 'Tender — Soft whispers, lingering warmth, and deep emotional closeness',
    'composed': 'Composed — Calm, poised restraint with deliberate, low-voiced delivery',
    'ardent': 'Ardent — Breathless, expressive fervor and unguarded vocal passion',
    'candid': 'Candid — Direct, plainspoken honesty that names what they feel and want',
    'bashful': 'Bashful — Earnest, easily flustered pauses and endearing shyness',
    'sultry': 'Sultry — Slow, husky allure with heavy-lidded, magnetic poise',
}
INTIMATE_DEMEANOR_TEMPLATES: list[str] = [
    INTIMATE_DEMEANOR_LABELS[k] for k in INTIMATE_DEMEANOR_IDS
]
INTIMATE_DEMEANOR_FEMALE_TEMPLATES = INTIMATE_DEMEANOR_TEMPLATES
INTIMATE_DEMEANOR_MALE_TEMPLATES = INTIMATE_DEMEANOR_TEMPLATES

INTIMATE_DYNAMIC_IDS: tuple[str, ...] = (
    'commanding',
    'provocateur',
    'surrendering',
    'voracious',
    'unhurried',
    'devoted',
    'reciprocal',
)
INTIMATE_DYNAMIC_LABELS: dict[str, str] = {
    'commanding': 'Commanding — Takes physical initiative, claims control, and sets the rhythm',
    'provocateur': 'Provocateur — Challenges boundaries, stirs tension, and tests whether you keep up',
    'surrendering': 'Surrendering — Craves yielding control to a confident partner who leads the pace',
    'voracious': 'Voracious — Relentless private hunger seeking deep stamina and repeat closeness',
    'unhurried': 'Unhurried — Savors slow, unforced buildup, lingering affection, and gentle pacing',
    'devoted': "Devoted — Thrives on attentive giving and centering their partner's pleasure",
    'reciprocal': 'Reciprocal — Balanced give-and-take that fluidly alternates leading and yielding',
}
INTIMATE_DYNAMIC_TEMPLATES: list[str] = [
    INTIMATE_DYNAMIC_LABELS[k] for k in INTIMATE_DYNAMIC_IDS
]
EROTIC_OPENNESS_TIERS = ['prude', 'moderate', 'bold', 'shameless']
EROTIC_OPENNESS_TEMPLATES = {
    'prude': 'Modest — High modesty barrier; strictly romance-focused until deep private trust is earned',
    'moderate': 'Reserved — Values private timing; naturally comfortable once mutual romance builds',
    'bold': 'Bold — Openly flirtatious and uninhibited in attitude, regardless of past experience',
    'shameless': 'Shameless — Zero verbal filter around desire; candidly provocative and eager',
}

# Zero-Schema With-You Comfort, Gap-Moe Contrast & Openness Gameplay Tuning
COMFORT_LIVE_STANDING_FLOOR = 50
COMFORT_WARMING_UP_SCORE = 100
COMFORT_WARMING_UP_DM_SCORE = 70
COMFORT_TRUSTING_SCORE = 150
COMFORT_TRUSTING_MILESTONES_ONLY = 3
ALL_TALK_TEASE_GRADUATION_MILESTONES = 2

OPENNESS_RUSHED_WARMUP_MULT = 0.80
OPENNESS_RUSHED_AROUSAL_THRESHOLD = 40
OPENNESS_TENDER_FOREPLAY_MULT = 1.15
OPENNESS_BOLD_MOMENTUM_MULT = 1.10
OPENNESS_HIDDEN_FIRE_MULT = 1.10
OPENNESS_HIDDEN_FIRE_DEMAND_BONUS = 0.10
OPENNESS_BYSTANDER_DAMPEN_MULT = 0.70
OPENNESS_BYSTANDER_THRILL_MULT = 1.15
OPENNESS_MULTIPARTNER_BOLD_MULT = 1.10
OPENNESS_MULTIPARTNER_SHY_MULT = 0.85
INTERCOURSE_STATES = ('virgin', 'non_virgin', 'unknown')
ORAL_INTIMACY_STATES = ('inexperienced', 'has_done_oral', 'has_received_oral', 'has_done_and_received_oral', 'unknown')
MANUAL_INTIMACY_STATES = ('inexperienced', 'has_done_manual', 'has_received_manual', 'has_done_and_received_manual', 'unknown')
ANAL_INTIMACY_STATES = ('inexperienced', 'has_done_anal', 'has_received_anal', 'has_done_and_received_anal', 'unknown')
TURN_ON_PHYSICAL_HUMANOID_ITEMS = ['Inner thighs', 'Nape of neck', 'Collarbone', 'Lower back', 'Behind the ears', 'Sides of waist', 'Wrists & palms', 'Shoulder blades', 'Chest & sternum', 'Hip bones', 'Sensitive stomach', 'Throat & neckline', 'Back of knees', 'Arch of feet', 'Base of spine', 'Earlobe & jawline', 'Navel area', 'Upper ribs', 'Inner arms', 'Back of neck', 'Hollow of collarbone', 'Tender hips', 'Underbust area', 'Sides of torso']
TURN_ON_MAMMALIAN_BEASTFOLK_ITEMS = ['Base of tail', 'Soft ear tips', 'Inner ear fluff', 'Behind animal ears', 'Tail base & spine line', 'Fur along the jawline', 'Sensitive tail fur', 'Underside of tail', 'Sensitive footpads & paw pads', 'Vulnerable throat fur', 'Soft underbelly', 'Flank along the ribcage', 'Between shoulder blades along spine', 'Tufted ear base']
TURN_ON_HORNED_ITEMS = ['Root of horns / antlers', 'Base of horns', 'Crown between horns', 'Ridges along horn base']
TURN_ON_WINGED_ITEMS = ['Wing base & flight joints', 'Underside of wings', 'Wing joints & primary feathers', 'Feathered nape']
TURN_ON_SCALY_AQUATIC_ITEMS = ['Dorsal fin base', 'Soft scales along the flank', 'Gills & neck crest', 'Scale line along spine']
TURN_ON_PHYSICAL_ITEMS = ['Inner thighs', 'Nape of neck', 'Collarbone', 'Lower back', 'Behind the ears', 'Sides of waist', 'Wrists & palms', 'Shoulder blades', 'Chest & sternum', 'Hip bones', 'Sensitive stomach', 'Throat & neckline', 'Back of knees', 'Arch of feet', 'Base of spine', 'Earlobe & jawline', 'Navel area', 'Upper ribs', 'Inner arms', 'Back of neck', 'Hollow of collarbone', 'Tender hips', 'Underbust area', 'Sides of torso', 'Base of tail', 'Soft ear tips', 'Inner ear fluff', 'Behind animal ears', 'Tail base & spine line', 'Fur along the jawline', 'Sensitive tail fur', 'Underside of tail', 'Sensitive footpads & paw pads', 'Vulnerable throat fur', 'Soft underbelly', 'Flank along the ribcage', 'Between shoulder blades along spine', 'Tufted ear base', 'Root of horns / antlers', 'Base of horns', 'Crown between horns', 'Ridges along horn base', 'Wing base & flight joints', 'Underside of wings', 'Wing joints & primary feathers', 'Feathered nape', 'Dorsal fin base', 'Soft scales along the flank', 'Gills & neck crest', 'Scale line along spine']
TURN_ON_ACTION_ITEMS = [sp.name for sp in INTIMATE_PREFERENCE_CATALOG.values() if sp.domain == 'touch_foreplay']
SENSITIVE_SPOT_ITEMS = ['Inner thighs', 'Nape of neck', 'Collarbone', 'Lower back', 'Behind the ears', 'Sides of waist', 'Wrists & palms', 'Shoulder blades', 'Chest & sternum', 'Hip bones', 'Sensitive stomach', 'Throat & neckline', 'Back of knees', 'Arch of feet', 'Base of spine', 'Earlobe & jawline', 'Navel area', 'Upper ribs', 'Inner arms', 'Back of neck', 'Hollow of collarbone', 'Tender hips', 'Underbust area', 'Sides of torso']
SENSITIVE_SPOT_MAMMALIAN_BEASTFOLK_ITEMS = ['Base of tail', 'Soft ear tips', 'Inner ear fluff', 'Behind animal ears', 'Tail base & spine line', 'Fur along the jawline', 'Sensitive tail fur', 'Underside of tail', 'Sensitive footpads & paw pads', 'Vulnerable throat fur', 'Soft underbelly', 'Flank along the ribcage', 'Between shoulder blades along spine', 'Tufted ear base']
SENSITIVE_SPOT_HORNED_ITEMS = ['Root of horns / antlers', 'Base of horns', 'Crown between horns', 'Ridges along horn base']
SENSITIVE_SPOT_WINGED_ITEMS = ['Wing base & flight joints', 'Underside of wings', 'Wing joints & primary feathers', 'Feathered nape']
SENSITIVE_SPOT_SCALY_AQUATIC_ITEMS = ['Dorsal fin base', 'Soft scales along the flank', 'Gills & neck crest', 'Scale line along spine']
SENSITIVE_SPOT_BEASTFOLK_ITEMS = ['Inner thighs', 'Nape of neck', 'Collarbone', 'Lower back', 'Behind the ears', 'Sides of waist', 'Wrists & palms', 'Shoulder blades', 'Chest & sternum', 'Hip bones', 'Sensitive stomach', 'Throat & neckline', 'Back of knees', 'Arch of feet', 'Base of spine', 'Earlobe & jawline', 'Navel area', 'Upper ribs', 'Inner arms', 'Back of neck', 'Hollow of collarbone', 'Tender hips', 'Underbust area', 'Sides of torso', 'Base of tail', 'Soft ear tips', 'Inner ear fluff', 'Behind animal ears', 'Tail base & spine line', 'Fur along the jawline', 'Sensitive tail fur', 'Underside of tail', 'Sensitive footpads & paw pads', 'Vulnerable throat fur', 'Soft underbelly', 'Flank along the ribcage', 'Between shoulder blades along spine', 'Tufted ear base', 'Root of horns / antlers', 'Base of horns', 'Crown between horns', 'Ridges along horn base', 'Wing base & flight joints', 'Underside of wings', 'Wing joints & primary feathers', 'Feathered nape', 'Dorsal fin base', 'Soft scales along the flank', 'Gills & neck crest', 'Scale line along spine']
TURN_ON_ITEMS = list(TURN_ON_ACTION_ITEMS)
FETISH_ITEMS = [sp.name for sp in INTIMATE_PREFERENCE_CATALOG.values() if sp.is_kink]
DESIRES_AND_KINKS_ITEMS = list(TURN_ON_ACTION_ITEMS) + list(FETISH_ITEMS)

TURN_OFF_ITEMS = derive_legacy_turn_off_items()
TURN_OFF_TEMPLATES = list(TURN_OFF_ITEMS)

TURN_OFF_DETECTION_REGISTRY = derive_legacy_turn_off_registry()

ACT_PREFERENCE_REGISTRY = derive_legacy_act_preference_registry()
SENSITIVE_SPOTS_TEMPLATES = ['Inner thighs', 'Nape of neck', 'Collarbone', 'Lower back', 'Behind the ears', 'Sides of waist', 'Wrists & palms', 'Shoulder blades', 'Chest & sternum', 'Hip bones', 'Sensitive stomach', 'Throat & neckline', 'Back of knees', 'Arch of feet', 'Base of spine', 'Earlobe & jawline', 'Navel area', 'Upper ribs', 'Inner arms', 'Back of neck', 'Hollow of collarbone', 'Tender hips', 'Underbust area', 'Sides of torso']
TURN_ONS_TEMPLATES = list(TURN_ON_ACTION_ITEMS)
FETISH_TEMPLATES = list(FETISH_ITEMS)

PLAYER_ROMANTIC_ACTION_KEYWORDS = {'kiss', 'hug', 'caress', 'embrace', 'hold hands', 'stroke', 'flirt', 'cuddle', 'snuggle', 'touch', 'massage'}
CONFESSION_KEYWORDS = {'confess', 'confession', 'i love you', 'feelings', 'admit', 'romantic feelings'}

NPC_ORAL_RECEIVE_KEYWORDS = ('receive oral', 'receiving oral', 'oral receive', 'head from', 'eaten out', 'blown', 'getting oral')
NPC_ORAL_GIVE_KEYWORDS = ('give oral', 'giving oral', 'go down', 'going down', 'oral give', 'fellatio', 'cunnilingus', 'blowjob', 'eat out', 'eating out')
NPC_MANUAL_RECEIVE_KEYWORDS = ('receive manual', 'receiving manual', 'fingered', 'fingering', 'handjob', 'fingers inside', 'rubbed', 'rubbing')
NPC_MANUAL_GIVE_KEYWORDS = ('give manual', 'giving manual', 'finger her', 'finger him', 'give handjob', 'rub her', 'rub him')
NPC_ANAL_RECEIVE_KEYWORDS = ('receive anal', 'receiving anal', 'taken anally', 'take anally', 'anal receive', 'backdoor', 'anal sex', 'in her ass', 'in his ass')
NPC_ANAL_GIVE_KEYWORDS = ('give anal', 'giving anal', 'penetrate anally', 'pegging', 'peg', 'anal give')
ANAL_KEYWORDS = ('anal', 'backdoor', 'asshole', 'pegging')
INTERCOURSE_KEYWORDS = ('intercourse', 'sex', 'fuck', 'penetration', 'inside her', 'inside him', 'pounding', 'thrusting')
KISS_KEYWORDS = ('kiss', 'kisses', 'make out', 'making out', 'lock lips', 'kissing')
DATE_KEYWORDS = ('date', 'romantic date', 'hang out romantically')
ROMANCE_KEYWORDS = ('love', 'romantic', 'feelings', 'confess', 'my heart', 'dating')

INTERCOURSE_MEMORY_KEYWORDS = (
    "shared intimate night", "intercourse", "penetrat", "took her virginity", "took his virginity",
    "made love", "first time together", "intimate night", "slept together", "lost her virginity", "lost his virginity", "sex with"
)
ORAL_GIVE_MEMORY_KEYWORDS = (
    "performed oral", "provided oral", "shared oral", "mutual oral", "took his release", "took her release",
    "sucked", "blowjob", "fellatio", "pleasure with her lips", "pleasure with his lips", "oral intimacy to",
    "tasted his", "tasted her", "went down on", "gave oral"
)
ORAL_RECEIVE_MEMORY_KEYWORDS = (
    "received oral", "first taste of his skill", "first taste of her skill", "eaten out", "cunnilingus",
    "pleasured orally", "oral intimacy from"
)
MANUAL_GIVE_MEMORY_KEYWORDS = (
    "manually stimulated", "stroked his", "stroked her", "gave a handjob", "hand stimulation",
    "manual intimacy to", "manual stimulation to", "fingered", "handjob"
)
MANUAL_RECEIVE_MEMORY_KEYWORDS = (
    "received manual", "fingered by", "touched her intimate", "stimulated by",
    "manual intimacy from", "manual stimulation from"
)
ANAL_GIVE_MEMORY_KEYWORDS = (
    "performed anal", "penetrated anally", "pegged", "anal intimacy to", "gave anal", "fucked anally", "fucked his partner anally"
)
ANAL_RECEIVE_MEMORY_KEYWORDS = (
    "received anal", "taken anally", "anal intimacy from", "anal penetration", "fucked in the ass"
)

__all__ = [
    'EYE_COLORS', 'HAIR_COLORS', 'HAIR_LENGTHS', 'HAIR_STYLES', 'STATURES', 'STATURE_TIERS', 'STATURE_RANK_MAP',
    'PROTAGONIST_STATURE_SPATIAL_FLAIR', 'STATURE_WEIGHTS_MINIATURE', 'STATURE_WEIGHTS_TINY_BEASTFOLK', 'STATURE_WEIGHTS_SMALL_BEASTFOLK',
    'STATURE_WEIGHTS_LARGE_BEASTFOLK', 'STATURE_WEIGHTS_STANDARD', 'STATURE_WEIGHTS_TALL_GRACEFUL',
    'STATURE_WEIGHTS_MALE_STANDARD', 'STATURE_WEIGHTS_FEMALE_STANDARD',
    'STATURE_WEIGHTS_MALE_TALL_GRACEFUL', 'STATURE_WEIGHTS_FEMALE_TALL_GRACEFUL',
    'STATURE_WEIGHTS_MALE_LARGE_BEASTFOLK', 'STATURE_WEIGHTS_FEMALE_LARGE_BEASTFOLK',
    'STATURE_WEIGHTS_MALE_SMALL_BEASTFOLK', 'STATURE_WEIGHTS_FEMALE_SMALL_BEASTFOLK',
    'STATURE_WEIGHTS_MALE_TINY_BEASTFOLK', 'STATURE_WEIGHTS_FEMALE_TINY_BEASTFOLK',
    'STATURE_INCOMPATIBLE_PHYSIQUES',
    'GENDER_INCOMPATIBLE_PHYSIQUES',
    'PHYSIQUE_TIERS', 'PHYSIQUES',
    'normalize_physique', 'heal_physique_for_context',
    'BREAST_SIZES', 'PENIS_SIZES',
    'DIVERSE_BEASTFOLK_COATS', 'DIVERSE_BEASTFOLK_SCALES', 'DIVERSE_BEASTFOLK_EYES', 'COLOR_FAMILIES',
    'SPECIES_TEMPLATES', 'DIVERSE_FEMALE_HAIR_STYLES', 'DIVERSE_MALE_HAIR_STYLES', 'DIVERSE_HAIR_LENGTHS_FEMALE',
    'DIVERSE_HAIR_LENGTHS_MALE', 'PHYSIQUE_FEMALE_TEMPLATES', 'PHYSIQUE_MALE_TEMPLATES', 'UNDERGARMENT_COLOR_PALETTES',
    'FEMALE_BRA_STYLES_PRUDE', 'FEMALE_BRA_STYLES_MODERATE', 'FEMALE_BRA_STYLES_BOLD', 'FEMALE_UNDERWEAR_STYLES_PRUDE',
    'FEMALE_UNDERWEAR_STYLES_MODERATE', 'FEMALE_UNDERWEAR_STYLES_BOLD', 'MALE_UNDERWEAR_STYLES_PRUDE',
    'MALE_UNDERWEAR_STYLES_MODERATE', 'MALE_UNDERWEAR_STYLES_BOLD', 'TRAIT_TEMPLATES', 'MANNERISM_TEMPLATES',
    'IMMUTABLE_PHYSICAL_APPEARANCE_KEYS', 'PREFERENCE_KEYWORDS', 'DISLIKE_KEYWORDS', 'LIKE_KEYWORDS',
    'VALID_MILESTONE_EVENTS', 'NSFW_SCENARIOS',
    'INTIMATE_DEMEANOR_IDS', 'INTIMATE_DEMEANOR_LABELS',
    'INTIMATE_DEMEANOR_FEMALE_TEMPLATES', 'INTIMATE_DEMEANOR_MALE_TEMPLATES',
    'INTIMATE_DEMEANOR_TEMPLATES',
    'INTIMATE_DYNAMIC_IDS', 'INTIMATE_DYNAMIC_LABELS', 'INTIMATE_DYNAMIC_TEMPLATES',
    'EROTIC_OPENNESS_TIERS', 'EROTIC_OPENNESS_TEMPLATES',
    'INTERCOURSE_STATES', 'ORAL_INTIMACY_STATES', 'MANUAL_INTIMACY_STATES', 'ANAL_INTIMACY_STATES', 'TURN_ON_PHYSICAL_HUMANOID_ITEMS',
    'TURN_ON_MAMMALIAN_BEASTFOLK_ITEMS', 'TURN_ON_HORNED_ITEMS', 'TURN_ON_WINGED_ITEMS', 'TURN_ON_SCALY_AQUATIC_ITEMS',
    'TURN_ON_PHYSICAL_ITEMS', 'TURN_ON_ACTION_ITEMS', 'SENSITIVE_SPOT_ITEMS', 'SENSITIVE_SPOT_MAMMALIAN_BEASTFOLK_ITEMS',
    'SENSITIVE_SPOT_HORNED_ITEMS', 'SENSITIVE_SPOT_WINGED_ITEMS', 'SENSITIVE_SPOT_SCALY_AQUATIC_ITEMS',
    'SENSITIVE_SPOT_BEASTFOLK_ITEMS', 'TURN_ON_ITEMS', 'FETISH_ITEMS', 'ACT_PREFERENCE_REGISTRY',
    'SENSITIVE_SPOTS_TEMPLATES', 'TURN_ONS_TEMPLATES', 'FETISH_TEMPLATES', 'PLAYER_ROMANTIC_ACTION_KEYWORDS',
    'NPC_ORAL_RECEIVE_KEYWORDS', 'CONFESSION_KEYWORDS', 'NPC_ORAL_GIVE_KEYWORDS', 'NPC_MANUAL_RECEIVE_KEYWORDS',
    'NPC_MANUAL_GIVE_KEYWORDS', 'NPC_ANAL_RECEIVE_KEYWORDS', 'NPC_ANAL_GIVE_KEYWORDS', 'ANAL_KEYWORDS',
    'INTERCOURSE_KEYWORDS', 'KISS_KEYWORDS', 'DATE_KEYWORDS', 'ROMANCE_KEYWORDS',
    'INTERCOURSE_MEMORY_KEYWORDS', 'ORAL_GIVE_MEMORY_KEYWORDS', 'ORAL_RECEIVE_MEMORY_KEYWORDS',
    'MANUAL_GIVE_MEMORY_KEYWORDS', 'MANUAL_RECEIVE_MEMORY_KEYWORDS',
    'ANAL_GIVE_MEMORY_KEYWORDS', 'ANAL_RECEIVE_MEMORY_KEYWORDS',
    'TURN_OFF_ITEMS', 'TURN_OFF_TEMPLATES', 'TURN_OFF_DETECTION_REGISTRY', 'DESIRES_AND_KINKS_ITEMS',
    'ASSET_SIZE_TIERS', 'FEMALE_ASSET_TEXTURES', 'MALE_ASSET_TEXTURES',
    'FEMALE_ASSET_TEXTURE_TEMPLATES', 'MALE_ASSET_TEXTURE_TEMPLATES',
    'FEMALE_TIER_INCOMPATIBLE_TEXTURES', 'MALE_TIER_INCOMPATIBLE_TEXTURES', 'TIER_INCOMPATIBLE_TEXTURES',
    'ASSET_TEXTURE_LEGACY_MAP_FEMALE', 'ASSET_TEXTURE_LEGACY_MAP_MALE',
    'SPECIES_TEXTURE_AFFINITIES', 'SPECIES_SURFACE_KEYS', 'SPECIES_SURFACE_PROFILES',
    'FEMALE_TEXTURE_NARRATIVE_FLAIR', 'MALE_TEXTURE_NARRATIVE_FLAIR', 'PHYSIQUE_NARRATIVE_FLAIR',
    'REAR_SIZE_TIERS', 'REAR_SIZE_LABELS', 'REAR_ASSET_TEXTURES',
    'REAR_TIER_INCOMPATIBLE_TEXTURES', 'REAR_TEXTURE_SYNONYMS', 'REAR_TEXTURE_NARRATIVE_FLAIR',
    'HEIGHT_PREFERENCE_KEYS', 'PHYSIQUE_PREFERENCE_KEYS', 'GENERAL_BODY_PREFERENCE_KEYS', 'INTIMATE_BODY_PREFERENCE_KEYS', 'BODY_PREFERENCE_KEYS', 'PP_PENETRATIVE_MULTIPLIERS',
    'BODY_PREF_AMBIENT_LIKE_MULT', 'BODY_PREF_TARGETED_LIKE_MULT',
    'BODY_PREF_AMBIENT_DISLIKE_MULT', 'BODY_PREF_TARGETED_DISLIKE_MULT',
    'HEIGHT_PREF_MOD_LIKE_MULT', 'HEIGHT_PREF_STRONG_LIKE_MULT',
    'HEIGHT_PREF_MOD_DISLIKE_MULT', 'HEIGHT_PREF_STRONG_DISLIKE_MULT',
    'HEIGHT_PREF_MOD_LIKE_DC', 'HEIGHT_PREF_STRONG_LIKE_DC', 'HEIGHT_PREF_DISLIKE_DC',
    'PHYSIQUE_PREF_LIKE_DC', 'PHYSIQUE_PREF_DISLIKE_DC', 'PHYSIQUE_PREF_LIKE_MULT', 'PHYSIQUE_PREF_DISLIKE_MULT',
    'ANATOMY_COMBINED_MULT_MIN', 'ANATOMY_COMBINED_MULT_MAX',
    'HUGE_PP_ENTRY_EXCITEMENT_THRESHOLD',
    'OPENNESS_FETISH_CHANCE', 'SOFT_ROMANTIC_FETISH_ITEMS', 'MODERATE_EXCLUDED_FETISH_ITEMS',
    'FEMALE_EXCLUDED_ACT_IDS', 'PRUDE_VIRGIN_EXCLUDED_ACT_IDS',
    'TURN_OFF_VS_ACT_LIKE_CONFLICTS', 'TURN_OFF_VS_FETISH_CONFLICTS', 'MUTUALLY_EXCLUSIVE_ACT_LIKE_PAIRS',
    'SHORT_ANATOMY_SPOT_WORDS', 'ACT_ID_TO_EXPERIENCE_TRACK',
    'COMBINED_INTIMATE_MULT_MIN', 'COMBINED_INTIMATE_MULT_MAX',
    'AROUSED_STACK_MAX', 'AROUSED_STACK_DURATION', 'AROUSED_STACK_BONUS_PER_STACK',
    'EXPLICIT_FINISHER_THRESHOLD', 'PARTNER_VORACIOUS_PLAYER_MULT',
    'DESIRE_EXCITEMENT_MULT', 'KINK_EXCITEMENT_MULT', 'CURIOUS_FIRST_EXCITEMENT_MULT', 'CRIT_SUCCESS_EXCITEMENT_MULT',
    'ACT_LIKE_EXCITEMENT_MULT', 'ACT_DISLIKE_EXCITEMENT_MULT',
    'GIVING_SERVICE_PLAYER_MULT', 'GIVING_SERVICE_NPC_BONUS', 'GIVING_SERVICE_NPC_CAP',
    'FOREPLAY_SPOT_WARMUP_BONUS', 'FOREPLAY_SPOT_WARMUP_CAP',
    'TURN_OFF_EXCITEMENT_DROP', 'MAX_PREFERENCE_DC_PENALTY',
    'DESIRE_AND_KINK_REGISTRY',
    'COMFORT_LIVE_STANDING_FLOOR', 'COMFORT_WARMING_UP_SCORE', 'COMFORT_WARMING_UP_DM_SCORE',
    'COMFORT_TRUSTING_SCORE', 'COMFORT_TRUSTING_MILESTONES_ONLY',
    'ALL_TALK_TEASE_GRADUATION_MILESTONES', 'OPENNESS_RUSHED_WARMUP_MULT',
    'OPENNESS_RUSHED_AROUSAL_THRESHOLD', 'OPENNESS_TENDER_FOREPLAY_MULT',
    'OPENNESS_BOLD_MOMENTUM_MULT', 'OPENNESS_HIDDEN_FIRE_MULT',
    'OPENNESS_HIDDEN_FIRE_DEMAND_BONUS', 'OPENNESS_BYSTANDER_DAMPEN_MULT',
    'OPENNESS_BYSTANDER_THRILL_MULT', 'OPENNESS_MULTIPARTNER_BOLD_MULT',
    'OPENNESS_MULTIPARTNER_SHY_MULT',
]

