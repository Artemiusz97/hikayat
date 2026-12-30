from __future__ import annotations
"""
Romance, intimacy, and oral/intercourse action keyword registries and
deterministic comparative cliché sanitization filter for Hikayat.
"""
import functools
import re
from typing import Any

from game_engine.text.matching import (
    matches_keyword_boundary,  # static-check: ignore[unused-import]
)

NPC_ORAL_RECEIVE_KEYWORDS = (
    "received oral sex", "received oral", "got head", "receiving head", "oral received",
    "went down on her", "going down on her", "went down on him", "going down on him",
    "eating her out", "ate her out", "eating him out", "ate him out",
    "eat her out", "eat him out", "kiss her pussy", "kissed her pussy",
    "lips against her pussy", "mouth against her pussy", "tongue on her clit",
    "tongue against her clitoris", "focusing on her clitoris", "focused on her clitoris",
    "lapping at her clit", "lapped at her clit", "licking her clit", "licked her clit",
    "between her thighs with his tongue", "between her thighs with her tongue",
    "between his thighs with her tongue", "between his thighs with his tongue",
    "pleasured her with his tongue", "orally pleasured her", "orally pleasured him",
    "tasted her center", "parted her folds with his tongue", "lips around her clit",
    "cunnilingus on her", "cunnilingus", "kissing her center",
    # Euphemisms & literary / hybrid blueprint descriptions
    "tongue against her center", "mouth against her center", "licked her center", "licking her center",
    "lapped at her center", "lips against her center", "first taste of his skill", "first taste of her skill",
    "use your tongue passionately", "rhythm of your tongue", "steady oral stimulation"
)

NPC_ORAL_GIVE_KEYWORDS = (
    "performed oral sex", "gave head", "giving head", "performed oral", "performing oral",
    "took him into her mouth", "took her into his mouth", "took his cock into her mouth",
    "took his shaft into her mouth", "wrapped her lips around his shaft", "wrapped her lips around his cock",
    "wrapped his lips around her shaft", "warmth of her mouth around his", "warmth of his mouth around",
    "into the warmth of her mouth", "into the warmth of his mouth",
    "she bobbed her head", "he bobbed his head", "swallowed his length", "swallowed her length",
    "sucking his cock", "sucked him off", "sucked her off", "fellatio on him", "fellatio",
    "gave him head", "giving him head", "gave her head", "giving her head",
    "she went down on him", "her tongue along his shaft", "his tongue along her shaft",
    "wrapped her lips around him", "deepthroat",
    # Euphemistic & literary / hybrid blueprint descriptions
    "inside her mouth", "inside his mouth", "in her mouth", "in his mouth",
    "rhythmic suction", "tight suction", "firm suction", "warm suction", "gentle suction", "suction that pulls",
    "suction against", "suction pulls", "tight, rhythmic suction",
    "pulled the heat from", "pulls the heat from", "pulled the warmth from", "pulls the warmth from",
    "every drop is accounted for", "every drop was accounted for", "swallowed every drop", "swallow every drop",
    "swallowed his release", "swallowed her release", "accepted his release", "accepted her release",
    "took his release", "took her release", "lips parted over his", "lips parted over her",
    "mouth worked rhythmically", "mouth worked along", "mouth slid down", "mouth slid over",
    "on her face or inside her mouth", "in her mouth or on her face", "blowjob", "blow job",
    "went down on his shaft", "went down on his length",
    "deepens her oral pace", "pleasures you with her mouth", "as her mouth works"
)

PLAYER_ROMANTIC_ACTION_KEYWORDS = (
    "kiss", "kissing", "kissed", "kisses", "embrace", "embracing",
    "confess", "date", "flirt", "flirting", "hug", "hugging", "cuddle", "cuddling", "hold hand", "romantic",
    "stargazing", "affection", "lean in", "tenderly", "blush", "whisper softly"
)

PLAYER_INTIMATE_ACTION_KEYWORDS = (
    "make love", "have sex", "sleep together", "undress", "intimate", "oral", "bedroom",
    "blowjob", "blow job", "bj", "head", "suck", "sucking", "inside her mouth", "inside his mouth",
    "in her mouth", "in his mouth", "on her face", "on his face", "lick", "licking", "eat out", "eating out",
    "cum", "climax", "ejaculate", "orgasm", "take over", "taste", "strip", "naked", "ride", "riding",
    "penetrate", "thrust", "stroke", "stroking", "condom", "dick", "cock", "pussy", "shaft", "clit",
    "swallow", "swallowing", "throat", "between her thighs", "between his thighs", "suction",
    "handjob", "fingering", "finger her", "finger him", "manual stimulation", "fondle", "fondling",
    "anal", "anal sex", "ass fuck", "pegging", "butt plug", "rimming", "backdoor"
)

PLAYER_INTERCOURSE_ACTION_KEYWORDS = (
    "make love", "have sex", "sleep together", "sleep with",
    "penetrate her", "penetrate him", "penetrating her", "penetrating him",
    "slide your dick", "slide his dick", "slide your cock", "slide his cock", "slide your shaft", "slide his shaft",
    "slide inside her", "slide inside him", "slide it inside her", "slide it inside him",
    "slide into her", "slide into him", "slide slowly inside her", "slide firmly inside her",
    "thrust inside her", "thrust inside him", "thrust into her", "thrust into him",
    "thrusting inside her", "thrusting inside him", "thrusting into her", "thrusting into him",
    "thrust deeply into her", "thrust deeply into him", "thrust deeply inside her", "thrust deeply inside him",
    "thrusting deeply into her", "thrusting deeply into him", "thrusting deeply inside her", "thrusting deeply inside him",
    "drive deep into her", "drive deep inside her", "drive deep into him", "drive deep inside him",
    "ride him", "riding him", "ride his cock", "riding his cock", "ride his dick", "riding his dick", "ride his shaft", "riding his shaft",
    "straddle and ride", "straddle his", "straddle her",
    "take her virginity", "take his virginity", "lose her virginity", "lose his virginity",
    "fuck her", "fuck him", "breed her", "creampie",
    "put your dick in", "put your cock in", "put your shaft in",
    "enter her pussy", "enter her warmth", "enter her body"
)

PLAYER_ORAL_ACTION_KEYWORDS = NPC_ORAL_RECEIVE_KEYWORDS + NPC_ORAL_GIVE_KEYWORDS + (
    "eat her out", "eat him out", "eat them out", "eat out", "eating out",
    "go down on", "went down on", "going down on",
    "blowjob", "blow job", "bj", "head", "fellatio", "cunnilingus",
    "suck her", "suck his", "sucking", "suck",
    "taste her", "taste his", "tasting",
    "tongue on", "tongue against", "tongue along", "with your tongue", "with his tongue", "with her tongue",
    "trace the edges of her clitoris", "focus on her clitoris", "focusing on her clitoris", "licking",
    "inside her mouth", "inside his mouth", "in her mouth", "in his mouth", "on her face", "on his face",
    "swallow", "swallowing", "deepthroat", "take her release", "take his release"
)

ORAL_GIVE_KEYWORDS = NPC_ORAL_GIVE_KEYWORDS

ORAL_RECEIVE_KEYWORDS = NPC_ORAL_RECEIVE_KEYWORDS

NPC_MANUAL_GIVE_KEYWORDS = (
    "stroked his shaft", "stroked your shaft", "handjob on him", "gave him a handjob",
    "gave you a handjob", "massaged his length", "massaged your length", "stroking his cock",
    "stroking your shaft", "hand wrapped around his shaft", "hand wrapped around your shaft",
    "rubbed his length with her hand", "hand worked along his shaft", "manual stimulation",
    "steady rhythm of her hand", "as she strokes you", "her hand strokes your", "strokes your shaft"
)

NPC_MANUAL_RECEIVE_KEYWORDS = (
    "fingered by", "fingered her", "stroked her folds", "rubbed her clit",
    "fingers slipped inside her", "stroking her center", "fondled her center",
    "received a handjob", "stroked by his hands", "stroked by her hands",
    "fingers worked inside her", "guided his fingers between her thighs",
    "received manual stimulation", "use your fingers to stroke", "curl your fingers",
    "quicken your fingers' rhythm", "quicken your fingers rhythm"
)

MANUAL_KEYWORDS = NPC_MANUAL_GIVE_KEYWORDS + NPC_MANUAL_RECEIVE_KEYWORDS

NPC_ANAL_RECEIVE_KEYWORDS = (
    "anal sex", "took him anal", "took her anal", "fucked in the ass", "fucked her ass", "fucked his ass",
    "fucked her in the ass", "penetrated her anally", "fucking her ass", "gave her anal",
    "slid his cock into her ass", "slid into her backside", "thrust into her backside",
    "penetrated her ass", "penetrated his ass", "entered her ass", "entered his ass",
    "slid into her ass", "slid into his ass", "slide into her ass", "slide into his ass",
    "thrust into her ass", "thrust into his ass", "deep in her ass", "deep in his ass",
    "anal penetration", "taking him in her ass", "taking him in his ass", "pegged",
    "rode his cock anally", "pegging", "anal creampie"
)

NPC_ANAL_GIVE_KEYWORDS = (
    "pegged him", "pegged you", "pegged her", "she pegs him", "she pegs you",
    "took him anally", "takes you anally", "fucked him in the ass", "penetrated him anally",
    "fucking his ass", "gave him anal", "penetrated your rear", "thrust into your rear"
)

ANAL_KEYWORDS = NPC_ANAL_RECEIVE_KEYWORDS + NPC_ANAL_GIVE_KEYWORDS + (
    "anal play", "butt plug", "rimming", "anal stimulation", "backdoor play"
)

PLAYER_ANAL_ACTION_KEYWORDS = ANAL_KEYWORDS + (
    "anal", "ass fuck", "peg", "pegging", "backdoor", "rimming"
)

INTERCOURSE_KEYWORDS = (
    "made love to each other", "make love to each other", "making love together",
    "made love", "make love", "making love", "had sex with each other", "having sex together",
    "had sex", "have sex", "having sex", "slept together in bed", "slept together",
    "sexual intercourse", "full intercourse", "intercourse",
    "took her virginity", "took his virginity", "lost her virginity to", "lost his virginity to",
    "lost her virginity", "lost his virginity",
    "creampie", "thrusting intimately inside", "straddling him intimately", "straddling her intimately",
    "came inside her", "came inside him", "came inside", "ejaculated inside her", "ejaculated inside him", "ejaculated inside",
    # Unambiguous literary & sensual penetration / intercourse descriptions
    "slide inside her", "slides inside her", "slid inside her", "sliding inside her",
    "slide inside him", "slides inside him", "slid inside him", "sliding inside him",
    "slide it inside her", "slides it inside her", "slid it inside her",
    "slid slowly inside her", "slides slowly inside her", "slid firmly inside her", "slides firmly inside her",
    "slid slowly and firmly inside her", "slides slowly and firmly inside her",
    "slid slowly and firmly inside", "slides slowly and firmly inside", "slid slowly inside", "slides slowly inside",
    "slid into her", "slides into her", "slid into him", "slides into him", "slide into her", "slide into him",
    "pushed inside her", "pushes inside her", "push inside her", "pushing inside her",
    "pushed deeper into her", "pushes deeper into her", "push deeper into her", "pushing deeper into her",
    "pushed deep into her", "pushes deep into her", "pushed deeper inside her", "pushes deeper inside her",
    "penetrate her body", "penetrated her body", "penetrating her body",
    "penetrated her deeply", "penetrate her deeply", "penetrating her deeply",
    "penetrated him deeply", "penetrate him deeply", "penetrating him deeply",
    "penetrated deep into her", "penetrate deep into her", "penetrating deep into her",
    "penetrated deep into him", "penetrate deep into him", "penetrating deep into him",
    "deep intimate penetration", "intimate penetration",
    "entered her body", "entered her completely", "entered her wetness", "entered her warmth", "entered her pussy",
    "enter her body", "enter her warmth", "enter her pussy",
    "entered him completely", "entered his warmth", "enter his warmth",
    "thrust inside her", "thrusts inside her", "thrusting inside her", "thrusted inside her",
    "thrust inside him", "thrusts inside him", "thrusting inside him", "thrusted inside him",
    "thrust into her", "thrusts into her", "thrusting into her", "thrusted into her",
    "thrust into him", "thrusts into him", "thrusting into him", "thrusted into him",
    "thrust deeply into her", "thrusts deeply into her", "thrusting deeply into her", "thrusted deeply into her",
    "thrust deeply into him", "thrusts deeply into him", "thrusting deeply into him", "thrusted deeply into him",
    "thrust deeply inside her", "thrusts deeply inside her", "thrusting deeply inside her", "thrusted deeply inside her",
    "thrust deeply inside him", "thrusts deeply inside him", "thrusting deeply inside him", "thrusted deeply inside him",
    "drives forward with a steady, rhythmic intensity", "drove forward with a steady, rhythmic intensity",
    "drive deep into her", "drives deep into her", "drove deep into her", "driving deep into her",
    "drive deep inside her", "drives deep inside her", "drove deep inside her", "driving deep inside her",
    "inside her pussy", "inside his pussy", "into her pussy", "into his pussy",
    "tight grip of her pussy", "tight heat of her pussy", "tight, welcoming heat of",
    "welcoming heat of her body", "welcoming heat of her pussy", "welcoming heat of his",
    "every millimeter of depth", "every single millimeter of depth", "seeking every single millimeter of depth",
    "legs wrapping tightly around his waist", "legs wrapped around his waist", "legs around his waist to lock him in",
    "legs wrapping tightly around", "legs wrapped tightly around",
    "straddling him intimately", "straddling her intimately",
    "rode his cock", "riding his cock", "rode his shaft", "riding his shaft", "rode his dick", "riding his dick",
    "filled her with his length", "fills her with his length", "filled him with her length",
    "claimed her body in bed", "claimed his body in bed",
    "maintain a steady, deep rhythm", "shift position to drive deeper"
)

INTIMACY_KEYWORDS = ORAL_GIVE_KEYWORDS + ORAL_RECEIVE_KEYWORDS + MANUAL_KEYWORDS + ANAL_KEYWORDS + INTERCOURSE_KEYWORDS + (
    "undressed each other in bed", "naked in bed together", "shared an intimate night in bed",
    "lay together naked", "lying together naked", "touching intimately in bed",
    "caressed her naked body", "caressed his naked body"
)

KISS_KEYWORDS = (
    "kissed passionately", "kissing passionately", "passionate kiss",
    "kiss her passionately", "kiss him passionately", "kissed her passionately", "kissed him passionately",
    "kissing her passionately", "kissing him passionately",
    "kissed her lips", "kissed his lips", "kiss her lips", "kiss his lips", "kissing her lips", "kissing his lips",
    "deep kiss", "french kiss", "pressed her lips to his", "pressed his lips to hers",
    "first kiss", "stole a kiss", "soft kiss on the lips", "kiss on the lips",
    "shared a tender kiss", "shared a passionate kiss", "pulled him into a kiss",
    "pulled her into a kiss", "kissed deeply", "kissing deeply",
    "kiss her deeply", "kiss him deeply", "kissed her deeply", "kissed him deeply", "kissing her deeply", "kissing him deeply",
    "shared a kiss"
)

DATE_KEYWORDS = (
    "went on a romantic date", "on a romantic date", "romantic date together",
    "romantic evening together", "stargazing together romantically", "cuddling in bed together"
)

