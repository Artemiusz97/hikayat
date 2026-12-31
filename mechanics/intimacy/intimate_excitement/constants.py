"""Intimate act keyword catalogs, Scunthorpe sanitization patterns, and decay/demand tables.

Belongs here: static keyword tuples, regex boundary caching/sanitization, and base demand/openness lookup maps.
Does not belong here: turn state mutation (`engine.py`), DB persistence (`db/`), or web formatting.
"""
from __future__ import annotations

import logging
import re
from typing import Dict, Tuple


log = logging.getLogger("hikayat.intimate_excitement")

# Non-genital body parts to prevent false positives (e.g. stroking hair, kissing cheek, touching breasts/chest)
NON_GENITAL_BODY_PARTS = (
    "cheek", "cheeks", "hair", "bangs", "forehead", "neck", "nape", "shoulder",
    "shoulders", "back", "hand", "hands", "palm", "palms", "arm", "arms", "lip",
    "lips", "eyelid", "eyelids", "ear", "ears", "chin", "jaw", "jawline",
    "breast", "breasts", "boob", "boobs", "tit", "tits", "chest", "nipple",
    "nipples", "stomach", "belly", "waist", "hip", "hips", "thigh", "thighs",
    "body", "fur", "torso", "rib", "ribs", "flank", "flanks", "tail", "collarbone"
)

# Explicit unambiguous romantic/affectionate verbs that may initiate S1/foreplay on their own
EXPLICIT_AFFECTION_VERBS = (
    "kiss", "kissing", "hug", "hugging", "cuddle", "cuddling", "embrace", "embracing",
    "hold close", "holding close", "caress", "caressing", "fondle", "fondling",
    "grope", "groping", "nuzzle", "nuzzling", "undress", "undressing", "strip", "stripping",
    "make love", "seduce", "seducing", "flirt", "flirting", "hold hands", "interlock fingers",
    "hold her hand", "hold her hands", "hold his hand", "hold his hands",
    "hold their hand", "hold their hands",
)

# Generic physical verbs that require a body-part noun pairing outside ongoing intimacy
PHYSICAL_TOUCH_VERBS = (
    "touch", "touching", "caress", "caressing", "stroke", "stroking", "fondle",
    "fondling", "rub", "rubbing", "massage", "massaging", "squeeze", "squeezing",
    "grope", "groping", "cup", "cupping", "tease", "teasing",
)

# Common non-genital interaction verbs (excluding everyday dialogue verbs like whisper/comfort/soothe/gaze/pat)
NON_GENITAL_VERBS = (
    "kiss", "kissing", "hug", "hugging", "cuddle", "cuddling", "embrace", "embracing",
    "hold close", "holding close", "undress", "undressing",
    "stroke cheek", "stroke hair", "brush hair", "hold hands", "interlock fingers",
    "lay together", "lie together", "pull blankets", "look into eyes",
    "touch", "touching", "caress", "caressing", "stroke", "stroking", "fondle",
    "fondling", "rub", "rubbing", "massage", "massaging", "squeeze", "squeezing",
    "grope", "groping", "cup", "cupping", "tease", "teasing", "nuzzle", "nuzzling",
)

INTIMATE_DECAY_GRACE_TURNS = 2
BASE_DECAY_PER_TURN = 10
AROUSED_DECAY_PER_TURN = 5
AROUSED_STATUS_NAME = "Aroused"

SENSUAL_MAINTENANCE_KEYWORDS = (
    "kiss", "kissing", "dirty talk", "caress", "caressing",
    "stroke hair", "nuzzle", "nuzzling", "tease", "teasing", "hold close", "holding close",
    "embrace", "embracing", "pant", "panting",
    "stroke cheek", "brush hair", "interlock fingers",
)

INTIMATE_DISENGAGEMENT_KEYWORDS = (
    "step back", "step away", "pull back", "pull away", "let go", "break contact",
    "break the kiss", "break away", "excuse myself", "excuse yourself", "leave the room", "part ways",
    "goodbye", "farewell", "walk away", "turn away", "head out", "disengage",
    "pull out", "pulled out", "withdraw", "withdrew", "stop", "slow down and rest",
    "gently withdraw", "ease back", "pause to catch your breath", "pause to catch my breath",
    "get dressed", "leave the bed", "conclude",
    "attack", "strike", "swing sword", "cast spell", "shoot arrow", "draw weapon",
    "open chest", "loot", "equip", "use potion", "drink potion", "check inventory",
    "flee", "escape", "run away", "defend", "block", "parry", "dodge"
)

INTIMATE_INTENT_KEYWORDS = (
    "kiss", "hug", "cuddle", "embrace", "caress", "fondle", "grope",
    "undress", "strip", "seduce", "flirt", "nuzzle", "make love",
    "pleasure", "surrender", "yield", "submit", "take the lead",
    "take charge", "let her lead", "let him lead", "let them lead",
    "lean in", "draw close", "pull close", "hold close", "hold her",
    "hold him", "take her", "take him", "intimate", "erotic", "sex", "intercourse",
    "naked", "nude",
)

ANAL_PENETRATIVE_KEYWORDS = (
    "anal intercourse", "anal sex", "anal penetration", "penetrate anally",
    "penetrated anally", "penetrating anally", "take her anally", "takes her anally",
    "take him anally", "takes him anally", "taken anally", "takes you anally",
    "take you anally", "pegging", "peg him", "peg you", "pegged", "she pegs",
    "thrust into her rear", "thrust into his rear", "thrust into your rear",
    "thrusting into her rear", "thrusting into his rear", "thrusting into your rear",
    "thrust into her anus", "thrust into his anus", "thrust into your anus",
    "thrusting into her anus", "thrusting into his anus", "thrusting into your anus",
    "slide into her rear", "slide into his rear", "slide into your rear",
    "slide into her anus", "slide into his anus", "slide into your anus",
    "enter her rear", "enter his rear", "enter your rear",
    "enter her anus", "enter his anus", "enter your anus",
    "penetrate her rear", "penetrate his rear", "penetrate your rear",
    "penetrate her anus", "penetrate his anus", "penetrate your anus",
    "backdoor intercourse", "backdoor penetration"
)

ANAL_RECEIVE_INDICATORS = (
    "pegging", "peg him", "peg you", "pegged", "she pegs",
    "takes you anally", "take you anally", "into your rear", "into your anus",
    "enter your rear", "enter your anus", "penetrate your rear", "penetrate your anus",
    "thrust into your rear", "thrusting into your rear",
    "thrust into your anus", "thrusting into your anus",
    "slide into your rear", "slide into your anus"
)

