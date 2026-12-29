from __future__ import annotations
"""
Unified Action Intent Engine for Hikayat.

Centralizes all linguistic parsing, regex pattern matching, negative disambiguation guards,
and structured intent classification across spatial movement, social meetups, romance milestones,
intimacy, disclosure, dialogue locks, party recruitment, rest, and notice boards.

Pure functional design: Zero database connections, zero cog dependencies, fail-safe fallbacks.
"""
import functools
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

logger = logging.getLogger("hikayat.mechanics.narrative.scene.intent")

MOVEMENT_INTENTS: frozenset[str] = frozenset({
    "movement",
    "travel",
    "fast_travel",
    "move",
    "move_location",
    "accompanied_travel",
})


def is_movement_intent(intent: Any) -> bool:
    """Return True when `intent` represents a spatial movement or travel action."""
    return str(intent or "").strip().lower() in MOVEMENT_INTENTS


# ==============================================================================
# 1. INTENT CATEGORIES & DATA SCHEMAS
# ==============================================================================

class IntentCategory(str, Enum):
    ROMANTIC_CONFESSION = "romantic_confession"    # Relationship proposals, confessing feelings, dating
    INTIMATE_ACT = "intimate_act"                  # Kisses, sensual intimacy, oral sex, intercourse
    AFFECTION_TOUCH = "affection_touch"            # Handholding, hugs, cuddles, hair stroking, caresses
    DISCLOSURE_INQUIRY = "disclosure_inquiry"      # Prying into sensitive spots, mannerisms, secrets
    SHARE_CONSUMABLE = "share_consumable"          # 1-turn sharing a meal or drink with companion/NPC/player
    GIFT_OFFER = "gift_offer"                      # Giving or offering items/gifts to NPCs
    MEDIA_CAPTURE = "media_capture"                # Taking photos, selfies, or recording video on smartphone
    PHONE_COMM = "phone_comm"                      # Remote calls, texts, DMs, feed browsing on phone
    PHONE_CONTACT_EXCHANGE = "phone_contact_exchange"  # Exchanging numbers, asking for phone number/contact info/Line ID
    DIALOGUE_EXIT = "dialogue_exit"                # Saying goodbye, leaving conversation
    SOCIAL_INVITE = "social_invite"                # Inviting NPC to hang out, study, walk home, or casual date
    PARTY_RECRUIT = "party_recruit"                # Inviting NPC to permanent tactical party
    MERCHANT_TRADE = "merchant_trade"              # Browsing, buying, selling at a merchant
    INSPECT_BOARD = "inspect_board"                # Checking bounty/notice boards
    AREA_SCOUT = "area_scout"                      # Surveying surroundings, scouting room layout
    INVESTIGATE_CLUE = "investigate_clue"          # Examining physical evidence, searching desks/drawers
    REST_SLEEP = "rest_sleep"                      # Sleeping until morning, taking breathers
    STEALTH_COVERT = "stealth_covert"              # Sneaking, lockpicking, pickpocketing, infiltration
    MOVEMENT = "movement"                          # Travel between zones, establishments, households
    APPOINTMENT_MEETUP = "appointment_meetup"      # Arriving at a scheduled date/hangout
    DIALOGUE_INIT = "dialogue_init"                # Initiating conversation with an NPC
    GENERAL_ACTION = "general_action"              # Standard skill checks and generic actions


@dataclass
class IntentContext:
    """Lightweight caller context passed into the intent classifier."""
    dialogue_partner: str = ""
    dialogue_partners: List[str] = field(default_factory=list)
    current_zone: str = ""
    current_primary: str = ""
    present_npcs: List[str] = field(default_factory=list)
    known_locations: List[Dict[str, Any]] = field(default_factory=list)
    scenario: str = "default"


@dataclass
class ActionIntent:
    """Structured representation of a classified player or choice action."""
    category: IntentCategory
    target_entity: str = ""      # e.g., "Maya Anderson", "Vintage Bookstore", "Notice Board"
    sub_target: str = ""         # e.g., "Foyer", "sensitive_spots", "Chemistry Assignment"
    confidence: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)
    raw_text: str = ""


# ==============================================================================
# 2. CONSOLIDATED PATTERN MATRICES & DISAMBIGUATION GUARDS
# ==============================================================================

# --- ROMANCE & CONFESSION ---
ROMANTIC_CONFESSION_FRAMES = (
    # Relationship Initiation
    re.compile(r'\b(?:pursue|start|begin|enter|build|want|form)\s+(?:a\s+)?(?:romantic\s+|committed\s+|official\s+)?(?:relationship|future|bond|thing|partnership)\b', re.I),
    # Status Shift / Title
    re.compile(r'\b(?:be|become|make us|ask (?:her|him|them) to be)\s+(?:(?:my|your|his|her|an?)\s+)?(?:girlfriend|boyfriend|partner|couple|lovers|more than friends|exclusive|together)\b', re.I),
    # Affection Commitment & Dating
    re.compile(r'\b(?:take\s+(?:our|things|this|us)\s+to\s+the\s+next\s+level|give\s+(?:us|this)\s+a\s+chance|date\s+(?:each other|officially|exclusively|her|him|you|me|together)|go\s+out\s+with\s+me|confess\s+(?:my|his|her)?\s*(?:feelings|love|attraction))\b', re.I),
    # Dating Initiation / Official Dating
    re.compile(r'\b(?:start|begin|started|want(?:s)?\s+to\s+start)\s+dating\b', re.I),
    re.compile(r'\b(?:start\s+dating\s+officially|officially\s+start\s+dating|date\s+officially|officially\s+dating|started\s+dating\s+romantically)\b', re.I),
    # Direct confession of romantic love (3rd/2nd person & 1st-person direct speech/DM)
    re.compile(r'\b(?:confess(?:ed|ing)?\s+(?:her|his|my|your|mutual|their)?\s*(?:romantic\s+)?(?:feelings|love)|admit(?:ted|ting)?\s+(?:her|his|my|your|their)?\s*(?:romantic\s+)?(?:feelings|love)|tell\s+(?:her|him|them|you)\s+(?:how\s+(?:i|he|she)\s+feels?|that\s+(?:i|he|she)\s+love\s+(?:her|him|you))|i\s+(?:really\s+|truly\s+)?love\s+you|i(?:\'m|\s+am)\s+in\s+love\s+with\s+you|i\s+have\s+(?:romantic\s+)?feelings\s+for\s+you)\b', re.I),
    # Romance agreement / official couple
    re.compile(r'\b(?:agreed\s+to\s+date|became\s+a\s+couple|become\s+romantically\s+involved|romantically\s+involved)\b', re.I),
)

NON_ROMANTIC_QUALIFIER_RE = re.compile(
    r'\b(?:working|business|professional|platonic|family|sibling|mentor|adversarial|strained|hostile|toxic)\s+relationship\b',
    re.I
)
ROMANCE_NEGATION_GUARD_RE = re.compile(
    r'\b(?:not|don\'t|dont|never|cannot|can\'t|cant|refuse\s+to|stop)\s+(?:want|pursue|date|be|start|enter)\b',
    re.I
)
THIRD_PARTY_GOSSIP_RE = re.compile(
    r'\b(?:ask\s+about|inquire\s+about|rumors?\s+about)\s+(?:her|his|their)\s+relationship\b',
    re.I
)

# --- INTIMACY & SENSUAL MILESTONES ---
INTIMATE_INTERCOURSE_RE = re.compile(
    r'\b(?:make\s+(?:passionate\s+|sweet\s+|gentle\s+|rough\s+|intimate\s+)?love|'
    r'made\s+(?:passionate\s+|sweet\s+|gentle\s+|rough\s+|intimate\s+)?love|'
    r'making\s+(?:passionate\s+|sweet\s+|gentle\s+|rough\s+|intimate\s+)?love|'
    r'have\s+(?:passionate\s+|sweet\s+|gentle\s+|rough\s+|intimate\s+)?(?:sex|intercourse)|'
    r'had\s+(?:passionate\s+|sweet\s+|gentle\s+|rough\s+|intimate\s+)?(?:sex|intercourse)|'
    r'having\s+(?:passionate\s+|sweet\s+|gentle\s+|rough\s+|intimate\s+)?(?:sex|intercourse)|'
    r'sleep\s+together|slept\s+together|spend\s+the\s+night\s+together|spent\s+the\s+night\s+together|'
    r'intercourse|sexual\s+intercourse|full\s+intercourse|'
    r'penetrate\s+(?:her|him)|penetrating\s+(?:her|him)|slide\s+(?:(?:your|his|it)\s+)?(?:inside|into)|'
    r'thrust(?:ing)?\s+(?:(?:deeply|slowly|hard|gently|firmly)\s+)?(?:inside|into)|thrusting\s+intimately|'
    r'ride\s+(?:him|his|her)|straddle\s+and\s+ride|'
    r'take\s+(?:her|his)\s+virginity|took\s+(?:her|his)\s+virginity|lose\s+(?:her|his)\s+virginity|'
    r'lost\s+(?:her|his)\s+virginity|fuck\s+(?:her|him)|breed\s+(?:her|him)|creampie|'
    r'enter\s+(?:her|his)\s+(?:warmth|body|pussy))\b',
    re.I
)

ORAL_RECEIVE_RE = re.compile(
    r'\b(?:eat\s+(?:(?:her|his|their)\s+)?out|eating\s+(?:(?:her|his|their)\s+)?out|'
    r'eats\s+(?:(?:her|his|their)\s+)?out|ate\s+(?:(?:her|his|their)\s+)?out|'
    r'(?:go|went|going)\s+down\s+on\s+(?!(?:you|your|me|my)\b)|'
    r'taste\s+(?:her|his|their)(?:\s+(?:folds|center|clit|entrance|nectar|body))?|tasting\s+(?:her|his|their)|'
    r'lick\s+(?:her|his|their)\s+(?:center|clit|folds|entrance)|'
    r'licking\s+(?:her|his|their)\s+(?:center|clit|folds|entrance)|'
    r'tongue\b[^.!?]*\b(?:clitoris|clit|pussy|folds|slit|center|entrance)|'
    r'oral\s+(?:sex\s+)?on\s+(?:her|him|them)|(?:give|giving|gave)\s+head\s+to\s+(?:her|him|them))\b',
    re.I
)

ORAL_GIVE_RE = re.compile(
    r'\b(?:blowjob|blow\s+job|bj|fellatio|take\s+(?:your|his)\s+release|taking\s+(?:your|his)\s+release|'
    r'suck\s+(?:your|his)\s+(?:cock|dick|shaft)|sucking\s+(?:your|his)|mouth\s+suction|'
    r'(?:go|went|going)\s+down\s+on\s+(?:you|me)\b|'
    r'take\s+you\s+(?:into|in)\s+(?:her|his|their)\s+mouth\b|'
    r'(?:her|his|their)\s+(?:lips|mouth|tongue)\s+(?:around|on)\s+(?:your|you)\b|'
    r'(?:cum|release)\b[^.!?]*\b(?:inside\s+her\s+mouth|in\s+her\s+mouth|on\s+her\s+face)|'
    r'swallow\s+(?:his|your)\s+release|swallowing\s+(?:his|your))\b',
    re.I
)

ANAL_RECEIVE_RE = re.compile(
    r'\b(?:anal(?:\s+sex)?|fucked\s+(?:in\s+the\s+ass|her\s+ass|his\s+ass)|'
    r'penetrate\s+(?:her|his)\s+ass|penetrated\s+(?:her|his)\s+ass|'
    r'entered\s+(?:her|his)\s+ass|enter\s+(?:her|his)\s+ass|'
    r'slide\s+into\s+(?:her|his)\s+ass|slid\s+into\s+(?:her|his)\s+ass|'
    r'thrust\s+into\s+(?:her|his)\s+ass|thrusting\s+into\s+(?:her|his)\s+ass|'
    r'anal\s+penetration|taking\s+him\s+in\s+(?:her|his)\s+ass|'
    r'anal\s+creampie)\b',
    re.I
)

ANAL_GIVE_RE = re.compile(
    r'\b(?:pegged|pegging|peg\s+(?:you|me)|fucks?\s+your\s+ass|fucked\s+your\s+ass|'
    r'penetrate[sd]?\s+your\s+ass|enter(?:s|ed)?\s+your\s+ass|'
    r'gives?\s+you\s+anal|gave\s+you\s+anal|takes?\s+(?:her|him)\s+in\s+your\s+ass)\b',
    re.I
)

KISS_RE = re.compile(
    r'\b(?:kiss|kisses|kissed|kissing|shared\s+a\s+(?:tender|passionate|deep)?\s*kiss|'
    r'pull\s+(?:her|him)\s+into\s+a\s+kiss|pulled\s+(?:her|him)\s+into\s+a\s+kiss|'
    r'kiss\s+(?:her|him)\s+deeply|kissed\s+(?:her|him)\s+deeply)\b',
    re.I
)