CONFESSION_KEYWORDS = (
    "be his girlfriend", "be her girlfriend", "be my girlfriend", "became his girlfriend",
    "became her girlfriend", "became my girlfriend", "be his boyfriend", "be her boyfriend",
    "be my boyfriend", "became his boyfriend", "became her boyfriend",
    "accepted his romantic confession", "accepted her romantic confession",
    "confessed her love", "confessed his love", "agreed to date officially",
    "became a couple", "officially dating", "started dating romantically"
)

ROMANCE_KEYWORDS = KISS_KEYWORDS + DATE_KEYWORDS + CONFESSION_KEYWORDS

ROMANCE_CONFESSION_KEYWORDS = CONFESSION_KEYWORDS

COMPARATIVE_CLICHE_TRIGGER_RE = re.compile(
    r'\b(?:most\s+(?:guys|men|boys|people|others|folks|students)|anyone\s+else|other\s+(?:guys|men|boys|people)|any\s+other\s+(?:guy|man|boy|person))\s+'
    r'(?:are|would\s+be|would|could|might\s+be|usually)\s+'
    r'(?:too\s+)?(?:nervous|scared|shy|timid|hesitant|afraid|flustered|intimidated|terrified|embarrassed|reluctant)\b|'
    r'\b(?:most\s+(?:guys|men|boys|people|others|folks)|anyone\s+else)\s+(?:would|could)\s+(?:never|hardly|just\s+stare)\b|'
    r'\b(?:you(?:\x27re|\s+are)\s+(?:not\s+like|different\s+from)\s+(?:the\s+)?(?:other|most)\s+(?:guys|men|boys|people|others))\b|'
    r'\b(?:most\s+(?:guys|men|boys|people|others|folks)|anyone\s+else)\s+(?:just\s+see|only\s+see|just\s+want|only\s+care\s+about)\b',
    re.IGNORECASE
)

INLINE_COMPARATIVE_CLICHE_RE = re.compile(
    r'(?i),\s*(?:unlike|whereas)\s+(?:most\s+(?:guys|men|boys|people|others)|anyone\s+else)\s+who\s+(?:are|would\s+be|usually)\s+(?:too\s+)?(?:nervous|shy|scared|timid|intimidated)[^.!?\n]*'
)

SENTENCE_SPLIT_RE = re.compile(r'((?:(?<!\.)\.(?!\.)|[!?]+)["\x27]?\s+|\n+)')


_CLICHE_DBL_QUOTE_RE = re.compile(r'""+')
_CLICHE_SGL_QUOTE_RE = re.compile(r"''+")
_CLICHE_SPACE_PUNCT_RE = re.compile(r'\s+([,.!?])')
_CLICHE_PUNCT_QUOTE_PUNCT_RE = re.compile(r'([.!?])\s*"\s*([.!?])')
_CLICHE_PUNCT_QUOTE_ALPHA_RE = re.compile(r'([.!?])"\s*([A-Za-z])')
_CLICHE_PUNCT_SPACE_QUOTE_RE = re.compile(r'([.!?])\s+"([A-Za-z])')
_CLICHE_EMPTY_DBL_QUOTE_RE = re.compile(r'\"\s*\"')
_CLICHE_MULTI_WS_RE = re.compile(r'\s{2,}')


def sanitize_comparative_cliches(text: str) -> str:
    """
    Deterministic pipeline guard that intercepts and prunes immersion-breaking comparative
    flattery tropes (e.g. 'Most guys are too nervous to look me in the eye...', 'You're not like other guys...')
    from narrative and dialogue outputs, while strictly preserving legitimate factual group discussions.
    """
    if not text or not isinstance(text, str):
        return text

    # First pass: strip inline comparative clauses (e.g. "...bold, unlike most guys who would be too nervous.")
    text = INLINE_COMPARATIVE_CLICHE_RE.sub("", text)

    paragraphs = text.split("\n")
    cleaned_paragraphs = []

    for para in paragraphs:
        if not para.strip():
            cleaned_paragraphs.append(para)
            continue

        tokens = SENTENCE_SPLIT_RE.split(para)
        cleaned_tokens = []
        i = 0
        while i < len(tokens):
            chunk = tokens[i]
            delim = tokens[i+1] if i + 1 < len(tokens) else ""
            
            if COMPARATIVE_CLICHE_TRIGGER_RE.search(chunk):
                has_open_quote = chunk.count('"') % 2 == 1 or chunk.count("'") % 2 == 1
                delim_has_close_quote = '"' in delim or "'" in delim
                
                # If chunk opened and closed its own quote (e.g. "Most guys are nervous."): drop both
                if has_open_quote and delim_has_close_quote:
                    pass
                elif delim_has_close_quote:
                    # Strip any trailing space before closing quote so quote hugs previous sentence
                    if cleaned_tokens:
                        cleaned_tokens[-1] = cleaned_tokens[-1].rstrip()
                    cleaned_tokens.append('"' if '"' in delim else "'")
                    cleaned_tokens.append(" ")
                elif has_open_quote:
                    pass
            else:
                cleaned_tokens.append(chunk)
                cleaned_tokens.append(delim)
            i += 2

        res_para = "".join(cleaned_tokens)
        # Normalize quotes and spacing
        res_para = _CLICHE_DBL_QUOTE_RE.sub('"', res_para)
        res_para = _CLICHE_SGL_QUOTE_RE.sub("'", res_para)
        res_para = _CLICHE_SPACE_PUNCT_RE.sub(r'\1', res_para)
        res_para = _CLICHE_PUNCT_QUOTE_PUNCT_RE.sub(r'\1"', res_para)
        res_para = _CLICHE_PUNCT_QUOTE_ALPHA_RE.sub(r'\1" \2', res_para)
        res_para = _CLICHE_PUNCT_SPACE_QUOTE_RE.sub(r'\1 "\2', res_para)
        res_para = _CLICHE_EMPTY_DBL_QUOTE_RE.sub('', res_para)
        res_para = _CLICHE_MULTI_WS_RE.sub(' ', res_para)
        cleaned_paragraphs.append(res_para.strip())

    return "\n".join(cleaned_paragraphs)


def sanitize_meta_objective_leaks(text: str) -> str:
    """
    Deterministic pipeline guard that intercepts and sanitizes leaked internal engine
    quest tracking tokens (e.g. 'Sub-Objective #2', 'Sub-Quest #1') from narrative prose
    and spoken character dialogue, replacing them with natural in-universe narrative phrasing.
    """
    if not text or not isinstance(text, str):
        return text

    # 1. Contextual phrase replacements
    text = re.sub(
        r'(?i)\b(lead\s+(?:on|for)|clue\s+(?:on|for|about)|information\s+(?:on|about)|breakthrough\s+(?:on|in))\s+(?:sub[-\s]?objective|sub[-\s]?quest)\s*#?\s*\d*\b',
        r'\1 the investigation',
        text
    )
    text = re.sub(
        r'(?i)\b(focus\s+on|tackle|pursue|resolve|complete|advance)\s+(?:sub[-\s]?objective|sub[-\s]?quest)\s*#?\s*\d*\b',
        r'\1 the objective',
        text
    )

    # 2. Standalone Sub-Objective / Sub-Quest with number (e.g. Sub-Objective #2)
    def _replace_numbered(m: re.Match) -> str:
        start = m.start()
        prefix = text[:start].rstrip()
        is_sentence_start = not prefix or prefix[-1] in ".!?\n" or prefix.endswith(('."', '!"', '?"', ".'", "!'", "?'"))
        return "The investigation" if is_sentence_start else "the investigation"

    text = re.sub(r'(?i)\bSub[-\s]?(?:Objective|Quest)\s*#?\s*\d+\b', _replace_numbered, text)

    # 3. Remaining standalone Sub-Objective / Sub-Quest without number
    def _replace_general(m: re.Match) -> str:
        start = m.start()
        prefix = text[:start].rstrip()
        is_sentence_start = not prefix or prefix[-1] in ".!?\n" or prefix.endswith(('."', '!"', '?"', ".'", "!'", "?'"))
        return "Objective" if is_sentence_start else "objective"

    text = re.sub(r'(?i)\bSub[-\s]?(?:Objective|Quest)\b', _replace_general, text)
    # 4. Bracketed meta tags e.g. [OBJECTIVE COMPLETE], [QUEST COMPLETED], [RESOURCE], [HOOK], [EVENT]
    text = re.sub(r'(?i)\s*\[(?:OBJECTIVE|QUEST|SUB[-\s]?OBJECTIVE|MISSION)\s+(?:COMPLETE|COMPLETED|RESOLVED|UPDATED|SUCCEEDED)\]\s*', ' ', text)
    text = re.sub(r'(?i)\[(?:RESOURCE|HOOK|EVENT)\b[^\]]*\]\s*', '', text)
    return re.sub(r' {2,}', ' ', text).strip()


def sanitize_auditor_meta_leaks(text: str) -> str:
    """
    Deterministic pipeline guard that intercepts and sanitizes leaked background engine
    auditor persona tokens (e.g. 'I'm an auditor', 'auditor of personal boundaries', 'audit meeting')
    from narrative prose and spoken character dialogue, replacing them with natural in-universe phrasing.
    """
    if not text or not isinstance(text, str):
        return text

    # 1. Metaphorical / role leaks regarding boundaries and inspection
    text = re.sub(
        r"(?i)\b(?:a\s+)?(?:very\s+)?thorough auditor of personal boundaries\b",
        "very thorough when it comes to personal boundaries",
        text
    )
    text = re.sub(
        r"(?i)\b(?:an\s+)?auditor of personal boundaries\b",
        "careful guardian of personal boundaries",
        text
    )

    # 2. Spoken character statements claiming to be an auditor
    text = re.sub(
        r"(?i)\bI['’]m an auditor,?\s*after all\b",
        "I'm thorough, after all",
        text
    )
    text = re.sub(
        r"(?i)\bI['’]m an auditor\b",
        "I'm thorough",
        text
    )

    # 3. Schedule / meeting references contaminated with 'audit'
    text = re.sub(
        r"(?i)\bmy next audit meeting\b",
        "my next scheduled meeting",
        text
    )
    text = re.sub(
        r"(?i)\b(?:the\s+)?next audit meeting\b",
        "the next scheduled meeting",
        text
    )
    text = re.sub(
        r"(?i)\b(?:an|the)\s+audit meeting\b",
        "a council meeting",
        text
    )
    text = re.sub(
        r"(?i)\bnext audit\b",
        "next meeting",
        text
    )

    return text


def sanitize_narrative_context_echo(
    text: str,
    session_or_prev: Any,
    action_label: str = "",
    character_name: str = "Player",
    is_next_narrative: bool = False,
) -> str:
    """
    Deterministic pipeline guard that intercepts and removes verbatim or heavy context echoes
    where the LLM mistakenly replays/recaps the previous turn's dialogue, agreements, or scenes
    inside outcome_narrative instead of strictly narrating the new action.
    """
    if not text or not isinstance(text, str):
        return text

    prev_blocks = []
    if isinstance(session_or_prev, dict):
        h_list = session_or_prev.get("history") or []
        for h in h_list[-2:]:
            if isinstance(h, dict):
                for k in ("outcome_narrative", "next_narrative", "narrative"):
                    val = h.get(k)
                    if val and isinstance(val, str):
                        prev_blocks.append(val)
        if session_or_prev.get("narrative"):
            prev_blocks.append(session_or_prev["narrative"])
    elif isinstance(session_or_prev, (list, tuple)):
        prev_blocks = [str(x) for x in session_or_prev if x]
    elif isinstance(session_or_prev, str):
        prev_blocks = [session_or_prev]

    if not prev_blocks:
        return text

    def _clean_norm(t: str) -> str:
        return re.sub(r"[^\w\s]", "", t.lower()).strip()

    prev_combined = "\n".join(prev_blocks)
    prev_norm = _clean_norm(prev_combined)
    if len(prev_norm) < 30:
        return text

    raw_paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not raw_paras:
        raw_paras = [text.strip()]

    kept_paras = []

    for para in raw_paras:
        para_norm = _clean_norm(para)
        # In next_narrative (scene description / ongoing dialogue), only drop if the entire paragraph is a verbatim duplicate
        if is_next_narrative:
            if len(para_norm) >= 50 and para_norm in prev_norm:
                continue
            kept_paras.append(para)
            continue

        p_quotes = [_clean_norm(q) for q in re.findall(r'["“]([^"”]{15,})["”]', para) if len(_clean_norm(q)) >= 15]
        echo_quotes = sum(1 for q in p_quotes if q in prev_norm)

        sentences = [s.strip() for s in re.split(r"[.!?\n]+", para) if len(_clean_norm(s)) >= 20]
        echo_sentences = sum(1 for s in sentences if _clean_norm(s) in prev_norm)

        sentence_ratio = (echo_sentences / len(sentences)) if sentences else 0.0
        # A paragraph is only an echo if the vast majority of its sentences are verbatim repeats (>= 75%)
        # or multiple verbatim quotes with majority repeated sentences (>= 50%)
        is_echo = (sentence_ratio >= 0.75) or (echo_quotes >= 2 and sentence_ratio >= 0.5)

        if not is_echo:
            kept_paras.append(para)

    if kept_paras:
        return "\n\n".join(kept_paras)

    # If the entire narrative was an echo, check if there was a leading non-echo sentence
    first_para = raw_paras[0]
    parts = re.split(r"([.!?]+)", first_para)
    cleaned_sents = []
    for i in range(0, len(parts) - 1, 2):
        cleaned_sents.append(parts[i] + parts[i + 1])
    if len(parts) % 2 == 1 and parts[-1].strip():
        cleaned_sents.append(parts[-1])

    lead_non_echo = []
    for s in cleaned_sents:
        s_norm = _clean_norm(s)
        if s_norm and len(s_norm) >= 15 and s_norm not in prev_norm:
            lead_non_echo.append(s.strip())
        else:
            break

    if lead_non_echo:
        lead_text = " ".join(lead_non_echo).strip()
        if lead_text.count('"') % 2 != 0:
            lead_text = lead_text.rstrip('"“\' ').strip()
        if len(lead_text) >= 15:
            return lead_text

    # Clean fallback if all content was an echo
    if action_label:
        is_second_person = str(character_name).strip().lower() in ("you", "i")
        act_verb = "act" if is_second_person else "acts"
        return f"{character_name} {act_verb} with deliberate intent: {action_label}."
    return text


