"""Single-source-of-truth catalog of 79 canonical intimate preferences across 4 non-overlapping domains."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Literal, Optional, Tuple

PreferenceDomain = Literal["touch_foreplay", "acts_positions", "pacing_style_kink", "dealbreakers"]

PREFERENCE_DOMAINS: Tuple[PreferenceDomain, ...] = (
    "touch_foreplay",
    "acts_positions",
    "pacing_style_kink",
    "dealbreakers",
)


@dataclass(frozen=True)
class PreferenceSpec:
    id: str
    name: str
    domain: PreferenceDomain
    allowed_polarities: Tuple[str, ...]
    is_kink: bool = False
    kink_tier: str = ""
    affinity_tags: Tuple[str, ...] = ()
    conflicts_with: Tuple[str, ...] = ()
    min_openness: str = "prude"
    prude_virgin_excluded: bool = False
    gender_guard: str = ""
    race_tags: Tuple[str, ...] = ()
    experience_track: Optional[str] = None
    stages: Tuple[str, ...] = ("S3", "S4", "S5")
    default_stage: str = "S3"
    sub_intent: str = ""
    structured_signals: Dict[str, Any] = field(default_factory=dict)
    keywords: Tuple[str, ...] = ()
    want_template: str = ""
    choice_template: str = ""


def _spec(
    id: str,
    name: str,
    domain: PreferenceDomain,
    *,
    allowed_polarities: Tuple[str, ...] = ("like", "dislike"),
    is_kink: bool = False,
    kink_tier: str = "",
    affinity_tags: Tuple[str, ...] = (),
    conflicts_with: Tuple[str, ...] = (),
    min_openness: str = "prude",
    prude_virgin_excluded: bool = False,
    gender_guard: str = "",
    race_tags: Tuple[str, ...] = (),
    experience_track: Optional[str] = None,
    stages: Tuple[str, ...] = ("S3", "S4", "S5"),
    default_stage: str = "S3",
    sub_intent: str = "",
    positions: Tuple[str, ...] = (),
    sub_intents: Tuple[str, ...] = (),
    act_types: Tuple[str, ...] = (),
    status_effects: Tuple[str, ...] = (),
    env_flags: Tuple[str, ...] = (),
    keywords: Tuple[str, ...] = (),
    want_template: str = "",
    choice_template: str = "",
) -> PreferenceSpec:
    signals: Dict[str, Any] = {}
    if positions:
        signals["positions"] = positions
    if sub_intents:
        signals["sub_intents"] = sub_intents
    if act_types:
        signals["act_types"] = act_types
    if status_effects:
        signals["status_effects"] = status_effects
    if env_flags:
        signals["env_flags"] = env_flags
    return PreferenceSpec(
        id=id,
        name=name,
        domain=domain,
        allowed_polarities=allowed_polarities,
        is_kink=is_kink,
        kink_tier=kink_tier,
        affinity_tags=affinity_tags,
        conflicts_with=conflicts_with,
        min_openness=min_openness,
        prude_virgin_excluded=prude_virgin_excluded,
        gender_guard=gender_guard,
        race_tags=race_tags,
        experience_track=experience_track,
        stages=stages,
        default_stage=default_stage,
        sub_intent=sub_intent,
        structured_signals=signals,
        keywords=keywords,
        want_template=want_template or f"Wants {name.lower()}",
        choice_template=choice_template or f"Lean into {name.lower()} with {{name}}",
    )


_RAW_CATALOG: Tuple[PreferenceSpec, ...] = (
    # =========================================================================
    # 1. TOUCH, SENSORY & VOCAL FOREPLAY (20 items)
    # =========================================================================
    _spec(
        "eye_contact",
        "Intimate eye contact",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("emotional", "tender", "sensory"),
        conflicts_with=("kink_blindfolds",),
        stages=("S0", "S1", "S2", "S5", "S6"),
        default_stage="S1",
        keywords=("eye contact", "lock eyes", "stare into", "gaze into", "meet her eyes", "meet his eyes"),
        want_template="Wants to lock eyes closely and hold your unbroken gaze",
        choice_template="Lock eyes warmly with {name} and hold {poss} gaze",
    ),
    _spec(
        "breath_on_skin",
        "Breath against sensitive skin",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("sensory", "tender", "pace_slow"),
        stages=("S2", "S3", "S4"),
        default_stage="S2",
        sub_intent="foreplay",
        keywords=("warm breath", "hot breath", "breath against", "breathe against", "exhale softly"),
        want_template="Wants to feel your warm breath brushing against {poss} skin",
        choice_template="Brush warm, unhurried breath along {name}'s neck and collarbone",
    ),
    _spec(
        "breathless_moans",
        "Soft breathless moans",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("vocal", "sensory", "intense"),
        stages=("S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("moan", "moans", "breathless gasp", "whimper softly", "soft gasp"),
        want_template="Wants to hear soft, breathless reactions escaping between touches",
        choice_template="Hold {name} close and whisper softly, savoring every breathless sound",
    ),
    _spec(
        "neck_kisses",
        "Neck kisses",
        "touch_foreplay",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("tender", "sensory", "pace_slow"),
        stages=("S2", "S3", "S4"),
        default_stage="S2",
        sub_intent="kiss",
        keywords=("kiss neck", "kisses along neck", "kissing neck", "neck kiss", "nape kiss", "throat kiss", "kiss her neck", "kiss his neck"),
        want_template="Wants slow, lingering kisses trailed along {poss} neck",
        choice_template="Trail slow, warm kisses along {name}'s neck",
    ),
    _spec(
        "collarbone_kisses",
        "Teasing kisses on collarbone",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("tender", "sensory", "playful"),
        stages=("S2", "S3", "S4"),
        default_stage="S2",
        sub_intent="kiss",
        keywords=("collarbone kiss", "kiss collarbone", "kisses along collarbone", "clavicle", "kiss her collarbone", "kiss his collarbone"),
        want_template="Wants teasing kisses brushed along {poss} collarbone",
        choice_template="Press soft, teasing kisses across {name}'s collarbone",
    ),
    _spec(
        "ear_whispering",
        "Ear whispering",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("vocal", "sensory", "playful"),
        stages=("S1", "S2", "S3"),
        default_stage="S2",
        keywords=("whisper in ear", "whispered in", "murmur against ear", "ear whisper", "against her ear", "against his ear"),
        want_template="Wants low, breathless whispers murmured right beside {poss} ear",
        choice_template="Lean in to murmur a low whisper beside {name}'s ear",
    ),
    _spec(
        "dominant_whispers",
        "Dominant whispers",
        "touch_foreplay",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("dominant", "submissive", "vocal"),
        conflicts_with=("unearned_bossiness",),
        stages=("S2", "S3", "S4", "S5"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("dominant whisper", "commanding whisper", "low command", "whisper firmly", "murmur command"),
        want_template="Wants firm, low-voiced commands murmured against {poss} ear",
        choice_template="Murmur a steady, guiding command close to {name}'s ear",
    ),
    _spec(
        "endearing_names",
        "Being called endearing names",
        "touch_foreplay",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("emotional", "tender", "vocal"),
        stages=("S1", "S2", "S6"),
        default_stage="S1",
        keywords=("sweetheart", "darling", "my love", "pet name", "endearing", "honey"),
        want_template="Wants warm, endearing pet names murmured softly between touches",
        choice_template="Whisper a tender pet name softly to {name} and pull {obj} closer",
    ),
    _spec(
        "gentle_nibbling",
        "Gentle nibbling & biting",
        "touch_foreplay",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("sensory", "playful", "intense"),
        stages=("S2", "S3", "S4"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("nibble", "gentle bite", "nibbling", "tease with teeth", "nip softly"),
        want_template="Wants soft, playful nibbles along warm skin",
        choice_template="Nibble gently along {name}'s ear and jawline with teasing warmth",
    ),
    _spec(
        "hair_stroking",
        "Hair stroking & gentle pulling",
        "touch_foreplay",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("tender", "sensory", "submissive"),
        stages=("S1", "S2", "S3", "S6"),
        default_stage="S1",
        keywords=("stroke hair", "tangle fingers in hair", "hair pulling", "tug hair", "grip hair", "card fingers through", "brush her hair", "brush his hair"),
        want_template="Wants fingers carding gently through {poss} hair",
        choice_template="Thread your fingers tenderly through {name}'s hair",
    ),
    _spec(
        "hand_holding",
        "Hand-holding with interlocked fingers",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("emotional", "tender", "aftercare"),
        stages=("S0", "S1", "S6"),
        default_stage="S1",
        keywords=("interlock fingers", "lace fingers", "hold hands", "hand-holding", "clasp hands", "take her hand", "take his hand"),
        want_template="Wants to lace fingers tightly together and hold close",
        choice_template="Lace your fingers firmly through {name}'s hand",
    ),
    _spec(
        "warm_embraces",
        "Sudden warm embraces",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("emotional", "tender", "aftercare"),
        stages=("S0", "S1", "S2", "S6"),
        default_stage="S1",
        keywords=("sudden embrace", "pull close", "wrap arms tightly", "warm embrace", "hold tight"),
        want_template="Wants to be swept into a tight, warm embrace",
        choice_template="Sweep {name} into a tight, lingering embrace",
    ),
    _spec(
        "forehead_rests",
        "Affectionate forehead rests",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("emotional", "tender", "aftercare"),
        stages=("S0", "S1", "S6"),
        default_stage="S1",
        keywords=("forehead against", "rest forehead", "brow together", "touch foreheads"),
        want_template="Wants to rest {poss} forehead quietly against yours",
        choice_template="Rest your forehead gently against {name}'s and share a quiet breath",
    ),
    _spec(
        "partner_scent",
        "Scent of partner",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("sensory", "emotional", "tender"),
        stages=("S1", "S2", "S6"),
        default_stage="S1",
        keywords=("inhale scent", "breathe in", "scent", "perfume", "musk", "cologne"),
        want_template="Wants to press close and breathe in your warmth and scent",
        choice_template="Draw {name} flush against you to savor each other's warmth and scent",
    ),
    _spec(
        "light_nails",
        "Light nails along skin",
        "touch_foreplay",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("sensory", "playful", "intense"),
        stages=("S3", "S4", "S5"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("light nails", "fingernails", "trace nails", "drag nails", "scratch lightly"),
        want_template="Wants light fingertips and nails dragged faintly down {poss} back",
        choice_template="Trace light fingernails slowly along {name}'s spine and shoulders",
    ),
    _spec(
        "slow_undressing",
        "Slow undressing",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("pace_slow", "sensory", "tender"),
        conflicts_with=("fast_urgent",),
        stages=("S3", "S4"),
        default_stage="S3",
        sub_intent="undress_partner",
        sub_intents=("undress_partner", "undress_self"),
        keywords=("slow undress", "unbutton slowly", "peel off slowly", "slip off slowly", "undress slowly", "unfasten slowly"),
        want_template="Wants every button and layer peeled back slowly without rushing",
        choice_template="Take your time slowly unfastening {name}'s layers with lingering touches",
    ),
    _spec(
        "physical_worship",
        "Gentle physical worship",
        "touch_foreplay",
        allowed_polarities=("like",),
        affinity_tags=("devoted", "tender", "sensory"),
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("worship", "reverent touch", "adore every inch", "tender worship", "devoted touch"),
        want_template="Wants reverent, unhurried adoration traced over bare skin",
        choice_template="Trace slow, reverent kisses and palms over {name}'s warm skin",
    ),
    _spec(
        "chest_breast_play",
        "Chest & breast play",
        "touch_foreplay",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("sensory", "tender", "manual"),
        stages=("S3", "S4", "S5"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("fondle breast", "cup breast", "caress chest", "nipple", "cleavage", "bust", "kiss her chest", "kiss his chest", "grope breast"),
        want_template="Wants warm, attentive hands and lips focused across {poss} chest",
        choice_template="Cup and caress {name}'s chest with slow, attentive warmth",
    ),
    _spec(
        "manual_giving",
        "Giving manual intimacy",
        "touch_foreplay",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("devoted", "manual", "sensory"),
        experience_track="manual",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="manual_receive",  # player receives -> NPC gives
        sub_intents=("manual_receive", "manual_mutual"),
        act_types=("manual_receive", "manual_mutual"),
        keywords=("stroke you", "strokes you", "handjob", "use her hand", "use his hand", "her fingers", "his fingers"),
        want_template="Wants to use {poss} hands to tease and build your pleasure slowly",
        choice_template="Invite {name} to take the lead with {poss} attentive hands",
    ),
    _spec(
        "manual_receiving",
        "Receiving manual intimacy",
        "touch_foreplay",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("manual", "sensory", "submissive"),
        experience_track="manual",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="manual_give",  # player gives -> NPC receives
        sub_intents=("manual_give", "manual_mutual"),
        act_types=("manual_give", "manual_mutual"),
        keywords=("finger her", "finger him", "stroke her", "stroke him", "use your fingers", "use your hand", "between her thighs", "between his thighs"),
        want_template="Wants to feel your skilled fingers and palms teasing {obj} closely",
        choice_template="Slide your hand tenderly between {name}'s thighs to tease {obj}",
    ),

    # =========================================================================
    # 2. ACTS, POSITIONS & FINISHES (19 items)
    # =========================================================================
    _spec(
        "self_pleasure",
        "Self-pleasure & watching",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("manual", "sensory", "exhibition", "playful"),
        min_openness="moderate",
        stages=("S2", "S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="self_pleasure_partner",
        sub_intents=("self_pleasure_partner", "self_pleasure_mutual", "self_pleasure_player"),
        act_types=("self_pleasure_partner", "self_pleasure_mutual", "self_pleasure_player"),
        keywords=(
            "self-pleasure", "self pleasure", "masturbat", "touch yourself", "touch herself", "touch himself",
            "pleasure yourself", "pleasure herself", "pleasure himself", "play with yourself", "play with herself",
            "play with himself", "stroke yourself", "finger yourself", "rub yourself", "watch her touch",
            "watch him touch", "put on a show", "solo play",
        ),
        want_template="Wants to touch {obj}self slowly while you watch every reaction",
        choice_template="Invite {name} to touch {obj}self slowly while you watch closely",
    ),
    _spec(
        "missionary",
        "Face-to-face missionary",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("penetrative", "emotional", "tender"),
        experience_track="intercourse",
        stages=("S5",),
        default_stage="S5",
        sub_intent="intercourse",
        positions=("missionary",),
        keywords=("missionary", "face-to-face", "face to face", "looking into eyes on back", "chest to chest"),
        want_template="Wants to lock eyes chest-to-chest in deep, intimate closeness",
        choice_template="Ease into close face-to-face missionary with {name}",
    ),
    _spec(
        "cowgirl_riding",
        "Riding / On top (Cowgirl)",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("penetrative", "dominant", "stamina"),
        experience_track="intercourse",
        stages=("S5",),
        default_stage="S5",
        sub_intent="intercourse",
        positions=("cowgirl",),
        keywords=("cowgirl", "riding", "ride", "straddle", "on top", "reverse cowgirl"),
        want_template="Wants to climb onto your lap and set {poss} own rhythm above you",
        choice_template="Pull {name} over your lap to ride at {poss} own pace",
    ),
    _spec(
        "from_behind",
        "From behind (Doggy style)",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("penetrative", "intense", "submissive"),
        experience_track="intercourse",
        stages=("S5",),
        default_stage="S5",
        sub_intent="intercourse",
        positions=("from_behind",),
        keywords=("from behind", "doggy", "doggy style", "rear entry", "take from behind", "hands and knees"),
        want_template="Wants to arch {poss} back and feel you hold {poss} hips from behind",
        choice_template="Guide {name} forward and hold {poss} hips closely from behind",
    ),
    _spec(
        "spooning",
        "Spooning & back embrace",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("penetrative", "tender", "pace_slow", "aftercare"),
        experience_track="intercourse",
        stages=("S5", "S6"),
        default_stage="S5",
        sub_intent="intercourse",
        positions=("spooning",),
        keywords=("spooning", "spoon", "side by side", "back embrace", "wrapped around from behind"),
        want_template="Wants to curl tight against your chest in warm, wrapped closeness",
        choice_template="Hold {name} close side-by-side in a warm spooning embrace",
    ),
    _spec(
        "seated_lap",
        "Seated lap embrace (Lotus)",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("penetrative", "emotional", "tender", "sensory"),
        experience_track="intercourse",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="intercourse",
        positions=("seated_lap",),
        keywords=("seated lap", "lotus position", "on your lap", "straddling your lap", "face-to-face seated"),
        want_template="Wants to settle flush onto your lap wrapped chest-to-chest",
        choice_template="Seat {name} warmly in your lap wrapped chest-to-chest",
    ),
    _spec(
        "standing_wall",
        "Standing against the wall",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("penetrative", "intense", "pace_fast", "stamina"),
        experience_track="intercourse",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="intercourse",
        positions=("embrace_standing",),
        keywords=("against the wall", "standing embrace", "pinned against wall", "standing sex", "press against the wall"),
        want_template="Wants to be pressed breathlessly against the wall in a heated embrace",
        choice_template="Draw {name} flush against the wall in a breathless standing embrace",
    ),
    _spec(
        "giving_oral",
        "Giving oral intimacy",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("oral", "devoted", "submissive"),
        experience_track="oral",
        stages=("S4", "S5"),
        default_stage="S4",
        sub_intent="oral_receive",  # player receives -> NPC gives
        sub_intents=("oral_receive", "oral_mutual"),
        act_types=("oral_receive", "oral_mutual"),
        positions=("oral_receive_kneeling", "oral_69"),
        keywords=("give oral", "giving oral", "oral give", "go down on you", "her mouth around", "his mouth around", "takes you in"),
        want_template="Wants to go down on you and savor every reaction",
        choice_template="Invite {name} to pleasure you slowly with {poss} mouth",
    ),
    _spec(
        "receiving_oral",
        "Receiving oral intimacy",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("oral", "sensory", "submissive"),
        experience_track="oral",
        stages=("S4", "S5"),
        default_stage="S4",
        sub_intent="oral_give",  # player gives -> NPC receives
        sub_intents=("oral_give", "oral_mutual"),
        act_types=("oral_give", "oral_mutual"),
        positions=("oral_give_kneeling", "oral_69"),
        keywords=("receive oral", "receiving oral", "oral receive", "eat out", "eating out", "cunnilingus", "go down on her", "go down on him"),
        want_template="Wants you to go down on {obj} with slow, attentive focus",
        choice_template="Kneel close and please {name} slowly with your lips and tongue",
    ),
    _spec(
        "mutual_oral_69",
        "Mutual oral (69)",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("oral", "playful", "intense", "stamina"),
        experience_track="oral",
        stages=("S4", "S5"),
        default_stage="S4",
        sub_intent="oral_mutual",
        sub_intents=("oral_mutual",),
        act_types=("oral_mutual",),
        positions=("oral_69",),
        keywords=("69", "sixty-nine", "mutual oral", "each other's mouth", "oral mutual"),
        want_template="Wants to tangle head-to-foot in shared mutual oral rhythm",
        choice_template="Shift into mutual oral closeness with {name} in shared rhythm",
    ),
    _spec(
        "thigh_intercrural",
        "Thigh & body gliding",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("tender", "sensory", "pace_slow"),
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("intercrural", "between her thighs", "between his thighs", "thigh friction", "body glide", "thighjob", "grind against"),
        want_template="Wants slow, warm friction pressed snugly between {poss} thighs",
        choice_template="Hold {name} tight and glide slowly against the warmth of {poss} thighs",
    ),
    _spec(
        "giving_anal",
        "Giving anal intimacy",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("anal", "dominant", "intense"),
        conflicts_with=(),
        min_openness="moderate",
        prude_virgin_excluded=True,
        gender_guard="non_female",
        experience_track="anal",
        stages=("S5",),
        default_stage="S5",
        sub_intent="anal_receive",  # player receives -> NPC gives
        sub_intents=("anal_receive",),
        act_types=("anal_receive",),
        keywords=("give anal", "giving anal", "penetrate anally", "anal give"),
        want_template="Wants to take the lead in slow, deep backdoor intimacy",
        choice_template="Let {name} guide slow, patient backdoor intimacy",
    ),
    _spec(
        "receiving_anal",
        "Receiving anal intimacy",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("anal", "intense", "submissive"),
        min_openness="moderate",
        prude_virgin_excluded=True,
        experience_track="anal",
        stages=("S5",),
        default_stage="S5",
        sub_intent="anal_give",  # player gives -> NPC receives
        sub_intents=("anal_give",),
        act_types=("anal_give",),
        positions=("anal_from_behind",),
        keywords=("receive anal", "receiving anal", "taken anally", "backdoor", "anal", "anus", "pegging", "peg", "anal receive"),
        want_template="Wants to open up slowly to deep, patient backdoor intimacy",
        choice_template="Guide {name} gently into slow, unhurried backdoor intimacy",
    ),
    _spec(
        "swallowing",
        "Swallowing climax",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("oral", "devoted", "intense"),
        min_openness="moderate",
        prude_virgin_excluded=True,
        experience_track="oral",
        stages=("S5",),
        default_stage="S5",
        sub_intent="oral_receive",
        keywords=("swallow", "swallowing", "drink climax", "swallow down"),
        want_template="Wants to take every drop of your release warmly on {poss} tongue",
        choice_template="Hold {name} gently close as you finish warmly inside {poss} mouth",
    ),
    _spec(
        "facial",
        "Facial climax",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("oral", "intense", "exhibition"),
        conflicts_with=("crude_degradation",),
        min_openness="moderate",
        prude_virgin_excluded=True,
        experience_track="oral",
        stages=("S5",),
        default_stage="S5",
        sub_intent="oral_receive",
        keywords=("facial", "climax on face", "on her face", "on his face", "across face"),
        want_template="Wants to feel your warm finish across {poss} flushed skin",
        choice_template="Finish warmly across {name}'s flushed cheek and lips",
    ),
    _spec(
        "internal_finish",
        "Internal finish",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("penetrative", "emotional", "intense"),
        min_openness="moderate",
        prude_virgin_excluded=True,
        experience_track="intercourse",
        stages=("S5",),
        default_stage="S5",
        sub_intent="intercourse",
        keywords=("finish inside", "cum inside", "internal finish", "creampie", "release inside", "fill her", "fill him"),
        want_template="Wants to hold you tight and feel your release deep inside",
        choice_template="Hold {name} flush against you and finish deeply inside",
    ),
    _spec(
        "body_finish",
        "Finishing on bare skin",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("sensory", "intense", "playful"),
        min_openness="moderate",
        experience_track="intercourse",
        stages=("S5",),
        default_stage="S5",
        sub_intent="intercourse",
        keywords=("pull out", "finish on her", "finish on his", "across her stomach", "across her chest", "body finish", "on bare skin"),
        want_template="Wants to pull back at the peak and feel warm release over bare skin",
        choice_template="Draw back at the peak to finish over {name}'s warm skin",
    ),
    _spec(
        "multiple_rounds",
        "Multiple rounds & stamina",
        "acts_positions",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("stamina", "intense", "pace_fast"),
        min_openness="moderate",
        stages=("S5", "S6"),
        default_stage="S6",
        sub_intent="round_two",
        sub_intents=("round_two",),
        env_flags=("round_two",),
        keywords=("round two", "another round", "second round", "go again", "keep going", "multiple rounds", "not done yet"),
        want_template="Wants to catch a single breath and plunge straight into another round",
        choice_template="Draw {name} back in breathlessly for another heated round",
    ),
    _spec(
        "tender_aftercare",
        "Aftercare & cuddling",
        "acts_positions",
        allowed_polarities=("like",),
        affinity_tags=("aftercare", "emotional", "tender"),
        stages=("S6",),
        default_stage="S6",
        sub_intent="aftercare",
        sub_intents=("aftercare",),
        positions=("aftercare_cuddle",),
        keywords=("aftercare", "cuddle after", "wipe clean", "wrap in blanket", "hold after climax", "post-climax warmth", "tender aftercare"),
        want_template="Wants lingering blankets, wiped warmth, and quiet cuddling afterward",
        choice_template="Wrap {name} close in tender aftercare and quiet warmth",
    ),

    # =========================================================================
    # 3. PACING, POWER STYLE (6) & SIGNATURE KINKS (20) = 26 items
    # =========================================================================
    _spec(
        "slow_sensual",
        "Slow & sensual pacing",
        "pacing_style_kink",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("pace_slow", "tender", "emotional"),
        conflicts_with=("fast_urgent",),
        stages=("S2", "S3", "S4", "S5"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("slow", "sensual", "slowly", "unhurried", "lingering", "tender pace"),
        want_template="Wants to keep every touch slow, deep, and unhurried",
        choice_template="Keep a slow, unhurried sensual rhythm with {name}",
    ),
    _spec(
        "fast_urgent",
        "Fast & passionate urgency",
        "pacing_style_kink",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("pace_fast", "intense", "stamina"),
        conflicts_with=("slow_sensual", "slow_undressing", "rushed_impatience"),
        stages=("S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("fast", "urgent", "urgency", "feverish", "hungry pace", "passionate speed", "breathless rush"),
        want_template="Wants to pick up a breathless, feverish rhythm together",
        choice_template="Pick up a breathless, urgent pace against {name}",
    ),
    _spec(
        "prolonged_teasing",
        "Prolonged foreplay & teasing",
        "pacing_style_kink",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("playful", "pace_slow", "sensory"),
        stages=("S1", "S2", "S3", "S4"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("foreplay", "teasing", "playful tease", "tease", "prolonged", "banter", "building anticipation", "smirk"),
        want_template="Wants playful, drawn-out teasing that builds unbearable anticipation",
        choice_template="Draw out playful teasing touches to build anticipation with {name}",
    ),
    _spec(
        "taking_charge",
        "Taking physical charge / leading",
        "pacing_style_kink",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("dominant", "stamina", "intense"),
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("take charge", "taking charge", "in command", "dominant pace", "guiding pace", "leading", "lead the pace"),
        want_template="Wants to take firm physical control and guide every beat",
        choice_template="Step back slightly and let {name} take confident charge of the pace",
    ),
    _spec(
        "yielding_control",
        "Yielding control / gentle pinning",
        "pacing_style_kink",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("submissive", "emotional", "sensory"),
        conflicts_with=("unearned_bossiness",),
        stages=("S3", "S4", "S5"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("pin against", "pinned", "hold wrists down", "press down gently", "submit", "obey", "kneel", "let me lead", "yield to me", "submission", "dominate softly"),
        want_template="Wants you to pin {poss} wrists gently and guide every movement",
        choice_template="Hold {name}'s wrists gently and take steady, reassuring control",
    ),
    _spec(
        "firm_rough_play",
        "Rough handling & firm grips",
        "pacing_style_kink",
        allowed_polarities=("like", "dislike"),
        affinity_tags=("intense", "pace_fast", "dominant", "submissive"),
        conflicts_with=("clumsy_rough_handling", "aggressive_biting", "crude_degradation"),
        min_openness="moderate",
        stages=("S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("rough", "firm grip", "gripping tightly", "aggressive touch", "hard grip", "strong grip"),
        want_template="Wants firm, anchoring grips holding {obj} tight in rising heat",
        choice_template="Grip {name}'s hips firmly and hold {obj} tight with passionate intensity",
    ),

    # --- 20 Signature Kinks ---
    _spec(
        "kink_praise",
        "Praise kink & verbal validation",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="soft",
        affinity_tags=("kink_soft", "vocal", "emotional", "devoted"),
        min_openness="prude",
        stages=("S2", "S3", "S4", "S5"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("praise", "good girl", "good boy", "so proud of you", "doing so well", "perfect for me", "so good for me"),
        want_template="Wants breathless praise and warm verbal validation through every touch",
        choice_template="Whisper heartfelt praise against {name}'s ear as you hold {obj} close",
    ),
    _spec(
        "kink_lingerie",
        "Lingerie & silk costumes",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="soft",
        affinity_tags=("kink_soft", "sensory", "playful"),
        min_openness="prude",
        stages=("S3", "S4"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("lingerie", "silk costume", "lace", "stockings", "garter", "corset"),
        want_template="Wants to savor delicate silk, lace, and half-worn lingerie",
        choice_template="Trace admiring fingers along the lace and silk draping {name}",
    ),
    _spec(
        "kink_massage_oil",
        "Massage oils & tactile worship",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="soft",
        affinity_tags=("kink_soft", "sensory", "devoted", "pace_slow"),
        min_openness="prude",
        stages=("S3", "S4", "S6"),
        default_stage="S3",
        sub_intent="foreplay",
        status_effects=("relaxed & warm", "tactile_excitement_mult"),
        keywords=("massage oil", "rub oil", "slick oil", "oil massage", "scented oil", "warm oil"),
        want_template="Wants warm scented massage oil gliding across bare shoulders and back",
        choice_template="Smooth warm oil across {name}'s shoulders and back with unhurried palms",
    ),
    _spec(
        "kink_romantic_worship",
        "Devoted romantic worship",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="soft",
        affinity_tags=("kink_soft", "devoted", "emotional", "aftercare"),
        min_openness="prude",
        stages=("S2", "S3", "S4", "S6"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("romantic worship", "cherish every inch", "adoring gaze", "devoted kiss", "treasured"),
        want_template="Wants breathless, reverent devotion honoring every touch like a vow",
        choice_template="Kiss {name}'s hands and throat with deep, unhurried devotion",
    ),
    _spec(
        "kink_petplay",
        "Petplay & ear/tail caressing",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "playful", "submissive", "sensory"),
        min_openness="moderate",
        race_tags=("fox", "beast", "wolf", "cat", "neko", "kitsune", "rabbit", "bunny", "anthro"),
        stages=("S2", "S3", "S4"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("petplay", "pet play", "caress tail", "rub ears", "scratch behind ear", "good pet"),
        want_template="Wants playful ear scratches, tail caresses, and affectionate petplay",
        choice_template="Scratch gently behind {name}'s ears with playful, affectionate warmth",
    ),
    _spec(
        "kink_blindfolds",
        "Blindfolds & sensory deprivation",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "sensory", "submissive"),
        conflicts_with=("eye_contact",),
        min_openness="moderate",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("blindfold", "blindfolded", "cover eyes", "sensory deprivation", "silk sash over eyes"),
        want_template="Wants sight stolen by a soft silk sash so every touch hits twice as sharply",
        choice_template="Slip a soft sash lightly over {name}'s eyes and trace unexpected kisses",
    ),
    _spec(
        "kink_silk_restraints",
        "Light silk restraints",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "submissive", "dominant"),
        conflicts_with=("clumsy_rough_handling",),
        min_openness="moderate",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("silk restraint", "tie wrists", "bind wrists", "bound with ribbon", "scarf around wrists"),
        want_template="Wants wrists bound loosely in soft ribbon or silk to yield safely",
        choice_template="Bind {name}'s wrists gently with soft silk ribbon before teasing closer",
    ),
    _spec(
        "kink_costume_roleplay",
        "Costume / uniform roleplay",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "playful", "exhibition"),
        min_openness="moderate",
        stages=("S3", "S4", "S5"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("roleplay", "uniform", "costume", "pretend to be", "maid", "knight"),
        want_template="Wants playful uniform or character roleplay in private",
        choice_template="Play along with {name}'s teasing roleplay scenario and step closer",
    ),
    _spec(
        "kink_biting_marking",
        "Biting & marking",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "intense", "dominant"),
        conflicts_with=("aggressive_biting",),
        min_openness="moderate",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("hickey", "love bite", "leave a mark", "marking", "bite mark"),
        want_template="Wants possessive love bites and lingering marks left along warm skin",
        choice_template="Press a possessive love bite along {name}'s shoulder and collarbone",
    ),
    _spec(
        "kink_temperature_play",
        "Temperature play (ice & warmth)",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "sensory", "playful"),
        min_openness="moderate",
        stages=("S3", "S4"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("ice cube", "melt ice", "warm wax", "chill against", "temperature play"),
        want_template="Wants sharp shivers between cool ice and feverish skin warmth",
        choice_template="Alternate cool teasing strokes with warm breath along {name}'s skin",
    ),
    _spec(
        "kink_edging_denial",
        "Overstimulation & gentle edging",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "pace_slow", "dominant", "playful"),
        min_openness="moderate",
        stages=("S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("edge", "edging", "overstimulat", "hold back", "right on the brink", "don't cum yet", "denial"),
        want_template="Wants to be teased right up to the trembling brink and held there",
        choice_template="Slow your rhythm right at {name}'s brink to edge {obj} breathlessly",
    ),
    _spec(
        "kink_mirror_exhibition",
        "Mirror observation & exhibition",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "exhibition", "playful"),
        conflicts_with=("careless_exposure",),
        min_openness="moderate",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("mirror", "watch yourself", "reflection", "exhibition"),
        want_template="Wants to watch tangled silhouettes unfold together in the mirror",
        choice_template="Angle {name} toward the mirror so you can watch each reaction together",
    ),
    _spec(
        "kink_dirty_talk",
        "Audio stimulation / dirty talk",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "vocal", "intense"),
        conflicts_with=("crude_degradation",),
        min_openness="moderate",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("dirty talk", "filthy whisper", "talk dirty", "explicitly describe", "lewd words", "husky whisper"),
        want_template="Wants husky, shameless whispered descriptions right against {poss} ear",
        choice_template="Whisper shameless, heated words close to {name}'s ear",
    ),
    _spec(
        "kink_mutual_voyeurism",
        "Mutual masturbation / voyeurism",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="moderate",
        affinity_tags=("kink_moderate", "exhibition", "sensory", "manual"),
        min_openness="moderate",
        stages=("S3", "S4"),
        default_stage="S4",
        sub_intent="manual_give",
        keywords=("touch yourself", "watch you touch", "mutual masturbation", "masturbate together", "watch each other"),
        want_template="Wants to watch each other touch openly under charged eyes",
        choice_template="Hold {name}'s gaze and invite {obj} to touch {obj}self while you watch",
    ),
    _spec(
        "kink_public_thrill",
        "Public thrill & risk of being caught",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="intense",
        affinity_tags=("kink_intense", "exhibition", "playful", "pace_fast"),
        conflicts_with=("careless_exposure",),
        min_openness="bold",
        stages=("S2", "S3", "S4"),
        default_stage="S3",
        sub_intent="foreplay",
        env_flags=("has_bystanders",),
        keywords=("caught", "risk of", "someone walks in", "public", "behind closed door", "quietly so nobody"),
        want_template="Wants hushed, daring closeness with the thrill of nearly being caught",
        choice_template="Keep {name} hushed and close, leaning into the daring thrill of secrecy",
    ),
    _spec(
        "kink_impact_spanking",
        "Impact play & gentle spanking",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="intense",
        affinity_tags=("kink_intense", "intense", "dominant", "submissive"),
        conflicts_with=("clumsy_rough_handling",),
        min_openness="bold",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("spank", "spanking", "smack", "slap rear", "paddle", "playful swat"),
        want_template="Wants crisp, playful swats and stinging warmth across {poss} rear",
        choice_template="Deliver a firm, playful swat to {name}'s rear before soothing it warm",
    ),
    _spec(
        "kink_collaring",
        "Collaring & leashes",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="intense",
        affinity_tags=("kink_intense", "dominant", "submissive"),
        conflicts_with=("clumsy_rough_handling", "crude_degradation", "unearned_bossiness"),
        min_openness="bold",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("collar", "leash", "clasp collar", "tug leash"),
        want_template="Wants the unmistakable weight of a clasped collar claiming devotion",
        choice_template="Trace the collar line around {name}'s throat with possessive warmth",
    ),
    _spec(
        "kink_shibari",
        "Bondage & shibari ropework",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="intense",
        affinity_tags=("kink_intense", "submissive", "dominant", "sensory"),
        conflicts_with=("clumsy_rough_handling",),
        min_openness="bold",
        stages=("S3", "S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("shibari", "rope", "knot", "ropework", "tie up in rope", "bondage"),
        want_template="Wants intricate ropework framing bare curves in total trust",
        choice_template="Secure soft rope loops carefully around {name} before drawing close",
    ),
    _spec(
        "kink_breath_play",
        "Breath play (light)",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="intense",
        affinity_tags=("kink_intense", "intense", "submissive"),
        conflicts_with=("clumsy_rough_handling",),
        min_openness="bold",
        stages=("S4", "S5"),
        default_stage="S4",
        sub_intent="foreplay",
        keywords=("breath play", "hand around throat", "light choke", "squeeze throat lightly"),
        want_template="Wants a careful, resting palm along {poss} throat that steals a gasp",
        choice_template="Rest a warm, steady hand along the sides of {name}'s throat",
    ),
    _spec(
        "kink_latex_leather",
        "Latex & leather accents",
        "pacing_style_kink",
        allowed_polarities=("kink",),
        is_kink=True,
        kink_tier="intense",
        affinity_tags=("kink_intense", "sensory", "dominant", "exhibition"),
        min_openness="bold",
        stages=("S3", "S4", "S5"),
        default_stage="S3",
        sub_intent="foreplay",
        keywords=("latex", "leather", "harness", "vinyl", "boots"),
        want_template="Wants sleek leather straps, polished boots, or glossy accents against skin",
        choice_template="Trace sleek leather or fitted accents along {name}'s bare waist",
    ),

    # =========================================================================
    # 4. DEALBREAKERS / BEHAVIORAL DISLIKES (14 items)
    # =========================================================================
    _spec(
        "rushed_impatience",
        "Rushed impatience & entitlement",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("pace_slow", "emotional", "dignity"),
        conflicts_with=("fast_urgent",),
        keywords=("hurry", "hurry up", "rush", "faster", "skip foreplay", "get on with it", "waste time", "impatient", "demand", "entitled"),
    ),
    _spec(
        "dead_silence",
        "Dead silence & emotional detachment",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("emotional", "vocal", "tender"),
        keywords=("dead silence", "cold silence", "in silence", "silence", "silent", "ignoring", "detached", "emotionless", "look away", "stare blankly", "bored"),
    ),
    _spec(
        "crude_degradation",
        "Crude degradation & insults",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("dignity", "emotional", "tender"),
        conflicts_with=("facial", "firm_rough_play", "kink_dirty_talk", "kink_collaring"),
        keywords=("degrade", "insult", "whore", "slut", "bitch", "filthy", "humiliate", "name-calling", "crude"),
    ),
    _spec(
        "clumsy_rough_handling",
        "Clumsy / careless rough handling",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("tender", "pace_slow", "dignity"),
        conflicts_with=("firm_rough_play", "kink_silk_restraints", "kink_impact_spanking", "kink_collaring", "kink_shibari", "kink_breath_play"),
        keywords=("yank", "pinch hard", "bruise", "careless", "clumsy", "painful grip", "rough squeeze", "drag roughly", "harsh tug", "yank hair", "careless rough handling", "clumsy rough handling", "too rough", "painful rough", "aggressive rough", "rough aggressive", "aggressive handling", "force down"),
    ),
    _spec(
        "unearned_bossiness",
        "Unearned bossiness & arrogance",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("dignity", "dominant"),
        conflicts_with=("dominant_whispers", "yielding_control", "kink_collaring"),
        keywords=("order around", "bark orders", "obey me", "arrogant", "boss around", "know your place", "subjugate"),
    ),
    _spec(
        "limp_passivity",
        "Limp passivity & lack of effort",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("stamina", "dominant", "playful"),
        keywords=("lie still", "do nothing", "dead weight", "limp", "passive", "motionless", "make no effort", "unresponsive"),
    ),
    _spec(
        "poor_hygiene",
        "Poor hygiene & neglect",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("hygiene", "dignity"),
        env_flags=("player_is_bloodied",),
        keywords=("grimy", "unwashed", "sweaty stench", "bad breath", "dirty clothes", "foul smell", "muddy", "filth"),
    ),
    _spec(
        "purely_transactional",
        "Purely transactional feeling",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("emotional", "devoted", "tender"),
        keywords=("transactional", "like an object", "treat as tool", "pay for", "deal is a deal", "business", "commodity", "use for pleasure"),
    ),
    _spec(
        "careless_exposure",
        "Lack of discretion & careless exposure",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("discretion", "dignity"),
        conflicts_with=("kink_public_thrill", "kink_mirror_exhibition"),
        env_flags=("has_bystanders",),
        keywords=("leave door open", "let anyone see", "make loud noise", "expose in public", "broadcast", "careless risk", "draw crowd"),
    ),
    _spec(
        "aggressive_biting",
        "Overly aggressive biting or pinching",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("tender", "dignity"),
        conflicts_with=("firm_rough_play", "kink_biting_marking"),
        keywords=("bite hard", "draw blood", "painful bite", "dig nails", "sharp pinch", "excessive force"),
    ),
    _spec(
        "mocking_vulnerability",
        "Mocking or laughing at vulnerability",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("emotional", "dignity", "tender"),
        keywords=("laugh at", "mock", "ridicule", "giggle at size", "tease cruelly", "make fun of", "scoff"),
    ),
    _spec(
        "invasive_prying",
        "Prying into past intimacy & personal secrets",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("discretion", "dignity"),
        keywords=("past experience", "past intimacy", "past relationship", "dating history", "body count", "intimate secrets", "interrogate", "prying", "demand secrets", "past partner", "challenge her about past", "challenge him about past"),
    ),
    _spec(
        "smothering_clinginess",
        "Smothering clinginess during intimacy",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("stamina", "playful", "pace_fast"),
        keywords=("cling desperately", "smother", "whine", "needy", "beg continuously", "possessive grasp"),
    ),
    _spec(
        "ignoring_aftercare",
        "Leaving abruptly without aftercare",
        "dealbreakers",
        allowed_polarities=("dislike",),
        affinity_tags=("aftercare", "emotional", "tender"),
        env_flags=("abrupt_exit_unsatisfied",),
        keywords=("leave immediately after", "skip aftercare", "walk out after", "brush off after", "turn back right after"),
    ),
)


def _build_symmetric_catalog(raw_specs: Tuple[PreferenceSpec, ...]) -> Dict[str, PreferenceSpec]:
    by_id: Dict[str, PreferenceSpec] = {}
    for sp in raw_specs:
        if sp.id in by_id:
            raise ValueError(f"Duplicate preference id: {sp.id}")
        by_id[sp.id] = sp

    sym_conflicts: Dict[str, set[str]] = {pid: set(sp.conflicts_with) for pid, sp in by_id.items()}
    for pid, sp in by_id.items():
        for cid in sp.conflicts_with:
            if cid not in by_id:
                raise ValueError(f"Unknown conflict target '{cid}' referenced by '{pid}'")
            sym_conflicts[cid].add(pid)

    return {
        pid: PreferenceSpec(
            id=sp.id,
            name=sp.name,
            domain=sp.domain,
            allowed_polarities=sp.allowed_polarities,
            is_kink=sp.is_kink,
            kink_tier=sp.kink_tier,
            affinity_tags=sp.affinity_tags,
            conflicts_with=tuple(sorted(sym_conflicts[pid])),
            min_openness=sp.min_openness,
            prude_virgin_excluded=sp.prude_virgin_excluded,
            gender_guard=sp.gender_guard,
            race_tags=sp.race_tags,
            experience_track=sp.experience_track,
            stages=sp.stages,
            default_stage=sp.default_stage,
            sub_intent=sp.sub_intent,
            structured_signals=dict(sp.structured_signals),
            keywords=sp.keywords,
            want_template=sp.want_template,
            choice_template=sp.choice_template,
        )
        for pid, sp in by_id.items()
    }


INTIMATE_PREFERENCE_CATALOG: Dict[str, PreferenceSpec] = _build_symmetric_catalog(_RAW_CATALOG)


def _norm_alias_key(raw: str) -> str:
    cleaned = re.sub(r"\s*\((?:physical|action|vanilla)\)\s*", " ", str(raw or ""), flags=re.IGNORECASE)
    cleaned = re.sub(r"[\s_\-/&,]+", " ", cleaned.strip().lower()).strip()
    return cleaned


_EXPLICIT_LEGACY_ALIASES: Dict[str, str] = {
    # Legacy desires / acts / kinks that merged
    "passionate_urgency": "fast_urgent",
    "passionate urgency": "fast_urgent",
    "fast & urgent pacing": "fast_urgent",
    "playful_teasing": "prolonged_teasing",
    "playful teasing": "prolonged_teasing",
    "pinned_gently": "yielding_control",
    "being pinned gently": "yielding_control",
    "gentle_dom_sub": "yielding_control",
    "gentle dominance / submission": "yielding_control",
    "gentle dominance submission": "yielding_control",
    "rough_handling": "firm_rough_play",
    "rough handling": "firm_rough_play",
    "rough handling & firm grips": "firm_rough_play",
    "anal_aversion": "receiving_anal",
    "anal play & backdoor intimacy": "receiving_anal",
    "anal play backdoor intimacy": "receiving_anal",
    "aftercare": "tender_aftercare",
    "aftercare obsession": "tender_aftercare",
    # Legacy kink IDs -> canonical kink_* IDs
    "praise_kink": "kink_praise",
    "lingerie_costumes": "kink_lingerie",
    "massage_oils": "kink_massage_oil",
    "petplay": "kink_petplay",
    "blindfolds": "kink_blindfolds",
    "silk_restraints": "kink_silk_restraints",
    "costume_roleplay": "kink_costume_roleplay",
    "biting_marking": "kink_biting_marking",
    "temperature_play": "kink_temperature_play",
    "edging": "kink_edging_denial",
    "mirror_exhibition": "kink_mirror_exhibition",
    "dirty_talk": "kink_dirty_talk",
    "mutual_voyeurism": "kink_mutual_voyeurism",
    "public_thrill": "kink_public_thrill",
    "impact_spanking": "kink_impact_spanking",
    "collaring": "kink_collaring",
    "shibari": "kink_shibari",
    "breath_play": "kink_breath_play",
    "latex_leather": "kink_latex_leather",
    # Common shorthand / legacy freeform
    "bondage & light restraint": "kink_silk_restraints",
    "bondage light restraint": "kink_silk_restraints",
    "ear nibbling": "gentle_nibbling",
    "aggressive hair pulling": "clumsy_rough_handling",
    "aggressive rough handling": "clumsy_rough_handling",
    "sudden biting & harsh pain": "aggressive_biting",
    "dirty talk & crude vulgarity": "crude_degradation",
    "dead silence": "dead_silence",
    "crude_degradation": "crude_degradation",
    "rushed_impatience": "rushed_impatience",
    "clumsy_rough_handling": "clumsy_rough_handling",
    "unearned_bossiness": "unearned_bossiness",
    "limp_passivity": "limp_passivity",
    "poor_hygiene": "poor_hygiene",
    "purely_transactional": "purely_transactional",
    "careless_exposure": "careless_exposure",
    "aggressive_biting": "aggressive_biting",
    "mocking_vulnerability": "mocking_vulnerability",
    "invasive_prying": "invasive_prying",
    "smothering_clinginess": "smothering_clinginess",
    "ignoring_aftercare": "ignoring_aftercare",
    "missionary": "missionary",
    "cowgirl": "cowgirl_riding",
    "doggy": "from_behind",
    "doggy_style": "from_behind",
    "seated lap": "seated_lap",
    "embrace_standing": "standing_wall",
    "oral_69": "mutual_oral_69",
    "aftercare_cuddle": "tender_aftercare",
}


def _build_alias_map() -> Dict[str, str]:
    out: Dict[str, str] = {}
    for pid, sp in INTIMATE_PREFERENCE_CATALOG.items():
        out[pid] = pid
        out[_norm_alias_key(pid)] = pid
        out[sp.name.lower()] = pid
        out[_norm_alias_key(sp.name)] = pid
    for alias, target in _EXPLICIT_LEGACY_ALIASES.items():
        if target in INTIMATE_PREFERENCE_CATALOG:
            out[alias.lower()] = target
            out[_norm_alias_key(alias)] = target
    return out


LEGACY_PREFERENCE_ALIAS_MAP: Dict[str, str] = _build_alias_map()


def resolve_preference_id(raw: Any) -> str:
    """Resolve a canonical ID, legacy ID, or English preference label to its canonical catalog ID (or '')."""
    if raw is None or isinstance(raw, bool):
        return ""
    text = str(raw).strip()
    if not text:
        return ""
    low = text.lower()
    if low in ("none", "none (vanilla)", "unknown", "n/a", "null", "???"):
        return ""
    if low in LEGACY_PREFERENCE_ALIAS_MAP:
        return LEGACY_PREFERENCE_ALIAS_MAP[low]
    norm = _norm_alias_key(text)
    if norm in LEGACY_PREFERENCE_ALIAS_MAP:
        return LEGACY_PREFERENCE_ALIAS_MAP[norm]
    if ":" in low:
        tail = low.split(":", 1)[1].strip()
        if tail in LEGACY_PREFERENCE_ALIAS_MAP:
            return LEGACY_PREFERENCE_ALIAS_MAP[tail]
        norm_tail = _norm_alias_key(tail)
        if norm_tail in LEGACY_PREFERENCE_ALIAS_MAP:
            return LEGACY_PREFERENCE_ALIAS_MAP[norm_tail]
    return ""


def get_preference_spec(pref_id: str) -> Optional[PreferenceSpec]:
    canon = resolve_preference_id(pref_id) or str(pref_id or "").strip().lower()
    return INTIMATE_PREFERENCE_CATALOG.get(canon)


def get_preference_label(pref_id: str, lang: str = "en") -> str:
    """Return localized display label for a canonical preference ID, falling back to English catalog name."""
    canon = resolve_preference_id(pref_id) or str(pref_id or "").strip()
    spec = INTIMATE_PREFERENCE_CATALOG.get(canon)
    en_fallback = spec.name if spec else str(pref_id or "").strip()
    eff_lang = str(lang or "en").strip().lower()
    if eff_lang and eff_lang != "en" and spec:
        try:
            import localization
            tr = localization.translate_intimate_preference(spec.id, eff_lang)
            if tr:
                return tr
        except Exception:
            pass
    return en_fallback


# ---------------------------------------------------------------------------
# Derived Legacy Compatibility Views (for constants.py & older callers)
# ---------------------------------------------------------------------------

def derive_legacy_desire_and_kink_registry() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for sp in INTIMATE_PREFERENCE_CATALOG.values():
        if sp.domain == "touch_foreplay":
            out.append({"id": sp.id, "name": sp.name, "kind": "desire", "keywords": list(sp.keywords)})
        elif sp.is_kink:
            out.append({"id": sp.id, "name": sp.name, "kind": "kink", "keywords": list(sp.keywords)})
    return out


def derive_legacy_act_preference_registry() -> List[Dict[str, Any]]:
    """Derive act/position/pacing registry (strictly excluding kinks and dealbreakers)."""
    pacing_ids = ("taking_charge", "slow_sensual", "fast_urgent", "prolonged_teasing", "firm_rough_play", "yielding_control")
    out: List[Dict[str, Any]] = []
    for sp in INTIMATE_PREFERENCE_CATALOG.values():
        if sp.domain == "acts_positions" or sp.id in pacing_ids:
            out.append({"id": sp.id, "name": sp.name, "keywords": list(sp.keywords)})
    return out


def derive_legacy_turn_off_registry() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    # Include receiving_anal as legacy anal_aversion detection entry first
    ra = INTIMATE_PREFERENCE_CATALOG["receiving_anal"]
    out.append({"id": "anal_aversion", "name": "Anal play & backdoor intimacy", "keywords": ["anal", "backdoor", "asshole", "pegging", "peg"]})
    for sp in INTIMATE_PREFERENCE_CATALOG.values():
        if sp.domain == "dealbreakers":
            out.append({"id": sp.id, "name": sp.name, "keywords": list(sp.keywords)})
    # Ensure exact keyword coverage even if caller passes canonical receiving_anal
    if not ra.id:
        return out
    return out


def derive_legacy_turn_off_items() -> List[str]:
    return [sp.name for sp in INTIMATE_PREFERENCE_CATALOG.values() if sp.domain == "dealbreakers"] + [
        "Anal play & backdoor intimacy"
    ]


def derive_legacy_conflict_maps() -> Dict[str, Any]:
    soft_kinks = tuple(
        sp.name for sp in INTIMATE_PREFERENCE_CATALOG.values()
        if sp.is_kink and sp.kink_tier == "soft"
    )
    mod_excluded_kinks = frozenset(
        sp.name for sp in INTIMATE_PREFERENCE_CATALOG.values()
        if sp.is_kink and sp.kink_tier == "intense"
    )
    female_excluded = frozenset(
        sp.id for sp in INTIMATE_PREFERENCE_CATALOG.values()
        if sp.gender_guard == "non_female"
    )
    prude_virgin_excluded = frozenset(
        sp.id for sp in INTIMATE_PREFERENCE_CATALOG.values()
        if sp.prude_virgin_excluded and sp.domain == "acts_positions"
    )
    act_to_track: Dict[str, Optional[str]] = {
        sp.id: sp.experience_track
        for sp in INTIMATE_PREFERENCE_CATALOG.values()
        if sp.domain == "acts_positions" or sp.id in ("manual_giving", "manual_receiving", "taking_charge", "slow_sensual", "fast_urgent", "prolonged_teasing", "firm_rough_play", "yielding_control")
    }
    act_to_track["rough_handling"] = None

    # Derive Turn-Off -> conflicting Act IDs & Fetish Names from symmetric catalog conflicts
    turn_off_vs_act: Dict[str, frozenset[str]] = {
        "Anal play & backdoor intimacy": frozenset({"giving_anal", "receiving_anal"}),
    }
    turn_off_vs_fetish: Dict[str, frozenset[str]] = {}
    for sp in INTIMATE_PREFERENCE_CATALOG.values():
        if sp.domain != "dealbreakers":
            continue
        act_c = {
            cid for cid in sp.conflicts_with
            if cid in INTIMATE_PREFERENCE_CATALOG and (
                INTIMATE_PREFERENCE_CATALOG[cid].domain == "acts_positions"
                or cid in ("slow_sensual", "fast_urgent", "prolonged_teasing", "firm_rough_play", "yielding_control")
            )
        }
        if "firm_rough_play" in act_c:
            act_c.add("rough_handling")
        if act_c:
            turn_off_vs_act[sp.name] = frozenset(act_c)

        kink_c = {
            INTIMATE_PREFERENCE_CATALOG[cid].name
            for cid in sp.conflicts_with
            if cid in INTIMATE_PREFERENCE_CATALOG and INTIMATE_PREFERENCE_CATALOG[cid].is_kink
        }
        if kink_c:
            turn_off_vs_fetish[sp.name] = frozenset(kink_c)

    mut_excl_pairs = (("slow_sensual", "fast_urgent"),)
    return {
        "SOFT_ROMANTIC_FETISH_ITEMS": soft_kinks,
        "MODERATE_EXCLUDED_FETISH_ITEMS": mod_excluded_kinks,
        "FEMALE_EXCLUDED_ACT_IDS": female_excluded,
        "PRUDE_VIRGIN_EXCLUDED_ACT_IDS": prude_virgin_excluded,
        "ACT_ID_TO_EXPERIENCE_TRACK": act_to_track,
        "TURN_OFF_VS_ACT_LIKE_CONFLICTS": turn_off_vs_act,
        "TURN_OFF_VS_FETISH_CONFLICTS": turn_off_vs_fetish,
        "MUTUALLY_EXCLUSIVE_ACT_LIKE_PAIRS": mut_excl_pairs,
    }