# --- INFORMATION DISCLOSURE & OBSERVATION ---
DISCLOSURE_SENSITIVE_SPOTS_RE = re.compile(
    r'\b(?:sensitive\s+spots?|erogenous\s+zones?|touch\s+where|tickle\s+spots?)\b', re.I
)
DISCLOSURE_TURN_ONS_RE = re.compile(
    r'\b(?:turn-?ons?|turns?\s+(?:her|him)\s+on|arousal\s+triggers?)\b', re.I
)
DISCLOSURE_FETISHES_RE = re.compile(
    r'\b(?:fetish(?:es)?|kinks?|bedroom\s+fantas(?:y|ies)|roleplay\s+in\s+bed|bondage)\b', re.I
)
DISCLOSURE_VIRGINITY_RE = re.compile(
    r'\b(?:virgin(?:ity)?|first\s+time|past\s+partners?|done\s+oral|received\s+oral|(?:how\s+)?experienced|sexual\s+experience|intimate\s+experience|body\s+count)\b', re.I
)
DISCLOSURE_RELATIONSHIP_RE = re.compile(
    r'\b(?:single|taken|dating(?:\s+anyone|\s+someone)?|relationship\s+status|(?:got|have|has)\s+a\s+boyfriend|(?:got|have|has)\s+a\s+girlfriend|current\s+partner|partner\s+status|her\s+boyfriend|his\s+boyfriend|her\s+girlfriend|his\s+girlfriend)\b', re.I
)
DISCLOSURE_DEMEANOR_RE = re.compile(
    r'\b(?:bedroom\s+demeanor|intimate\s+demeanor|(?:demeanor|acts?|attitude)\s+in\s+private|in\s+bed)\b', re.I
)
DISCLOSURE_MANNERISMS_RE = re.compile(
    r'\b(?:observe\s+(?:expression|body\s+language|habits?)|watch\s+closely|study\s+(?:her|his)\s+expression|'
    r'notice\s+body\s+language|gauge\s+reaction|subtle\s+mannerisms?)\b',
    re.I
)

# --- MEDIA CAPTURE & SMARTPHONE RECORDINGS ---
MEDIA_PHOTO_RE = re.compile(
    r'\b(?:take|snap|capture|shoot|get)\s+(?:a\s+)?(?:[a-zA-Z0-9_\-]+\s+){0,3}(?:photo|picture|pic|selfie|snapshot|polaroid|image)s?\b|'
    r'\b(?:take|snap)\s+(?:a\s+)?(?:[a-zA-Z0-9_\-]+\s+){0,3}selfie\b|'
    r'\b(?:photograph|take\s+photos?\s+of|snap\s+photos?\s+of)\b',
    re.I
)

MEDIA_VIDEO_RE = re.compile(
    r'\b(?:record|film|capture|shoot)\s+(?:a\s+)?(?:[a-zA-Z0-9_\-]+\s+){0,3}(?:video|video\s+clip|footage|recording|clip)s?\b|'
    r'\b(?:take\s+a\s+video|film\s+(?:the|a|her|him|this|them))\b',
    re.I
)

MEDIA_DEVICE_AIM_RE = re.compile(
    r'\b(?:aim|point|hold\s+up|pull\s+out)\s+(?:[a-zA-Z0-9_\-]+\s+){0,3}(?:phone|smartphone|camera|cyberdeck|lens)\b',
    re.I
)

MEDIA_NEGATION_GUARD_RE = re.compile(
    r'\b(?:look\s+at\s+the\s+picture|picture\s+this|snapshot\s+of\s+the\s+economy|shoot\s+an\s+arrow|film\s+review|movie|cinema|theater)\b',
    re.I
)

# Central Media & Phone Messaging Vocabularies
MEDIA_NSFW_KEYWORDS = (
    "spicy", "nsfw", "intimate", "nude", "nudes", "naked", "lewd", "bedroom",
    "undies", "lingerie", "underwear", "boudoir", "bikini", "bra", "panties",
    "shirtless", "topless", "sexy"
)

MEDIA_VIDEO_KEYWORDS = ("video", "vid", "clip", "recording", "footage", "film")

MEDIA_PHOTO_KEYWORDS = (
    "photo", "picture", "pic", "pics", "pictures", "selfie", "selfies",
    "snapshot", "image", "snap", "look like"
)

INTEL_RUMOR_KEYWORDS = (
    "rumor", "rumours", "rumors", "intel", "gossip", "heard anything", "what's going on"
)

PHONE_MEETUP_PATTERNS = (
    re.compile(r"\b(?:want|wanna|wish)\s+to\s+(?:meet|hang\s*out|go\s+out|catch\s*up|grab|get)\b", re.I),
    re.compile(r"\b(?:can|could|should|shall|would)\s+we\s+(?:meet|hang\s*out|go\s+out|catch\s*up|grab|get)\b", re.I),
    re.compile(r"\blet'?s\s+(?:meet|hang\s*out|go\s+out|catch\s*up|grab|get)\b", re.I),
    re.compile(r"\bare\s+you\s+free\b", re.I),
    re.compile(r"\bfree\s+(?:to\s+(?:meet|hang\s*out|talk)|right\s+now|later|today|tonight)\b", re.I),
    re.compile(r"\b(?:grab|get)\s+(?:a\s+)?(?:coffee|lunch|dinner|drinks?)\b", re.I),
    re.compile(r"\b(?:want|wanna|let'?s|can\s+we|would\s+you\s+like\s+to|like\s+to)\s+go\s+(?:out\s+)?on\s+a\s+date\b", re.I),
    re.compile(r"\b(?:take\s+you\s+out\s+on\s+a\s+date|go\s+out\s+on\s+a\s+date)\b", re.I),
    re.compile(r"\b(?:go\s+out\s+(?:with\s+me|together)|ask\s+you\s+out)\b", re.I),
    re.compile(r"\bmeet\s*(?:up)?\s+(?:with\s+me|somewhere|at\s+the|in\s+the|near\s+the|later|soon|now|today|tonight)\b", re.I),
    re.compile(r"\bmeet\s+me\b", re.I),
)

PHONE_FLIRT_PATTERNS = (
    re.compile(r"\byou(?:'re| are)\s+(?:so\s+|really\s+|looking\s+)?(?:cute|hot|gorgeous|beautiful|handsome|sexy|pretty|stunning|adorable)\b", re.I),
    re.compile(r"\b(?:thinking\s+(?:about|of)|can't\s+stop\s+thinking\s+about|dreaming\s+(?:about|of)|fall(?:ing)?\s+for|crush\s+on)\s+you\b", re.I),
    re.compile(r"\b(?:miss\s+you|missed\s+you|teasing\s+you|flirt\s+with\s+you|blushing\s+over\s+you)\b", re.I),
    re.compile(r"\b(?:you\s+look(?:ing)?\s+(?:amazing|great|stunning|cute|handsome|pretty|gorgeous))\b", re.I),
    re.compile(r"(?:[😉😘😏❤️💕]\s*(?:you|babe|cutie|handsome)?|[😉😘😏])", re.I),
    re.compile(r"\b(?:wish\s+you\s+were\s+here|date\s+me|be\s+my\s+(?:girlfriend|boyfriend|date))\b", re.I),
)

PHONE_MEDIA_SEND_PATTERNS = (
    re.compile(r"\b(?:here(?:'s| is)|sending\s+you|sending|sent\s+you|sent|check\s+out|look\s+at|attached)\s+(?:a\s+|my\s+|this\s+)?(?:photo|pic|selfie|picture|video|snapshot|clip)\b", re.I),
    re.compile(r"\[attached\s+(?:casual\s+|everyday\s+|intimate\s+|spicy\s+|nsfw\s+)?(?:photo|pic|video|snapshot)", re.I),
    re.compile(r"\b(?:look\s+at\s+my|check\s+out\s+my)\s+(?:body|abs|chest|curves|outfit)\b", re.I),
)

PHONE_MEDIA_GUARD_PATTERNS = (
    re.compile(r"\b(?:in\s+the\s+picture|picture\s+this|picture\s+of\s+the\s+(?:room|school|building|book|textbook)|profile\s+(?:picture|pic|photo)|movie|film\s+review)\b", re.I),
    re.compile(r"\b(?:saw|seen|found|looked\s+at|noticed|bought|painted|drew)\s+(?:a|an|that|the|this)?\s*(?:[a-zA-Z_\-]+\s+){0,3}(?:picture|photo|painting|pic)\b", re.I),
)

PHONE_MEETUP_GUARD_PATTERNS = (
    re.compile(r"\b(?:nice\s+to\s+meet|pleased\s+to\s+meet|met\s+(?:her|him|someone|them)|meet\s+(?:deadlines?|requirements?))\b", re.I),
)

PHONE_RUMOR_GUARD_PATTERNS = (
    re.compile(r"\b(?:that\s+rumor|rumor\s+is\s+false|homework|assignment|class|test|exam|math|chemistry|physics)\b", re.I),
)

PHONE_FLIRT_GUARD_PATTERNS = (
    re.compile(r"\b(?:good\s+job|thanks\s+for|helpful|you're\s+a\s+(?:good|great)\s+friend|appreciate\s+your\s+help)\b", re.I),
)

# --- DIALOGUE LOCK & EXITS ---
from localization import (
    ALL_MOVEMENT_PREFIXES,
    get_all_dialogue_exit_phrases,
    get_all_dialogue_init_prefixes,
)

DIALOGUE_EXIT_PHRASES = (
    "say goodbye", "take your leave", "part ways", "excuse your", "excuse yourself",
    "leave conversation", "leave the conversation", "end conversation", "end the conversation",
    "wrap up the chat", "step away", "bid farewell", "head back to class",
    "return to what you were doing", "walk away", "exit conversation", "farewell"
) + get_all_dialogue_exit_phrases()

PARTING_REQUEST_RE = re.compile(
    r"\b(?:thank\w*|thanks)\b.*?\b(?:keep (?:an eye out|in touch|me posted)|let (?:me|us) know if you (?:hear|see|find|spot)|take care)\b",
    re.I
)

TAKE_CARE_FAREWELL_RE = re.compile(
    r"\btake care\b(?!\s+(?:of|about|for)\b)",
    re.I
)

DIALOGUE_INIT_PREFIXES = (
    "speak with ", "speak to ", "talk to ", "talk with ", "consult the ", "consult with ",
    "address the ", "converse with ", "greet ", "chat with ",
    "strike up a conversation with ", "approach and speak with ", "approach and talk to ",
    "approach and greet ", "say hello to ", "say hi to ", "say hello", "say hi",
    "wave to ", "wave at ", "wave towards ", "wave toward ", "call over "
) + get_all_dialogue_init_prefixes()

# --- SPATIAL MOVEMENT & RESIDENCES ---
MOVEMENT_PREFIXES = ALL_MOVEMENT_PREFIXES + (
    "head over to ", "moving to ", "moving toward ", "moving into ",
    "lead her to ", "lead him to ", "lead them to ", "take her to ", "take him to ", "bring her to ", "bring him to ",
)

_LEADING_PUNCT_RE = re.compile(r'^[\s"\'“”‘’\*\[\(]+')
_MEDIA_NSFW_RE = re.compile(r'\b(?:' + '|'.join(map(re.escape, MEDIA_NSFW_KEYWORDS)) + r')\b', re.IGNORECASE)
_MEDIA_TARGET_RE = re.compile(r'\b(?:of|with|at)\s+([A-Za-z0-9_\-\s]+?)(?:$|\s*[,.\-(])', re.IGNORECASE)
_WITH_TARGET_RE = re.compile(r'\bwith\s+([A-Za-z0-9_\-\']+)')
_TOPIC_RE = re.compile(r'\b(?:discuss|talk\s+about|confer\s+about|regarding)\s+([A-Za-z0-9_\-\s\'\"]+?)(?:\.|$)', re.IGNORECASE)
_BOARD_PREP_RE = re.compile(
    r'\b(?:near|by|next to|beside|behind|past|under|across from)\s+(?:the\s+)?(?:contract|notice|bounty|bulletin|quest|public|town|inn|guild)\s+boards?\b'
)
_ALPHA_WORDS_RE = re.compile(r'[a-z]+')
_QUIETER_SPOT_RE = re.compile(r'\b(?:quieter|secluded|quiet|private)\s+spot\b')
_MOVEMENT_PREFIX_RE = re.compile(
    r'(?:^| )(?:' + '|'.join(re.escape(p) for p in sorted(MOVEMENT_PREFIXES, key=len, reverse=True)) + r')'
)
_NOUN_VISIT_RE = re.compile(
    r"\b(?:her|his|their|your|my|our|the|a|an|this|that|recent|brief|sudden|unexpected|prompted|during|about|after|before)\s+visit\b",
    re.I,
)
_ADV_DIALOGUE_PREFIX_RE = re.compile(
    r'^(?:politely|warmly|softly|quietly|gently|nervously|confidently|casually)\s+(?:'
    + '|'.join(re.escape(v) for v in sorted(DIALOGUE_INIT_PREFIXES, key=len, reverse=True))
    + r')'
)