def sanitize_absent_npc_hallucinations(
    text: str,
    session: dict | None = None,
    result: dict | None = None,
    actions: list | None = None,
    party: list | None = None,
) -> str:
    """
    Deterministic pipeline guard that intercepts and purges hallucinated physically-present
    actions and descriptions of absent contacts (e.g. Yuki or Leon leaning against walls,
    watching, or standing nearby in a private/different room when their canonical home is elsewhere).

    Spoken dialogue quotes about absent characters (e.g. "Yuki warned me earlier")
    and reflective thoughts/memories are strictly preserved.
    """
    if not text or not isinstance(text, str) or not session or not session.get("id"):
        return text

    session_id = session["id"]
    allowed_names: set[str] = set()

    from content import namegen
    allowed_full_list: list[str] = []

    def _add_allowed_person(raw_nm: Any) -> None:
        s = str((raw_nm.get("name") if isinstance(raw_nm, dict) else raw_nm) or "").strip()
        if s:
            s_low = s.lower()
            allowed_names.add(s_low)
            allowed_full_list.append(s)

    for n in (session.get("current_npcs") or []):
        _add_allowed_person(n)

    if result and isinstance(result, dict):
        for n in (result.get("npcs_present") or []):
            _add_allowed_person(n)

        for e in (result.get("new_entities") or []):
            if isinstance(e, dict) and e.get("name"):
                _add_allowed_person(e["name"])

    party_npcs = session.get("party_npcs") or []
    if not party_npcs and session_id:
        try:
            import db
            party_npcs = db.get_session_party_npcs(session_id)
        except Exception:
            party_npcs = []
    for p in party_npcs:
        _add_allowed_person(p)

    for e in (session.get("nearby_enemies") or []):
        _add_allowed_person(e)

    for c, _ in (party or []):
        if isinstance(c, dict) and c.get("name"):
            _add_allowed_person(c["name"])

    try:
        from mechanics.world.venues.mobility import get_session_dialogue_partners
        for dp in get_session_dialogue_partners(session):
            _add_allowed_person(dp)
    except Exception:
        pass

    COMMON_NAME_EXCLUSIONS = {
        "may", "will", "can", "well", "man", "guy", "boy", "her", "she",
        "him", "his", "the", "and", "one", "two", "red", "old", "new",
        "grace", "mark", "rose", "hope", "amber", "dawn", "chase", "dean",
        "bill", "penny", "summer", "autumn", "faith", "joy", "clove", "holly",
        "ivy", "lane", "miles", "reed", "wade", "cliff", "rob", "pat"
    }

    absent_contacts: list[tuple[str, str]] = []
    try:
        import db
        contacts = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False)
        all_known_peer_names = list(allowed_full_list) + [
            str(ct.get("name") or "").strip() for ct in contacts if ct.get("name")
        ]
        allowed_disambig_tokens: set[str] = set(allowed_names)
        allowed_raw_words: set[str] = set()
        for af in allowed_full_list:
            allowed_disambig_tokens |= namegen.get_unique_person_tokens(af, peer_names=all_known_peer_names, min_len=2)
            for w in af.lower().replace(".", " ").split():
                if w:
                    allowed_raw_words.add(w)

        for c in contacts:
            c_name = str(c.get("name") or "").strip()
            if not c_name:
                continue
            c_low = c_name.lower()
            c_given = namegen.get_given_name(c_name).strip()
            c_toks = namegen.get_unique_person_tokens(c_name, peer_names=all_known_peer_names, min_len=2)

            is_allowed = (c_low in allowed_names) or bool(c_toks & allowed_disambig_tokens)
            if not is_allowed:
                invited = False
                if actions:
                    for a in actions:
                        lbl = (a.get("label") if isinstance(a, dict) else str(a)).lower()
                        if c_low in lbl or any(tok in lbl for tok in c_toks if len(tok) >= 3):
                            invited = True
                            break
                if not invited:
                    safe_given = c_given if (c_given and c_given.lower() not in allowed_raw_words and c_given.lower() not in namegen.NAME_PARTICLES_AND_HONORIFICS) else ""
                    absent_contacts.append((c_name, safe_given))
    except Exception:
        pass

    if not absent_contacts:
        return text

    from mechanics.world.venues.mobility import is_mentioned_only_in_dialogue
    from game_engine.npcs.presence import is_mentioned_only_in_absence_or_memory

    paragraphs = text.split("\n\n")
    cleaned_paragraphs = []

    for para in paragraphs:
        if not para.strip():
            continue

        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', para) if s.strip()]
        if not sentences:
            sentences = [para.strip()]

        kept_sentences = []
        for sent in sentences:
            drop_sent = False
            for c_name, c_first in absent_contacts:
                c_low = c_name.lower()
                c_f_low = c_first.lower() if len(c_first) >= 3 and c_first.lower() not in COMMON_NAME_EXCLUSIONS else ""

                # Full name matches case-insensitively
                is_match = bool(re.search(r'\b' + re.escape(c_low) + r'\b', sent, re.IGNORECASE))
                # First name ONLY matches capitalized (proper noun) to avoid dropping sentences with common English words
                if not is_match and c_f_low:
                    is_match = bool(re.search(r'\b' + re.escape(c_first.title()) + r'\b', sent))

                if is_match:
                    if is_mentioned_only_in_dialogue(c_name, sent):
                        continue
                    if is_mentioned_only_in_absence_or_memory(c_name, sent):
                        continue
                    drop_sent = True
                    break

            if not drop_sent:
                kept_sentences.append(sent)

        if kept_sentences:
            cleaned_paragraphs.append(" ".join(kept_sentences))

    if cleaned_paragraphs:
        return "\n\n".join(cleaned_paragraphs)

    return text


def _clean_quotes_and_split(text: str) -> list[tuple[str, bool]]:
    """Split text into segments: (segment_text, is_inside_quote)."""
    pattern = r'("[^"]*"|[“][^”]*[”])'
    parts = re.split(pattern, text)
    segments = []
    for p in parts:
        if not p:
            continue
        if (p.startswith('"') and p.endswith('"')) or (p.startswith('“') and p.endswith('”')):
            segments.append((p, True))
        else:
            segments.append((p, False))
    return segments


def _split_into_sentences(text: str) -> list[str]:
    """Splits text into sentence chunks such that ''.join(chunks) == text without splitting inside quotes."""
    chunks = []
    in_quote = False
    current = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == '"':
            in_quote = not in_quote
        elif c == '“':
            in_quote = True
        elif c == '”':
            in_quote = False

        current.append(c)

        if not in_quote and c in ('.', '!', '?'):
            m = re.match(r'^([”"]?\s+)', text[i+1:])
            if m:
                matched_str = m.group(1)
                current.append(matched_str)
                chunks.append("".join(current))
                current = []
                i += 1 + len(matched_str)
                continue
        elif in_quote and c in ('.', '!', '?'):
            m = re.match(r'^([”"]\s+)(?=[A-Z])', text[i+1:])
            if m:
                matched_str = m.group(1)
                current.append(matched_str)
                chunks.append("".join(current))
                current = []
                in_quote = False
                i += 1 + len(matched_str)
                continue
        i += 1

    if current:
        chunks.append("".join(current))

    return chunks if chunks else [text]


COMMON_VERBS = (
    r"(?:said|asked|replied|answered|muttered|sighed|laughed|chuckled|whispered|"
    r"spoke|stated|continued|added|noted|murmured|demanded|inquired|snapped|gasped|"
    r"looked|glanced|stared|watched|turned|stepped|walked|moved|stood|sat|leaned|"
    r"crossed|placed|held|reached|pulled|pushed|tilted|lifted|lowered|nodded|shook|"
    r"smiled|grinned|frowned|scowled|blinked|smirked|shrugged|fidgeted|flicked|froze|"
    r"blushed|blushes|turns|looks|glances|stares|smiles|grins|frowns|steps|stands|sits|leans|"
    r"crosses|places|holds|reaches|pulls|pushes|tilts|lifts|lowers|nods|shakes|shrugs|"
    r"fidgets|flicks|freezes|sighs|laughs|speaks|says|asks|replies|answers|whispers|"
    r"is|was|had|has|felt|seemed|appeared|began|started|hesitated|stopped|"
    r"adjusts|adjusted|straightens|straightened|clears|cleared|taps|tapped|touches|touched|"
    r"brushes|brushed|checks|checked|writes|wrote|reads|read|types|typed|points|pointed|"
    r"gestures|gestured|waves|waved|unfolds|unfolded|folds|folded)"
)

COMMON_FEATURES_AND_TAGS = (
    r"(?:tail|ears|eyes|gaze|voice|tone|expression|face|features|head|brow|"
    r"hand|hands|paw|paws|claw|claws|finger|fingers|arm|arms|shoulder|shoulders|chest|heart|pulse|hair|fur|coat|"
    r"snout|muzzle|whiskers|wings|horns|breath|lips|mouth|chin|posture|stance|stride|steps|footsteps|stomach|skin|blood|thoughts|grip|"
    r"desk|chair|seat|office|room|door|uniform|clothes|clothing|jacket|coat|blazer|pocket|pockets|"
    r"shirt|skirt|pants|trousers|bag|backpack|notebook|paper|papers|files|folder|"
    r"keycard|badge|pen|phone|planner|screen|books|notes|coffee|cup|drink|snack|tray|"
    r"glasses|spectacles|shoes|boots|watch|tie|collar|hat|cap|body|mind|attention|words|side|lap|knees|feet|throat|neck)"
)


def _inflect_verb_to_singular(verb: str) -> str:
    v_low = verb.lower()
    modals = {"can", "could", "will", "would", "shall", "should", "may", "might", "must"}
    if v_low in modals:
        return verb
    irregulars = {
        "are": "is", "were": "was", "have": "has", "do": "does", "go": "goes"
    }
    if v_low in irregulars:
        res = irregulars[v_low]
        return res.capitalize() if verb[0].isupper() else res
    if v_low.endswith(("ed", "s", "ing")) or v_low in ("did", "had", "said", "spoke", "ran", "saw", "went", "got", "came", "made", "knew", "thought", "felt", "began", "stood", "took", "fell"):
        return verb
    if v_low.endswith(("ch", "sh", "ss", "x", "z")):
        return verb + "es"
    if v_low.endswith("y") and len(v_low) > 1 and v_low[-2] not in "aeiou":
        return verb[:-1] + "ies"
    return verb + "s"


_OBJECT_PLURAL_ANTECEDENT_RE = re.compile(
    r"\b(?:the|these|those|its|two|three|four|several|many|all|both)\s+(?:[a-z-]+\s+){0,2}?"
    r"(?!(?:students|people|passersby|patrons|guards|teachers|members|classmates|bystanders|others|men|women|children|kids|friends|girls|boys|twins|siblings|parents|officers|soldiers)\b)"
    r"[a-z]{3,}s\b",
    re.IGNORECASE,
)


_THEY_ANY_RE = re.compile(r"\b(?:they|them|their|theirs|themselves)\b", re.I)
_THEY_CONTRACTIONS_RE = re.compile(r"\b(?:they(?:'re|'ve|'d|'ll|’re|’ve|’d|’ll)?|them|their|theirs|themselves)\b", re.I)
_PLURAL_OF_THEM_RE = re.compile(r"\b(?:one|some|all|both|most|none|few|many|several|couple)\s+of\s+them\b", re.I)
_THEIR_PLURAL_NOUN_RE = re.compile(
    r"\b(?:their)\s+(?:voices|heads|eyes|ears|tails|faces|footsteps|whispers|murmurs|hands|fingers|clothes|uniforms|banners|flyers|activities|desks|belongings|chances|lives|bodies|minds|words|questions|answers|shoulders|backs|chests|conversations|routes|paths|tracks|steps|thoughts)\b",
    re.I,
)
_GROUP_THEIR_RE = re.compile(
    r"\b(?:a\s+group\s+of\s+students|students|people|passersby|crowd|patrons|guards|teachers|members|classmates|bystanders|others)\s+[^.!?\n]{0,80}?\b(?:their|they|them)\b",
    re.I,
)
_THEY_RE_CAP_RE = re.compile(r"\bThey\'re\b")
_THEY_RE_LOW_RE = re.compile(r"\bthey\'re\b")
_THEY_VE_CAP_RE = re.compile(r"\bThey\'ve\b")
_THEY_VE_LOW_RE = re.compile(r"\bthey\'ve\b")
_THEY_D_CAP_RE = re.compile(r"\bThey\'d\b")
_THEY_D_LOW_RE = re.compile(r"\bthey\'d\b")
_THEY_LL_CAP_RE = re.compile(r"\bThey\'ll\b")
_THEY_LL_LOW_RE = re.compile(r"\bthey\'ll\b")
_THEY_VERB_RE = re.compile(r'(^|[\s"“‘\'([{\-—])(They|they)\s+([A-Za-z]+)\b')
_THEY_CAP_RE = re.compile(r'(^|[\s"“‘\'([{\-—])They\b')
_THEY_LOW_RE = re.compile(r'\bthey\b')
_THEIR_CAP_RE = re.compile(r'(^|[\s"“‘\'([{\-—])Their\b')
_THEIR_LOW_RE = re.compile(r'\btheir\b')
_THEIRS_LOW_RE = re.compile(r'\btheirs\b')
_THEMSELVES_CAP_RE = re.compile(r'\bThemselves\b')
_THEMSELVES_LOW_RE = re.compile(r'\bthemselves\b')
_SHE_START_CAP_RE = re.compile(r'(^|[.!?]\s+)She\b')
_SHE_VERB_CAP_RE = re.compile(rf'\bShe\s+({COMMON_VERBS})\b')
_SHE_VERB_LOW_RE = re.compile(rf'\bshe\s+({COMMON_VERBS})\b')
_HER_START_POSS_RE = re.compile(rf'(^|[.!?]\s+)Her\s+((?:[a-z]+\s+){{0,2}})({COMMON_FEATURES_AND_TAGS})\b', re.IGNORECASE)
_HER_MID_CAP_POSS_RE = re.compile(rf'\bHer\s+((?:[a-z]+\s+){{0,2}})({COMMON_FEATURES_AND_TAGS})\b')
_HER_LOW_POSS_RE = re.compile(rf'\bher\s+((?:[a-z]+\s+){{0,2}})({COMMON_FEATURES_AND_TAGS})\b')
_HERSELF_CAP_RE = re.compile(r'\b(?:Herself)\b')
_HERSELF_LOW_RE = re.compile(r'\b(?:herself)\b')
_PREP_THEM_HER_RE = re.compile(r'\b(behind|beside|after|with|to|for|at|from|near|toward|towards|against|around|about|over|under|before|without|by|of|into|onto|in|on)\s+(?:them|her)\b', re.IGNORECASE)
_VERB_THEM_RE = re.compile(r'\b(gives?|gave|hands?|handed|leaves?|left|shows?|showed|tells?|told|asks?|asked|calls?|called|pushes?|pushed|pulls?|pulled|warns?|warned|stops?|stopped|catches?|caught|releases?|released)\s+them\b', re.IGNORECASE)
_PREP_THEM_HIM_RE = re.compile(r'\b(behind|beside|after|with|to|for|at|from|near|toward|towards|against|around|about|over|under|before|without|by|of|into|onto|in|on)\s+(?:them|him)\b', re.IGNORECASE)
_HE_START_CAP_RE = re.compile(r'(^|[.!?]\s+)He\b')
_HE_VERB_CAP_RE = re.compile(rf'\bHe\s+({COMMON_VERBS})\b')
_HE_VERB_LOW_RE = re.compile(rf'\bhe\s+({COMMON_VERBS})\b')
_HIS_START_POSS_RE = re.compile(rf'(^|[.!?]\s+)His\s+((?:[a-z]+\s+){{0,2}})({COMMON_FEATURES_AND_TAGS})\b', re.IGNORECASE)
_HIS_MID_CAP_POSS_RE = re.compile(rf'\bHis\s+((?:[a-z]+\s+){{0,2}})({COMMON_FEATURES_AND_TAGS})\b')
_HIS_LOW_POSS_RE = re.compile(rf'\bhis\s+((?:[a-z]+\s+){{0,2}})({COMMON_FEATURES_AND_TAGS})\b')
_HIMSELF_CAP_RE = re.compile(r'\b(?:Himself)\b')
_HIMSELF_LOW_RE = re.compile(r'\b(?:himself)\b')


def _rewrite_unanchored_segment(segment: str, replacer, allow_they: bool) -> str:
    """
    Applies a gender pronoun replacer to a narration segment with no named character anchor.
    Singular-they conversion is allowed only when a present NPC anchors the scene and the
    sentence has no plural object antecedent before 'they' (e.g. "the digital numbers ... they").
    """
    if not allow_they:
        return replacer(segment, convert_they=False)
    out = []
    for sent in _split_into_sentences(segment):
        they_m = _THEY_ANY_RE.search(sent)
        has_object_plural = bool(they_m and _OBJECT_PLURAL_ANTECEDENT_RE.search(sent[:they_m.start()]))
        out.append(replacer(sent, convert_they=not has_object_plural))
    return "".join(out)