# Direct penetrative keywords bound to intimate targets
PENETRATIVE_KEYWORDS = (
    "intercourse", "enter her", "enter him", "entered her", "entered him",
    "penetrate her", "penetrate him", "penetrated her", "penetrated him",
    "penetrating her", "penetrating him", "penetrate inside", "penetrated inside",
    "penetrating inside", "penetrate her core", "penetrate her folds", "penetrate her entrance",
    "sexual penetration", "thrust inside", "thrusts inside", "thrusted inside",
    "thrusting inside", "thrust into her", "thrust into him", "thrusting into her",
    "thrusting into him", "thrust into them", "thrusting into them",
    "thrust into both", "thrusting into both", "thrust between both", "thrusting between both",
    "penetrate both", "penetrating both",
    "thrust deeper inside", "thrusting deeper inside", "thrust deep",
    "thrust deeply inside", "thrusting deeply inside", "thrust deeply into her", "thrust deeply into him", "thrust deeply",
    "thrust steadily inside", "thrusting steadily inside", "thrust steadily into her", "thrust steadily into him", "thrust steadily into them", "thrust steadily",
    "thrust gently inside", "thrust gently into her", "thrust gently into him", "thrust rhythmically inside", "thrust rhythmically into her", "thrust rhythmically into him",
    "thrust hips", "thrusting hips", "thrust his pelvis",
    "thrust your pelvis", "deep thrusts", "steady thrusts", "rhythmic thrusts",
    "maintain a steady, deep rhythm", "maintain a steady deep rhythm",
    "shift position to drive deeper", "shift position for a deeper angle",
    "whisper breathless praise as you quicken your pace",
    "ride him", "rides him", "riding him", "rode him", "ride her", "rides her", "riding her",
    "ride his cock", "rides his cock", "riding his cock", "ride his shaft", "riding his shaft",
    "ride your shaft", "riding your shaft", "ride your cock", "riding your cock",
    "straddle and ride", "straddling and riding", "straddle and lower", "straddles and lowers",
    "plunge inside", "plunged inside", "plunging inside", "slide inside", "slid inside",
    "sliding inside", "slides inside", "deep inside her", "deep inside him",
    "take him inside", "takes him inside", "rhythm inside", "pound inside", "pounding inside",
    "fuck her", "fuck him", "fucking her", "fucking him", "fucked her", "fucked him",
    "fucking each other", "fuck inside", "fucking inside", "have sex", "having sex",
    "make love", "making love", "breed her", "breeding her", "breed him", "breeding him",
    "breed inside", "slide into her", "slide into him", "slid into her", "slid into him",
    "push inside her", "push inside him", "pushed inside her", "pushed inside him",
    "push into her", "push into him", "pushing into her", "pushing into him", "pushed into her", "pushed into him",
    "press into her", "press into him", "pressing into her", "pressing into him", "pressed into her", "pressed into him",
    "press inside her", "press inside him", "press in slow", "press in slowly",
    "ease into her", "ease into him", "easing into her", "easing into him",
    "ease yourself into", "ease yourself in", "guide yourself in", "guide yourself into",
    "guide your hips", "guiding your hips",
    "shallow strokes", "short, shallow strokes", "shallow inside her", "shallow inside him", "still shallow inside",
    "stretch around you", "opens around you", "open around you", "opening around you",
    "slick heat", "into her heat", "into her slick", "into her warmth", "into her wetness",
    "push into her slick", "sink into her heat", "slip into her", "slip into him", "slipping into her", "slipping into him",
    "settle between her spread thighs", "settle between her thighs", "settle between his thighs",
    "parting herself", "move inside her", "move inside him", "stay inside her", "stay inside him",
    "buried inside her", "buried inside him", "stroke inside her", "stroke inside him",
    "sink inside her", "sink inside him", "sank inside her", "sank inside him",
    "sink into her", "sink into him", "sank into her", "sank into him",
    "bottom out inside", "bottomed out inside", "bottoming out inside",
    "sheath yourself", "sheathed inside", "sheathing yourself",
    "fill her inside", "fill him inside", "fill her core", "fill his core",
    "fills her inside", "filled her inside", "fill her with your length",
    "fill her with your cock", "fill her with his cock", "buried to the hilt", "bury to the hilt",
    "pace inside her", "pace inside him", "quicken your pace inside",
    "drive deeper into her", "drive deeper into him", "drive deeper inside",
    "spill deep inside", "spilling deep inside", "spilled deep inside",
    "finish deep inside", "finishing deep inside", "finished deep inside",
    "cum deep inside", "cumming deep inside",
    "climax inside her", "climax inside him", "release inside her", "release inside him",
    "finish inside her", "finish inside him", "spill inside her", "spill inside him",
    "cum inside her", "cum inside him",
    "push over the edge together", "push over the edge into release", "over the edge to finish",
    "taking her from behind", "taking him from behind", "take her from behind", "take him from behind",
    "taking her harder from behind", "taking him harder from behind", "take her harder from behind",
    "taking them from behind", "take them from behind", "from behind",
    "hands and knees", "onto her hands and knees", "onto his hands and knees", "on her hands and knees", "on his hands and knees",
    "doggy style", "doggystyle", "flip her onto", "flip him onto", "turn her onto", "turn him onto",
    "pull out and flip", "pull out and take", "pull out and drive", "pull out and reposition"
) + ANAL_PENETRATIVE_KEYWORDS



PENETRATIVE_EXCLUSIVE_VERBS = (
    "thrust inside", "thrusting inside", "thrust into her", "thrust into him",
    "ride his cock", "ride his shaft", "riding his cock", "riding his shaft",
    "intercourse", "pound inside", "pounding inside", "fucking her", "fucking him",
    "breeding her", "breeding him", "sexual penetration",
    "maintain a steady, deep rhythm", "maintain a steady deep rhythm",
    "shift position to drive deeper", "shift position for a deeper angle"
) + ANAL_PENETRATIVE_KEYWORDS