RESIDENCE_VISIT_RE = re.compile(
    r"\b(?:her|his|their|my|our)\s+(?:home|house|place|apartment|residence|foyer|dorm|porch)\b|"
    r"\b([A-Za-z0-9_\-]+)'s\s+(?:home|house|place|apartment|residence|foyer|dorm|porch)\b|"
    r"\b(?:head|walk|travel|go|return|step)\s+(?:to\s+)?(?:her|his|their|my|our|[A-Za-z0-9_\-]+)\s*(?:'s)?\s*(?:home|house|place|apartment|residence)\b",
    re.I
)

HALLWAY_CORRIDOR_RE = re.compile(
    r"\b(?:hallway|corridor|hallways|corridors|stairwell|stairs|passage|passageway)\b",
    re.I
)
_HALLWAY_ENTER_PREFIX_RE = re.compile(
    r"\b(?:enter|step\s+(?:out\s+)?into|walk\s+into|into)\s+",
    re.I,
)

# Room / Facility exit patterns
ROOM_EXIT_RE = re.compile(
    r"\b(?:step\s+out|head\s+out|walk\s+out|leave\s+the|exit\s+the|leads?\s+the\s+way\s+out\s+of\s+the|go\s+out\s+of\s+the)\s+"
    r"(?:office|room|classroom|hall|building|staff\s+room|council\s+office|library|lab|guild|tavern|inn|shop|store|house|estate|mansion|castle)\b|"
    r"\b(?:step|head|walk|go)\s+outside\b|"
    r"\b(?:get\s+some\s+fresh\s+air|step\s+out\s+for\s+fresh\s+air)\b",
    re.I
)

# Accompanied movement / following NPC patterns
ACCOMPANIED_MOVEMENT_RE = re.compile(
    r"\b(?:follow|accompany|go\s+with|leave\s+with|walk\s+with|head\s+out\s+with)\s+([A-Za-z0-9_\-\s']+?)"
    r"(?:\s+(?:deeper|further|down|up|back|along|around|away|out|outside|to|into|toward|towards|through)\b|\s*$)",
    re.I
)

# Exterior / Macro destination patterns
EXTERIOR_DESTINATION_RE = re.compile(
    r"\b(?:to\s+(?:the\s+)?|onto\s+(?:the\s+)?|toward\s+(?:the\s+)?|towards\s+(?:the\s+)?)"
    r"(?:terrace|garden|gardens|courtyard|balcony|rooftop|roof|patio|grounds|plaza|park|promenade|veranda|gazebo)\b|"
    r"\b(?:terrace|garden|gardens|courtyard|balcony|rooftop|roof|patio|grounds|plaza|park|promenade|veranda|gazebo)\b",
    re.I
)
_EXTERIOR_MOVEMENT_VERB_RE = re.compile(
    r"\b(?:walk|head|go|step|move|stroll|run|jog|venture|wander|slip|sneak|return)\b",
    re.I,
)
_DIRECT_EXTERIOR_PREP_RE = re.compile(
    r"\b(?:to|onto|toward|towards)\s+(?:the\s+)?(?:[a-z]+\s+){0,2}"
    r"(?:terrace|garden|gardens|courtyard|balcony|rooftop|roof|patio|grounds|plaza|park|promenade|veranda|gazebo)\b",
    re.I,
)

GENERIC_COMMERCIAL_WORDS: Set[str] = {
    "store", "shop", "market", "bazaar", "outlet", "spot", "center", "centre",
    "place", "building", "district", "street", "road", "area", "zone", "corner"
}

# --- DOWNTIME & REST ---
SLEEP_ACTION_RE = re.compile(
    r"\b(?:sleep\s+until\s+morning|go\s+to\s+sleep|sleep\s+for\s+the\s+night|head\s+to\s+bed|go\s+to\s+bed|"
    r"retire\s+for\s+the\s+night|rest\s+until\s+morning|sleep\s+in\s+bed)\b",
    re.I
)

REST_DOWNTIME_RE = re.compile(
    r"\b(?:sit,\s*drink|sit\s+down|take\s+a\s+seat|rest\s+beside|rest\s+and\s+recover|take\s+a\s+breather|relax\s+at\s+the)\b",
    re.I
)

# --- RECRUITMENT & BOARDS ---
RECRUIT_KEYWORDS = (
    "join your party", "join party", "recruit to party", "recruit into party", "recruit companion",
    "recruit as companion", "join our party", "permanent companion", "recruit",
    "travel with us as companion", "travel with us as a companion", "party member", "join the party",
    "invite into party", "invite to party",
    "join your field team", "join your field party", "join your field squad", "onto your field squad", "onto your field team",
    "join your retinue", "travel with your retinue", "join your band", "travel with your group",
    "join your group", "run with your team", "join your team", "join your crew", "join your expedition crew",
    "partner up and join", "team up and join", "team up and travel", "partner up and run", "join forces and travel",
)
RECRUIT_DISAMBIGUATION_GUARDS = (
    "club", "committee", "council", "school", "literature", "volunteer", "volunteers",
    "staff", "employee", "employees", "militia", "army", "cult", "organization",
    "project", "study group", "homework", "festival"
)

BOARD_INSPECT_RE = re.compile(
    r"\b(?:contract\s+boards?|notice\s+boards?|bounty\s+boards?|bulletin\s+boards?|quest\s+boards?|public\s+notices?|town\s+boards?|inn\s+boards?|guild\s+boards?)\b",
    re.I
)

BOARD_DIRECT_INSPECT_RE = re.compile(
    r"\b(?:inspect|check|read|examine|look\s+(?:closely\s+)?at|study|browse|scan|view)\s+(?:the\s+|at\s+the\s+)?(?:contract|notice|bounty|bulletin|quest|public|town|inn|guild)\s+boards?\b",
    re.I
)

# --- PHYSICAL AFFECTION & TENDER TOUCH ---
AFFECTION_HANDHOLD_RE = re.compile(
    r'\b(?:hold|holds|holding|take|takes|taking|clasp|clasping|intertwine|intertwining)\s+(?:[A-Za-z0-9_\-\']+\s*(?:\'s)?\s+|each other\'s\s+)?(?:hands?|fingers?)\b|'
    r'\b(?:walk\s+hand[- ]in[- ]hand|hold\s+hands?)\b',
    re.I
)
AFFECTION_HUG_RE = re.compile(
    r'\b(?:hug|hugs|hugged|hugging|pull\s+(?:her|him|them)\s+into\s+a\s+hug|pulled\s+(?:her|him|them)\s+into\s+a\s+hug|'
    r'wrap\s+(?:your|his|her)\s+arms?\s+around|embrace|embraced|embracing|tender\s+embrace|warm\s+embrace)\b',
    re.I
)
AFFECTION_CUDDLE_RE = re.compile(
    r'\b(?:cuddle|cuddles|cuddled|cuddling|snuggle|snuggles|snuggled|snuggling|'
    r'lean\s+against\s+(?:her|him|them)|rest\s+(?:your|his|her)\s+head\s+on\s+(?:her|his|their)\s+shoulder)\b',
    re.I
)
AFFECTION_CARESS_RE = re.compile(
    r'\b(?:stroke|strokes|stroked|stroking|caress|caresses|caressed|caressing)\s+(?:her|his|their|[A-Za-z0-9_\-\']+(?:\'s)?)\s+(?:[a-zA-Z0-9_\-]+\s+){0,2}(?:hair|cheek|head|face|back|arm|shoulder)\b|'
    r'\b(?:tuck|brush)\s+(?:her|his|their|[A-Za-z0-9_\-\']+(?:\'s)?)\s+hair\s+behind\s+(?:her|his|their)\s+ear\b|'
    r'\b(?:wrap\s+(?:your|his|her)\s+arm\s+around\s+(?:her|his|their)\s+waist|arm\s+around\s+(?:her|his|their)\s+waist|gentle\s+touch)\b',
    re.I
)
AFFECTION_NEGATION_GUARD_RE = re.compile(
    r'\b(?:choke|strangle|tackle|shove|push\s+away|punch|slap|strike|hit|grab\s+by\s+the\s+throat|wrestle|restrain)\b',
    re.I
)

# --- GIFT OFFERING ---
GIFT_OFFER_RE = re.compile(
    r'\b(?:give|gift|offer|present|hand\s+over)\s+(?:a\s+|the\s+|some\s+)?([A-Za-z0-9_\-\s\']+?)\s+(?:to|as\s+a\s+gift\s+to|as\s+a\s+present\s+to)\s+([A-Za-z0-9_\-\s\']+)\b|'
    r'\b(?:give|gift|offer|present)\s+([A-Za-z0-9_\-\s\']+?)\s+(?:a\s+|the\s+|some\s+)?(?:gift|present|bouquet|flowers?|chocolates?|drink|tea|coffee|pendant|token)\b|'
    r'\b(?:give|gift|offer)\s+(?:her|him|them)\s+(?:a\s+|the\s+|some\s+)?([A-Za-z0-9_\-\s\']+?)(?:\s+as\s+a\s+gift)?\b',
    re.I
)
GIFT_NEGATION_GUARD_RE = re.compile(
    r'\b(?:give\s+up|give\s+in|give\s+(?:her|him|them)\s+a\s+(?:punch|slap|beating|lesson|warning|scare)|give\s+way)\b',
    re.I
)

# --- PHONE & CYBERDECK REMOTE COMMS ---
PHONE_COMM_RE = re.compile(
    r'\b\[phone\]\b|'
    r'\b(?:text|message|dm|send\s+(?:a\s+)?(?:text|message|dm)\s+to)\s+([A-Za-z0-9_\-\s\']+)\b|'
    r'\b(?:call|phone|ring|dial|voice\s+call)\s+([A-Za-z0-9_\-\s\']+)\b|'
    r'\b(?:check|open|browse|scroll\s+through|view)\s+(?:the\s+)?(?:peerpulse|netwire|gossip\s+feed|social\s+feed|feed\s+app|phone\s+feed|student\s+directory|net\s+directory)\b',
    re.I
)
PHONE_NEGATION_GUARD_RE = re.compile(
    r'\b(?:call\s+(?:for\s+help|an\s+ambulance|the\s+police|him\s+a|her\s+a|them\s+a)|textbook|call\s+out|call\s+upon|'
    r'phone\s+number|phone\s+contact|contact\s+info|line\s+id|'
    r'(?:silver|gold|iron|brass|magic|wedding|mood|signet|copper|ancient|metal|shiny|glowing)\s+ring|'
    r'ring\s+(?:on|of|in|around|finger|box|slot))\b',
    re.I
)

# --- SMARTPHONE / CORRESPONDENCE / SPIRIT RELAY CONTACT EXCHANGE ---
CONTACT_EXCHANGE_RE = re.compile(
    r'\b(?:ask\s+for|exchange|request|trade|add|give\s+me|get|have|share|attune)\b.*?\b(?:contact(?:s)?|phone\s+number|phone|number|line(?:\s+id)?|contact\s+info|correspondence(?:\s+details)?|spirit\s+relay)\b|'
    r'\b(?:phone\s+number|contact\s+info|line\s+id|correspondence\s+details|spirit\s+relay)\b.*?\b(?:exchange|request|add|ask|share|get|give|attune)\b|'
    r'\b(?:ask\s+for\s+[A-Za-z0-9_\-\s\']+?\'s\s+(?:contact|phone\s+number|number|line(?:\s+id)?|correspondence))\b|'
    r'\b(?:add\s+(?:her|him|them|you|[A-Za-z0-9_\-\s\']+?)\s+(?:as\s+(?:a\s+)?contact|on\s+line|to\s+contacts|to\s+phone))\b',
    re.I
)


def _matches_localized_contact_exchange(act_lower: str) -> bool:
    """Return True when `act_lower` matches English or localized contact-exchange phrases."""
    if not act_lower:
        return False
    if CONTACT_EXCHANGE_RE.search(act_lower):
        return True
    from localization import get_contact_exchange_keywords

    return any(kw in act_lower for kw in get_contact_exchange_keywords())


# --- IN-PERSON RENDEZVOUS & SEPARATED APPOINTMENT PROPOSALS ---
RENDEZVOUS_PROPOSAL_RE = re.compile(
    r'\b(?:propose\s+moving|suggest\s+moving|propose\s+heading|suggest\s+heading|'
    r'meet\s+(?:up\s+)?at|meet\s+me\s+at|see\s+you\s+at|wait\s+for\s+me\s+at|rendezvous\s+at|'
    r'take\s+this\s+(?:discussion|conversation|talk)\s+to|'
    r'move\s+to\s+a\s+(?:quieter|quiet|secluded|private)\s+spot|'
    r'talk\s+in\s+private\s+at|speak\s+in\s+private\s+at)\b',
    re.I
)

PART_WAYS_RE = re.compile(
    r'\b(?:part\s+ways|split\s+up|say\s+goodbye|see\s+you\s+later|head\s+off\s+alone|walk\s+alone|dismiss\s+(?:companion|partner))\b',
    re.I
)