def _replace_pronouns_to_masculine(segment: str, convert_they: bool = True) -> str:
    res = segment
    placeholders = {}
    def _mask(m):
        tok = f"__PLURAL_MASK_{len(placeholders)}__"
        placeholders[tok] = m.group(0)
        return tok

    # When no named character anchors the segment, plural they/them/their most likely refers
    # to objects or groups (e.g. "the numbers... they are spinning"), so never singularize it.
    if not convert_they:
        res = _THEY_CONTRACTIONS_RE.sub(_mask, res)

    # Protect genuine plural phrases from singular masculine conversion
    res = _PLURAL_OF_THEM_RE.sub(_mask, res)
    res = _THEIR_PLURAL_NOUN_RE.sub(_mask, res)
    res = _GROUP_THEIR_RE.sub(_mask, res)

    res = _THEY_RE_CAP_RE.sub("He's", res)
    res = _THEY_RE_LOW_RE.sub("he's", res)
    res = _THEY_VE_CAP_RE.sub("He has", res)
    res = _THEY_VE_LOW_RE.sub("he has", res)
    res = _THEY_D_CAP_RE.sub("He'd", res)
    res = _THEY_D_LOW_RE.sub("he'd", res)
    res = _THEY_LL_CAP_RE.sub("He'll", res)
    res = _THEY_LL_LOW_RE.sub("he'll", res)

    def _sub_they_verb_m(m):
        prefix = m.group(1)
        pronoun = m.group(2)
        verb = m.group(3)
        inflected = _inflect_verb_to_singular(verb)
        target_pr = "He" if pronoun[0].isupper() else "he"
        return f"{prefix}{target_pr} {inflected}"

    res = _THEY_VERB_RE.sub(_sub_they_verb_m, res)

    res = _THEY_CAP_RE.sub(r'\1He', res)
    res = _THEY_LOW_RE.sub('he', res)

    res = _THEIR_CAP_RE.sub(r'\1His', res)
    res = _THEIR_LOW_RE.sub('his', res)
    res = _THEIRS_LOW_RE.sub('his', res)

    res = _THEMSELVES_CAP_RE.sub('Himself', res)
    res = _THEMSELVES_LOW_RE.sub('himself', res)

    # She/Her -> He/His
    res = _SHE_START_CAP_RE.sub(r'\1He', res)
    res = _SHE_VERB_CAP_RE.sub(r'He \1', res)
    res = _SHE_VERB_LOW_RE.sub(r'he \1', res)
    # Possessive Her/her before nouns/features must be converted to His/his BEFORE preposition-objective substitution
    res = _HER_START_POSS_RE.sub(r'\1His \2\3', res)
    res = _HER_MID_CAP_POSS_RE.sub(r'His \1\2', res)
    res = _HER_LOW_POSS_RE.sub(r'his \1\2', res)
    res = _HERSELF_CAP_RE.sub('Himself', res)
    res = _HERSELF_LOW_RE.sub('himself', res)

    # Preposition + objective them/her -> him (possessives like "at her phone" were already converted to "at his phone")
    res = _PREP_THEM_HER_RE.sub(r'\1 him', res)
    res = _VERB_THEM_RE.sub(r'\1 him', res)

    for tok, orig in placeholders.items():
        res = res.replace(tok, orig)

    return res


def _replace_pronouns_to_feminine(segment: str, convert_they: bool = True) -> str:
    res = segment
    placeholders = {}
    def _mask(m):
        tok = f"__PLURAL_MASK_{len(placeholders)}__"
        placeholders[tok] = m.group(0)
        return tok

    # When no named character anchors the segment, plural they/them/their most likely refers
    # to objects or groups, so never singularize it.
    if not convert_they:
        res = _THEY_CONTRACTIONS_RE.sub(_mask, res)

    # Protect genuine plural phrases from singular feminine conversion
    res = _PLURAL_OF_THEM_RE.sub(_mask, res)
    res = _THEIR_PLURAL_NOUN_RE.sub(_mask, res)
    res = _GROUP_THEIR_RE.sub(_mask, res)

    res = _THEY_RE_CAP_RE.sub("She's", res)
    res = _THEY_RE_LOW_RE.sub("she's", res)
    res = _THEY_VE_CAP_RE.sub("She has", res)
    res = _THEY_VE_LOW_RE.sub("she has", res)
    res = _THEY_D_CAP_RE.sub("She'd", res)
    res = _THEY_D_LOW_RE.sub("she'd", res)
    res = _THEY_LL_CAP_RE.sub("She'll", res)
    res = _THEY_LL_LOW_RE.sub("she'll", res)

    def _sub_they_verb_f(m):
        prefix = m.group(1)
        pronoun = m.group(2)
        verb = m.group(3)
        inflected = _inflect_verb_to_singular(verb)
        target_pr = "She" if pronoun[0].isupper() else "she"
        return f"{prefix}{target_pr} {inflected}"

    res = _THEY_VERB_RE.sub(_sub_they_verb_f, res)

    res = _THEY_CAP_RE.sub(r'\1She', res)
    res = _THEY_LOW_RE.sub('she', res)

    res = _THEIR_CAP_RE.sub(r'\1Her', res)
    res = _THEIR_LOW_RE.sub('her', res)
    res = _THEIRS_LOW_RE.sub('hers', res)

    res = _THEMSELVES_CAP_RE.sub('Herself', res)
    res = _THEMSELVES_LOW_RE.sub('herself', res)

    res = _PREP_THEM_HIM_RE.sub(r'\1 her', res)
    res = _VERB_THEM_RE.sub(r'\1 her', res)

    # He/His -> She/Her
    res = _HE_START_CAP_RE.sub(r'\1She', res)
    res = _HE_VERB_CAP_RE.sub(r'She \1', res)
    res = _HE_VERB_LOW_RE.sub(r'she \1', res)
    res = _HIS_START_POSS_RE.sub(r'\1Her \2\3', res)
    res = _HIS_MID_CAP_POSS_RE.sub(r'Her \1\2', res)
    res = _HIS_LOW_POSS_RE.sub(r'her \1\2', res)
    res = _HIMSELF_CAP_RE.sub('Herself', res)
    res = _HIMSELF_LOW_RE.sub('herself', res)

    for tok, orig in placeholders.items():
        res = res.replace(tok, orig)

    return res


_BIO_STATIC_RULES = tuple(
    (re.compile(pat, re.IGNORECASE), repl)
    for pat, repl in (
        # 1. Animal Ears on the Player
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)?\s*ears?\s+twitch(?:es|ed)?\b', 'your brow furrows'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)?\s*ears?\s+twitching\b', 'your brow furrowing'),
        (r'\b(?:twitching|twitch)\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)?\s*ears?\b', 'tilting your head'),
        (r'\btwitched\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)?\s*ears?\b', 'tilted your head'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)?\s*ears?\s+perk(?:ed|s)?\s+up\b', 'you perk up'),
        (r'\bperk(?:ing)?\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)?\s*ears?\b', 'raising your gaze'),
        (r'\bflatten(?:ing)?\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)?\s*ears?\b', 'narrowing your eyes'),
        (r'\bflattened\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)?\s*ears?\b', 'narrowed your eyes'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)\s+ears\b', 'your ears'),
        # 2. Tail on the Player — Wagging
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+wagged(?:\s+happily|\s+excitedly|\s+eagerly)?\b', 'you smiled warmly'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+wag(?:s)?(?:\s+happily|\s+excitedly|\s+eagerly)?\b', 'you smile warmly'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+wagging(?:\s+happily|\s+excitedly|\s+eagerly)?\b', 'smiling warmly'),
        (r'\bwag(?:ging)?\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\b', 'smiling warmly'),
        (r'\bwagged\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\b', 'smiled warmly'),
        # Swishing
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+swish(?:es)?\b', 'you shift your stance'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+swished\b', 'you shifted your stance'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+swishing\b', 'shifting your stance'),
        (r'\bswish(?:ing)?\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\b', 'shifting your stance'),
        (r'\bswished\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\b', 'shifted your stance'),
        # Flicking
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+flick(?:s)?\b', 'your jaw tightens'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+flicked\b', 'your jaw tightened'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+flicking\b', 'your jaw tightening'),
        (r'\bflick(?:ing)?\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\b', 'clenching your jaw'),
        (r'\bflicked\s+your\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\b', 'clenched your jaw'),
        # Curling / drooping
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+curl(?:s)?\b', 'you tense slightly'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+curled\b', 'you tensed slightly'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+droop(?:s)?\b', 'your shoulders sag'),
        (r'\byour\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+drooped\b', 'your shoulders sagged'),
        (r'\bwith\s+your\s+tail\s+between\s+your\s+legs\b', 'with downcast eyes'),
        # 3. Purring, Paws, Whiskers, Snout
        (r'\ba\s+(?:soft|low|gentle|quiet)?\s*purr\s+rumbles?\s+(?:in|from)\s+your\s+throat\b', 'a soft chuckle rumbles in your throat'),
        (r'\ba\s+(?:soft|low|gentle|quiet)?\s*purr\s+rumbled\s+(?:in|from)\s+your\s+throat\b', 'a soft chuckle rumbled in your throat'),
        (r'\byou\s+purr(?:ed)?\s+softly\b', 'you chuckled softly'),
        (r'\byour\s+paws\b', 'your hands'),
        (r'\byour\s+claws\b', 'your fingertips'),
        (r'\byour\s+whiskers\b', 'your cheeks'),
        (r'\byour\s+(?:snout|muzzle)\b', 'your face'),
    )
)


@functools.lru_cache(maxsize=256)
def _player_bio_name_rules(p_name: str) -> tuple[tuple[re.Pattern[str], str], ...]:
    esc = re.escape(p_name)
    return (
        (
            re.compile(rf"\b{esc}'s\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|animal|furry)?\s*ears?\s+twitch(?:es|ed)?\b", re.IGNORECASE),
            f"{p_name}'s brow furrowed",
        ),
        (
            re.compile(rf"\b{esc}'s\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+wag(?:s|ged)?\b", re.IGNORECASE),
            f"{p_name} smiled warmly",
        ),
        (
            re.compile(rf"\b{esc}'s\s+(?:fox|cat|wolf|rabbit|bunny|bear|tiger|lion|dog|fennec|bushy|furry)?\s*tail\s+swish(?:es|ed)?\b", re.IGNORECASE),
            f"{p_name} shifted his stance",
        ),
        (
            re.compile(rf"\b{esc}\s+wag(?:ged|s)?\s+(?:his|her|their)\s+tail\b", re.IGNORECASE),
            f"{p_name} smiled warmly",
        ),
    )


def sanitize_player_physical_biology(
    text: str,
    session: dict | None = None,
    party: list | None = None,
    actions: list | None = None,
) -> str:
    """
    Deterministic narrative guard that intercepts and sanitizes phantom animal physical features
    (e.g., fox/cat/wolf ear twitching, tail wagging, tail swishing, purring) erroneously
    attributed to the player protagonist or human characters.
    Preserves text inside quoted dialogue and respects present beastfolk NPCs.
    """
    if not text or not isinstance(text, str):
        return text

    player_chars: list[dict] = []
    if party:
        for item in party:
            char = item[0] if isinstance(item, (tuple, list)) else item
            if isinstance(char, dict):
                player_chars.append(char)
    if not player_chars and actions:
        for a in actions:
            if isinstance(a, dict) and isinstance(a.get("char"), dict):
                player_chars.append(a["char"])
    if not player_chars and isinstance(session, dict) and session.get("user_id"):
        try:
            import db
            c = db.get_character(session["user_id"])
            if c:
                player_chars.append(c)
        except Exception:
            pass

    # Check if any player character is human / non-beast
    is_non_beast = True
    player_names = []
    beast_kws = (
        "beast", "fur", "half_beast", "hybrid", "kitsune", "neko",
        "cat", "fox", "wolf", "rabbit", "bunny", "bear", "tiger",
        "lion", "cheetah", "fennec", "mouse", "reptile", "dragon",
        "snake", "bird", "avian"
    )
    for pc in player_chars:
        nm = str(pc.get("name") or "").strip().lower()
        if nm:
            player_names.append(nm)
            if len(nm.split()) > 1:
                player_names.append(nm.split()[0])
        r = str(pc.get("race") or "human").strip().lower()
        if any(kw in r for kw in beast_kws):
            is_non_beast = False

    if not is_non_beast:
        return text

    # Split outside / inside quotes so character speech is untouched
    segs = _clean_quotes_and_split(text)
    out_segs = []

    for s, in_q in segs:
        if in_q:
            out_segs.append(s)
            continue

        cleaned = s
        for bio_re, repl in _BIO_STATIC_RULES:
            def _repl(m, _repl_base=repl):
                matched = m.group(0)
                if matched and matched[0].isupper():
                    return _repl_base[0].upper() + _repl_base[1:]
                return _repl_base
            cleaned = bio_re.sub(_repl, cleaned)

        # 4. Third-Person Player Name matches (e.g. "Artem's fox ears twitch", "Artem's tail wagged")
        for p_name in player_names:
            for name_re, repl_txt in _player_bio_name_rules(p_name):
                cleaned = name_re.sub(repl_txt, cleaned)

        out_segs.append(cleaned)

    return "".join(out_segs)