# Oral stimulation keywords bound to explicit genital anatomy or oral sex indicators
ORAL_KEYWORDS = (
    "oral", "orally", "blowjob", "blowjobs", "fellatio", "cunnilingus", "anilingus",
    "pleasure her orally", "pleasures her orally", "pleasuring her orally",
    "pleasure him orally", "pleasures him orally", "pleasuring him orally",
    "pleasure them orally", "pleasures them orally", "pleasuring them orally",
    "pleasure both orally", "pleasures both orally", "pleasure orally",
    "lick her clit", "licks her clit", "licking her clit", "licked her clit",
    "lick her pussy", "licks her pussy", "licking her pussy",
    "lick her slit", "licks her slit", "licking her slit",
    "lick her core", "licks her core", "licking her core",
    "lick her folds", "licks her folds", "licking her folds",
    "lick his shaft", "licks his shaft", "licking his shaft", "licked his shaft",
    "lick his cock", "licks his cock", "licking his cock", "licked his cock",
    "lick your shaft", "licks your shaft", "lick your cock", "licks your cock",
    "lick between her thighs", "lick between her legs", "lick between his legs",
    "lick her entrance", "licks her entrance", "licking her entrance",
    "lick his balls", "licks his balls",
    "lick her anus", "licks her anus", "licking her anus", "licked her anus",
    "lick his anus", "licks his anus", "licking his anus",
    "lick your anus", "licks your anus", "licking your anus",
    "lick her rear", "licks her rear", "licking her rear",
    "lick his rear", "licks his rear", "lick your rear", "licks your rear",
    "lick tenderly through her", "lick tenderly through his",
    "rhythm of your tongue", "teasing rhythm of your tongue",
    "focus your tongue", "use your tongue", "use your tongue to", "use your tongue on", "use your tongue passionately",
    "circles with your tongue", "circles with his tongue", "teasing her with your tongue",
    "steady oral stimulation", "oral stimulation", "oral pace", "oral rhythm",
    "climax from her mouth", "climax from his mouth",
    "release from her mouth", "release from his mouth",
    "pleasures you with her mouth", "pleasures you with his mouth",
    "pleasure each other with your mouths",
    "rim her", "rims her", "rimming her", "rimmed her",
    "rim him", "rims him", "rimming him", "rimmed him",
    "rim you", "rims you", "rimming you",
    "tongue on her rear", "tongue on his rear", "tongue on your rear",
    "tongue on her anus", "tongue on his anus", "tongue on your anus",
    "tongue inside her", "tongue inside him", "tongue inside",
    "suck his cock", "sucks his cock", "sucking his cock", "sucked his cock",
    "suck his shaft", "sucks his shaft", "sucking his shaft", "sucked his shaft",
    "suck your cock", "sucks your cock", "sucking your cock",
    "suck your shaft", "sucks your shaft", "sucking your shaft",
    "suck his penis", "sucks his penis", "sucking his penis",
    "suck your penis", "sucks your penis",
    "suck her clit", "sucks her clit", "sucking her clit", "sucked her clit",
    "suck her core", "sucks her core", "sucking her core",
    "suck him off", "sucks him off", "sucking him off", "suck you off", "sucks you off",
    "suck between her thighs", "suck between her legs",
    "taste her wetness", "taste his wetness", "taste her core", "taste his core",
    "taste her folds", "taste her clit", "taste her slit", "taste her pussy",
    "taste his shaft", "taste his cock", "taste between her thighs", "taste between her legs",
    "taste of her wetness", "taste of her core", "taste of her folds",
    "kneel between her thighs", "kneel between his thighs", "kneel between her legs", "kneel between his legs",
    "taste her intimately", "taste him intimately", "tasting her intimately", "tasting him intimately",
    "take in mouth", "takes in mouth", "took in mouth", "take into mouth", "takes into mouth",
    "took into mouth", "takes you into her mouth", "takes you into his mouth", "take you into mouth",
    "take his shaft into her mouth", "takes his shaft into her mouth",
    "takes your shaft into her mouth", "take your shaft into her mouth",
    "take his cock into her mouth", "takes his cock into her mouth",
    "takes your cock into her mouth", "take your cock into her mouth",
    "mouth around your shaft", "mouth around his shaft", "mouth around your cock", "mouth around his cock",
    "what that mouth can do", "show me what that mouth", "show you what that mouth",
    "warmth of her mouth", "warmth of his mouth", "warmth of your mouth",
    "deep throat", "deep-throat", "lap at her core", "lap at her clit", "lap at her slit",
    "head down toward your lap", "head down to your lap", "head to your lap",
    "head into your lap", "face into your lap", "face toward your lap",
    "lips and tongue teasing", "tongue teasing",
    "between her thighs to taste", "between his thighs to taste", "between their thighs to taste",
    "go down on her", "go down on him", "go down on them",
    "going down on her", "going down on him", "going down on them",
    "lips around your shaft", "lips around his shaft", "lips around your cock", "lips around his cock",
    "lips parted around", "suction on your", "suction on his", "deepen the suction",
    "deepen suction", "deepens suction", "throat relaxes", "draw you deeper", "draws you deeper",
    "swirls around the crown", "swirl around the crown", "swirls around the head",
    "between your parted thighs", "between her parted thighs",
    "sink between your thighs", "sinks between your thighs",
    "sink between her thighs", "sinks between her thighs",
    "hollowing cheeks", "hollowing her cheeks", "hollowing his cheeks",
    "bobbing her head", "bobbing his head", "bobbing on your shaft", "bobbing on his shaft",
    "eat her out", "eat him out", "eating her out", "eating him out"
)

# Explicit anatomical words
EXPLICIT_GENITAL_WORDS = (
    "clit", "clitoris", "vagina", "core", "shaft", "cock", "penis", "pussy", "slit", "folds",
    "entrance", "groin", "wetness", "between legs", "between thighs", "balls", "ass", "rear", "anus",
    "sensitive crown", "crown", "anal", "anally", "backdoor", "pegging"
)

# Direct genital manual stimulation keywords (handjob, fingering)
MANUAL_KEYWORDS = (
    "finger her", "finger him", "fingering her", "fingering him", "fingering",
    "finger her pussy", "finger her clit", "finger her slit", "finger her cunt",
    "finger her vagina", "finger her core", "fingers inside", "finger inside",
    "fingers in her", "fingers in him", "fingers inside her", "fingers inside him",
    "slide fingers inside", "slip fingers inside", "thrust fingers inside",
    "slide your fingers inside", "slip your fingers inside",
    "two fingers inside", "three fingers inside", "fingers in her core",
    "curl your fingers", "quicken your fingers", "fingers' rhythm",
    "use your fingers to stroke", "use your hands to stroke", "use your hand to stroke",
    "use your hands to please", "use your hand to please", "use your fingers to please",
    "use your hands to please her", "use your hands to please him",
    "stroke her gently with your fingers", "stroke him gently with your fingers",
    "stroke her with your fingers", "stroke him with your fingers",
    "strokes her with your fingers", "strokes him with your fingers",
    "stroke her intimately between", "stroke him intimately between",
    "stroke her tenderly between", "stroke him tenderly between",
    "teasing her with your hand", "teasing her with your fingers",
    "teasing him with your hand", "teasing him with your fingers",
    "steady rhythm of her hand", "steady rhythm of his hand", "rhythm of her hand", "rhythm of his hand",
    "as she strokes you", "as he strokes you", "she strokes you", "he strokes you",
    "climax in her hand", "climax in his hand",
    "finger her anus", "fingers her anus", "fingering her anus",
    "finger his anus", "fingers his anus", "fingering his anus",
    "finger your anus", "fingers your anus", "fingering your anus",
    "finger her rear", "fingers her rear", "fingering her rear",
    "finger his rear", "fingers his rear", "fingering his rear",
    "finger your rear", "fingers your rear", "fingering your rear",
    "fingers in her rear", "fingers in his rear", "fingers in your rear",
    "fingers in her anus", "fingers in his anus", "fingers in your anus",
    "tease her anus", "teases her anus", "teasing her anus", "tease his anus",
    "tease your anus", "teases your anus", "teasing your anus",
    "tease her rear", "teases her rear", "teasing her rear",
    "tease your rear", "teases your rear",
    "handjob", "handjobs",
    "stroke shaft", "strokes shaft", "stroking shaft", "stroke cock", "strokes cock", "stroking cock",
    "stroke penis", "strokes penis", "stroking penis", "stroke his shaft", "strokes his shaft", "stroking his shaft",
    "stroke your shaft", "strokes your shaft", "stroking your shaft",
    "rub clit", "rubs clit", "rubbing clit", "rub her clit", "rubs her clit", "rubbing her clit",
    "rub her core", "rubs her core", "rubbing her core",
    "jack off", "jerk off", "jacking off", "jerking off",
    "pump shaft", "pumps shaft", "pumping shaft", "pump your shaft", "pumps your shaft", "pumping your shaft",
    "tease entrance", "teases entrance", "teasing entrance",
    "tease her entrance", "teases her entrance", "teasing her entrance",
    "tease his entrance", "teases his entrance", "teasing his entrance",
    "tease your entrance", "teases your entrance", "teasing your entrance",
    "massage core", "massages core", "massaging core", "massage her core", "massage his core", "massage your core",
    "touch her core", "touch his core", "touch your core",
    "tease her core", "teases her core", "teasing her core",
    "caress her core", "caressing her core",
    "circle her clit", "circles her clit", "circling her clit",
    "pump him", "pumps him", "pumped him", "pumping him",
    "pump his shaft", "pumps his shaft", "pumping his shaft",
    "stroke her core", "strokes her core", "stroking her core",
    "stroke her clit", "strokes her clit", "stroking her clit",
    "stroke her folds", "strokes her folds", "tease her folds", "teases her folds", "teasing her folds",
    "hand around his length", "hand around your length", "hand around his shaft", "hand around your shaft",
    "fingers around his length", "fingers around your length", "fingers around his shaft", "fingers around your shaft",
    "wrapping around your shaft", "wrapping around his shaft", "wraps around your shaft", "wraps around his shaft",
    "strokes your length", "strokes his length", "stroke your length", "stroke his length",
    "stroking your length", "stroking his length", "pumping your length", "pumping his length",
    "finger you", "fingers you", "fingering you", "fingers inside you", "slide fingers inside you", "slip fingers inside you",
    "stroke your core", "strokes your core", "stroking your core", "rub your core", "rubs your core", "rubbing your core",
    "fingers between her thighs", "fingers between her legs", "hands between her thighs", "hands between her legs",
    "fingers between your thighs", "fingers between your legs", "hand between your thighs", "hand between your legs"
)