# --- SOCIAL ESCORT & CASUAL INVITATIONS ---
SOCIAL_INVITE_RE = re.compile(
    r'\b(?:ask|invite)\s+([A-Za-z0-9_\-\s\']+?)\s+(?:to\s+(?:walk\s+home(?:\s+together)?|walk\s+with\s+me|study(?:\s+together)?|hang\s+out(?:\s+together)?|grab\s+lunch(?:\s+together)?|eat\s+(?:lunch\s+)?together|get\s+coffee|go\s+on\s+a\s+date|come\s+over|join\s+me)|out\s+on\s+a\s+(?:casual\s+)?date|out\s+for\s+(?:coffee|lunch|dinner))\b|'
    r'\b(?:walk\s+home\s+with|walk\s+with|come\s+with\s+me|walk\s+together\s+with|hang\s+out\s+with|study\s+with|grab\s+lunch\s+with|eat\s+lunch\s+with|go\s+on\s+a\s+date\s+with|get\s+coffee\s+with)\s+([A-Za-z0-9_\-\s\']+)\b|'
    r'\b(?:walk\s+home\s+together|walk\s+together|hang\s+out\s+together|study\s+together|eat\s+lunch\s+together|grab\s+lunch\s+together|head\s+out\s+together|go\s+on\s+a\s+casual\s+date)\b',
    re.I
)

# --- ENVIRONMENTAL SCOUTING & SURROUNDINGS ---
AREA_SCOUT_RE = re.compile(
    r'\b(?:scout\s+(?:the\s+)?|survey\s+(?:the\s+)?|look\s+around\s+(?:the\s+)?|observe\s+the\s+surroundings|examine\s+the\s+room\s+layout|survey\s+the\s+area|scout\s+area|check\s+the\s+perimeter|scan\s+the\s+area|scan\s+the\s+room|inspect\s+(?:the\s+)?(?:undercroft|basement|room|area)|search\s+(?:the\s+)?(?:undercroft|basement|room|area)|explore\s+(?:the\s+)?(?:undercroft|basement|room|area))\b',
    re.I
)
AREA_SCOUT_NEGATION_RE = re.compile(
    r'\b(?:hack|pick\s+lock|breach|force\s+open|steal|pickpocket|infiltrate|attack|strike|slash|stab|shoot|cleave)\b',
    re.I
)

# --- CLUE & CASEBOARD INVESTIGATION ---
INVESTIGATE_CLUE_RE = re.compile(
    r'\b(?:investigate|examine|inspect|search|check)\s+(?:the\s+)?(?:[a-zA-Z0-9_\-]+\s+){0,3}(?:desk|drawer|drawers|documents?|clues?|evidence|chalk\s+marks?|footprints?|computer|terminal|records?|safe|ledger|body|crime\s+scene|bloodstains?|markings?|notes?|files?|archives?|caseboard|hidden\s+compartment)\b|'
    r'\b(?:search|look)\s+for\s+(?:clues?|evidence|leads?|prints?|hidden\s+items?|fingerprints?)\b',
    re.I
)

# --- STEALTH, LOCKPICKING & SUBTERFUGE ---
STEALTH_COVERT_RE = re.compile(
    r'\b(?:pick\s+(?:the\s+)?(?:[a-zA-Z_\-]+\s+){0,3}lock|picklock|crack\s+(?:the\s+)?safe|bypass\s+(?:the\s+)?(?:[a-zA-Z_\-]+\s+){0,2}lock|tamper\s+with\s+(?:the\s+)?(?:[a-zA-Z_\-]+\s+){0,2}lock)\b|'
    r'\b(?:pickpocket|pick\s+the\s+pocket|steal\s+from|lift\s+(?:the|a)\s+(?:[a-zA-Z_\-]+\s+){0,2}(?:wallet|keycard|key|creds?|credits)|palm\s+(?:the|a)\s+item)\b|'
    r'\b(?:distract|distraction|throw\s+(?:a\s+)?(?:stone|rock|pebble)|divert\s+(?:their\s+|the\s+)?attention|create\s+(?:a\s+)?distraction|noise\s+distraction)\b|'
    r'\b(?:sneak|sneaks|sneaking|sneaked|snuck|slip\s+past|creep|creeping|tiptoe|skulk|skulking|infiltrate|infiltrating|blend\s+into\s+shadows?|move\s+silently|stealthily\s+(?:approach|move|step)|stay\s+hidden|hide\s+in\s+the\s+shadows?)\b',
    re.I
)

_ENGLISH_CONSUMABLE_VERB_FALLBACK: Dict[str, Tuple[str, ...]] = {
    "share": ("share", "split", "offer drink", "offer meal", "toast"),
    "coat": ("coat", "apply coating", "imbue weapon", "poison blade", "venom blade", "oil blade", "grease blade"),
    "dose": ("dose", "slip", "spike", "administer"),
    "throw": ("throw", "toss", "hurl", "lob", "detonate", "pop smoke"),
    "eat_drink": ("eat", "drink", "sip", "chew", "bite", "snack", "consume", "dine", "feast", "quaff", "chug", "gulp"),
}

_SHARE_NON_CONSUMABLE_GUARD_RE = re.compile(
    r"\b(?:share\s+(?:a\s+|your\s+|the\s+|some\s+)?(?:secrets?|feelings?|thoughts?|rumors?|gossip|intel|information|news|story|stories|memories|kiss(?:es)?|bed|room|blanket|glance|look|smile|laugh|contact|phone|number)|"
    r"split\s+(?:up|the\s+(?:party|group|team|bill|check|loot)|ways)|toast\s+to\s+(?:our|the|your|his|her))\b",
    re.I,
)
_SHARE_TARGET_CLAUSE_RE = re.compile(
    r"\b(?:with|to)\s+([A-Za-z0-9_\-\s']+?)(?:$|[,.!?;])",
    re.I,
)


def _load_consumable_verb_keywords_all() -> Dict[str, Tuple[str, ...]]:
    """Aggregate optional `localization.<lang>.CONSUMABLE_VERB_KEYWORDS` across all locales with English fallback."""
    from localization import LOCALES

    merged: Dict[str, List[str]] = {
        cls: list(words) for cls, words in _ENGLISH_CONSUMABLE_VERB_FALLBACK.items()
    }
    for _lang, loc_mod in LOCALES.items():
        ext_verbs = getattr(loc_mod, "CONSUMABLE_VERB_KEYWORDS", _ENGLISH_CONSUMABLE_VERB_FALLBACK)
        if not isinstance(ext_verbs, Mapping):
            continue
        for cls in _ENGLISH_CONSUMABLE_VERB_FALLBACK:
            ext_words = ext_verbs.get(cls)
            if isinstance(ext_words, (list, tuple, set)):
                for raw_w in ext_words:
                    w = str(raw_w or "").strip().lower()
                    if w and w not in merged[cls]:
                        merged[cls].append(w)
    return {cls: tuple(words) for cls, words in merged.items()}


def _phrase_matches_consumable_verb(act_lower: str, phrase: str) -> bool:
    p = phrase.strip().lower()
    if not p:
        return False
    if any("\u4e00" <= ch <= "\u9fff" for ch in p):
        return p in act_lower
    pattern = rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(p)}(?![a-zA-Z0-9\u00C0-\u024F])"
    return bool(re.search(pattern, act_lower))


def classify_consumable_text_intent(action_text: str, *, context: Optional[IntentContext] = None) -> Dict[str, Any]:
    """Classify 5-locale free-text consumable verbs (`share`, `coat`, `dose`, `throw`, `eat_drink`)."""
    raw_text = str(action_text or "").strip()
    act_lower = raw_text.lower()
    if not act_lower:
        return {"verb_class": None, "item_name": "", "target_entity": ""}

    verb_map = _load_consumable_verb_keywords_all()
    matched_verb: Optional[str] = None
    for cls in ("share", "coat", "dose", "throw", "eat_drink"):
        if cls == "share" and _SHARE_NON_CONSUMABLE_GUARD_RE.search(act_lower):
            continue
        for phrase in verb_map.get(cls, ()):
            if _phrase_matches_consumable_verb(act_lower, phrase):
                matched_verb = cls
                break
        if matched_verb is not None:
            break

    if matched_verb is None:
        return {"verb_class": None, "item_name": "", "target_entity": ""}

    target_entity = _extract_target_npc(raw_text, context) if context is not None else ""
    if not target_entity:
        m_tgt = _SHARE_TARGET_CLAUSE_RE.search(raw_text)
        if m_tgt:
            cand_tgt = m_tgt.group(1).strip()
            if cand_tgt.lower() not in ("me", "us", "you", "her", "him", "them", "everyone", "someone"):
                target_entity = cand_tgt

    item_cand = _extract_shared_item_name(raw_text, verb_map.get(matched_verb, ()))
    return {
        "verb_class": matched_verb,
        "item_name": item_cand,
        "target_entity": target_entity,
    }


def _extract_shared_item_name(action_text: str, share_verbs: Tuple[str, ...]) -> str:
    """Extract candidate food/drink item name from a share phrase."""
    raw = str(action_text or "").strip()
    low = raw.lower()
    for verb in sorted(share_verbs, key=len, reverse=True):
        v_low = verb.lower().strip()
        if not v_low:
            continue
        if low.startswith(v_low):
            rest = raw[len(v_low):].strip()
            rest = re.sub(r"^(?:a|an|the|some|with|to)\s+", "", rest, flags=re.I)
            rest = re.split(r"\s+(?:with|to)\s+", rest, maxsplit=1, flags=re.I)[0].strip(" .!?")
            if rest and rest.lower() not in ("it", "this", "that", "her", "him", "them"):
                return rest
    m_offer = re.search(r"\b(?:offer|share|split)\s+(?:a\s+|an\s+|the\s+|some\s+)?([A-Za-z0-9_\-\s']+?)(?:\s+(?:with|to)\s+|$)", raw, re.I)
    if m_offer:
        cand = m_offer.group(1).strip()
        if cand.lower() not in ("it", "this", "that", "her", "him", "them"):
            return cand
    return ""


# --- MERCHANT & COMMERCIAL TRANSACTIONS ---
MERCHANT_TRADE_RE = re.compile(
    r'\b(?:browse\s+(?:the\s+)?(?:[a-zA-Z0-9_\-\']+\s+){0,2}(?:wares|goods|stock|shop|store|counter|inventory)|'
    r'buy\s+(?:[a-zA-Z0-9_\-]+\s+){0,2}(?:items?|potions?|gear|equipment|supplies|weapons?|armor)(?:\s+from\s+(?:the\s+)?(?:merchant|shopkeeper|trader))?|'
    r'sell\s+(?:[a-zA-Z0-9_\-]+\s+){0,2}(?:items?|gear|loot|equipment|weapons?|armor)(?:\s+to\s+(?:the\s+)?(?:merchant|shopkeeper|trader))?|'
    r'(?:buy|sell)\s+(?:from|to)\s+(?:the\s+)?(?:merchant|shopkeeper|trader)|'
    r'open\s+(?:the\s+)?(?:shop|store)|visit\s+(?:the\s+)?merchant|trade\s+with\s+(?:the\s+)?(?:merchant|shopkeeper|trader))\b',
    re.I
)



# ==============================================================================
# 3. CORE CLASSIFICATION & DISAMBIGUATION ENGINE
# ==============================================================================