def sanitize_npc_pronoun_consistency(
    text: str,
    session: dict | None = None,
    result: dict | None = None,
    actions: list | None = None,
    party: list | None = None,
) -> str:
    """
    Deterministic pipeline guard that intercepts and corrects misgendered pronouns in generated
    narrative prose based on the canonical genders of present NPCs and party characters.
    Also strips erroneous phantom animal traits from human player characters.
    Preserves text inside quotes and respects multi-character discourse boundaries.
    """
    if not text or not isinstance(text, str):
        return text

    # First sanitize phantom biology traits on the player character
    text = sanitize_player_physical_biology(text, session=session, party=party, actions=actions)

    from content import namegen
    char_genders: dict[str, str] = {}
    ambiguous_gender_tokens: set[str] = set()
    exact_full_gender_keys: set[str] = set()

    def _set_gender_token(target_dict: dict, tok: str, g_val: str, is_exact_full: bool = False) -> None:
        t_clean = tok.strip().lower()
        if not t_clean or t_clean.rstrip(".") in namegen.NAME_PARTICLES_AND_HONORIFICS:
            return
        if is_exact_full:
            exact_full_gender_keys.add(t_clean)
            target_dict[t_clean] = g_val
            return
        if t_clean in ambiguous_gender_tokens:
            return
        existing_g = target_dict.get(t_clean)
        if existing_g is not None and existing_g != g_val and t_clean not in exact_full_gender_keys:
            ambiguous_gender_tokens.add(t_clean)
            target_dict.pop(t_clean, None)
            return
        if existing_g is None:
            target_dict[t_clean] = g_val

    def _register_name_gender(target_dict: dict, name_str: str, gender_str: str):
        if not name_str or not gender_str:
            return
        c_gen = str(gender_str).strip().lower()
        is_m = ("male" in c_gen or "man" in c_gen or "boy" in c_gen) and "female" not in c_gen
        is_f = "female" in c_gen or "woman" in c_gen or "girl" in c_gen
        target_g = "male" if is_m else ("female" if is_f else None)
        if not target_g:
            return
        raw_no_nee = re.sub(r"\s*\((?:née|nee)\s+[^)]*\)", "", name_str, flags=re.IGNORECASE).strip()
        clean = raw_no_nee.lower()
        if not clean:
            return
        _set_gender_token(target_dict, clean, target_g, is_exact_full=True)
        if clean != name_str.strip().lower():
            _set_gender_token(target_dict, name_str.strip().lower(), target_g, is_exact_full=True)
        words = raw_no_nee.split()
        if not words:
            return
        first_w_low = words[0].lower().rstrip(".")
        if len(words) >= 2 and first_w_low in namegen._HONORIFIC_PREFIXES:
            without_title = " ".join(words[1:]).strip().lower()
            if without_title:
                _set_gender_token(target_dict, without_title, target_g, is_exact_full=True)
            formal_t = namegen.format_formal_title(words[0], raw_no_nee).strip().lower()
            if formal_t:
                _set_gender_token(target_dict, formal_t, target_g, is_exact_full=False)
                _set_gender_token(target_dict, formal_t.replace(".", ""), target_g, is_exact_full=False)

        given_first, surname_str = namegen.extract_first_and_last_name(raw_no_nee)
        if given_first and len(given_first.strip()) >= 2:
            _set_gender_token(target_dict, given_first, target_g, is_exact_full=False)
        if surname_str:
            if len(surname_str.strip()) >= 3:
                _set_gender_token(target_dict, surname_str, target_g, is_exact_full=False)
            for sp in surname_str.split():
                if len(sp.strip()) >= 3:
                    _set_gender_token(target_dict, sp, target_g, is_exact_full=False)

    if party:
        for item in party:
            char = item[0] if isinstance(item, (tuple, list)) else item
            if isinstance(char, dict) and char.get("name"):
                _register_name_gender(char_genders, char["name"], str(char.get("gender") or "male"))

    if actions:
        for a in actions:
            if isinstance(a, dict) and isinstance(a.get("char"), dict):
                char = a["char"]
                if char.get("name"):
                    _register_name_gender(char_genders, char["name"], str(char.get("gender") or "male"))

    if isinstance(session, dict):
        lead_n = session.get("lead_character_name")
        lead_g = session.get("lead_character_gender")
        if not lead_g and session.get("user_id"):
            try:
                import db
                p_char = db.get_character(session["user_id"])
                if p_char:
                    lead_n = lead_n or p_char.get("name")
                    lead_g = p_char.get("gender")
            except Exception:
                pass
        if lead_n and lead_g:
            _register_name_gender(char_genders, str(lead_n), str(lead_g))

    session_id = session.get("id") if isinstance(session, dict) else None
    contacts_map = {}
    if session_id:
        try:
            import db
            hit_gm, cached_gm = db.uow_cache_get(("pronoun_gender_map", int(session_id)))
            if hit_gm and isinstance(cached_gm, dict):
                contacts_map = dict(cached_gm)
            else:
                with db.get_conn() as _conn:
                    for row in _conn.execute("SELECT name, gender FROM contacts WHERE session_id=?", (session_id,)).fetchall():
                        if row["name"] and row["gender"]:
                            contacts_map[row["name"].strip().lower()] = str(row["gender"]).strip().lower()
                    for row in _conn.execute("SELECT name, gender FROM school_directory WHERE session_id=?", (session_id,)).fetchall():
                        if row["name"] and row["gender"] and row["name"].strip().lower() not in contacts_map:
                            contacts_map[row["name"].strip().lower()] = str(row["gender"]).strip().lower()
                    for row in _conn.execute("SELECT name, gender FROM lorebook WHERE session_id=? AND entity_type='person'", (session_id,)).fetchall():
                        if row["name"] and row["gender"] and row["name"].strip().lower() not in contacts_map:
                            contacts_map[row["name"].strip().lower()] = str(row["gender"]).strip().lower()
                db.uow_cache_set(("pronoun_gender_map", int(session_id)), dict(contacts_map))
        except Exception:
            pass

    # Register contacts mentioned in the text even if they were omitted from npcs_present
    text_lower = text.lower()
    for c_name, c_gen in contacts_map.items():
        if (
            (c_name in text_lower and re.search(rf"\b{re.escape(c_name)}\b", text_lower))
            or any(
                len(tok) >= 4
                and tok in text_lower
                and re.search(rf"\b{re.escape(tok)}\b", text_lower)
                for tok in c_name.replace(".", " ").split()
            )
        ):
            _register_name_gender(char_genders, c_name, c_gen)

    scene_npcs = []
    if isinstance(result, dict) and result.get("npcs_present"):
        scene_npcs.extend(result["npcs_present"])
    if isinstance(session, dict) and session.get("current_npcs"):
        scene_npcs.extend(session["current_npcs"])
    if isinstance(session, dict) and session.get("dialogue_partner"):
        dp = session["dialogue_partner"]
        if isinstance(dp, str):
            scene_npcs.append({"name": dp})
        elif isinstance(dp, dict):
            scene_npcs.append(dp)

    for n in scene_npcs:
        nm = (n.get("name") if isinstance(n, dict) else str(n)) or ""
        nm_low = nm.strip().lower()
        if not nm_low:
            continue
        raw_g = (n.get("gender") if isinstance(n, dict) else "") or contacts_map.get(nm_low, "")
        if not raw_g:
            n_given_low = namegen.get_given_name(nm).strip().lower()
            if n_given_low and n_given_low in contacts_map:
                raw_g = contacts_map[n_given_low]
        if not raw_g and isinstance(n, dict):
            try:
                from mechanics.characters.persona.core import infer_contact_gender
                raw_g = infer_contact_gender(n)
            except Exception:
                pass
        if raw_g:
            _register_name_gender(char_genders, nm, raw_g)

    if not char_genders:
        return text

    paragraphs = text.split("\n\n")
    processed_paragraphs = []

    for para in paragraphs:
        if not para.strip():
            processed_paragraphs.append(para)
            continue

        segs = _clean_quotes_and_split(para)
        nar_only = " ".join(s for s, in_q in segs if not in_q).strip()
        nar_lower = nar_only.lower()

        # Check actor names in narrative prose outside quotes to avoid vocative dialogue hijacking
        male_matches = [name for name, g in char_genders.items() if g == "male" and re.search(rf"\b{re.escape(name)}\b", nar_lower)]
        female_matches = [name for name, g in char_genders.items() if g == "female" and re.search(rf"\b{re.escape(name)}\b", nar_lower)]

        active_dp_name = str(session.get("dialogue_partner") or "").strip().lower() if isinstance(session, dict) else ""
        active_dp_gender = char_genders.get(active_dp_name) or (char_genders.get(active_dp_name.split()[0]) if active_dp_name else None)

        # Check for mixed pronouns and protagonist gender boundaries
        has_masc_pronouns = bool(re.search(r'\b(?:he|him|his|himself)\b', nar_only, re.I))
        has_fem_pronouns = bool(re.search(r'\b(?:she|her|hers|herself)\b', nar_only, re.I))

        # Unpack lead protagonist gender cleanly handling nested lists or session fields
        lead_g_canon = ""
        if isinstance(session, dict) and session.get("lead_character_gender"):
            lead_g_canon = str(session["lead_character_gender"]).strip().lower()
        if not lead_g_canon and party:
            p0 = party[0]
            if isinstance(p0, (list, tuple)) and p0:
                p0 = p0[0]
            if isinstance(p0, dict) and p0.get("gender"):
                lead_g_canon = str(p0["gender"]).strip().lower()
        if not lead_g_canon:
            lead_g_canon = "male"

        is_lead_female = any(kw in lead_g_canon for kw in ("female", "woman", "girl", "fem"))
        is_lead_male = not is_lead_female

        # CRITICAL SAFEGUARD: If paragraph contains mixed pronouns, or if the opposite-gender pronouns
        # belong to the protagonist in third-person narrative, NEVER do a blind whole-paragraph rewrite!
        # This prevents mangling 'his ears as he stands alone in his search' -> 'her ears as she stands alone...'
        # and 'gaze lingering on him' -> 'gaze lingering on her' when female NPCs are present.
        is_mixed_discourse = has_masc_pronouns and has_fem_pronouns
        if (is_lead_male and has_masc_pronouns and female_matches) or (is_lead_female and has_fem_pronouns and male_matches):
            is_mixed_discourse = True

        if is_mixed_discourse:
            # Fall through - preserve multi-character protagonist & NPC discourse as written
            processed_paragraphs.append(para)
            continue

        # If the paragraph matches opposite gender NPCs, but active dialogue partner or existing narrative
        # already uses the partner's canon gender, do NOT do a blanket rewrite! Fall through to sentence-by-sentence.
        is_dp_conflict = False
        if active_dp_gender == "female":
            if (male_matches and not female_matches and active_dp_name not in male_matches) or re.search(r'\b(?:she|her|hers|herself)\b', nar_only, re.I):
                is_dp_conflict = True
        elif active_dp_gender == "male":
            if (female_matches and not male_matches and active_dp_name not in female_matches) or re.search(r'\b(?:he|him|his|himself)\b', nar_only, re.I):
                is_dp_conflict = True

        if male_matches and not female_matches and not is_dp_conflict:
            out_segs = []
            for s, in_q in segs:
                out_segs.append(s if in_q else _replace_pronouns_to_masculine(s))
            processed_paragraphs.append("".join(out_segs))
        elif female_matches and not male_matches and not is_dp_conflict:
            out_segs = []
            for s, in_q in segs:
                out_segs.append(s if in_q else _replace_pronouns_to_feminine(s))
            processed_paragraphs.append("".join(out_segs))
        elif not male_matches and not female_matches:
            scene_genders = set()
            npc_contributed = False
            for n in scene_npcs:
                n_nm = (n.get("name") if isinstance(n, dict) else str(n)).strip().lower()
                if n_nm in char_genders:
                    scene_genders.add(char_genders[n_nm])
                    npc_contributed = True
                elif n_nm.split() and n_nm.split()[-1] in char_genders:
                    scene_genders.add(char_genders[n_nm.split()[-1]])
                    npc_contributed = True
            for p in (party or []):
                p_c = p[0] if isinstance(p, (list, tuple)) else p
                if isinstance(p_c, dict) and p_c.get("name"):
                    p_nm = p_c["name"].strip().lower()
                    if p_nm in char_genders:
                        scene_genders.add(char_genders[p_nm])

            if not scene_genders:
                active_text_genders = {g for name, g in char_genders.items() if re.search(rf"\b{re.escape(name)}\b", text_lower)}
                if active_text_genders:
                    scene_genders = active_text_genders
                    npc_contributed = True

            # Second-person narration addresses the protagonist as "you": when no NPC anchors the
            # scene, any third-person pronoun must belong to an unnamed person or object
            # (e.g. "a man ... his eyes", "the numbers ... they are spinning"), so never rewrite.
            if not npc_contributed and re.search(r"\b(?:you|your|yours|yourself)\b", nar_only, re.I):
                processed_paragraphs.append(para)
                continue

            if scene_genders == {"male"}:
                # If paragraph contains explicit feminine markers (girl, woman, she, her, etc.)
                # that were not matched to male characters, preserve it to prevent misgendering unnamed/emergent female NPCs
                if re.search(r'\b(?:girl|woman|female|lady|sister|mother|daughter|she|her|hers|herself)\b', para, re.I):
                    processed_paragraphs.append(para)
                    continue
                out_segs = []
                for s, in_q in segs:
                    out_segs.append(s if in_q else _rewrite_unanchored_segment(s, _replace_pronouns_to_masculine, npc_contributed))
                processed_paragraphs.append("".join(out_segs))
            elif scene_genders == {"female"}:
                # If paragraph contains explicit masculine markers (boy, man, he, him, etc.)
                # that were not matched to female characters, preserve it to prevent misgendering unnamed/emergent male NPCs
                if re.search(r'\b(?:boy|man|male|guy|brother|father|son|he|him|his|himself)\b', para, re.I):
                    processed_paragraphs.append(para)
                    continue
                out_segs = []
                for s, in_q in segs:
                    out_segs.append(s if in_q else _rewrite_unanchored_segment(s, _replace_pronouns_to_feminine, npc_contributed))
                processed_paragraphs.append("".join(out_segs))
            else:
                processed_paragraphs.append(para)
        else:
            sentences = _split_into_sentences(para)
            proc_sentences = []
            current_subj_gender = None

            for sent in sentences:
                sent_segs = _clean_quotes_and_split(sent)
                sent_nar = " ".join(s for s, in_q in sent_segs if not in_q).strip()
                sent_lower = sent_nar.lower()

                s_male = any(re.search(rf"\b{re.escape(name)}\b", sent_lower) for name, g in char_genders.items() if g == "male")
                s_female = any(re.search(rf"\b{re.escape(name)}\b", sent_lower) for name, g in char_genders.items() if g == "female")

                # If active dialogue partner is female and this sentence already has feminine pronouns,
                # do not let a male name mentioned in an object/prepositional role flip the pronoun
                if s_male and not s_female and active_dp_gender == "female" and re.search(r'\b(?:she|her|hers|herself)\b', sent_nar, re.I):
                    s_male = False
                elif s_female and not s_male and active_dp_gender == "male" and re.search(r'\b(?:he|him|his|himself)\b', sent_nar, re.I):
                    s_female = False

                if s_male and not s_female:
                    current_subj_gender = "male"
                elif s_female and not s_male:
                    current_subj_gender = "female"

                out_segs = []
                for s, in_q in sent_segs:
                    if in_q:
                        out_segs.append(s)
                    elif current_subj_gender == "male":
                        out_segs.append(_replace_pronouns_to_masculine(s))
                    elif current_subj_gender == "female":
                        out_segs.append(_replace_pronouns_to_feminine(s))
                    else:
                        out_segs.append(s)
                proc_sentences.append("".join(out_segs))
            processed_paragraphs.append("".join(proc_sentences))

    return "\n\n".join(processed_paragraphs)