SELF_PLEASURE_KEYWORDS = (
    "self-pleasure", "self pleasure", "masturbate", "masturbating", "masturbation",
    "touch yourself", "touch herself", "touch himself", "touch themselves",
    "pleasure yourself", "pleasure herself", "pleasure himself", "pleasure themselves",
    "play with yourself", "play with herself", "play with himself", "play with themselves",
    "stroke yourself", "stroke herself", "stroke himself",
    "finger yourself", "finger herself",
    "rub yourself", "rub herself", "rub himself",
    "touch myself", "pleasure myself", "play with myself", "stroke myself", "finger myself", "rub myself",
    "solo play", "put on an intimate show",
)

SELF_PLEASURE_MUTUAL_INDICATORS = (
    "mutual masturbation", "touch each other's selves", "touch ourselves",
    "pleasure yourselves", "both touch", "watch each other touch",
    "touch yourself while she", "touch yourself while he", "touch yourself as she", "touch yourself as he",
    "masturbate together", "together while watching",
)

SELF_PLEASURE_PARTNER_INDICATORS = (
    "touch herself", "touch himself", "touch themselves",
    "pleasure herself", "pleasure himself", "pleasure themselves",
    "play with herself", "play with himself", "play with themselves",
    "stroke herself", "stroke himself", "finger herself",
    "rub herself", "rub himself", "put on an intimate show",
    "watch her touch", "watch him touch", "watch them touch",
    "ask her to touch herself", "ask him to touch himself",
    "invite her to touch herself", "invite him to touch himself",
)

SELF_PLEASURE_PLAYER_INDICATORS = (
    "touch yourself", "touch myself", "pleasure yourself", "pleasure myself",
    "play with yourself", "play with myself", "stroke yourself", "stroke myself",
    "finger yourself", "finger myself", "rub yourself", "rub myself",
    "masturbate", "solo play", "self-pleasure", "self pleasure",
)

ALL_GENITAL_KEYWORDS = PENETRATIVE_KEYWORDS + ORAL_KEYWORDS + MANUAL_KEYWORDS + SELF_PLEASURE_KEYWORDS + EXPLICIT_GENITAL_WORDS

ANAL_DETECTION_KEYWORDS = ANAL_PENETRATIVE_KEYWORDS + (
    "anal", "anally", "anus", "backdoor", "pegging", "peg", "anilingus",
    "rim her", "rims her", "rimming her", "rimmed her",
    "rim him", "rims him", "rimming him", "rimmed him",
    "rim you", "rims you", "rimming you",
    "lick her rear", "licks her rear", "licking her rear", "lick his rear", "lick your rear",
    "finger her rear", "fingers her rear", "fingering her rear", "finger his rear", "finger your rear",
    "fingers in her rear", "fingers in his rear", "fingers in your rear",
    "tease her rear", "teases her rear", "teasing her rear", "tease your rear",
    "into her rear", "into his rear", "into your rear"
)

# Non-genital mouth-to-mouth kissing phrases
MOUTH_KISS_KEYWORDS = (
    "kiss her mouth", "kiss his mouth", "kiss on the mouth", "kissing her mouth",
    "kissing his mouth", "kiss on the lips", "kiss her lips", "kiss his lips",
    "kissing her lips", "kissing his lips", "pressed lips together", "press lips together",
    "lips meet", "lips touch", "soft kiss", "gentle kiss", "tender kiss"
)

# Explicit oral triggers that disambiguate genital oral from facial mouth contact
EXPLICIT_ORAL_TRIGGERS = (
    "blowjob", "fellatio", "cunnilingus", "anilingus", "what that mouth can do", "into her mouth",
    "into his mouth", "in her mouth", "in his mouth", "mouth around", "mouth on your",
    "mouth on my", "head down toward your lap", "head down to your lap", "head to your lap",
    "head into your lap", "face into your lap", "face toward your lap",
    "lips and tongue teasing", "tongue teasing",
    "draw you deeper", "suction", "deep throat", "lap at",
    "swirls around", "shaft into", "takes you into", "takes him into", "cock into",
    "tongue between", "tongue inside her", "tongue inside him", "tongue inside", "lick her clit", "lick his shaft", "lick her core",
    "lick her anus", "lick his anus", "lick your anus", "lick her rear", "lick your rear",
    "rim her", "rimming her", "rim him", "rimming him", "rim you", "rimming you",
    "hollowing her cheeks", "hollowing cheeks", "bobbing on",
    "rhythm of your tongue", "focus your tongue", "use your tongue", "use your tongue to", "use your tongue on", "use your tongue passionately",
    "circles with your tongue", "circles with his tongue", "steady oral stimulation",
    "oral stimulation", "oral pace", "oral rhythm", "climax from her mouth",
    "climax from his mouth", "release from her mouth", "release from his mouth",
    "pleasures you with her mouth", "pleasures you with his mouth",
    "pleasure each other with your mouths", "lick tenderly through her", "lick tenderly through his",
    "taste her intimately", "taste him intimately", "tasting her intimately", "tasting him intimately",
    "eat her out", "eat him out", "eating her out", "eating him out", "eats her out", "eats him out",
    "go down on her", "go down on him", "going down on her", "going down on him",
    "between her thighs", "between his thighs", "between her legs", "taste her", "taste him"
)