def _classify_action_intent_impl(action_text: str, ctx: IntentContext) -> ActionIntent:
    """Core regex/frame classification implementation (ctx must already be resolved)."""
    raw_text = str(action_text).strip()
    act_lower = raw_text.lower()
    clean_lower = _LEADING_PUNCT_RE.sub('', act_lower)

    try:
        # ----------------------------------------------------------------------
        # Priority 1: Romantic Confessions & Relationship Milestones
        # ----------------------------------------------------------------------
        if not NON_ROMANTIC_QUALIFIER_RE.search(act_lower) and not ROMANCE_NEGATION_GUARD_RE.search(act_lower) and not THIRD_PARTY_GOSSIP_RE.search(act_lower):
            for rx in ROMANTIC_CONFESSION_FRAMES:
                if rx.search(act_lower):
                    target = _extract_target_npc(raw_text, ctx)
                    return ActionIntent(
                        category=IntentCategory.ROMANTIC_CONFESSION,
                        target_entity=target,
                        raw_text=raw_text,
                        metadata={"milestone_type": "confession"}
                    )

        # ----------------------------------------------------------------------
        # Priority 2: Intimate & Sensual Milestones
        # ----------------------------------------------------------------------
        if ORAL_GIVE_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(
                category=IntentCategory.INTIMATE_ACT,
                target_entity=target,
                sub_target="oral_receive",
                raw_text=raw_text,
                metadata={"milestone_event": "oral_give"}
            )

        if ORAL_RECEIVE_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(
                category=IntentCategory.INTIMATE_ACT,
                target_entity=target,
                sub_target="oral_give",
                raw_text=raw_text,
                metadata={"milestone_event": "oral_receive"}
            )

        if ANAL_GIVE_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(
                category=IntentCategory.INTIMATE_ACT,
                target_entity=target,
                sub_target="anal_receive",
                raw_text=raw_text,
                metadata={"milestone_event": "anal_give"}
            )

        if ANAL_RECEIVE_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(
                category=IntentCategory.INTIMATE_ACT,
                target_entity=target,
                sub_target="anal_give",
                raw_text=raw_text,
                metadata={"milestone_event": "anal_receive"}
            )

        if INTIMATE_INTERCOURSE_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(
                category=IntentCategory.INTIMATE_ACT,
                target_entity=target,
                sub_target="intercourse",
                raw_text=raw_text,
                metadata={"milestone_event": "intercourse"}
            )

        if KISS_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(
                category=IntentCategory.INTIMATE_ACT,
                target_entity=target,
                sub_target="kiss",
                raw_text=raw_text,
                metadata={"milestone_event": "kiss"}
            )

        # ----------------------------------------------------------------------
        # Priority 2.5: Physical Affection & Tender Touch
        # ----------------------------------------------------------------------
        is_residence_travel = bool(RESIDENCE_VISIT_RE.search(act_lower) and any(mv in act_lower for mv in ("head to", "walk to", "travel to", "go to", "return to", "enter ", "step into ")))
        if not is_residence_travel and not AFFECTION_NEGATION_GUARD_RE.search(act_lower):
            is_handhold = bool(AFFECTION_HANDHOLD_RE.search(act_lower))
            is_hug = bool(AFFECTION_HUG_RE.search(act_lower))
            is_cuddle = bool(AFFECTION_CUDDLE_RE.search(act_lower))
            is_caress = bool(AFFECTION_CARESS_RE.search(act_lower))
            if is_handhold or is_hug or is_cuddle or is_caress:
                target = _extract_target_npc(raw_text, ctx)
                if is_handhold:
                    sub_t = "handhold"
                elif is_hug:
                    sub_t = "hug"
                elif is_cuddle:
                    sub_t = "cuddle"
                else:
                    sub_t = "caress"
                return ActionIntent(
                    category=IntentCategory.AFFECTION_TOUCH,
                    target_entity=target,
                    sub_target=sub_t,
                    raw_text=raw_text,
                    metadata={"sub_type": sub_t}
                )

        # ----------------------------------------------------------------------
        # Priority 3: Progressive Information Disclosure & Observation
        # ----------------------------------------------------------------------
        if DISCLOSURE_SENSITIVE_SPOTS_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(category=IntentCategory.DISCLOSURE_INQUIRY, target_entity=target, sub_target="sensitive_spots", raw_text=raw_text)

        if DISCLOSURE_TURN_ONS_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(category=IntentCategory.DISCLOSURE_INQUIRY, target_entity=target, sub_target="turn_ons", raw_text=raw_text)

        if DISCLOSURE_FETISHES_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(category=IntentCategory.DISCLOSURE_INQUIRY, target_entity=target, sub_target="fetishes", raw_text=raw_text)

        if DISCLOSURE_VIRGINITY_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(category=IntentCategory.DISCLOSURE_INQUIRY, target_entity=target, sub_target="intercourse_experience", raw_text=raw_text)

        if DISCLOSURE_RELATIONSHIP_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(category=IntentCategory.DISCLOSURE_INQUIRY, target_entity=target, sub_target="relationship_status", raw_text=raw_text)

        if DISCLOSURE_DEMEANOR_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(category=IntentCategory.DISCLOSURE_INQUIRY, target_entity=target, sub_target="demeanor", raw_text=raw_text)

        if DISCLOSURE_MANNERISMS_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(category=IntentCategory.DISCLOSURE_INQUIRY, target_entity=target, sub_target="mannerisms", raw_text=raw_text)

        # ----------------------------------------------------------------------
        # Priority 3.15: Share a Meal / Drink (1-turn social consumption)
        # ----------------------------------------------------------------------
        if not _SHARE_NON_CONSUMABLE_GUARD_RE.search(act_lower):
            _cons_cls = classify_consumable_text_intent(raw_text, context=ctx)
            if _cons_cls["verb_class"] == "share" and (
                _cons_cls["target_entity"]
                or any(k in act_lower for k in ("offer drink", "offer meal", "share meal", "share a meal", "share drink", "share a drink", "toast"))
            ):
                return ActionIntent(
                    category=IntentCategory.SHARE_CONSUMABLE,
                    target_entity=_cons_cls["target_entity"],
                    sub_target=_cons_cls["item_name"],
                    raw_text=raw_text,
                    metadata={
                        "item_name": _cons_cls["item_name"],
                        "consumable_verb": "share",
                    },
                )

        # ----------------------------------------------------------------------
        # Priority 3.2: Gift & Item Offering
        # ----------------------------------------------------------------------
        if not GIFT_NEGATION_GUARD_RE.search(act_lower):
            if GIFT_OFFER_RE.search(act_lower):
                target = _extract_target_npc(raw_text, ctx)
                gift_item = _extract_gift_item(raw_text)
                return ActionIntent(
                    category=IntentCategory.GIFT_OFFER,
                    target_entity=target,
                    sub_target=gift_item,
                    raw_text=raw_text,
                    metadata={"item_name": gift_item}
                )

        # ----------------------------------------------------------------------
        # Priority 3.5: Media Capture (Photos, Selfies, Videos)
        # ----------------------------------------------------------------------
        if not MEDIA_NEGATION_GUARD_RE.search(act_lower):
            has_device_aim = bool(MEDIA_DEVICE_AIM_RE.search(act_lower))
            is_video = bool(MEDIA_VIDEO_RE.search(act_lower) or (has_device_aim and any(k in act_lower for k in ("record", "video", "film", "footage"))))
            is_photo = bool(MEDIA_PHOTO_RE.search(act_lower) or (has_device_aim and any(k in act_lower for k in ("photo", "picture", "pic", "snap", "shoot", "selfie", "capture", "scene", "stage", "performance"))))
            if is_video or is_photo:
                # Use regex with word boundaries to prevent Scunthorpe problems (e.g. "bra" in "library")
                is_nsfw = bool(_MEDIA_NSFW_RE.search(act_lower))

                target = _extract_target_npc(raw_text, ctx)
                if not target:
                    m = _MEDIA_TARGET_RE.search(raw_text)
                    if m:
                        target = m.group(1).strip()
                if not target and ctx.dialogue_partner:
                    target = ctx.dialogue_partner

                if is_video:
                    media_type = "nsfw_video" if is_nsfw else "video"
                    sub_target = "video"
                else:
                    is_selfie = "selfie" in act_lower
                    media_type = "nsfw_photo" if is_nsfw else "photo"
                    sub_target = "selfie" if is_selfie else "photo"

                return ActionIntent(
                    category=IntentCategory.MEDIA_CAPTURE,
                    target_entity=target or "Scene",
                    sub_target=sub_target,
                    raw_text=raw_text,
                    metadata={"media_type": media_type, "is_selfie": "selfie" in act_lower, "is_nsfw": is_nsfw}
                )

        # ----------------------------------------------------------------------
        # Priority 3.8: Contact Exchange (Phone, Correspondence, Spirit Relay)
        # ----------------------------------------------------------------------
        if _matches_localized_contact_exchange(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(
                category=IntentCategory.PHONE_CONTACT_EXCHANGE,
                target_entity=target,
                raw_text=raw_text,
                metadata={"is_contact_request": True}
            )

        # ----------------------------------------------------------------------
        # Priority 3.9: Smartphone & Cyberdeck Remote Communication
        # ----------------------------------------------------------------------
        if not PHONE_NEGATION_GUARD_RE.search(act_lower):
            if PHONE_COMM_RE.search(act_lower):
                phone_target, comm_type = _extract_phone_target(raw_text, ctx)
                return ActionIntent(
                    category=IntentCategory.PHONE_COMM,
                    target_entity=phone_target,
                    sub_target=comm_type,
                    raw_text=raw_text,
                    metadata={"comm_type": comm_type}
                )


        # ----------------------------------------------------------------------
        # Priority 4: Conversational Exits
        # ----------------------------------------------------------------------
        has_active_partner = bool(ctx and (ctx.dialogue_partner or ctx.dialogue_partners))
        is_direct_exit = any(p in act_lower for p in DIALOGUE_EXIT_PHRASES)
        is_parting_request = bool(
            PARTING_REQUEST_RE.search(act_lower)
            or (has_active_partner and TAKE_CARE_FAREWELL_RE.search(act_lower))
        )
        if is_direct_exit or (has_active_partner and is_parting_request):
            return ActionIntent(category=IntentCategory.DIALOGUE_EXIT, raw_text=raw_text)

        # ----------------------------------------------------------------------
        # Priority 4.5: In-Person Rendezvous Proposals & Social Hangouts
        # ----------------------------------------------------------------------
        if RENDEZVOUS_PROPOSAL_RE.search(act_lower):
            m_with = _WITH_TARGET_RE.search(raw_text)
            if m_with and m_with.group(1).lower() not in ("me", "us", "each other", "the", "a", "an", "all"):
                target = _extract_target_npc(raw_text, ctx) or m_with.group(1).strip()
                return ActionIntent(
                    category=IntentCategory.SOCIAL_INVITE,
                    target_entity=target,
                    sub_target="accompany",
                    raw_text=raw_text,
                    metadata={"invite_type": "accompany", "is_social": True, "is_accompany": True}
                )
            target = _extract_target_npc(raw_text, ctx)
            is_confidential = any(k in act_lower for k in ("secret", "private", "privately", "quieter spot", "quiet spot", "secluded spot", "confidentially", "budget leaks", "leak", "conspiracy", "whisper", "in private"))
            topic = ""
            m_top = _TOPIC_RE.search(raw_text)
            if m_top:
                topic = m_top.group(1).strip()
            dest = _extract_movement_target(raw_text) or ""
            return ActionIntent(
                category=IntentCategory.SOCIAL_INVITE,
                target_entity=target,
                sub_target="rendezvous_proposal",
                raw_text=raw_text,
                metadata={
                    "invite_type": "rendezvous",
                    "is_rendezvous": True,
                    "is_confidential": is_confidential,
                    "target_location": dest,
                    "topic": topic
                }
            )

        if PART_WAYS_RE.search(act_lower) and any(kw in act_lower for kw in ("part ways", "split up", "goodbye", "alone", "dismiss")):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(
                category=IntentCategory.SOCIAL_INVITE,
                target_entity=target,
                sub_target="part_ways",
                raw_text=raw_text,
                metadata={"invite_type": "part_ways"}
            )

        if SOCIAL_INVITE_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            dest = _extract_movement_target(raw_text) or ""
            is_immediate_walk = bool(
                any(act_lower.startswith(p) for p in ("walk with ", "stroll with ", "head with ", "go with ", "follow "))
                and any(prep in act_lower for prep in (" to ", " toward ", " towards ", " into "))
            )
            if is_immediate_walk:
                return ActionIntent(
                    category=IntentCategory.MOVEMENT,
                    target_entity=target,
                    sub_target="accompanied_travel",
                    raw_text=raw_text,
                    metadata={
                        "is_accompanied": True,
                        "accompanying_npc": target,
                        "target_location": dest,
                        "is_room_exit": True,
                    },
                )
            if "walk home" in act_lower:
                sub_t = "walk_home"
            elif "study" in act_lower:
                sub_t = "study"
            elif "date" in act_lower:
                sub_t = "date"
            elif any(k in act_lower for k in ("lunch", "eat", "coffee")):
                sub_t = "lunch"
            elif any(k in act_lower for k in ("walk with", "walk together", "come with", "stroll with")):
                sub_t = "accompany"
            else:
                sub_t = "hangout"
            return ActionIntent(
                category=IntentCategory.SOCIAL_INVITE,
                target_entity=target,
                sub_target=sub_t,
                raw_text=raw_text,
                metadata={"invite_type": sub_t, "is_social": True, "is_accompany": True, "target_location": dest}
            )

        # ----------------------------------------------------------------------
        # Priority 5: Companion Recruitment (Combat Scenarios)
        # ----------------------------------------------------------------------
        from game_engine.text.matching import matches_keyword_boundary
        is_org_recruit = matches_keyword_boundary(act_lower, RECRUIT_DISAMBIGUATION_GUARDS, allow_negated=False)
        if not is_org_recruit and matches_keyword_boundary(act_lower, RECRUIT_KEYWORDS, allow_negated=False):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(category=IntentCategory.PARTY_RECRUIT, target_entity=target, raw_text=raw_text)

        # ----------------------------------------------------------------------
        # Priority 5.5: Merchant & Commercial Trade
        # ----------------------------------------------------------------------
        if MERCHANT_TRADE_RE.search(act_lower) and not any(k in act_lower for k in ("steal", "rob", "loot the corpse", "kill the merchant")):
            if "buy" in act_lower:
                sub_t = "buy"
            elif "sell" in act_lower:
                sub_t = "sell"
            else:
                sub_t = "browse"
            target = _extract_target_npc(raw_text, ctx) or "Merchant"
            return ActionIntent(
                category=IntentCategory.MERCHANT_TRADE,
                target_entity=target,
                sub_target=sub_t,
                raw_text=raw_text,
                metadata={"trade_action": sub_t}
            )

        # ----------------------------------------------------------------------
        # Priority 6: Notice & Bounty Board Inspections
        # ----------------------------------------------------------------------
        is_diag_start = any(clean_lower.startswith(v) or act_lower.startswith(v) for v in DIALOGUE_INIT_PREFIXES)
        is_prep_phrase = bool(_BOARD_PREP_RE.search(act_lower))
        is_prep_only = is_prep_phrase and not BOARD_DIRECT_INSPECT_RE.search(act_lower)
        if BOARD_INSPECT_RE.search(act_lower) and not is_diag_start and not is_prep_only and not any(k in act_lower for k in ("steal", "vandalize", "destroy", "tear down")):
            return ActionIntent(category=IntentCategory.INSPECT_BOARD, raw_text=raw_text)

        # ----------------------------------------------------------------------
        # Priority 6.2: Environmental Area Scouting
        # ----------------------------------------------------------------------
        if AREA_SCOUT_RE.search(act_lower) and not AREA_SCOUT_NEGATION_RE.search(act_lower):
            return ActionIntent(
                category=IntentCategory.AREA_SCOUT,
                target_entity=ctx.current_zone or "Surroundings",
                sub_target="scout",
                raw_text=raw_text
            )

        # ----------------------------------------------------------------------
        # Priority 6.4: Clue & Evidence Investigation
        # ----------------------------------------------------------------------
        if INVESTIGATE_CLUE_RE.search(act_lower):
            examined_target = _extract_examined_target(raw_text)
            return ActionIntent(
                category=IntentCategory.INVESTIGATE_CLUE,
                target_entity=examined_target,
                sub_target="evidence",
                raw_text=raw_text,
                metadata={"examined_target": examined_target}
            )

        # ----------------------------------------------------------------------
        # Priority 7: Rest & Nighttime Sleep
        # ----------------------------------------------------------------------
        has_intimate_or_affection_cue = any(
            k in act_lower
            for k in (
                "aftercare", "undress", "kiss", "embrace", "cuddle", "caress",
                "make love", "intercourse", "rhythm", "pace", "climax", "hips",
                "thighs", "collarbone", "neck", "breathless", "tremor",
                "aftershock", "intimate", "pleasure", "arousal", "straddle",
                "kneel", "stroke", "thrust", "inside", "warmth",
            )
        )
        if SLEEP_ACTION_RE.search(act_lower) and not has_intimate_or_affection_cue:
            return ActionIntent(category=IntentCategory.REST_SLEEP, sub_target="sleep", raw_text=raw_text)

        if (
            REST_DOWNTIME_RE.search(act_lower)
            and not has_intimate_or_affection_cue
            and not any(k in act_lower for k in ("resist", "endure", "withstand", "wave", "greet", "say hello", "say hi", "talk", "speak"))
        ):
            return ActionIntent(category=IntentCategory.REST_SLEEP, sub_target="rest", raw_text=raw_text)

        # ----------------------------------------------------------------------
        # Priority 7.5: Stealth, Lockpicking & Covert Actions
        # ----------------------------------------------------------------------
        if STEALTH_COVERT_RE.search(act_lower):
            if "lock" in act_lower or any(k in act_lower for k in ("safe", "bypass", "tamper", "picklock")):
                sub_t = "lockpick"
            elif any(k in act_lower for k in ("pickpocket", "pick the pocket", "steal from", "lift")):
                sub_t = "pickpocket"
            elif any(k in act_lower for k in ("distract", "throw stone", "throw a stone", "stone", "pebble", "diversion")):
                sub_t = "distraction"
            else:
                sub_t = "sneak"
            target = _extract_target_npc(raw_text, ctx) or "Shadows"
            return ActionIntent(
                category=IntentCategory.STEALTH_COVERT,
                target_entity=target,
                sub_target=sub_t,
                raw_text=raw_text,
                metadata={"sub_type": sub_t, "is_stealth": True}
            )

        # ----------------------------------------------------------------------
        # Priority 8: Spatial Movement & Residence Navigation
        # ----------------------------------------------------------------------
        # Check accompanied movement (e.g. "Follow Rachel out of the office", "Go with Maya to the garden")
        acc_match = ACCOMPANIED_MOVEMENT_RE.search(act_lower)
        _NON_PERSON_FOLLOW_WORDS = {
            "instructions", "instruction", "orders", "order", "protocol", "protocols",
            "signal", "signals", "resonance", "pattern", "patterns", "rules", "rule",
            "advice", "clues", "clue", "data", "frequency", "instinct", "instincts",
            "gut", "plan", "procedure", "procedures", "steps", "directions", "map",
            "wire", "wires", "cable", "cables", "conversation", "topic", "thought",
            "thoughts", "gaze", "eyes", "sound", "noise", "voice", "scent", "smell",
        }
        if acc_match and not any(w in _NON_PERSON_FOLLOW_WORDS for w in _ALPHA_WORDS_RE.findall(acc_match.group(1).lower())):
            cand_npc = acc_match.group(1).strip()
            cand_clean = cand_npc.title() if len(cand_npc) <= 30 else cand_npc
            if cand_npc.lower() in ("her", "him", "them", "someone", "the npc"):
                target = _extract_target_npc(raw_text, ctx) or cand_clean
            else:
                target = cand_clean
            is_exit = bool(ROOM_EXIT_RE.search(act_lower) or any(k in act_lower for k in ("out", "outside", "away", "leave", "exit")))
            ext_match = EXTERIOR_DESTINATION_RE.search(act_lower)
            target_archetype = "exterior" if ext_match else ("corridor" if HALLWAY_CORRIDOR_RE.search(act_lower) else "")
            return ActionIntent(
                category=IntentCategory.MOVEMENT,
                target_entity=target,
                sub_target="accompanied_travel",
                raw_text=raw_text,
                metadata={
                    "is_accompanied": True,
                    "accompanying_npc": target,
                    "is_room_exit": is_exit,
                    "target_archetype": target_archetype
                }
            )

        # Check room / building exit intents (e.g. "Step out of the office", "Head outside")
        if ROOM_EXIT_RE.search(act_lower):
            ext_match = EXTERIOR_DESTINATION_RE.search(act_lower)
            dest = _extract_movement_target(raw_text) or ("Exterior" if ext_match else "Hallway")
            return ActionIntent(
                category=IntentCategory.MOVEMENT,
                target_entity=dest,
                sub_target="room_exit",
                raw_text=raw_text,
                metadata={
                    "is_room_exit": True,
                    "target_archetype": "exterior" if ext_match else "corridor"
                }
            )

        # Check direct exterior destination intents (e.g. "Step out onto the terrace", "Head to the botanical garden")
        if (
            (EXTERIOR_DESTINATION_RE.search(act_lower) and _EXTERIOR_MOVEMENT_VERB_RE.search(act_lower))
            or _DIRECT_EXTERIOR_PREP_RE.search(act_lower)
        ):
            dest = _extract_movement_target(raw_text) or "Exterior"
            return ActionIntent(
                category=IntentCategory.MOVEMENT,
                target_entity=dest,
                sub_target="exterior",
                raw_text=raw_text,
                metadata={
                    "is_room_exit": True,
                    "target_archetype": "exterior"
                }
            )

        # Check residence visit intents (e.g. "Maya's home", "her house")
        if RESIDENCE_VISIT_RE.search(act_lower):
            target = _extract_target_npc(raw_text, ctx)
            return ActionIntent(
                category=IntentCategory.MOVEMENT,
                target_entity=target,
                sub_target="residence",
                raw_text=raw_text,
                metadata={"is_residence": True}
            )

        # Check hallway/corridor transitions
        if HALLWAY_CORRIDOR_RE.search(act_lower) and _HALLWAY_ENTER_PREFIX_RE.search(act_lower):
            return ActionIntent(
                category=IntentCategory.MOVEMENT,
                target_entity="Hallway",
                sub_target="corridor",
                raw_text=raw_text,
                metadata={"is_hallway": True, "is_room_exit": True}
            )

        # Check general travel / movement prefixes (excluding in-scene intimate posture/rhythm transitions)
        is_mv = bool(_MOVEMENT_PREFIX_RE.search(act_lower) or _MOVEMENT_PREFIX_RE.match(clean_lower))
        if is_mv and _NOUN_VISIT_RE.search(act_lower):
            masked_act = _NOUN_VISIT_RE.sub(" ", act_lower)
            masked_clean = _NOUN_VISIT_RE.sub(" ", clean_lower).strip()
            is_mv = bool(_MOVEMENT_PREFIX_RE.search(masked_act) or _MOVEMENT_PREFIX_RE.match(masked_clean))
        has_dest_target = bool(_QUIETER_SPOT_RE.search(act_lower)) or bool(_extract_movement_target(raw_text))
        if (
            is_mv
            and not has_intimate_or_affection_cue
            and not any(k in act_lower for k in ("greet", "say hello", "say hi", "wave", "position", "angle", "slowly", "deeply"))
        ):
            # Extract destination string if present
            dest = _extract_movement_target(raw_text) or ("Secluded Spot" if "spot" in act_lower else None)
            return ActionIntent(
                category=IntentCategory.MOVEMENT,
                target_entity=dest,
                raw_text=raw_text,
                metadata={"is_room_exit": True}
            )

        # ----------------------------------------------------------------------
        # Priority 9: Dialogue Initiation
        # ----------------------------------------------------------------------
        is_diag_prefix = bool(_ADV_DIALOGUE_PREFIX_RE.match(act_lower)) or any(
            clean_lower.startswith(v)
            or act_lower.startswith(v)
            or f" and {v}" in act_lower
            for v in DIALOGUE_INIT_PREFIXES
        )
        is_diag_init = is_diag_prefix and not clean_lower.startswith("ask around")

        # Guard: In-dialogue interactions or sensitive/probing actions are never dialogue initiation
        disqualify_init = any(k in act_lower for k in (
            "intimidate", "threaten", "torture", "deceive", "bribe", "attack",
            "suggestive", "flirt", "seduce", "tease", "experienced", "single",
            "kiss", "touch", "caress", "persuade", "convince", "interrogate",
            "turn-on", "fetish", "virgin", "boyfriend", "girlfriend"
        ))
        if is_diag_init and not disqualify_init:
            target = _extract_target_npc(raw_text, ctx)
            curr_partners = set()
            if ctx:
                if ctx.dialogue_partner:
                    curr_partners.add(ctx.dialogue_partner.strip().lower())
                if ctx.dialogue_partners:
                    curr_partners.update(p.strip().lower() for p in ctx.dialogue_partners if p)
            # If already in dialogue and not switching to a different known NPC, this is an in-dialogue interaction
            if not curr_partners or (target and target.lower() not in curr_partners):
                return ActionIntent(category=IntentCategory.DIALOGUE_INIT, target_entity=target, raw_text=raw_text)

        # ----------------------------------------------------------------------
        # Default Fallback: General Action
        # ----------------------------------------------------------------------
        target = _extract_target_npc(raw_text, ctx)
        return ActionIntent(category=IntentCategory.GENERAL_ACTION, target_entity=target, raw_text=raw_text)


    except Exception as e:
        logger.warning(f"Error during intent classification on '{action_text}': {e}")
        return ActionIntent(category=IntentCategory.GENERAL_ACTION, raw_text=raw_text)


@functools.lru_cache(maxsize=4096)
def _classify_action_intent_nocontext_cached(raw_text: str) -> ActionIntent:
    """Cached context-free action intent classification."""
    return _classify_action_intent_impl(raw_text, IntentContext())


def classify_action_intent(action_text: str, context: Optional[IntentContext] = None) -> ActionIntent:
    """
    Parses any raw player action or choice label through the 3-layer intent pipeline:
    1. Tests structural regex frames across all 10 gameplay categories.
    2. Runs negative disambiguation guards (excludes non-romantic qualifiers, generic nouns, negations).
    3. Resolves specific target entities and sub-targets based on context.
    4. Enforces strict priority hierarchy (Romance/Intimacy > Exit > Movement > Dialogue > Rest > General).
    """
    if not action_text:
        return ActionIntent(category=IntentCategory.GENERAL_ACTION, raw_text="")
    if context is None:
        raw_text = str(action_text).strip()
        if not raw_text:
            return ActionIntent(category=IntentCategory.GENERAL_ACTION, raw_text="")
        cached = _classify_action_intent_nocontext_cached(raw_text)
        return ActionIntent(
            category=cached.category,
            target_entity=cached.target_entity,
            sub_target=cached.sub_target,
            raw_text=cached.raw_text,
            confidence=cached.confidence,
            metadata=dict(cached.metadata),
        )
    return _classify_action_intent_impl(action_text, context)


def resolve_action_intent(
    action_or_text: Dict[str, Any] | str,
    context: Optional[IntentContext] = None
) -> ActionIntent:
    """
    LLM-First, Fallback-Guarded intent resolver.
    1. If action_or_text is a dict with a specific LLM-emitted `intent` (!= 'general_action' and != ''),
       constructs ActionIntent directly from the structured tag and `target_npc`,
       using `classify_action_intent(label, context)` only to fill in any missing target_entity / sub_target.
    2. If `intent` is 'general_action' or empty (or input is a plain string), delegates to
       `classify_action_intent(label, context)` and preserves any explicit `sub_intent` or `target_npc`.
    """
    if isinstance(action_or_text, str):
        return classify_action_intent(action_or_text, context)

    if not isinstance(action_or_text, dict):
        return ActionIntent(category=IntentCategory.GENERAL_ACTION, raw_text=str(action_or_text))

    raw_label = str(action_or_text.get("label") or action_or_text.get("text") or "").strip()
    explicit_intent_str = str(action_or_text.get("intent") or action_or_text.get("action_category") or "").lower().strip()
    explicit_sub_intent = str(action_or_text.get("sub_intent") or "").lower().strip()
    explicit_target = str(action_or_text.get("target_npc") or action_or_text.get("target_entity") or "").strip()

    # 1. If a specific non-general intent is pre-tagged:
    if explicit_intent_str and explicit_intent_str != "general_action":
        try:
            cat_enum = IntentCategory(explicit_intent_str)
        except ValueError:
            cat_enum = IntentCategory.GENERAL_ACTION

        if cat_enum != IntentCategory.GENERAL_ACTION:
            parsed_fallback = classify_action_intent(raw_label, context) if raw_label else None
            resolved_target = explicit_target or (parsed_fallback.target_entity if parsed_fallback else "")
            resolved_sub = explicit_sub_intent or (parsed_fallback.sub_target if parsed_fallback and parsed_fallback.category == cat_enum else "")
            meta = dict(parsed_fallback.metadata) if parsed_fallback and parsed_fallback.category == cat_enum else {}
            if explicit_sub_intent:
                meta["sub_intent"] = explicit_sub_intent

            return ActionIntent(
                category=cat_enum,
                target_entity=resolved_target,
                sub_target=resolved_sub,
                raw_text=raw_label,
                metadata=meta,
                confidence=1.0
            )

    # 2. Otherwise, fall back to linguistic classifier
    parsed = classify_action_intent(raw_label, context)
    if explicit_target and not parsed.target_entity:
        parsed.target_entity = explicit_target
    if explicit_sub_intent and not parsed.sub_target:
        parsed.sub_target = explicit_sub_intent
    return parsed


def get_resolved_intent(action: Any) -> Dict[str, Any]:
    """Retrieve normalized {intent, sub_intent, target_npc, ends_dialogue, source} from an action.
    
    If the action already has 'resolved_intent', returns it directly.
    Otherwise extracts 'intent', 'sub_intent', 'target_npc', 'ends_dialogue' if present,
    or resolves via resolve_action_intent as a fallback.
    """
    if isinstance(action, dict):
        if "resolved_intent" in action and isinstance(action["resolved_intent"], dict):
            return dict(action["resolved_intent"])
        intent = action.get("intent") or action.get("action_category") or ""
        sub_intent = action.get("sub_intent") or ""
        target_npc = action.get("target_npc") or action.get("target_entity") or ""
        ends_dialogue = bool(action.get("ends_dialogue") or intent == "dialogue_exit")
        if intent and intent != "general_action":
            return {
                "intent": intent,
                "sub_intent": sub_intent,
                "target_npc": target_npc,
                "ends_dialogue": ends_dialogue,
                "source": "choice_tag",
            }
        res = resolve_action_intent(action)
        return {
            "intent": res.category.value,
            "sub_intent": sub_intent or res.sub_target or "",
            "target_npc": target_npc or res.target_entity or "",
            "ends_dialogue": ends_dialogue or res.category.value == "dialogue_exit",
            "source": "regex_fallback",
        }
    if isinstance(action, str):
        res = classify_action_intent(action)
        return {
            "intent": res.category.value,
            "sub_intent": res.sub_target or "",
            "target_npc": res.target_entity or "",
            "ends_dialogue": res.category.value == "dialogue_exit",
            "source": "regex_fallback",
        }
    return {
        "intent": "general_action",
        "sub_intent": "",
        "target_npc": "",
        "ends_dialogue": False,
        "source": "default",
    }


def is_dialogue_exit_action(action: Any) -> bool:
    """Return True if action explicitly ends dialogue via ends_dialogue, dialogue_exit intent, or exit phrasing."""
    if not action:
        return False
    if isinstance(action, dict):
        if action.get("ends_dialogue"):
            return True
        r_intent = action.get("resolved_intent")
        if isinstance(r_intent, dict) and (r_intent.get("ends_dialogue") or r_intent.get("intent") == "dialogue_exit"):
            return True
        if action.get("intent") == "dialogue_exit":
            return True
        label = str(action.get("label") or action.get("text") or "")
        return is_conversational_exit(label)
    if isinstance(action, str):
        return is_conversational_exit(action)
    return False


# ==============================================================================
# 4. ENTITY EXTRACTION HELPERS (PURE FUNCTIONAL)
# ==============================================================================

_NON_CHARACTER_NOUNS = {
    "it", "that", "this", "these", "those", "nearby", "those nearby", "them", "him", "her", "someone", "anyone", "everyone", "nobody", "one",
    "the", "a", "an", "around", "directions", "help", "permission", "advice", "information",
    "yesterday", "today", "tomorrow", "tonight", "morning", "afternoon", "evening", "night",
    "week", "month", "year", "school", "room", "town", "city", "building", "class", "door", "window",
    "table", "chair", "bed", "desk", "house", "home", "shop", "café", "cafe", "bar", "tavern", "world",
    "god", "heaven", "hell", "earth", "nature", "life", "death",
    "circle", "club", "council", "academy", "guild", "society", "order", "union", "faction", "party", "team", "alliance"
}

def _extract_target_npc(action_text: str, context: IntentContext) -> str:
    """Extracts target NPC name from text or resolves from context."""
    act_lower = action_text.lower()

    # 1. Match against known present NPCs or dialogue partners
    candidates = list(context.dialogue_partners)
    if context.dialogue_partner and context.dialogue_partner not in candidates:
        candidates.append(context.dialogue_partner)
    for np in context.present_npcs:
        if np and np not in candidates:
            candidates.append(np)

    from content.namegen import (
        is_collective_entity_name,
        is_generic_role_name,
        is_valid_entity_name,
        extract_first_and_last_name,
        NAME_PARTICLES_AND_HONORIFICS,
    )
    valid_candidates = [
        cand for cand in candidates
        if cand and not is_collective_entity_name(cand) and not is_generic_role_name(cand) and is_valid_entity_name(cand)
    ]

    # Pass 1: Exact full name match in action text
    for cand in valid_candidates:
        c_low = cand.lower().strip()
        if c_low and c_low in act_lower:
            return cand

    # Pass 2: Extracted given name match (handles Western first names, East Asian surname-first given names, and Malay patronymics)
    for cand in valid_candidates:
        first_tok, _ = extract_first_and_last_name(cand)
        f_low = first_tok.lower().strip(".,")
        if len(f_low) >= 3 and f_low not in _NON_CHARACTER_NOUNS and f_low not in NAME_PARTICLES_AND_HONORIFICS:
            if re.search(rf"\b{re.escape(f_low)}\b", act_lower):
                return cand

    # Pass 3: Surname match when addressed by last name or title+last name (e.g. "Talk to Zhang", "Consult with Kowalska", "Mr. Harrison")
    for cand in valid_candidates:
        first_tok, last_tok = extract_first_and_last_name(cand)
        for s_tok in last_tok.lower().split():
            s_clean = s_tok.strip(".,")
            if len(s_clean) >= 3 and s_clean not in _NON_CHARACTER_NOUNS and s_clean not in NAME_PARTICLES_AND_HONORIFICS:
                if re.search(rf"\b{re.escape(s_clean)}\b", act_lower):
                    # Guard: if preceded by another given name that differs from cand's first name (e.g. "Maya Vance" vs "Mila Vance"),
                    # it is addressing a different person by full name rather than cand by surname.
                    preceding_match = re.search(rf"\b([a-zA-Z0-9_\-]+)\s+{re.escape(s_clean)}\b", act_lower)
                    if preceding_match:
                        preceding_word = preceding_match.group(1).lower()
                        if (
                            preceding_word not in NAME_PARTICLES_AND_HONORIFICS
                            and preceding_word not in ("to", "with", "at", "towards", "toward", "and", "the", "ask", "greet", "approach", "see", "meet", "find", "for")
                            and preceding_word != first_tok.lower()
                        ):
                            continue
                    return cand

    # 2. Extract from possessive residence patterns (e.g. "enter Maya's home" -> "Maya")
    poss_match = re.search(r"\b([A-Z][a-zA-Z0-9_\-]+)'s\s+(?:home|house|place|room|dorm|apartment|residence|bedroom|office)\b", action_text, re.I)
    if poss_match:
        cand = poss_match.group(1).strip()
        for pfx in ("enter ", "visit ", "walk to ", "head to ", "go to "):
            if cand.lower().startswith(pfx):
                cand = cand[len(pfx):].strip()
        from content.namegen import is_collective_entity_name, is_generic_role_name, is_valid_entity_name
        if cand and cand.lower() not in _NON_CHARACTER_NOUNS and not is_collective_entity_name(cand) and not is_generic_role_name(cand) and is_valid_entity_name(cand):
            return cand

    # 3. Extract named entities following dialogue verbs (e.g. "Ask Arthur for a quick briefing" -> "Arthur", "Ask Eldrin the Wise" -> "Eldrin the Wise")
    diag_match = re.search(
        r"(?i:\b(?:ask|speak with|speak to|talk with|talk to|consult with|consult|address|converse with|greet|question|chat with|inquire with|inquire of|say hello to|say hi to|wave to|wave at|wave towards|wave toward)\s+(?:the\s+)?)(?!(?:if|about|for|to|whether|how|why|what|where|when|her|him|them|someone|anyone|everyone|we|i|you|he|she|they|it)\b)([A-Z][a-zA-Z0-9_\-]+(?:\s+(?:the\s+)?(?!(?:We|I|You|He|She|They|It)\b)[A-Z][a-zA-Z0-9_\-]+)*)",
        action_text
    )
    if diag_match:
        cand = diag_match.group(1).strip()
        from content.namegen import is_collective_entity_name, is_generic_role_name, is_valid_entity_name
        first_tok = cand.split()[0] if cand else ""
        if (
            cand
            and cand.lower() not in _NON_CHARACTER_NOUNS
            and first_tok.lower() not in _NON_CHARACTER_NOUNS
            and not is_collective_entity_name(cand)
            and not is_collective_entity_name(first_tok)
            and not is_generic_role_name(cand)
            and is_valid_entity_name(cand)
        ):
            return cand

    # Extract target from approach + greeting pattern (e.g. "Approach Maya Vance and say hello")
    approach_match = re.search(
        r"(?i:\bapproach\s+)([A-Z][a-zA-Z0-9_\-]+(?:\s+(?:the\s+)?[A-Z][a-zA-Z0-9_\-]+)*)(?=\s+and\s+(?:say|greet|speak|talk|wave))",
        action_text
    )
    if approach_match:
        cand = approach_match.group(1).strip()
        from content.namegen import is_collective_entity_name, is_generic_role_name, is_valid_entity_name
        if cand and cand.lower() not in _NON_CHARACTER_NOUNS and not is_collective_entity_name(cand) and not is_generic_role_name(cand) and is_valid_entity_name(cand):
            return cand

    # Lowercase regex fallback for user custom actions: "ask arthur for a quick briefing"
    diag_match_lower = re.search(
        r"(?i:\b(?:ask|speak with|speak to|talk with|talk to|consult with|consult|address|converse with|greet|question|chat with|inquire with|inquire of|say hello to|say hi to|wave to|wave at|wave towards|wave toward)\s+(?:the\s+)?)(?!(?:if|about|for|to|whether|how|why|what|where|when|her|him|them|someone|anyone|everyone|we|i|you|he|she|they|it)\b)([a-z0-9_\-]+(?:\s+(?:the\s+)?(?!(?:we|i|you|he|she|they|it)\b)[a-z0-9_\-]+){0,2}?)(?=\s+(?:about|for|regarding|to|if|how|why|what|where|when|whether|on|concerning|with|and|near|while|by|in|at|from|as|before|after|beside|behind|we|i|you|he|she|they|it|there|here|then|now|who|which|that)\b|[,\.\?!]|$)",
        action_text,
        re.I
    )
    if diag_match_lower:
        cand = diag_match_lower.group(1).strip()
        from content.namegen import is_collective_entity_name, is_generic_role_name, is_valid_entity_name
        first_tok = cand.split()[0] if cand else ""
        if (
            cand
            and cand.lower() not in _NON_CHARACTER_NOUNS
            and first_tok.lower() not in _NON_CHARACTER_NOUNS
            and not is_collective_entity_name(cand)
            and not is_collective_entity_name(first_tok)
            and not is_generic_role_name(cand)
            and is_valid_entity_name(cand)
        ):
            return cand

    # 4. Default to active dialogue partner if set
    if context.dialogue_partner:
        return context.dialogue_partner

    return ""


def _extract_movement_target(action_text: str) -> str:
    """Extracts raw destination string following movement verbs or proposal phrases."""
    act_lower = action_text.lower()
    candidate_prefixes = (
        "propose moving to ", "suggest moving to ", "propose heading to ", "suggest heading to ",
        "meet at ", "meet up at ", "meet me at ", "rendezvous at ", "moving to a quieter spot near ",
        "move to a quieter spot near ", "quieter spot near "
    ) + MOVEMENT_PREFIXES
    for pfx in candidate_prefixes:
        if pfx in act_lower:
            idx = act_lower.find(pfx) + len(pfx)
            target = action_text[idx:].strip().rstrip(".")
            # Clean up trailing conjunctions or subordinate clauses
            for sep in (" and ", " to ", " with ", " while ", " before ", ","):
                if sep in target.lower():
                    sep_idx = target.lower().find(sep)
                    target = target[:sep_idx].strip()
            return target
    return ""


def _extract_gift_item(action_text: str) -> str:
    """Extracts candidate item or gift name from action text."""
    act_lower = action_text.lower()
    m1 = re.search(r'\b(?:give|gift|offer|present|hand\s+over)\s+(?:a\s+|the\s+|some\s+)?([A-Za-z0-9_\-\s\']+?)\s+(?:to|as\s+a\s+gift\s+to|as\s+a\s+present\s+to)\b', action_text, re.I)
    if m1:
        cand = m1.group(1).strip()
        if cand.lower() not in ("it", "this", "that", "her", "him", "them"):
            return cand
    m2 = re.search(r'\b(?:give|gift|offer|present)\s+[A-Za-z0-9_\-\s\']+?\s+(?:a\s+|the\s+|some\s+)?([A-Za-z0-9_\-\s\']+)$', action_text, re.I)
    if m2:
        cand = m2.group(1).strip()
        if cand.lower() not in ("gift", "present", "it", "this", "that"):
            return cand
    for kw in ("bouquet", "flowers", "chocolates", "pendant", "tea", "coffee", "gift", "present", "drink"):
        if kw in act_lower:
            return kw.title()
    return "Gift"


def _extract_phone_target(action_text: str, context: IntentContext) -> tuple[str, str]:
    """Returns (target_entity, sub_target) for smartphone/cyberdeck communication."""
    act_lower = action_text.lower()
    for app in ("peerpulse", "netwire", "gossip feed", "social feed", "feed app", "student directory", "net directory", "gallery", "photo vault"):
        if app in act_lower:
            return app.title(), "feed_browse"

    for kw in ("send a message to ", "send a text to ", "send a dm to ", "text ", "message ", "dm "):
        if kw in act_lower:
            idx = act_lower.find(kw) + len(kw)
            cand = action_text[idx:].strip().rstrip(".")
            for sep in (" about ", " saying ", " to ", " and ", " regarding ", ","):
                if sep in cand.lower():
                    cand = cand[:cand.lower().find(sep)].strip()
            if cand.lower() in ("her", "him", "them", "someone"):
                cand = context.dialogue_partner or cand.title()
            return cand or context.dialogue_partner or "Contact", "sms_text"

    for kw in ("voice call ", "call ", "phone ", "ring ", "dial "):
        if kw in act_lower:
            idx = act_lower.find(kw) + len(kw)
            cand = action_text[idx:].strip().rstrip(".")
            for sep in (" about ", " to ", " and ", " regarding ", ","):
                if sep in cand.lower():
                    cand = cand[:cand.lower().find(sep)].strip()
            if cand.lower() in ("her", "him", "them", "someone"):
                cand = context.dialogue_partner or cand.title()
            return cand or context.dialogue_partner or "Contact", "voice_call"

    return context.dialogue_partner or "Phone", "sms_text"


def _extract_examined_target(action_text: str) -> str:
    """Extracts clue or object examined from text."""
    act_lower = action_text.lower()
    for obj in (
        "desk", "drawer", "drawers", "documents", "document", "chalk marks", "chalk mark",
        "footprints", "footprint", "terminal", "computer", "records", "safe", "ledger",
        "crime scene", "bloodstain", "bloodstains", "markings", "marking", "notes", "note",
        "files", "file", "archives", "caseboard", "hidden compartment", "clues", "clue", "evidence"
    ):
        if obj in act_lower:
            return obj.title()
    m = re.search(r'\b(?:examine|inspect|search|investigate)\s+(?:the\s+)?([A-Za-z0-9_\-\s]+?)(?:$|\s*[,.\-(])', action_text, re.I)
    if m:
        cand = m.group(1).strip()
        if len(cand) <= 40:
            return cand.title()
    return "Clue"


# ==============================================================================
# 5. CONVENIENCE WRAPPERS & AMBIENT NORMALIZATION
# ==============================================================================

def is_free_ambient_action(intent: ActionIntent) -> bool:
    """
    Returns True if the intent represents a routine ambient exploration interaction
    that requires no skill check (stat="NONE", requirement=0, mp_cost=0).
    """
    if not intent:
        return False
    cat = intent.category
    if cat in (
        IntentCategory.DIALOGUE_INIT,
        IntentCategory.DIALOGUE_EXIT,
        IntentCategory.INSPECT_BOARD,
        IntentCategory.AREA_SCOUT,
        IntentCategory.REST_SLEEP,
        IntentCategory.PHONE_COMM,
    ):
        return True
    if cat == IntentCategory.MOVEMENT:
        return not intent.metadata.get("is_stealth", False)
    return False


def is_romantic_confession_intent(text: str) -> bool:
    """Facade for checking romantic confession intent."""
    return classify_action_intent(text).category == IntentCategory.ROMANTIC_CONFESSION


def is_dialogue_initiation(text: str) -> bool:
    """Facade for checking dialogue initiation intent."""
    return classify_action_intent(text).category == IntentCategory.DIALOGUE_INIT


def is_conversational_exit(text: str) -> bool:
    """Facade for checking conversational exit intent."""
    if not text:
        return False
    raw = str(text).strip()
    if not raw:
        return False
    return _classify_action_intent_nocontext_cached(raw).category == IntentCategory.DIALOGUE_EXIT


def is_sleep_action(text: str) -> bool:
    """Facade for checking nighttime sleep action."""
    intent = classify_action_intent(text)
    return intent.category == IntentCategory.REST_SLEEP and intent.sub_target == "sleep"


def is_board_inspection_action(text: str) -> bool:
    """Facade for checking notice/bounty board inspection."""
    return classify_action_intent(text).category == IntentCategory.INSPECT_BOARD


def is_companion_recruitment_action(text: str) -> bool:
    """Facade for checking party companion recruitment."""
    return classify_action_intent(text).category == IntentCategory.PARTY_RECRUIT


def is_affection_action(text: str) -> bool:
    """Facade for checking non-explicit physical affection intent."""
    return classify_action_intent(text).category == IntentCategory.AFFECTION_TOUCH


def is_gift_offer_action(text: str) -> bool:
    """Facade for checking item or gift offering intent."""
    return classify_action_intent(text).category == IntentCategory.GIFT_OFFER


def is_share_consumable_action(text: str) -> bool:
    """Facade for checking 1-turn Share a Meal / Drink intent."""
    return classify_action_intent(text).category == IntentCategory.SHARE_CONSUMABLE


def is_social_invite_action(text: str) -> bool:
    """Facade for checking social hangout or casual date invitation."""
    return classify_action_intent(text).category == IntentCategory.SOCIAL_INVITE


def is_contact_exchange_action(text: str) -> bool:
    """Facade for checking smartphone contact addition / phone number exchange."""
    return classify_action_intent(text).category == IntentCategory.PHONE_CONTACT_EXCHANGE


def is_scout_action(text: str) -> bool:
    """Facade for checking environmental scouting or area survey."""
    return classify_action_intent(text).category == IntentCategory.AREA_SCOUT


def is_investigate_action(text: str) -> bool:
    """Facade for checking clue or crime scene investigation."""
    return classify_action_intent(text).category == IntentCategory.INVESTIGATE_CLUE


def is_stealth_action(text: str) -> bool:
    """Facade for checking stealth, lockpicking, or pickpocketing."""
    return classify_action_intent(text).category == IntentCategory.STEALTH_COVERT


def is_escort_dismissal_action(text: str) -> bool:
    """Facade for checking party/social escort dismissal."""
    t = text.lower()
    return bool(
        is_conversational_exit(text) 
        or any(k in t for k in ("head home alone", "go home alone", "head out alone", "leave alone", "split up", "see you tomorrow", "goodnight", "part ways", "say goodbye"))
    )


def is_phone_comm_action(text: str) -> bool:
    """Facade for checking remote smartphone or cyberdeck communication."""
    return classify_action_intent(text).category == IntentCategory.PHONE_COMM


def is_merchant_action(text: str) -> bool:
    """Facade for checking merchant trade or shop browsing."""
    return classify_action_intent(text).category == IntentCategory.MERCHANT_TRADE


def is_travel_action(text: str) -> bool:
    """Facade for checking movement or travel action."""
    return classify_action_intent(text).category == IntentCategory.MOVEMENT


CONVERSATIONAL_ACTION_PREFIXES = (
    "ask ", "inquire ", "chat ", "talk ", "speak ", "greet ", "compliment ", "flirt ",
    "confess ", "whisper ", "joke ", "reassure ", "tell ", "say ", "thank ", "converse ",
    "question ", "bicker ", "taunt ", "tease ", "banter ", "discuss "
)


def is_conversational_action(text: str) -> bool:
    """Facade for checking conversational or social dialogue action."""
    intent = classify_action_intent(text)
    if intent.category in (
        IntentCategory.DIALOGUE_INIT,
        IntentCategory.DIALOGUE_EXIT,
        IntentCategory.ROMANTIC_CONFESSION,
        IntentCategory.SOCIAL_INVITE
    ):
        return True
    act_lower = str(text or "").lower().strip()
    return any(act_lower.startswith(pfx) or f" {pfx}" in act_lower for pfx in CONVERSATIONAL_ACTION_PREFIXES)


def classify_message_intent(user_message: str) -> str:
    """Classifies user's freeform text message / phone DM into mechanical intents with false-positive guarding."""
    msg = (user_message or "").lower().strip()
    if not msg:
        return "custom"

    # 1. Negative Disambiguation Guards for Casual Conversation
    is_guarded_photo = any(p.search(msg) for p in PHONE_MEDIA_GUARD_PATTERNS)
    is_guarded_meetup = any(p.search(msg) for p in PHONE_MEETUP_GUARD_PATTERNS)
    is_guarded_rumor = any(p.search(msg) for p in PHONE_RUMOR_GUARD_PATTERNS)
    is_guarded_flirt = any(p.search(msg) for p in PHONE_FLIRT_GUARD_PATTERNS)

    # 2. Check for player sending photo / video vs asking
    is_sending_media = any(p.search(msg) for p in PHONE_MEDIA_SEND_PATTERNS)

    # Check intimate / NSFW keywords (regex word boundary to prevent false positives like 'bra' in 'library')
    nsfw_pattern = r'\b(?:' + '|'.join(map(re.escape, ["nude", "nudes", "naked"] + list(MEDIA_NSFW_KEYWORDS))) + r')\b'
    is_intimate = bool(re.search(nsfw_pattern, msg, re.IGNORECASE))
    
    is_video = any(w in msg for w in MEDIA_VIDEO_KEYWORDS)
    is_photo = (is_intimate or any(w in msg for w in MEDIA_PHOTO_KEYWORDS)) and not is_guarded_photo

    if is_photo or is_video:
        if is_sending_media:
            if is_intimate:
                return "spicy_send"
            return "photo_send"
        if is_video and is_intimate:
            return "nsfw_video"
        if is_video:
            return "video"
        if is_photo and is_intimate:
            return "nsfw_photo"
        if is_photo:
            return "photo"

    # 3. Meetup invitation check (with negative guards)
    if not is_guarded_meetup and any(pat.search(msg) for pat in PHONE_MEETUP_PATTERNS):
        return "meetup"

    # 4. Intel / Rumor check (with negative guards)
    if not is_guarded_rumor and any(w in msg for w in INTEL_RUMOR_KEYWORDS):
        return "intel_rumor"

    # 5. Flirt check (with negative guards)
    if not is_guarded_flirt and any(p.search(msg) for p in PHONE_FLIRT_PATTERNS):
        return "flirt"

    return "custom"