_DLG_MALE_RULES = tuple(
    (re.compile(pat, re.IGNORECASE), repl)
    for pat, repl in (
        (r"\b(what (?:exactly )?(?:are you|do you|you're) looking for in a\s+)(?:guy|man|boy|dude)\b", r"\g<1>girl"),
        (r"\b(what (?:kind|type|sort) of )(?:guy|man|boy|dude)(\s+(?:are you|do you|you're) looking for)\b", r"\g<1>girl\g<2>"),
        (r"\b(what (?:kind|type|sort) of )(?:guys|men)(\s+(?:are you|do you|you're) (?:looking for|into|attracted to|interested in))\b", r"\g<1>girls\g<2>"),
        (r"\b(interested in a )(?:guy|man|boy|dude)\b", r"\g<1>girl"),
        (r"\b(looking for a )(?:guy|man|boy|dude)\b", r"\g<1>girl"),
    )
)
_DLG_FEMALE_RULES = tuple(
    (re.compile(pat, re.IGNORECASE), repl)
    for pat, repl in (
        (r"\b(what (?:exactly )?(?:are you|do you|you're) looking for in a\s+)(?:girl|woman|lady)\b", r"\g<1>guy"),
        (r"\b(what (?:kind|type|sort) of )(?:girl|woman|lady)(\s+(?:are you|do you|you're) looking for)\b", r"\g<1>guy\g<2>"),
        (r"\b(what (?:kind|type|sort) of )(?:girls|women)(\s+(?:are you|do you|you're) (?:looking for|into|attracted to|interested in))\b", r"\g<1>guys\g<2>"),
        (r"\b(interested in a )(?:girl|woman|lady)\b", r"\g<1>guy"),
        (r"\b(looking for a )(?:girl|woman|lady)\b", r"\g<1>guy"),
    )
)
_DLG_VIRGIN_RULES = tuple(
    (re.compile(pat, re.IGNORECASE), repl)
    for pat, repl in (
        (r"\b(?:I['’]ve had |I have )?plenty of practice balancing (?:them|guys|men|suitors) on my schedule(?:[—–\s-]+though most of them break under the pressure)?\.?", "I don't waste time on guys who can't keep up with me—most people break under my standards anyway."),
        (r"\bbalancing (?:them|guys|men|suitors) on my schedule\b", "making time for people who can't meet my standards"),
        (r"\bmost (?:guys|of them|suitors) break under the pressure\b", "most people can't keep up with my standards anyway"),
        (r"\b(?:make(?:s)? me want to )?strangle (?:them|guys|men|suitors) for being boring\b", "actually catches my interest and can keep up with me"),
        (r"\b(?:all )?my (?:ex-boyfriends|past boyfriends|past suitors|former suitors)\b", "people who've tried to approach me"),
        (r"\b(?:all )?my exes\b", "anyone who's tried to pursue me"),
        (r"\b(?:the )?guys I['’]ve dated\b", "the guys who've tried to catch my interest"),
        (r"\bI(?:['’]ve| have) dated (?:plenty|a lot|many|dozens)\b", "I've had plenty of admirers"),
        (r"\bI(?:['’]ve| have) had (?:plenty of|many|a lot of) (?:boyfriends|suitors|lovers)\b", "I've had plenty of people try their luck"),
    )
)
_DLG_COMMANDO_RULES = tuple(
    (re.compile(pat, re.IGNORECASE), repl)
    for pat, repl in (
        (r"\b(?:peel(?:ed|s|ing)?|pull(?:ed|s|ing)?|slid(?:e|ing|es)?|tug(?:ged|s|ging)?|hook(?:ed|s|ing)?)\s+(?:back\s+|aside\s+|down\s+)?(?:the\s+)?(?:damp\s+|soaked\s+|thin\s+|silk\s+|lace\s+|cotton\s+)?fabric\s+of\s+her\s+(?:soaked\s+|damp\s+|lace\s+|silk\s+)?panties(?:\s+from\s+between\s+her\s+(?:swollen\s+)?(?:lips|folds))?", "parted the hem of her skirt to reveal she was completely bare underneath, exposing her damp, swollen folds"),
        (r"\b(?:with\s+a\s+(?:soft\s+|sharp\s+|gentle\s+)?snap(?:\s+of\s+(?:elastic|fabric))?\s+against\s+her\s+thigh)\b", "as her bare skin flushed against the cool air"),
        (r"\b(?:peel(?:ed|s|ing)?|pull(?:ed|s|ing)?|slid(?:e|ing|es)?|tug(?:ged|s|ging)?|push(?:ed|es|ing)?)\s+(?:aside\s+|back\s+|down\s+|off\s+)(?:her|the)\s+(?:soaked\s+|damp\s+|lace\s+|silk\s+|white\s+|black\s+|pink\s+)?panties(?:\s+(?:aside|to the side))?\b", "lifted her skirt to reveal she was completely bare underneath"),
        (r"\b(?:the\s+)?(?:damp\s+|soaked\s+|thin\s+|silk\s+|lace\s+)?fabric\s+of\s+her\s+panties\b", "her damp, bare intimacy"),
        (r"(?<!no\s)(?<!not\s)(?<!without\s)\bher\s+(?:soaked|damp|wet|lace|pink|silk)\s+panties\b", "her bare, exposed folds"),
        (r"(?<!no\s)(?<!not\s)(?<!without\s)\bunderneath\s+her\s+skirt(?:,\s*|\s+)her\s+panties\b", "underneath her skirt, she wore nothing at all"),
    )
)
_DLG_BRALESS_RULES = tuple(
    (re.compile(pat, re.IGNORECASE), repl)
    for pat, repl in (
        (r"\b(?:unhook(?:ed|s|ing)?|unfasten(?:ed|s|ing)?|unclasp(?:ed|s|ing)?)\s+(?:the\s+)?(?:clasp\s+of\s+)?her\s+bra\b", "loosened her top to reveal her bare breasts"),
        (r"\b(?:the\s+)?fabric\s+of\s+her\s+bra\b", "the fabric of her top"),
    )
)


def sanitize_dialogue_canon_and_attraction_integrity(
    text: str,
    session: dict | None = None,
    result: dict | None = None,
    actions: list | None = None,
    party: list | None = None,
) -> str:
    """
    Deterministic pipeline guard that intercepts and sanitizes:
    1. Protagonist Gender & Attraction Inversions:
       Ensures that when NPCs flirt, tease, or ask the protagonist what they are looking for,
       the inquiry aligns with the protagonist's canonical gender (e.g. female NPCs asking a male player
       'what are you looking for in a girl/woman/partner', never in a 'guy/man').
    2. Canon Virginity & Zero-Ex Romance/Dating History Integrity:
       Ensures that an NPC who is canonically a virgin with zero ex-partners (empty ex_partners in romance relations)
       never boasts of past suitors, past boyfriends, or 'balancing suitors/guys on their schedule',
       sanitizing fabricated claims while preserving their authentic voice and confidence.
    """
    if not text or not isinstance(text, str):
        return text

    # --- 1. PROTAGONIST GENDER & ATTRACTION TARGET INTEGRITY ---
    lead_char = party[0][0] if party and isinstance(party[0], (tuple, list)) else (party[0] if party and isinstance(party[0], dict) else None)
    if not lead_char and actions and isinstance(actions[0], dict) and isinstance(actions[0].get("char"), dict):
        lead_char = actions[0]["char"]
    if not lead_char and isinstance(session, dict):
        uid = session.get("host_user_id") or session.get("user_id")
        if uid:
            try:
                import db
                lead_char = db.get_character(uid)
            except Exception:
                pass

    pl_gen = str(lead_char.get("gender") if isinstance(lead_char, dict) else "male").strip().lower()
    is_pl_male = ("male" in pl_gen or "man" in pl_gen or "boy" in pl_gen) and "female" not in pl_gen

    for attr_re, attr_repl in (_DLG_MALE_RULES if is_pl_male else _DLG_FEMALE_RULES):
        text = attr_re.sub(attr_repl, text)

    # --- 2. CANON VIRGINITY & ZERO-EX DATING HISTORY INTEGRITY ---
    dialogue_partners = []
    if isinstance(session, dict):
        dp = session.get("dialogue_partner")
        if dp:
            dialogue_partners.append(str(dp).strip())
        dps = session.get("dialogue_partners")
        if isinstance(dps, list):
            for p in dps:
                if p and str(p).strip() not in dialogue_partners:
                    dialogue_partners.append(str(p).strip())

    session_id = session.get("id") if isinstance(session, dict) else None
    if session_id and dialogue_partners:
        try:
            import db
            contacts = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False)
            for p_name in dialogue_partners:
                p_low = p_name.lower().strip()
                matched_c = next((
                    c for c in contacts
                    if c.get("name", "").lower().strip() == p_low
                    or c.get("npc_id", "").lower().strip() == p_low.replace(" ", "_")
                    or p_low in c.get("name", "").lower().strip()
                ), None)

                if matched_c:
                    appr = matched_c.get("appearance", {}) if isinstance(matched_c.get("appearance"), dict) else {}
                    prof = matched_c.get("intimate_profile", {}) if isinstance(matched_c.get("intimate_profile"), dict) else {}
                    ic_exp = str(
                        matched_c.get("intercourse_experience")
                        or prof.get("tracks", {}).get("intercourse")
                        or prof.get("predetermined_intercourse")
                        or appr.get("intercourse_experience")
                        or appr.get("predetermined_intercourse")
                        or ""
                    ).strip().lower()
                    rom = matched_c.get("relations", {}).get("romance", {}) if isinstance(matched_c.get("relations"), dict) else {}
                    ex_partners = rom.get("ex_partners") or []
                    is_virgin_no_ex = (ic_exp == "virgin" and len(ex_partners) == 0)

                    if is_virgin_no_ex:
                        for v_re, v_repl in _DLG_VIRGIN_RULES:
                            text = v_re.sub(v_repl, text)

                    # --- 3. CANON COMMANDO & BRA-LESS UNDERGARMENTS INTEGRITY ---
                    under = prof.get("undergarments", {}) if isinstance(prof.get("undergarments"), dict) else (appr.get("undergarments", {}) if isinstance(appr.get("undergarments"), dict) else {})
                    und_str = str(under.get("underwear") or prof.get("underwear") or appr.get("underwear") or "").strip().lower()
                    bra_str = str(under.get("bra") or prof.get("bra") or appr.get("bra") or "").strip().lower()
                    is_commando = any(k in und_str for k in ("none", "commando", "freeball"))
                    is_braless = any(k in bra_str for k in ("none", "bra-less", "braless", "free"))

                    if is_commando:
                        for c_re, c_repl in _DLG_COMMANDO_RULES:
                            text = c_re.sub(c_repl, text)

                    if is_braless:
                        for b_re, b_repl in _DLG_BRALESS_RULES:
                            text = b_re.sub(b_repl, text)
        except Exception:
            pass

    return text


_INTERNAL_TAG_BLOCK_RE = re.compile(
    r"\[(?P<tag>ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|CONSUMABLE_JSON|AUDITOR_NOTE)\][\s\S]*?\[/(?P=tag)\]",
    re.IGNORECASE,
)
_INTERNAL_TAG_ORPHAN_RE = re.compile(
    r"\[(?:ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|CONSUMABLE_JSON|AUDITOR_NOTE)\][^\r\n]*|\[/(?:ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|CONSUMABLE_JSON|AUDITOR_NOTE)\]",
    re.IGNORECASE,
)
_PAREN_STAT_LEAK_RE = re.compile(
    r"\(\s*(?:[^()\r\n]*?\b(?:HP|MP)\s*:\s*-?\d+\s*/\s*\d+[^()\r\n]*|DC\s*:?\s*-?\d+[^()\r\n]*)\)",
    re.IGNORECASE,
)
_BRACKET_STAT_LEAK_RE = re.compile(
    r"\[\s*(?:[^\[\]\r\n]*?\b(?:HP|MP)\s*:\s*-?\d+\s*/\s*\d+[^\[\]\r\n]*|DC\s*:?\s*-?\d+[^\[\]\r\n]*)\]",
    re.IGNORECASE,
)
_UNCLOSED_DC_LEAK_RE = re.compile(r"\(\s*DC\s*:?\s*-?\d+\b", re.IGNORECASE)
_INLINE_VITALS_LEAK_RE = re.compile(r"\b(?:HP|MP)\s*:\s*-?\d+\s*/\s*\d+\b", re.IGNORECASE)
_STAT_SPACE_COLLAPSE_RE = re.compile(r"[ \t]{2,}")
_STAT_PUNCT_SPACE_RE = re.compile(r"[ \t]+([.,;:!?])")
_STAT_EOL_SPACE_RE = re.compile(r"[ \t]+(\r?\n)")
_PAREN_TEMP_LEAK_RE = re.compile(
    r"\(\s*~?\s*-?\d+(?:\.\d+)?\s*(?:°\s*[CF]|degrees?\s+(?:Celsius|Fahrenheit|centigrade))\s*\)",
    re.IGNORECASE,
)
_INLINE_TEMP_LEAK_RE = re.compile(
    r"(?P<val>~?\s*-?\d+(?:\.\d+)?)\s*(?P<unit>°\s*[CF]|degrees?\s+(?:Celsius|Fahrenheit|centigrade))\b",
    re.IGNORECASE,
)


def _qualitative_temp_label(temp_c: float) -> str:
    """Map numeric Celsius temperature onto its catalog feel-band adjective."""
    from content.data_paths import load_calendar_weather_catalog

    bands = load_calendar_weather_catalog().get("feel_bands") or []
    rounded = round(temp_c)
    for band in bands:
        max_c = band.get("max_c")
        if max_c is None or rounded <= int(max_c):
            return str(band.get("label") or band.get("key") or "mild").lower()
    return "scorching"


def sanitize_anachronistic_temperatures(text: str, *, allow_numeric_temp: bool = True) -> str:
    """Replace or strip numeric `°C`/`°F`/Celsius temperature readings when disallowed by setting/stasis."""
    if allow_numeric_temp or not text or not isinstance(text, str):
        return text
    cleaned = _PAREN_TEMP_LEAK_RE.sub(" ", text)

    def _replace_temp(match: re.Match[str]) -> str:
        raw_num = str(match.group("val") or "").lstrip("~").strip()
        unit = str(match.group("unit") or "").lower()
        try:
            num = float(raw_num)
        except (TypeError, ValueError):
            return "mild"
        temp_c = (num - 32.0) * 5.0 / 9.0 if "f" in unit else num
        return _qualitative_temp_label(temp_c)

    cleaned = _INLINE_TEMP_LEAK_RE.sub(_replace_temp, cleaned)
    cleaned = _STAT_SPACE_COLLAPSE_RE.sub(" ", cleaned)
    cleaned = _STAT_PUNCT_SPACE_RE.sub(r"\1", cleaned)
    cleaned = _STAT_EOL_SPACE_RE.sub(r"\1", cleaned)
    return cleaned.strip()


def sanitize_internal_tags_and_raw_stats(text: str) -> str:
    """Strip leaked internal JSON/audit tags and raw HP/MP/DC tokens from player-facing text."""
    if not text or not isinstance(text, str):
        return text
    cleaned = _INTERNAL_TAG_BLOCK_RE.sub(" ", text)
    cleaned = _INTERNAL_TAG_ORPHAN_RE.sub(" ", cleaned)
    cleaned = _PAREN_STAT_LEAK_RE.sub(" ", cleaned)
    cleaned = _BRACKET_STAT_LEAK_RE.sub(" ", cleaned)
    cleaned = _UNCLOSED_DC_LEAK_RE.sub(" ", cleaned)
    cleaned = _INLINE_VITALS_LEAK_RE.sub(" ", cleaned)
    cleaned = _STAT_SPACE_COLLAPSE_RE.sub(" ", cleaned)
    cleaned = _STAT_PUNCT_SPACE_RE.sub(r"\1", cleaned)
    cleaned = _STAT_EOL_SPACE_RE.sub(r"\1", cleaned)
    return cleaned.strip()


_OVERLAP_PUNCT_RE = re.compile(r"[^\w\s]")
_OVERLAP_SENT_SPLIT_RE = re.compile(r"[.!?\n。！？]+")
_OVERLAP_PARA_SPLIT_RE = re.compile(r"\n\s*\n")