# Directionality indicators
ORAL_RECEIVE_INDICATORS = (
    "she takes", "he takes", "let her take", "let him take", "she licks", "he licks",
    "she sucks", "he sucks", "her mouth on", "his mouth on", "into her mouth", "into his mouth",
    "in her mouth", "in his mouth", "blowjob", "fellatio", "what that mouth can do",
    "show me what that mouth", "show you what that mouth",
    "head down toward your lap", "head down to your lap", "head to your lap",
    "head into your lap", "face into your lap", "face toward your lap",
    "takes you into", "take you into",
    "takes you in", "take you in", "takes him in", "draw you deeper", "draws you deeper",
    "guide her head", "guide his head", "her head down", "his head down", "between your thighs",
    "between your parted thighs", "bare skin of your groin", "her tongue swirls", "his tongue swirls",
    "she deepens the suction", "he deepens the suction", "on her knees before you",
    "on his knees before you", "mouth on your", "mouth on my", "lips around your",
    "lips around his", "hollowing her cheeks", "hollowing his cheeks",
    "deepens her oral pace", "deepens his oral pace",
    "climax from her mouth", "climax from his mouth",
    "release from her mouth", "release from his mouth",
    "pleasures you with her mouth", "pleasures you with his mouth",
    "lick your anus", "licks your anus", "licking your anus", "lick your rear", "licks your rear",
    "rim you", "rims you", "rimming you", "she rims", "he rims",
    "tongue on your rear", "tongue on your anus"
)

ORAL_GIVE_INDICATORS = (
    "taste her", "tastes her", "tasting her", "tasted her",
    "taste him", "tastes him", "tasting him", "tasted him",
    "taste them", "tastes them", "tasting them", "tasted them",
    "between her thighs to taste", "between his thighs to taste", "between their thighs to taste",
    "go down on her", "go down on him", "go down on them",
    "going down on her", "going down on him", "going down on them",
    "your lips and tongue", "with your lips and tongue", "lips and tongue teasing", "tongue teasing",
    "kneel between", "kneels between", "kneeling between", "knelt between",
    "get on your knees", "gets on your knees", "drop to your knees", "drops to your knees",
    "eat her", "eats her", "eating her", "ate her",
    "eat her out", "eats her out", "eating her out", "ate her out",
    "eat him", "eats him", "eating him", "ate him",
    "eat him out", "eats him out", "eating him out", "ate him out",
    "lick her", "licks her", "licking her", "licked her",
    "lick his", "licks his", "licking his", "licked his",
    "lick tenderly through her", "lick tenderly through his",
    "suck her", "sucks her", "sucking her", "sucked her",
    "pleasure her", "pleasures her", "pleasuring her",
    "pleasure him", "pleasures him", "pleasuring him",
    "my tongue on", "your tongue on", "tongue between", "your tongue",
    "rhythm of your tongue", "focus your tongue", "use your tongue", "use your tongue to", "use your tongue on", "use your tongue passionately",
    "circles with your tongue", "circles with his tongue", "steady oral stimulation",
    "deepen your oral rhythm",
    "bury your face", "buries your face", "burying your face",
    "part her folds", "parts her folds", "parting her folds",
    "lap at her", "laps at her", "lapping at her", "lapped at her",
    "lap at his", "laps at his", "lapping at his", "lapped at his",
    "between her thighs", "between her spread thighs", "between her parted thighs",
    "between her legs", "between her spread legs", "between her parted legs",
    "between his thighs", "between his spread thighs", "between his legs",
    "press your mouth to her", "press your lips to her", "your lips meeting her",
    "your mouth on her", "your mouth on his", "take her into your mouth",
    "takes her into your mouth", "taking her into your mouth", "into your mouth",
    "cunnilingus", "anilingus", "taste of her", "taste of him", "lick her slit",
    "lick her clit", "lick her core",
    "lick her anus", "licks her anus", "licking her anus", "licked her anus",
    "lick his anus", "licks his anus", "licking his anus",
    "lick her rear", "licks her rear", "licking her rear", "lick his rear", "licks his rear",
    "rim her", "rims her", "rimming her", "rimmed her",
    "rim him", "rims him", "rimming him", "rimmed him",
    "tongue on her rear", "tongue on his rear", "tongue on her anus", "tongue on his anus"
)

MANUAL_RECEIVE_INDICATORS = (
    "she strokes", "he strokes", "she is stroking", "he is stroking",
    "as she strokes you", "as he strokes you", "she strokes you", "he strokes you",
    "steady rhythm of her hand", "steady rhythm of his hand", "rhythm of her hand", "rhythm of his hand",
    "climax in her hand", "climax in his hand",
    "she pumps", "he pumps", "she is pumping", "he is pumping",
    "her hand on your", "his hand on your", "her hand around", "his hand around",
    "wraps her hand", "wraps his hand", "wraps her fingers", "wraps his fingers",
    "her fingers wrap", "his fingers wrap", "wrapping around your", "wraps around your",
    "hand around your", "fingers around your",
    "pump your shaft", "pumps your shaft", "pumping your shaft",
    "pump your length", "pumps your length", "pumping your length",
    "stroke your shaft", "strokes your shaft", "stroking your shaft",
    "stroke your length", "strokes your length", "stroking your length",
    "her palm around", "his palm around", "her fingers stroke", "his fingers stroke",
    "let her stroke", "let him stroke", "guide her hand", "guide his hand",
    "give you a handjob", "gives you a handjob", "giving you a handjob",
    "finger you", "fingers you", "fingering you", "she fingers you", "he fingers you",
    "fingers inside you", "slide fingers inside you", "slip fingers inside you",
    "stroke your core", "strokes your core", "stroking your core",
    "rub your core", "rubs your core", "rubbing your core",
    "tease your entrance", "teases your entrance", "teasing your entrance",
    "massage your core", "touch your core",
    "fingers between your thighs", "fingers between your legs",
    "hand between your thighs", "hand between your legs",
    "finger your anus", "fingers your anus", "fingering your anus",
    "finger your rear", "fingers your rear", "fingering your rear",
    "fingers in your rear", "fingers in your anus",
    "tease your anus", "teases your anus", "teasing your anus",
    "tease your rear", "teases your rear"
)

MANUAL_GIVE_INDICATORS = (
    "slip fingers", "slips fingers", "slipping fingers",
    "slide fingers", "slides fingers", "sliding fingers",
    "thrust fingers", "thrusts fingers", "thrusting fingers",
    "two fingers inside", "three fingers inside",
    "fingers in her", "fingers in him", "fingers inside her", "fingers inside him",
    "curl your fingers", "quicken your fingers", "fingers' rhythm",
    "use your fingers to stroke", "use your hands to stroke", "use your hand to stroke",
    "use your hands to please", "use your hand to please", "use your fingers to please",
    "use your hands to please her", "use your hands to please him",
    "stroke her gently with your fingers", "stroke him gently with your fingers",
    "stroke her with your fingers", "stroke him with your fingers",
    "strokes her with your fingers", "strokes him with your fingers",
    "stroke her intimately between", "stroke him intimately between",
    "stroke her tenderly between", "stroke him tenderly between",
    "teasing her with your hand", "teasing her with your fingers",
    "teasing him with your hand", "teasing him with your fingers",
    "rub clit", "rubs clit", "rubbing clit", "rub her", "rubs her", "rubbing her",
    "rub her core", "rubs her core", "rubbing her core",
    "stroke shaft", "strokes shaft", "stroking shaft",
    "circle her clit", "circles her clit", "circling her clit",
    "stroke her core", "strokes her core", "stroking her core",
    "stroke her clit", "strokes her clit", "stroking her clit",
    "stroke her folds", "strokes her folds",
    "tease entrance", "tease her entrance", "teases her entrance", "teasing her entrance",
    "tease his entrance", "teases his entrance", "teasing his entrance",
    "massage core", "massage her core", "massaging her core", "massage his core",
    "slip your fingers", "slide your fingers",
    "touch her core", "touching her core", "touch his core",
    "caress her core", "caressing her core", "caress thighs",
    "tease her core", "teases her core", "teasing her core",
    "tease her folds", "teases her folds", "teasing her folds",
    "fingers between her thighs", "fingers between her legs",
    "hands between her thighs", "hands between her legs",
    "give him a handjob", "giving him a handjob",
    "finger her", "fingers her", "fingering her", "fingered her",
    "finger him", "fingers him", "fingering him", "fingered him", "fingering",
    "finger her anus", "fingers her anus", "fingering her anus",
    "finger his anus", "fingers his anus", "fingering his anus",
    "finger her rear", "fingers her rear", "fingering her rear",
    "finger his rear", "fingers his rear", "fingering his rear",
    "fingers in her rear", "fingers in his rear",
    "fingers in her anus", "fingers in his anus",
    "tease her anus", "teases her anus", "teasing her anus", "tease his anus",
    "tease her rear", "teases her rear", "teasing her rear"
)