_OFF_QUOTE_LATIN_VERBS = (
    "said|says|say|asked|asks|ask|whispered|whispers|whisper|"
    "replied|replies|reply|muttered|mutters|mutter|shouted|shouts|shout|"
    "yelled|yells|yell|murmured|murmurs|murmur|answered|answers|answer|"
    "called|calls|call|snapped|snaps|snap|hissed|hisses|hiss|"
    "exclaimed|exclaims|exclaim|sighed|sighs|sigh|groaned|groans|groan|"
    "powiedział|powiedziała|odpowiedział|odpowiedziała|zapytał|zapytała|"
    "spytał|spytała|szepnął|szepnęła|wyszeptał|wyszeptała|"
    "mruknął|mruknęła|krzyknął|krzyknęła|zawołał|zawołała|warknął|warknęła|rzekł|rzekła|"
    "kata|katanya|berkata|tanya|tanyanya|bertanya|bisik|bisiknya|berbisik|"
    "jawab|jawabnya|menjawab|jerit|jeritnya|menjerit|gumam|gumamnya|bergumam|ujar|ujarnya|"
    "sagte|sagt|fragte|fragt|flüsterte|flüstert|antwortete|antwortet|"
    "murmelte|murmelt|rief|ruft|schrie|schreit|zischte|zischt|brummte|brummt|entgegnete|meinte"
)
_OFF_QUOTE_AUXILIARIES = (
    "is|am|are|was|were|be|been|being|has|have|had|"
    "will|would|could|should|might|may|can|must|do|did|does|"
    "jest|są|był|była|było|byli|były|został|została|zostało|będzie|"
    "ist|sind|war|waren|wird|werden|wurde|wurden|worden|hat|haben|hatte|hatten|sein|"
    "telah|sudah|sedang|pernah|adalah|merupakan"
)
_OFF_QUOTE_CJK_VERBS = "说道|问道|低声说|轻声说|小声说|回道|回答|喊道|叫道|喃喃|叹道|说|问|低声|轻声|小声"
_OFF_QUOTE_PRE_RE = re.compile(
    rf"(?:\b(?:{_OFF_QUOTE_LATIN_VERBS})\b(?:\s+(?:him|her|them|me|us|you|mu|jej|go|nya|ihm|ihr))?|(?:{_OFF_QUOTE_CJK_VERBS}))\s*[,:：\-—]?\s*$",
    re.IGNORECASE,
)
_OFF_QUOTE_POST_RE = re.compile(
    rf"^\s*[,—\-]?\s*(?:"
    rf"(?:(?!\b(?:{_OFF_QUOTE_AUXILIARIES})\b)\w+\s+){{1,2}}\b(?:{_OFF_QUOTE_LATIN_VERBS})\b"
    rf"|\b(?:{_OFF_QUOTE_LATIN_VERBS})\b(?!\s+(?:to|be|for|by|as|out\s+to)\b)"
    rf"|[^\s。，！？\.\,\!\?]{{0,4}}(?:{_OFF_QUOTE_CJK_VERBS})"
    rf")",
    re.IGNORECASE,
)
_OFF_QUOTE_SPAN_RE = re.compile(r'["“]([^"”\n]+)["”]|「([^」\n]+)」|『([^』\n]+)』')
_OFF_QUOTE_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
_OFF_QUOTE_LATIN_END_PUNCT_RE = re.compile(r"[.!?…,—]\s*$")
_OFF_QUOTE_EA_END_PUNCT_RE = re.compile(r"[。！？…—，.!?]\s*$")


def sanitize_outcome_next_overlap(outcome_narrative: str, next_narrative: str) -> str:
    """Drop leading next_narrative paragraphs that >=70% repeat outcome_narrative, never emptying a sole paragraph."""
    if not outcome_narrative or not next_narrative:
        return next_narrative
    if not isinstance(outcome_narrative, str) or not isinstance(next_narrative, str):
        return next_narrative

    def _norm(val: str) -> str:
        return re.sub(r"\s+", " ", _OVERLAP_PUNCT_RE.sub("", val.lower())).strip()

    out_norm = _norm(outcome_narrative)
    out_sents = {
        s for s in (_norm(raw_s) for raw_s in _OVERLAP_SENT_SPLIT_RE.split(outcome_narrative))
        if len(s) >= 20
    }
    if not out_sents and len(out_norm) < 20:
        return next_narrative

    remaining = [p.strip() for p in _OVERLAP_PARA_SPLIT_RE.split(next_narrative) if p.strip()]
    if len(remaining) <= 1:
        return next_narrative

    dropped = 0
    while len(remaining) > 1:
        lead = remaining[0]
        lead_sents = [
            s for s in (_norm(raw_s) for raw_s in _OVERLAP_SENT_SPLIT_RE.split(lead))
            if len(s) >= 20
        ]
        if not lead_sents:
            break
        matches = sum(1 for s in lead_sents if s in out_sents or s in out_norm)
        overlap = matches / len(lead_sents)
        if overlap >= 0.70:
            remaining.pop(0)
            dropped += 1
        else:
            break

    return "\n\n".join(remaining) if dropped else next_narrative


def sanitize_dialogue_off_quotes(text: str) -> str:
    """Conservatively strip surrounding quote marks from spoken dialogue when dialogue_mode == 'off', preserving short titles/signs."""
    if not text or not isinstance(text, str):
        return text

    def _replace_quote(match: re.Match[str]) -> str:
        inner_double, inner_ea1, inner_ea2 = match.group(1), match.group(2), match.group(3)
        is_east_asian = inner_ea1 is not None or inner_ea2 is not None
        inner = inner_ea1 if inner_ea1 is not None else (inner_ea2 if inner_ea2 is not None else (inner_double or ""))
        stripped = inner.strip()
        if not stripped:
            return match.group(0)

        before = text[max(0, match.start() - 40):match.start()]
        after = text[match.end():min(len(text), match.end() + 40)]
        pre_match = bool(_OFF_QUOTE_PRE_RE.search(before))
        post_match = bool(_OFF_QUOTE_POST_RE.match(after))

        has_cjk = is_east_asian or bool(_OFF_QUOTE_CJK_CHAR_RE.search(stripped))
        if has_cjk:
            char_count = len(re.sub(r"\s+", "", stripped))
            adjacent_verb = pre_match or post_match
            looks_spoken = (char_count >= 4 and bool(_OFF_QUOTE_EA_END_PUNCT_RE.search(stripped))) or adjacent_verb
        else:
            word_count = len(stripped.split())
            has_end_punct = bool(_OFF_QUOTE_LATIN_END_PUNCT_RE.search(stripped))
            has_post_sep = bool(re.match(r"^\s*[,—\-]", after))
            post_spoken = post_match and (has_end_punct or has_post_sep or word_count > 3)
            adjacent_verb = pre_match or post_spoken
            looks_spoken = (word_count >= 4 and has_end_punct) or adjacent_verb

        return inner if looks_spoken else match.group(0)

    return _OFF_QUOTE_SPAN_RE.sub(_replace_quote, text)


def sanitize_narrator_prose(
    result: dict,
    session: dict | None = None,
    party: list | None = None,
    actions: list | None = None,
    present_npcs: list | None = None,
) -> dict:
    """
    Consolidated <1ms single-pass prose guard for narrator outputs.
    Applies all 7 deterministic prose sanitizers once across `outcome_narrative`,
    `next_narrative`, and `narrative` (if present).
    """
    if not isinstance(result, dict):
        return result
    from contextlib import nullcontext
    import db
    sid = session.get("id") if isinstance(session, dict) else None
    with (db.ReadUnitOfWork() if sid else nullcontext()):
        return _sanitize_narrator_prose_impl(
            result,
            session=session,
            party=party,
            actions=actions,
            present_npcs=present_npcs,
        )


def _sanitize_narrator_prose_impl(
    result: dict,
    session: dict | None = None,
    party: list | None = None,
    actions: list | None = None,
    present_npcs: list | None = None,
) -> dict:
    if not isinstance(result, dict):
        return result

    sess = dict(session) if isinstance(session, dict) else {}
    if result.get("location"):
        sess["current_location"] = result["location"]
    if present_npcs is not None:
        sess["current_npcs"] = present_npcs
    elif result.get("npcs_present") is not None:
        sess["current_npcs"] = result["npcs_present"]
    if result.get("dialogue_partners") is not None:
        sess["dialogue_partners"] = result["dialogue_partners"]
    if result.get("dialogue_partner") is not None:
        sess["dialogue_partner"] = result["dialogue_partner"]

    act_label = ""
    if actions and isinstance(actions, list) and actions[0]:
        act_label = actions[0].get("label", "") if isinstance(actions[0], dict) else str(actions[0])

    lead_char_name = "You"
    lead_char_obj: dict = {}
    if party and isinstance(party, list) and party[0]:
        lead_c = party[0][0] if isinstance(party[0], (tuple, list)) else party[0]
        if isinstance(lead_c, dict):
            lead_char_obj = lead_c
            if lead_c.get("name"):
                lead_char_name = str(lead_c["name"])
    elif actions and isinstance(actions, list) and isinstance(actions[0], dict) and isinstance(actions[0].get("char"), dict):
        lead_char_obj = actions[0]["char"]
        lead_char_name = str(actions[0]["char"].get("name") or "You")

    _hier_lang = str(sess.get("narration_language") or sess.get("language") or "en")
    _hier_is_breach = bool(
        sess.get("_etiquette_breach_turn")
        or (result.get("_pre_turn_social") or {}).get("etiquette_breach_turn")
        or any(
            isinstance(a, dict) and (a.get("_etiquette_eval") or {}).get("verdict") == "breach"
            for a in (actions or [])
        )
    )
    _hier_protocols: list = list(sess.get("_active_dialogue_protocols") or [])
    if not _hier_protocols and isinstance(sess.get("_room_hierarchy_cache"), dict):
        _p2n_map = (sess["_room_hierarchy_cache"].get("player_to_npc_protocols") or {})
        if isinstance(_p2n_map, dict):
            _hier_protocols.extend(_p2n_map.values())
    if not _hier_protocols and isinstance(sess.get("current_npcs"), list) and not _hier_is_breach:
        try:
            from mechanics.social.factions.hierarchy import resolve_deference_protocol as _kw_resolve_proto
            _kw_factions = sess.get("_cached_factions")
            _kw_loc = str(sess.get("current_location") or "")
            _kw_lead_low = str(lead_char_name or "").strip().lower()
            _kw_room: list = [n for n in sess["current_npcs"] if isinstance(n, dict) and n.get("name")]
            for _kw_pc in list(sess.get("party_npcs") or []) + list(party or []):
                _kw_pc_obj = _kw_pc[0] if isinstance(_kw_pc, (tuple, list)) and _kw_pc else _kw_pc
                if isinstance(_kw_pc_obj, dict) and str(_kw_pc_obj.get("name") or "").strip().lower() not in ("", _kw_lead_low):
                    _kw_room.append({"name": str(_kw_pc_obj["name"])})
            for _kn in sess["current_npcs"]:
                if isinstance(_kn, dict) and _kn.get("name"):
                    _kn_low = str(_kn["name"]).strip().lower()
                    _kw_bys = [b for b in _kw_room if str(b.get("name") or "").strip().lower() != _kn_low]
                    _kw_rel = {"affinity": _kn.get("affinity") or _kn.get("relationship_score") or 0, "track": _kn.get("track") or "", "status": _kn.get("relationship") or _kn.get("relationship_status") or ""}
                    _kp = _kw_resolve_proto(
                        lead_char_obj or {"name": lead_char_name},
                        _kn,
                        session=sess,
                        factions=_kw_factions,
                        location=_kw_loc,
                        is_private=not _kw_bys, bystanders=_kw_bys, relationship=_kw_rel,
                        language=_hier_lang,
                        narrative_style=str(sess.get("narrative_style") or ""),
                        is_speaker_player=True,
                        is_target_player=False,
                    )
                    if _kp.mode != "peer_casual":
                        _hier_protocols.append(_kp)
                    else:
                        _kp_rev = _kw_resolve_proto(
                            _kn,
                            lead_char_obj or {"name": lead_char_name},
                            session=sess,
                            factions=_kw_factions,
                            location=_kw_loc,
                            is_private=not _kw_bys, bystanders=_kw_bys, relationship=_kw_rel,
                            language=_hier_lang,
                            narrative_style=str(sess.get("narrative_style") or ""),
                            is_speaker_player=False,
                            is_target_player=True,
                        )
                        if _kp_rev.is_reverse:
                            _hier_protocols.append(_kp_rev)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    _hier_violations: list[dict] = []
    _allow_numeric_temp = True
    _sess_stasis = bool(
        (sess.get("calendar") or {}).get("is_temporal_stasis")
        if isinstance(sess.get("calendar"), dict)
        else False
    )
    if _sess_stasis:
        _allow_numeric_temp = False
    if _sess_stasis:
        _allow_numeric_temp = False
    elif sess.get("scenario"):
        from mechanics.world.calendar import should_show_numeric_temp

        _temp_realm_id = str(
            (sess.get("realm_hud") or {}).get("realm_id")
            if isinstance(sess.get("realm_hud"), dict)
            else ""
        ) or str(sess.get("active_realm_id") or "")
        _allow_numeric_temp = bool(
            should_show_numeric_temp(str(sess["scenario"]), realm_id=_temp_realm_id)
        )

    from game_engine.prompts.narration_contract import resolve_style_and_pacing
    _is_dialogue_off = resolve_style_and_pacing(sess)[2] == "off"

    def _clean_field(text: str, is_next: bool) -> str:
        if not text or not isinstance(text, str):
            return text
        if _is_dialogue_off:
            text = sanitize_dialogue_off_quotes(text)
        text = sanitize_internal_tags_and_raw_stats(text)
        text = sanitize_anachronistic_temperatures(text, allow_numeric_temp=_allow_numeric_temp)
        text = sanitize_comparative_cliches(text)
        text = sanitize_meta_objective_leaks(text)
        text = sanitize_auditor_meta_leaks(text)
        text = sanitize_narrative_context_echo(
            text,
            sess,
            action_label="" if is_next else act_label,
            character_name=lead_char_name,
            is_next_narrative=is_next,
        )
        text = sanitize_absent_npc_hallucinations(
            text, sess, result=result, actions=actions, party=party
        )
        text = sanitize_npc_pronoun_consistency(
            text, session=sess, result=result, actions=actions, party=party
        )
        text = sanitize_dialogue_canon_and_attraction_integrity(
            text, session=sess, result=result, actions=actions, party=party
        )
        if _hier_protocols and not _hier_is_breach:
            from mechanics.social.factions.hierarchy import audit_and_guard_hierarchy_quotes
            text, _f_viols = audit_and_guard_hierarchy_quotes(
                text,
                _hier_protocols,
                language=_hier_lang,
                is_etiquette_breach_turn=_hier_is_breach,
            )
            if _f_viols:
                _hier_violations.extend(_f_viols)
        return text

    if result.get("scene_title") and isinstance(result["scene_title"], str):
        result["scene_title"] = sanitize_internal_tags_and_raw_stats(result["scene_title"])

    if result.get("outcome_narrative"):
        result["outcome_narrative"] = _clean_field(result["outcome_narrative"], is_next=False)
        sess["narrative"] = result["outcome_narrative"]

    if result.get("next_narrative"):
        result["next_narrative"] = _clean_field(result["next_narrative"], is_next=True)

    if result.get("outcome_narrative") and result.get("next_narrative"):
        result["next_narrative"] = sanitize_outcome_next_overlap(
            result["outcome_narrative"],
            result["next_narrative"],
        )

    if result.get("narrative"):
        result["narrative"] = _clean_field(result["narrative"], is_next=True)

    if _hier_violations:
        result["_hierarchy_audit_violations"] = _hier_violations

    return result


_ANATOMY_SPECIES_SYNONYMS: dict[str, str] = {
    "fox": "fox",
    "kitsune": "fox",
    "vulpine": "fox",
    "cat": "cat",
    "feline": "cat",
    "kitty": "cat",
    "neko": "cat",
    "wolf": "wolf",
    "lupine": "wolf",
    "canid": "canine",
    "canine": "canine",
    "bunny": "rabbit",
    "rabbit": "rabbit",
    "bear": "bear",
    "tiger": "tiger",
    "lion": "lion",
    "cheetah": "cheetah",
    "fennec": "fennec",
    "mouse": "mouse",
    "rat": "mouse",
    "bird": "bird",
    "avian": "bird",
    "owl": "bird",
    "raven": "bird",
    "crow": "bird",
    "eagle": "bird",
    "hawk": "bird",
    "falcon": "bird",
    "reptile": "reptile",
    "lizard": "reptile",
    "snake": "reptile",
    "dragon": "dragon",
}