# Scunthorpe problem benign phrase and idiom exclusion regexes
SCUNTHORPE_EXCLUSION_PATTERNS = (
    # Cock derivatives & benign weapon/head gestures
    re.compile(r"\bcock(?:tail|atoo|swain|pit|roach)\w*\b", re.IGNORECASE),
    re.compile(r"\bcock(?:ed|ing)?\s+(?:an?\s+eyebrow|(?:his|her|their|your|one's)?\s*head|the\s+(?:gun|pistol|hammer|trigger|rifle|weapon))\b", re.IGNORECASE),
    # Shaft benign idioms (light, mine, architectural, weapon)
    re.compile(r"\bshaft\s+of\s+(?:light|sunlight|sun|dawn|moonlight|gold|golden\s+light|silver|darkness)\b", re.IGNORECASE),
    re.compile(r"\b(?:mine|elevator|arrow|spear|ventilation|cart|wagon)\s+shaft\w*\b", re.IGNORECASE),
    # Riding benign idioms (horse, vehicle, travel)
    re.compile(r"\b(?:horseback|horse|carriage|boat|cart|wagon|train|bus)\s+ride\w*\b", re.IGNORECASE),
    re.compile(r"\b(?:rode|ride|riding|rides)\s+(?:into\s+town|a\s+horse|the\s+carriage|away|home|back|on\s+horseback|along|past|through\s+town)\b", re.IGNORECASE),
    # Words with 'oral' substring
    re.compile(r"\b(?:moral|morals|morale|coral|floral|pastoral|corporal)\b", re.IGNORECASE),
    # Words with 'cum' substring
    re.compile(r"\b(?:document\w*|cucumber\w*|accumulat\w*|circumstan\w*|succumb\w*)\b", re.IGNORECASE),
    # Words with 'ass' substring
    re.compile(r"\b(?:assassin\w*|assign\w*|assembl\w*|assist\w*|compass\w*|grass\w*|glass\w*|classic\w*|embarrass\w*|harass\w*)\b", re.IGNORECASE),
    # Benign finger gestures & foods
    re.compile(r"\b(?:pointed?\s+a?\s*finger|crossed?\s+(?:his|her|their|your)?\s*fingers?|finger\s+foods?|snapped?\s+(?:his|her|their|your)?\s*fingers?|wagged?\s+(?:his|her|their|your)?\s*finger)\b", re.IGNORECASE),
    # Benign breath / suction idioms
    re.compile(r"\b(?:suck(?:ed|ing)?\s+in\s+a?\s*(?:sharp\s+)?breath|suck(?:ed|ing)?\s+in\s+air|that\s+sucks|it\s+sucks)\b", re.IGNORECASE),
    # Benign swallow idioms
    re.compile(r"\bswallow(?:ed|ing)?\s+(?:hard|dryly|a\s+lump|his\s+pride|her\s+pride|their\s+pride)\b", re.IGNORECASE),
    # Benign lap idioms
    re.compile(r"\b(?:running|run|ran|walked?)\s+a\s+lap\b", re.IGNORECASE),
    re.compile(r"\b(?:lap\s+of\s+luxury|waves?\s+lap(?:ped|ping)?|water\s+lap(?:ped|ping)?)\b", re.IGNORECASE),
    # Benign taste idioms
    re.compile(r"\btast(?:ed|ing|e)\s+(?:the\s+(?:tea|food|wine|ale|soup|stew|drink|meal|bread|meat)|of\s+(?:victory|defeat|blood|iron|ash|ashes|fear|copper))\b", re.IGNORECASE),
    # Benign lick idioms
    re.compile(r"\bflames?\s+lick(?:ed|ing)?\b", re.IGNORECASE),
    re.compile(r"\blick(?:ed|ing|s)?\s+(?:the\s+spoon|(?:his|her|their|your|one's)?\s*(?:dry\s+|chapped\s+|parched\s+|nervous\s+|own\s+)?lips|his\s+wounds|her\s+wounds|their\s+wounds|its\s+paws?)\b", re.IGNORECASE),
    # Benign enter / penetrate / plunge / thrust idioms
    re.compile(r"\benter(?:ed|ing)?\s+(?:the\s+(?:room|tavern|inn|house|building|hall|dungeon|cave|chamber|shop|gate|portal|clearing)|through\s+the)\b", re.IGNORECASE),
    re.compile(r"\bpenetrat(?:ed|ing|e)?\s+(?:the\s+(?:armor|shield|defense|darkness|gloom|mist|fog|forest|veil)|enemy\s+lines)\b", re.IGNORECASE),
    re.compile(r"\bplung(?:ed|ing|e)?\s+(?:into\s+(?:darkness|the\s+water|the\s+lake|the\s+river|the\s+sea|the\s+depths|despair|thought))\b", re.IGNORECASE),
    re.compile(r"\bthrust(?:ed|ing)?\s+(?:his|her|the|a)?\s*(?:sword|spear|dagger|blade|rapier|weapon|torch)\b", re.IGNORECASE),
    # Benign furniture / dungeon chest idioms (prevents RPG treasure chest matching body chest)
    re.compile(r"\b(?:wooden|iron|metal|treasure|dungeon|gold|storage|loot|locked|open)\s+chests?\b", re.IGNORECASE),
    re.compile(r"\b(?:open|opened|opening|unlock|unlocked|unlocking|investigate|investigated|investigating|loot|looted|looting|search|searched|searching|examine|examined|examining)\s+(?:the\s+|a\s+|an?\s+)?chests?\b", re.IGNORECASE),
    re.compile(r"\bchests?\s+of\s+drawers\b", re.IGNORECASE),
    # Profanities used as expletives/adverbs (not sexual intercourse)
    re.compile(r"\b(?:what|who|why|where|how)\s+the\s+fuck\b", re.IGNORECASE),
    re.compile(r"\bfuck\s+(?:off|you|that|it|no|yeah|this|me\s+sideways)\b", re.IGNORECASE),
    re.compile(r"\b(?:give|gives|gave|giving)\s+a\s+fuck\b", re.IGNORECASE),
    re.compile(r"\bholy\s+fuck\b", re.IGNORECASE),
    re.compile(r"\bfucking\s+(?:hell|idiot|moron|crazy|insane|ridiculous|awesome|cool|great|terrible|bad|liar|bastard|jerk|annoying|stupid|kidding|serious)\b", re.IGNORECASE),
    re.compile(r"\bfuck(?:ed)?\s+up\b", re.IGNORECASE),
    # Food / beverage / utensil tasting, licking, or eating
    re.compile(r"\b(?:tast(?:e|ed|ing|es)|lick(?:ed|ing|s)?|suck(?:ed|ing|s)?)\s+(?:the\s+|a\s+|some\s+|her\s+|his\s+|their\s+|your\s+)?(?:tea|coffee|wine|beer|ale|cider|soup|stew|broth|bread|meal|dish|food|meat|fruit|apple|berry|berries|candy|lollipop|ice\s+cream|syrup|honey|sauce|salt|sugar|potion|elixir|draught|brew|drink|water|juice|cooking|baking|pastry|cake|pie)\b", re.IGNORECASE),
    re.compile(r"\btaste\s+(?:of\s+)?(?:her|his|their|your)\s+(?:cooking|baking|food|recipe|dish|cuisine)\b", re.IGNORECASE),
    re.compile(r"\blick(?:ed|ing|s)?\s+(?:the\s+|a\s+)?(?:plate|bowl|spoon|fork|knife|pan|pot|cup|glass|fingers?|lips?)\b", re.IGNORECASE),
    # Investigation / interrogation / workout "pumping"
    re.compile(r"\bpump(?:ed|ing|s)?\s+(?:him|her|them|someone|the\s+guard|the\s+merchant|the\s+witness|the\s+informant)\s+for\s+(?:info|information|answers|details|clues|secrets|news)\b", re.IGNORECASE),
    re.compile(r"\bpump(?:ed|ing|s)?\s+(?:iron|fists?|shotgun|brakes?|water|gas|fuel|tires?|air)\b", re.IGNORECASE),
    re.compile(r"\bpumped\s+up\b", re.IGNORECASE),
    # Emotional metaphors ("touch to the core") and non-genital gestures
    re.compile(r"\btouch(?:ed|ing|es)?\s+(?:her|him|them|me|us|you|one)\s+(?:to\s+the\s+core|deeply|emotionally)\b", re.IGNORECASE),
    re.compile(r"\bcore\s+(?:values?|beliefs?|principles?|strength|workout|concept|idea|problem|issue)\b", re.IGNORECASE),
    re.compile(r"\bstrok(?:e|ed|ing|es)\s+(?:(?:his|her|their|your|one's)?\s*(?:chin|beard|mustache|cat|dog|pet|ego)|(?:your|one's|own)\s+(?:hair|head))\b", re.IGNORECASE),
    re.compile(r"\brub(?:bed|bing|s)?\s+(?:his|her|their|your|one's)?\s*(?:eyes?|temples?|forehead|brow|hands?\s+together|shoulders?\s+with)\b", re.IGNORECASE),
    # Container, room, and emotional filling
    re.compile(r"\bfill(?:ed|ing|s)?\s+(?:the\s+|a\s+|her\s+|his\s+|their\s+|your\s+)?(?:cup|glass|mug|tankard|plate|bowl|room|hall|air|lungs|silence|mind|pages?|gap|void|blanks?)\b", re.IGNORECASE),
    re.compile(r"\bfill(?:ed|ing|s)?\s+(?:him|her|them|me|us|you)\s+with\s+(?:pride|joy|rage|dread|fear|hope|determination|wonder|disgust|sorrow)\b", re.IGNORECASE),
    # Spatial furniture sinking & sliding
    re.compile(r"\bsink(?:ing|s)?\s+(?:into\s+the\s+|onto\s+the\s+)?(?:chair|couch|sofa|bed|seat|floor|ground|cushion|shadows?)\b", re.IGNORECASE),
    re.compile(r"\bsank\s+(?:into\s+the\s+|onto\s+the\s+)?(?:chair|couch|sofa|bed|seat|floor|ground|cushion|shadows?)\b", re.IGNORECASE),
    re.compile(r"\bslide\s+(?:the\s+|a\s+)?(?:door|drawer|window|bolt|latch|glass|coin)\b", re.IGNORECASE),
    re.compile(r"\bslid\s+(?:the\s+|a\s+)?(?:door|drawer|window|bolt|latch|glass|coin)\b", re.IGNORECASE),
    # Food into mouth
    re.compile(r"\b(?:put|placed?|toss(?:ed)?|pop(?:ped)?)\s+(?:food|bread|meat|fruit|berry|pill|medicine|candy)\s+(?:in|into)\s+(?:his|her|their|your)?\s*mouth\b", re.IGNORECASE),
    # Heart pounding inside chest / skull
    re.compile(r"\b(?:heart|pulse|chest)\s+(?:was\s+)?pound(?:ed|ing|s)?\s+(?:inside|deep\s+inside)\b", re.IGNORECASE),
    re.compile(r"\bpound(?:ed|ing|s)?\s+inside\s+(?:her|his|their|your)?\s*(?:chest|ribs|head|ears|skull)\b", re.IGNORECASE),
    # Spatial enter her / his room, home, or metaphorical thoughts
    re.compile(r"\benter(?:ed|ing)?\s+(?:her|his|their)\s+(?:house|home|room|chamber|office|shop|tavern|inn|store|tent|castle|cabin|cell|carriage|mind|thoughts|head|dreams|life)\b", re.IGNORECASE),
    # Combat or accidental penetration of armor, limbs, or defense
    re.compile(r"\bpenetrat(?:e|ed|ing|es)?\s+(?:her|his|their)\s+(?:shoulder|arm|leg|chest|body\s+armor|flesh|skin\s+with|armor|shield)\b", re.IGNORECASE),
    # Sliding items into pocket, purse, or hand
    re.compile(r"\bslid(?:e|ing|es)?\s+into\s+(?:her|his|their)\s+(?:pocket|bag|purse|hand|room|ear|mind)\b", re.IGNORECASE),
    # Pushing into non-intimate physical rooms or buildings
    re.compile(r"\bpush(?:ed|ing|es)?\s+inside\s+(?:her|his|their)\s+(?:room|house|shop|chamber|tent|cabin)\b", re.IGNORECASE),
    # Metaphorical sink into thoughts, mind, or gaze
    re.compile(r"\bs(?:i|a)nk\s+(?:into|inside)\s+(?:her|his|their)\s+(?:thoughts|mind|eyes|memory|memories|chair|seat)\b", re.IGNORECASE),
    # Acoustic or spatial rhythm inside a structure
    re.compile(r"\brhythm\s+inside\s+(?:the\s+)?(?:room|hall|house|clock|tavern|inn|carriage)\b", re.IGNORECASE),
    # Spatial transport into buildings
    re.compile(r"\btakes?\s+(?:him|her|them)\s+inside\s+(?:the\s+)?\w*\s*(?:tavern|inn|room|house|clinic|hospital|shop|store|tent|carriage|station)\b", re.IGNORECASE),
    # Non-intimate oral terminology
    re.compile(r"\boral\s+(?:tradition|history|hygiene|exam|examination|argument|report|presentation|medication|medicine|pill|dosage|surgery)\b", re.IGNORECASE),
    # Combat / beast teeth or weapon sinking
    re.compile(r"\bs(?:i|a)nk\s+(?:(?:his|her|their|its|your)?\s*(?:teeth|fangs|claws|talons|blade|dagger|knife|sword|spear|weapon)\s+into\s+(?:her|him|them|me|you))\b", re.IGNORECASE),
    # Thrusting an opponent away or aside
    re.compile(r"\bthrust(?:ed|ing)?\s+(?:him|her|them|it)\s+(?:away|aside|back|off)\b", re.IGNORECASE),
    # Benign spatial / architectural "rear" and "peg" idioms
    re.compile(r"\brear\s+(?:of\s+the|door|doors|entrance|gate|window|guard|flank|view|end|wheel|seat|ranks?|wall|courtyard|alley|room|building|tavern|inn|house|shop|wagon|cart)\b", re.IGNORECASE),
    re.compile(r"\b(?:in|at|to|from|toward|towards|into|through)\s+the\s+rear\b", re.IGNORECASE),
    re.compile(r"\brear(?:ed|ing|s)?\s+(?:up|back|its\s+head|his\s+head|her\s+head)\b", re.IGNORECASE),
    re.compile(r"\b(?:wooden|tent|clothes|iron|coat|tuning)\s+pegs?\b", re.IGNORECASE),
    re.compile(r"\bpeg(?:ged|ging)?\s+(?:down|the\s+tent|him\s+as|her\s+as|them\s+as|you\s+as)\b", re.IGNORECASE),
    # Non-erotic narrative / quest / chapter climax idioms
    re.compile(r"\b(?:story|chapter|narrative|quest|dramatic|arc|plot|final|act)\s+climax\b", re.IGNORECASE),
    re.compile(r"\bclimax\s+of\s+the\s+(?:story|chapter|quest|battle|fight|trial|play|performance|investigation|case|arc|act)\b", re.IGNORECASE),
)