_ANATOMY_BODY_PART_RE = re.compile(
    r"\b(fox|kitsune|vulpine|cat|feline|kitty|neko|wolf|lupine|canid|canine|bunny|rabbit|bear|tiger|lion|cheetah|fennec|mouse|rat|bird|avian|owl|raven|crow|eagle|hawk|falcon|reptile|lizard|snake|dragon)"
    r"(?:\s*-\s*(?:ears?|ear\s+tips?|ear\s+base|tails?|muzzles?|snouts?|paws?|beaks?|wings?|feathers?|scales?|beastfolk|kin)"
    r"|\s+(?:ears?|ear\s+tips?|ear\s+base|tails?|muzzles?|snouts?|paws?|beaks?|wings?|feathers?|scales?))\b",
    re.IGNORECASE,
)
_ANATOMY_NEGATION_RE = re.compile(
    r"(?:\b(?:no|not|never|unlike|without|zero)\s+|\brather\s+than\s+|\binstead\s+of\s+)$",
    re.IGNORECASE,
)
_CLOTHING_MATERIAL_PREFIX_RE = re.compile(
    r"(?:\b(?:faux|lined|trimmed|trim|collar|coat|jacket|hood|parka|cloak|rug|cape|boot|scarf|gloves?)\s+)$",
    re.IGNORECASE,
)

_AVIAN_FORBIDDEN_RE = re.compile(
    r"\b(?:paws?|muzzles?|snouts?|fur|furred|furry|whiskers?|canine|lupine|vulpine|feline|"
    r"fox(?:-?beastfolk)?|wolf|cat|ears?\s+(?:pinned|flat|flattened|swivel(?:s|ed|ing)?|twitch(?:es|ed|ing)?|perk(?:s|ed|ing)?)|"
    r"bushy\s+tail|furry\s+tail|wagging\s+tail)\b",
    re.IGNORECASE,
)
_REPTILE_FORBIDDEN_RE = re.compile(
    r"\b(?:paws?|fur|furred|furry|whiskers?|beaks?|feathers?|feathered|mammal\s+ears|"
    r"ears?\s+(?:pinned|flat|flattened|swivel(?:s|ed|ing)?|twitch(?:es|ed|ing)?))\b",
    re.IGNORECASE,
)
_CANINE_FORBIDDEN_RE = re.compile(
    r"\b(?:beaks?|feathers?|feathered|feline|cat-?like|scales?|scaly)\b",
    re.IGNORECASE,
)
_FELINE_FORBIDDEN_RE = re.compile(
    r"\b(?:beaks?|feathers?|feathered|canid|canine|lupine|vulpine|snouts?|dog-?like|wolf-?like|fox-?like)\b",
    re.IGNORECASE,
)
_HUMAN_FORBIDDEN_RE = re.compile(
    r"\b(?:paws?|muzzles?|snouts?|whiskers?|beaks?|animal\s+ears|wagging\s+tail)\b",
    re.IGNORECASE,
)


def format_species_anatomy_guardrail(race: Any, desc: str = "") -> str:
    """Return a concise positive-only prompt guardrail naming canonical anatomy for *race*."""
    race_str = str(race or "").strip()
    if not race_str:
        return ""
    r_low = f"{race_str} {desc}".lower()
    if any(k in r_low for k in ("bird", "avian", "owl", "raven", "crow", "eagle", "hawk", "falcon", "sparrow")):
        return "feathers, beak, wings, talons (avian anatomy only)"
    if any(k in r_low for k in ("fox", "kitsune", "vulpine", "wolf", "lupine", "canine", "canid", "fennec", "jackal", "hound")):
        return "canid ears, snout/muzzle, bushy tail"
    if any(k in r_low for k in ("cat", "feline", "neko", "tiger", "lion", "cheetah", "panther", "lynx")):
        return "short feline nose/mouth, pointed cat ears, slender tail, claws"
    if any(k in r_low for k in ("rabbit", "bunny", "lagomorph", "hare")):
        return "long rabbit ears, cotton puff tail"
    if any(k in r_low for k in ("bear", "ursine")):
        return "round bear ears, broad claws"
    if any(k in r_low for k in ("reptile", "lizard", "snake", "serpent", "kobold")):
        return "scales, slit pupils"
    if "dragon" in r_low:
        return "scales, horns, wings"
    if "human" in r_low and "beast" not in r_low and "furry" not in r_low:
        return "human anatomy only"
    return ""


def _classify_actor_anatomy_family(race: str, desc: str = "") -> str:
    from mechanics.characters.persona import get_species_key_from_race, is_beast_race

    r_low = str(race or "").strip().lower()
    if not r_low:
        return ""
    if any(k in r_low for k in ("bird", "avian", "owl", "raven", "crow", "eagle", "hawk", "falcon", "sparrow")):
        return "avian"
    if any(k in r_low for k in ("reptile", "lizard", "snake", "serpent", "kobold", "dragon")):
        return "reptile"
    if "human" in r_low and not is_beast_race(r_low):
        return "human"
    if is_beast_race(race):
        spec = get_species_key_from_race(race, desc=desc)
        spec_low = str(spec or r_low).lower()
        if any(k in spec_low for k in ("bird", "avian")):
            return "avian"
        if any(k in spec_low for k in ("reptile", "lizard", "snake", "dragon")):
            return "reptile"
        if any(k in spec_low for k in ("cat", "feline", "tiger", "lion", "cheetah")):
            return "feline"
        if any(k in spec_low for k in ("fox", "wolf", "fennec", "canine", "lupine", "vulpine")):
            return "canine"
        return _ANATOMY_SPECIES_SYNONYMS.get(spec_low, spec_low)
    return ""


_UNNAMED_ROLE_SUBJECT_RE = re.compile(
    r"\b(?:vendor|merchant|shopkeeper|clerk|barista|bartender|waitress|waiter|guard|sentry|"
    r"volunteer|student|pedestrian|passerby|bystander|patron|customer|stranger|figure|"
    r"runner|courier|mechanic|technician|worker|nurse|doctor|cleaner|janitor|receptionist|"
    r"driver|officer|soldier|bandit|thug|traveller|traveler|villager|farmer|baker|blacksmith|"
    r"innkeeper|performer|musician|broker|fixer)\b",
    re.IGNORECASE,
)


def _actor_pronoun_matches(sent: str, gender: str) -> bool:
    """Return True when a sentence uses 3rd-person pronouns consistent with *gender*."""
    g_low = str(gender or "").strip().lower()
    has_fem = bool(re.search(r"\b(?:she|her|hers|herself)\b", sent, re.IGNORECASE))
    has_masc = bool(re.search(r"\b(?:he|him|his|himself)\b", sent, re.IGNORECASE))
    has_neut = bool(re.search(r"\b(?:they|them|their|theirs|themselves)\b", sent, re.IGNORECASE))
    if not (has_fem or has_masc or has_neut):
        return False
    if "female" in g_low or "woman" in g_low or "girl" in g_low:
        return has_fem
    if "male" in g_low or "man" in g_low or "boy" in g_low:
        return has_masc
    if "non" in g_low or "enby" in g_low or "neutral" in g_low:
        return has_neut
    return has_fem or has_masc or has_neut


def detect_beastfolk_anatomy_mismatch(
    prose: str,
    present_npcs: list | None = None,
    party: list | None = None,
    *,
    dialogue_partners: list[str] | None = None,
) -> list[str]:
    """
    Detect explicit animal species ear/tail/muzzle/paw mentions in narration prose
    that do not match canonical beastfolk/half-beast species present in the scene,
    plus sentence-level per-actor anatomical attribution mismatches (e.g. Bird Beastfolk given paws/fur).
    """
    if not prose or not isinstance(prose, str):
        return []

    from mechanics.characters.persona import get_species_key_from_race, is_beast_race

    present_species: set[str] = set()
    actors: list[dict] = []
    if party:
        for item in party:
            char = item[0] if isinstance(item, (tuple, list)) and item else item
            if isinstance(char, dict):
                actors.append(char)
    if present_npcs:
        for npc in present_npcs:
            if isinstance(npc, dict):
                actors.append(npc)

    actor_anatomy: list[tuple[str, re.Pattern, str, str, str]] = []
    for act in actors:
        basic = act.get("basic_info") if isinstance(act.get("basic_info"), dict) else {}
        race = str(act.get("race") or basic.get("race") or "").strip()
        if not race:
            continue
        app = act.get("appearance") if isinstance(act.get("appearance"), dict) else {}
        desc_joined = " ".join([
            str(app.get("distinctive_features") or ""),
            str(act.get("description") or ""),
        ])
        if is_beast_race(race):
            spec = get_species_key_from_race(race, desc=desc_joined)
            if spec:
                canon_spec = _ANATOMY_SPECIES_SYNONYMS.get(spec.lower(), spec.lower())
                present_species.add(canon_spec)
        fam = _classify_actor_anatomy_family(race, desc=desc_joined)
        nm = str(act.get("name") or "").strip()
        gender = str(act.get("gender") or basic.get("gender") or app.get("gender") or "").strip()
        if fam and nm:
            toks = [re.escape(nm)]
            first = nm.split()[0]
            if len(first) >= 3 and first.lower() != nm.lower():
                toks.append(re.escape(first))
            nm_re = re.compile(r"\b(?:" + "|".join(toks) + r")(?:'s|’s)?\b", re.IGNORECASE)
            actor_anatomy.append((nm, nm_re, fam, race, gender))

    plain_prose = re.sub(r"<[^>]+>", "", prose)
    unquoted_prose = re.sub(r'"[^"]*"|“[^”]*”', lambda m: " " * len(m.group(0)), plain_prose)
    violations: list[str] = []
    seen_phrases: set[str] = set()

    # 1. Global species-prefixed check (when beastfolk actors exist)
    # Skip matches inside sentences that describe an un-named generic role (e.g. "a fox-beastfolk vendor")
    # with no canonical named actor mentioned in that sentence.
    if present_species:
        canine_present = bool(present_species & {"wolf", "fox", "fennec", "canine"})
        for sent in _split_into_sentences(unquoted_prose):
            has_named_actor_in_sent = any(nm_re.search(sent) for _, nm_re, _, _, _ in actor_anatomy)
            has_unnamed_role_in_sent = bool(_UNNAMED_ROLE_SUBJECT_RE.search(sent))
            if not has_named_actor_in_sent and has_unnamed_role_in_sent:
                continue
            for m in _ANATOMY_BODY_PART_RE.finditer(sent):
                prefix = sent[max(0, m.start() - 24):m.start()]
                if _ANATOMY_NEGATION_RE.search(prefix):
                    continue
                if _CLOTHING_MATERIAL_PREFIX_RE.search(prefix):
                    continue
                raw_spec = m.group(1).lower()
                canon_spec = _ANATOMY_SPECIES_SYNONYMS.get(raw_spec, raw_spec)
                if canon_spec in present_species or (canon_spec == "canine" and canine_present):
                    continue
                phrase = m.group(0).strip()
                phrase_k = phrase.lower()
                if phrase_k in seen_phrases:
                    continue
                seen_phrases.add(phrase_k)
                violations.append(
                    f"Prose mentioned '{phrase}' ({canon_spec}), but no {canon_spec}-species character is present "
                    f"(canonical present species: {', '.join(sorted(present_species))})."
                )

    # 2. Per-actor sentence-level anatomy check (prevents attributing paws/fur/canine traits to Bird/Cat Beastfolk etc.)
    family_checks = {
        "avian": _AVIAN_FORBIDDEN_RE,
        "reptile": _REPTILE_FORBIDDEN_RE,
        "canine": _CANINE_FORBIDDEN_RE,
        "feline": _FELINE_FORBIDDEN_RE,
        "human": _HUMAN_FORBIDDEN_RE,
    }
    if actor_anatomy:
        sole_partner_actor: tuple[str, re.Pattern, str, str, str] | None = None
        clean_dps = [str(dp).strip().lower() for dp in (dialogue_partners or ()) if str(dp or "").strip()]
        if len(clean_dps) == 1:
            dp_low = clean_dps[0]
            for entry in actor_anatomy:
                e_nm_low = entry[0].lower()
                if e_nm_low == dp_low or e_nm_low.split()[0] == dp_low.split()[0]:
                    sole_partner_actor = entry
                    break
        elif len(actor_anatomy) == 1:
            sole_partner_actor = actor_anatomy[0]

        last_actor: tuple[str, re.Pattern, str, str, str] | None = sole_partner_actor
        for sent in _split_into_sentences(unquoted_prose):
            mentions: list[tuple[int, str, str, str, tuple[str, re.Pattern, str, str, str]]] = []
            for entry in actor_anatomy:
                nm, nm_re, fam, race, _gender = entry
                for mm in nm_re.finditer(sent):
                    mentions.append((mm.start(), nm, fam, race, entry))
            if not mentions:
                # Pronoun-only sentence fallback: validate against last_actor (or sole active dialogue partner)
                fallback_actor = last_actor or sole_partner_actor
                if fallback_actor is None:
                    continue
                if _UNNAMED_ROLE_SUBJECT_RE.search(sent):
                    continue
                f_nm, _f_re, f_fam, f_race, f_gender = fallback_actor
                if not _actor_pronoun_matches(sent, f_gender):
                    continue
                forb_re = family_checks.get(f_fam)
                if forb_re is None:
                    continue
                for bm in forb_re.finditer(sent):
                    prefix = sent[max(0, bm.start() - 24):bm.start()]
                    if _ANATOMY_NEGATION_RE.search(prefix) or _CLOTHING_MATERIAL_PREFIX_RE.search(prefix):
                        continue
                    bad_tok = bm.group(0).strip()
                    key = f"{f_nm.lower()}:{bad_tok.lower()}"
                    if key in seen_phrases:
                        continue
                    seen_phrases.add(key)
                    violations.append(
                        f"'{f_nm}' is canonically {f_race} ({f_fam}), so attributing '{bad_tok}' to {f_nm} is an anatomy mismatch."
                    )
                continue
            mentions.sort(key=lambda x: x[0])
            last_actor = mentions[-1][4]
            for idx, (start_pos, nm, fam, race, _entry) in enumerate(mentions):
                forb_re = family_checks.get(fam)
                if forb_re is None:
                    continue
                span_start = 0 if len(mentions) == 1 else start_pos
                span_end = mentions[idx + 1][0] if idx + 1 < len(mentions) else len(sent)
                span_txt = sent[span_start:span_end]
                for bm in forb_re.finditer(span_txt):
                    prefix = span_txt[max(0, bm.start() - 24):bm.start()]
                    if _ANATOMY_NEGATION_RE.search(prefix) or _CLOTHING_MATERIAL_PREFIX_RE.search(prefix):
                        continue
                    bad_tok = bm.group(0).strip()
                    key = f"{nm.lower()}:{bad_tok.lower()}"
                    if key in seen_phrases:
                        continue
                    seen_phrases.add(key)
                    violations.append(
                        f"'{nm}' is canonically {race} ({fam}), so attributing '{bad_tok}' to {nm} is an anatomy mismatch."
                    )

    return violations