_SCUNTHORPE_COMBINED_RE = re.compile(
    "|".join(f"(?:{p.pattern})" for p in SCUNTHORPE_EXCLUSION_PATTERNS),
    re.IGNORECASE,
)
_ESC_WS_RE = re.compile(r"\\\s+")

_BOUNDARY_CACHE: Dict[Tuple[str, ...], re.Pattern] = {}

def get_boundary_pattern(keywords: Tuple[str, ...]) -> re.Pattern:
    """Compiles and caches word-boundary regex for the given tuple of keywords."""
    cached = _BOUNDARY_CACHE.get(keywords)
    if cached is not None:
        return cached
    patterns = []
    for k in keywords:
        clean_k = k.strip()
        if not clean_k:
            continue
        escaped = re.escape(clean_k)
        flexible = _ESC_WS_RE.sub(r"\\s+", escaped)
        patterns.append(rf"\b{flexible}\b")
    compiled = re.compile("|".join(patterns), re.IGNORECASE) if patterns else re.compile(r"$^")
    _BOUNDARY_CACHE[keywords] = compiled
    return compiled

def matches_boundary(text: str, keywords: Tuple[str, ...]) -> bool:
    """Checks whether text contains any of the keywords bounded by word boundaries."""
    if not text or not keywords:
        return False
    return bool(get_boundary_pattern(keywords).search(text))

def sanitize_scunthorpe_text(text: str) -> str:
    """Sanitizes benign non-intimate words and idioms before running intimate keyword detection."""
    if not text:
        return ""
    return _SCUNTHORPE_COMBINED_RE.sub(" ", text)


DEMAND_BASE_RATES: Dict[str, float] = {
    "commanding": 0.85,
    "provocateur": 0.72,
    "surrendering": 0.30,
    "voracious": 0.88,
    "unhurried": 0.18,
    "devoted": 0.22,
    "reciprocal": 0.55,
}

LEGACY_DEMAND_BASE_RATES: Dict[str, float] = {
    "dominant": 0.85,
    "proactive": 0.85,
    "insatiable": 0.88,
    "high-drive": 0.88,
    "brat": 0.72,
    "switch": 0.55,
    "receptive": 0.30,
    "surrender": 0.30,
    "submissive": 0.30,
    "service": 0.22,
    "gentle": 0.18,
    "yielding": 0.18,
}

OPENNESS_MODIFIERS = {
    "shameless": 0.20,
    "lewd": 0.20,
    "bold": 0.10,
    "moderate": 0.00,
    "reserved": 0.00,
    "prude": -0.20,
    "modest": -0.20,
}

for _prewarm_kws in (
    NON_GENITAL_BODY_PARTS,
    NON_GENITAL_VERBS,
    SENSUAL_MAINTENANCE_KEYWORDS,
    INTIMATE_DISENGAGEMENT_KEYWORDS,
    INTIMATE_INTENT_KEYWORDS,
    ANAL_PENETRATIVE_KEYWORDS,
    ANAL_RECEIVE_INDICATORS,
    PENETRATIVE_KEYWORDS,
    PENETRATIVE_EXCLUSIVE_VERBS,
    ORAL_KEYWORDS,
    EXPLICIT_GENITAL_WORDS,
    MANUAL_KEYWORDS,
    ALL_GENITAL_KEYWORDS,
    ANAL_DETECTION_KEYWORDS,
    MOUTH_KISS_KEYWORDS,
    EXPLICIT_ORAL_TRIGGERS,
    ORAL_RECEIVE_INDICATORS,
    ORAL_GIVE_INDICATORS,
    MANUAL_RECEIVE_INDICATORS,
    MANUAL_GIVE_INDICATORS,
    SELF_PLEASURE_KEYWORDS,
    SELF_PLEASURE_MUTUAL_INDICATORS,
    SELF_PLEASURE_PARTNER_INDICATORS,
    SELF_PLEASURE_PLAYER_INDICATORS,
):
    get_boundary_pattern(_prewarm_kws)
