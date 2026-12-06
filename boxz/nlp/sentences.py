"""Modules E and F -- sentence structure, relations, and negation.

The brief's requirement is explicit: *"Do not treat every sentence as a bag of
keywords."*  Three sentences share every content word and mean three different
games:

    "Player jumps over enemy."     -> jump_over,  subject=player
    "Player jumps on enemy."       -> jump_on,    subject=player
    "Enemy jumps over player."     -> jump_over,  subject=enemy

So this module extracts (subject, action, target, relationship, negated) rather
than a word list, and the engine below refuses to proceed when a request's word
order does not determine who does what.

Negation is handled as a *property of the relation*, not as a filter:

    "Player can jump"            -> jump,      negated=False
    "Player cannot jump"         -> jump,      negated=True
    "Enemies don't attack"       -> attack,    negated=True   (enemies exist)
    "Don't add enemies"          -> add_enemy, negated=True   (they do not)
    "Make enemies not attack"    -> attack,    negated=True   (they do)

The difference between the last three is the *verb* the negation binds to, which
is why the scope has to be resolved rather than the word dropped.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .lexicon import tokenize

__all__ = ["Clause", "analyze_sentence", "split_sentences", "named_entities", "NEGATORS",
           "ACTIONS", "PREPOSITION_RELATIONS", "ENTITY_NOUNS"]

#: Words that negate.  Never removed, never corrected, always scoped.
NEGATORS: Tuple[str, ...] = (
    "not", "no", "never", "without", "cannot", "cant", "can't", "dont",
    "don't", "doesnt", "doesn't", "didnt", "didn't", "wont", "won't", "isnt",
    "isn't", "arent", "aren't", "shouldnt", "shouldn't", "wouldnt", "wouldn't",
    "no", "none", "nothing", "nor", "neither", "avoid", "exclude", "except",
    "unless", "disable", "disabled", "remove", "delete", "stop", "prevent",
    "omit", "skip", "hide",
)
_NEGATOR_SET = {n.replace("'", "") for n in NEGATORS}

#: Verbs that describe something to build or change.
ACTIONS: Dict[str, Tuple[str, ...]] = {
    "jump": ("jump", "jumps", "jumping", "jumped", "leap", "leaps", "hop",
             "hops", "bounce", "vault"),
    "move": ("move", "moves", "moving", "moved", "walk", "walks", "run",
             "runs", "steer", "drive", "control", "controls", "go"),
    "collect": ("collect", "collects", "collecting", "collected", "pick",
                "picks", "picked", "grab", "grabs", "grabbed", "gather",
                "gathers"),
    "attack": ("attack", "attacks", "attacking", "attacked", "hit", "hits",
               "shoot", "shoots", "shot", "damage", "damages", "damaged",
               "kill", "kills", "killed", "hurt", "hurts", "strike",
               "strikes", "fire", "fires", "fired", "destroy", "destroys",
               "destroyed"),
    # A fight is mutual by nature: "the dragon the knight fights" names both
    # participants and the action, which is a complete rule.
    "fight": ("fight", "fights", "fighting", "fought", "battle", "battles",
              "duel", "duels", "brawl", "brawls", "combat"),
    "chase": ("chase", "chases", "chased", "follow", "follows", "followed",
              "pursue", "track"),
    "avoid": ("avoid", "avoids", "avoided", "dodge", "dodges", "escape",
              "flee"),
    "add": ("add", "adds", "adding", "include", "includes", "put", "puts",
            "create", "creates", "make", "makes", "spawn", "spawns"),
    "remove": ("remove", "removes", "delete", "deletes", "drop", "drops",
               "take", "takes"),
    "score": ("score", "scores", "count", "counts", "track", "tracks"),
    "die": ("die", "dies", "lose", "loses", "respawn", "respawns"),
    "win": ("win", "wins", "reach", "reaches", "finish", "finishes",
            "complete", "completes"),
    "face": ("face", "faces", "look", "looks", "turn", "turns"),
}
_ACTION_LOOKUP: Dict[str, str] = {}
for _lemma, _forms in ACTIONS.items():
    for _form in _forms:
        _ACTION_LOOKUP[_form] = _lemma

#: Verbs that talk *about* the build rather than describing gameplay inside it.
#: "Make a platformer where the player jumps over enemies" is not an action of
#: adding an enemy; the relation is jump_over.  Choosing the first verb in the
#: sentence picked "make" and produced add_over, which is not a relation at all.
_META_ACTIONS = frozenset({"add", "remove"})

#: Rank used when choosing which verb describes the clause.
_ACTION_RANK = {lemma: (1 if lemma in _META_ACTIONS else 0)
                for lemma in ACTIONS}

#: Prepositions that create a relationship between an action and its target.
#: The value is the relationship suffix; ``over`` vs ``on`` is the difference
#: between a platformer and a stomp-'em-up.
PREPOSITION_RELATIONS: Dict[str, str] = {
    "over": "over", "on": "on", "onto": "onto", "into": "into", "at": "at",
    "to": "to", "toward": "toward", "towards": "toward", "from": "from",
    "with": "with", "against": "against", "through": "through",
    "under": "under", "above": "above", "below": "below", "past": "past",
    "across": "across", "around": "around", "behind": "behind",
    "beside": "beside", "near": "near", "after": "after", "before": "before",
    "for": "for", "by": "by",
}

#: Nouns that name an entity in a game.  Kept small and game-specific: the
#: point is to know *which* words can be a subject or target, not to tag every
#: noun in English.
ENTITY_NOUNS: Dict[str, str] = {
    "player": "player", "hero": "player", "character": "player",
    "avatar": "player", "protagonist": "player", "box": "player",
    "square": "player", "figure": "player", "you": "player",
    "enemy": "enemy", "enemies": "enemy", "foe": "enemy", "foes": "enemy",
    "monster": "enemy", "monsters": "enemy", "zombie": "enemy",
    "zombies": "enemy", "opponent": "enemy", "opponents": "enemy",
    "villain": "enemy", "badguy": "enemy", "boss": "enemy",
    "coin": "collectible", "coins": "collectible", "gem": "collectible",
    "gems": "collectible", "collectible": "collectible",
    "collectibles": "collectible", "pickup": "collectible",
    "pickups": "collectible", "item": "collectible", "items": "collectible",
    "platform": "platform", "platforms": "platform", "ground": "platform",
    "floor": "platform", "wall": "platform", "walls": "platform",
    "block": "platform", "blocks": "platform", "obstacle": "platform",
    "projectile": "projectile", "projectiles": "projectile",
    "bullet": "projectile", "bullets": "projectile", "missile": "projectile",
    "arrow": "projectile", "arrows": "projectile",
    "queen": "character", "king": "character", "princess": "character",
    "prince": "character", "knight": "character", "wizard": "character",
    "dragon": "character", "ghost": "character", "slime": "character",
    "robot": "character", "alien": "character", "skeleton": "character",
    "spider": "character", "bat": "character", "npc": "character",
    "health": "resource", "heart": "resource", "hearts": "resource",
    "lives": "resource", "life": "resource", "score": "resource",
    "key": "collectible", "keys": "collectible", "door": "goal",
    "exit": "goal", "goal": "goal", "finish": "goal", "checkpoint": "goal",
}

#: Determiners and quantifiers that precede an entity and carry count.
_QUANTIFIERS: Dict[str, Optional[int]] = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "single": 1,
    "double": 2, "another": 1, "second": 2, "third": 3, "some": None,
    "many": None, "several": None, "a couple of": 2,
}

_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                 "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
                 "eleven": 11, "twelve": 12, "twenty": 20}

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;\n])\s+|\s+\b(?:but|however|although)\b\s+",
                             re.I)


@dataclass
class Clause:
    """One (subject, action, target, relationship) with its negation."""

    subject: str = ""
    subject_surface: str = ""
    action: str = ""
    action_surface: str = ""
    target: str = ""
    target_surface: str = ""
    relationship: str = ""
    negated: bool = False
    #: Where in the clause the negation applied, for debugging.
    negation_scope: str = ""
    text: str = ""
    confidence: float = 1.0
    #: Set when the clause's roles could not be assigned unambiguously.
    unresolved: bool = False
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "subject": self.subject, "action": self.action,
            "target": self.target, "relationship": self.relationship,
            "negated": self.negated, "negation_scope": self.negation_scope,
            "subject_surface": self.subject_surface,
            "action_surface": self.action_surface,
            "target_surface": self.target_surface,
            "text": self.text, "confidence": self.confidence,
            "unresolved": self.unresolved, "notes": list(self.notes),
        }


def split_sentences(text: str) -> List[str]:
    """Split on sentence boundaries and contrastive conjunctions.

    "Make a game with no enemies, but add three enemies" is two requirements
    that contradict each other.  Keeping them as one clause would hide the
    contradiction, which is the whole point of splitting here.
    """
    parts = [p.strip() for p in _SENTENCE_SPLIT.split(text or "") if p.strip()]
    return parts or ([text.strip()] if (text or "").strip() else [])


#: Ways a user introduces a name.  A name is user-defined vocabulary: it must
#: never be spell-corrected, and two names that look alike must not be merged.
#: A name is one or two words ("R2D2", "Sir Lancel"): the second word is only
#: taken when it starts with a capital, so "named bob is nice" does not swallow
#: "is".
_NAMING = re.compile(
    r"\b(?:named|called|name[ds]?|titled)\s+[\"']?"
    r"([A-Za-z][A-Za-z0-9'_-]*(?:\s+[A-Z][A-Za-z0-9'_-]*)?)"
    # "two characters called Zeek and Zeke": the conjunction is part of the
    # same naming phrase, and stopping at the first name silently dropped the
    # second -- which is the pair the ambiguity check exists to compare.
    r"(?:\s*(?:,|\band\b|\bor\b)\s*(?:and\s+)?[\"']?" 
    r"([A-Za-z][A-Za-z0-9'_-]*))*")


#: Tokens that follow a naming verb but are not names ("one named Anna"):
#: the determiner of the *next* noun phrase, not the name itself.
_NOT_A_NAME = frozenset(
    "one another other the a an it them him her his its their this that these "
    "those and or with which who whom each".split())


def named_entities(text: str) -> List[str]:
    """Names the user explicitly introduced."""
    names: List[str] = []
    for match in _NAMING.finditer(text or ""):
        for name in match.groups():
            if not name or name.lower() in _NOT_A_NAME:
                continue
            if name.lower() not in names:
                names.append(name)
    return names


def _normalise_word(word: str) -> str:
    return word.lower().replace("'", "").strip(",.;:!?\"()[]")


def _is_negator(word: str) -> bool:
    return _normalise_word(word) in _NEGATOR_SET


def analyze_sentence(sentence: str) -> Clause:
    """Extract the meaning structure of one clause."""
    clause = Clause(text=sentence)
    tokens = tokenize(sentence)
    if not tokens:
        return clause

    lower = [_normalise_word(t) for t in tokens]

    # ---- subjects and targets from entity nouns ---------------------
    entity_positions: List[Tuple[int, str, str]] = []   # (index, lemma, surface)
    for index, word in enumerate(lower):
        lemma = ENTITY_NOUNS.get(word)
        if lemma:
            entity_positions.append((index, lemma, tokens[index]))

    # ---- action ------------------------------------------------------
    # Pick the verb that describes the game, not the one that describes the
    # request.  Candidates are ranked so a gameplay verb beats a meta-verb, and
    # among equals the earlier one wins (English puts the main verb first).
    action_index: Optional[int] = None
    action_lemma = ""
    best_rank = 99
    for index, word in enumerate(lower):
        if any(pos == index for pos, _, _ in entity_positions) and word not in (
                "score", "finish", "run", "dodge"):
            continue
        lemma = _ACTION_LOOKUP.get(word)
        if not lemma:
            continue
        rank = _ACTION_RANK.get(lemma, 0)
        if rank < best_rank:
            action_index, action_lemma, best_rank = index, lemma, rank

    if action_index is not None:
        clause.action = action_lemma
        clause.action_surface = tokens[action_index]
    else:
        clause.notes.append("no action verb found")

    # ---- relationship via preposition --------------------------------
    prep_index: Optional[int] = None
    if action_index is not None:
        for index in range(action_index + 1, len(lower)):
            prep = PREPOSITION_RELATIONS.get(lower[index])
            if prep:
                prep_index = index
                if clause.action:
                    clause.relationship = f"{clause.action}_{prep}"
                break
        if prep_index is None and action_index > 1 \
                and lower[0] in PREPOSITION_RELATIONS:
            # A preposition in front of the verb is a fronted phrase ("over the
            # enemy the player jumps"), not a missing object.
            for index in range(action_index - 1, -1, -1):
                prep = PREPOSITION_RELATIONS.get(lower[index])
                if prep:
                    prep_index = index
                    if clause.action:
                        clause.relationship = f"{clause.action}_{prep}"
                    break

    # ---- assign subject and target ----------------------------------
    before = [(i, l, s) for i, l, s in entity_positions
              if action_index is None or i < action_index]
    after = [(i, l, s) for i, l, s in entity_positions
             if action_index is not None and i > action_index]

    # An entity separated by "over/on/at" from the action is the *target* even
    # if it appears before the verb in a relative clause ("enemy player jumps
    # over" is word salad; see the ambiguity detector for that case).
    # A negated entity is not an actor: "add coins add health no enemies" has
    # no subject at all, and taking "enemies" as one changes the meaning.
    negated_entities = {i for i, w in enumerate(lower) if _is_negator(w)}
    # Only a negator *before* the noun negates it ("no enemies").  A negator
    # after the noun scopes the verb instead ("enemy no attack player"), and
    # dropping the actor there loses the subject of the clause.
    actor_pool = [e for e in before
                  if not any(0 <= e[0] - n <= 2 for n in negated_entities)]
    # A list of things to add ("add coins add health add enemies") is not a
    # relation at all, so nothing in it is an actor.  Two of these have to be
    # present for that reading; one request verb and one noun is a sentence.
    request_verbs = sum(1 for w in lower if w in _ADD_VERBS)
    if request_verbs >= 2:
        actor_pool = []
    if actor_pool:
        clause.subject, clause.subject_surface = actor_pool[0][1], actor_pool[0][2]
    elif request_verbs >= 2:
        # A list of things to add has no actor; do not invent one from the end
        # of the clause either.
        pass
    elif action_index is not None and entity_positions:
        # Verb first ("attacks the enemy the player"): English puts the actor
        # last in this shape, so the *final* entity is the subject.  Reading
        # the first one made the object the actor -- the word-order defect the
        # held-out audit reproduced.  With a preposition ("jump the player over
        # the enemy") the preposition already fixes the target, and the actor is
        # the entity on the far side of it.
        if prep_index is None:
            last = entity_positions[-1]
            if last[0] > action_index:
                clause.subject, clause.subject_surface = last[1], last[2]
                clause.notes.append("verb-initial: subject from clause end")
        else:
            pre_prep = [e for e in entity_positions
                        if action_index < e[0] < prep_index]
            if pre_prep:
                clause.subject, clause.subject_surface = pre_prep[0][1], \
                    pre_prep[0][2]
                clause.notes.append("verb-initial: subject before preposition")
    if after and prep_index is None and not before \
            and clause.subject_surface == after[-1][2]:
        # the last entity became the subject; it cannot also be the target
        after = after[:-1]
    if after:
        # prefer an entity after the preposition, else the nearest after
        chosen = after[0]
        if prep_index is not None:
            post_prep = [e for e in after if e[0] > prep_index]
            if post_prep:
                chosen = post_prep[0]
        clause.target, clause.target_surface = chosen[1], chosen[2]
    elif prep_index is not None:
        # "player jumps over" -- the target was elided.  A *fronted* phrase
        # ("over the enemy the player jumps") has its object already, so the
        # only case left is a preposition with nothing after the verb.
        if prep_index > action_index:
            clause.notes.append("preposition with no object after it")

    # ---- fronted preposition -----------------------------------------
    # "over the enemy the player jumps": English moved the prepositional phrase
    # to the front, so the noun *inside* it is not the actor -- the actor comes
    # after it.  Reading by position made the enemy jump over the player.
    if action_index is not None and prep_index is not None \
            and prep_index < action_index:
        in_phrase = [e for e in entity_positions if e[0] > prep_index]
        if len(in_phrase) >= 2:
            actor = in_phrase[-1]
            if actor[2] != clause.subject_surface:
                clause.subject, clause.subject_surface = actor[1], actor[2]
                first = in_phrase[0]
                clause.target, clause.target_surface = first[1], first[2]
                clause.notes.append("fronted phrase: subject follows it")

    # ---- an actor has to be able to act ------------------------------
    # "coins collect player" and "the coin the player collects" both assigned
    # the coin as the one doing the collecting, because it is the noun nearest
    # the front.  Coins and hearts never act; when the entity chosen as subject
    # cannot perform the action and another one can, the other one is the actor
    # and the first is what the action is done to.
    if clause.subject and action_index is not None:
        others = [e for e in entity_positions if e[2] != clause.subject_surface]
        able = [e for e in others if e[1] not in _NON_ACTING_LEMMAS]
        subject_lemma = next((e[1] for e in entity_positions
                              if e[2] == clause.subject_surface), "")
        if subject_lemma in _NON_ACTING_LEMMAS and able:
            actor = able[-1] if len(able) > 1 else able[0]
            clause.notes.append("non-acting noun cannot be the subject")
            previous = clause.subject
            previous_surface = clause.subject_surface
            clause.subject, clause.subject_surface = actor[1], actor[2]
            if not clause.target or clause.target_surface == actor[2]:
                clause.target, clause.target_surface = previous, previous_surface

    # ---- passive voice ----------------------------------------------
    # "coins are collected by the player": the thing before the verb is the
    # *object*, and the actor follows "by".  Left alone this reads as
    # subject=collectible action=collect target=player -- the opposite of what
    # was said.  The earlier rule handled only "collect"; every other verb in
    # the table had the same problem.
    if action_index is not None:
        by_index = next((i for i in range(action_index + 1, len(lower))
                         if lower[i] == "by"), None)
        if by_index is not None:
            actor = next(((i, l, s) for i, l, s in entity_positions
                          if i > by_index), None)
            obj = next(((i, l, s) for i, l, s in entity_positions
                        if i < action_index), None)
            if actor is not None:
                clause.notes.append("passive voice: subject and object swapped")
                clause.subject, clause.subject_surface = actor[1], actor[2]
                clause.target, clause.target_surface = obj[1], obj[2]
                clause.relationship = ""
        elif (action_index > 0 and lower[action_index - 1] in ("is", "are",
                                                              "was", "were")
              and len(entity_positions) >= 2):
            # "the player is damaged by enemies" -- the actor is after "by";
            # without an actor the passive is still reversed, but there is
            # nothing to promote, so leave it to the ambiguity check.
            pass

    # ---- negation, scoped -------------------------------------------
    negated, scope = _scope_negation(lower, action_index)
    clause.negated = negated
    clause.negation_scope = scope

    # ---- how sure are we about the roles? ---------------------------
    clause.confidence = _role_confidence(clause, entity_positions, action_index,
                                         prep_index, lower)
    # Three or more *distinct* entities around one verb leaves one of them
    # unassigned ("the player makes the enemy jump over the coin").  Repeats
    # ("the player ... the player") are not extra things, and "you" is a helper,
    # so neither triggers this.
    distinct_entities = {lemma for _, lemma, _ in entity_positions} - {"player_you"}
    # An enumeration ("add coins add health add enemies") names three things and
    # no relation between them, so there is no relation to be unsure about.
    if request_verbs >= 2:
        distinct_entities = set()
    # A pronoun is not an entity to be assigned a role: "where the character
    # can double jump" names one character, and "that hurt you" names the
    # player without a role to fill.  Counting them made a three-noun terse
    # request ("platformer three lives enemies that hurt you") look like a
    # relation with a noun left over.
    # Two different surface forms can share one lemma ("wall" and "platform"
    # are both scenery), and that is one thing, not two, so the count is over
    # the words the user actually wrote.
    surfaces = {surface.lower() for _, _, surface in entity_positions}
    if (action_index is not None and len(distinct_entities) >= 3
            and len(surfaces) >= 3
            and not _PRONOUN_SURFACES.intersection(surfaces)):
        # A relation-shaped clause defeats this: the user wrote a subject, a
        # verb and an object ("the boss fight the player"), which is not a
        # request to add things but a thing that happens.
        if clause.subject and clause.target:
            distinct_entities = set()
        # A clause that also contains a second verb is a sequence of separate
        # statements ("jump over the enemy then collect the coin", "chases the
        # player and runs away"); each verb has its own pair.
        directive_verbs = _directive_verbs(lower, entity_positions, action_index)
        if len(directive_verbs) < 2:
            clause.confidence = round(min(clause.confidence, 0.45), 3)
            clause.notes.append(f"{len(distinct_entities)} entities, one verb")
    if clause.confidence < 0.6:
        clause.unresolved = True
    return clause


#: Lemmas produced by request verbs rather than gameplay verbs.  They describe
#: what the *user* wants, not what happens in the game.
_META_ACTION_LEMMAS = frozenset((
    "add", "create", "build", "make", "want", "need", "get", "give", "put",
    "have", "use", "let", "start"))


def _directive_verbs(lower: Sequence[str],
                     entities: Sequence[Tuple[int, str, str]],
                     action_index: int) -> List[int]:
    """Indices of verbs that describe gameplay, optionally preceded by a noun.

    Used only to tell one long relation from several short ones.
    """
    positions = {index for index, _, _ in entities}
    found: List[int] = []
    for index, word in enumerate(lower):
        if not _ACTION_LOOKUP.get(word):
            continue
        if index == action_index or index in positions:
            continue
        if _ACTION_LOOKUP.get(word) in _META_ACTION_LEMMAS:
            continue
        # the verb must not be acting as a noun here ("enemies" is handled by
        # the entity table, so anything left is a verb or a miss)
        found.append(index)
    found.insert(0, action_index)
    return found


#: Request verbs that enumerate things ("add coins add health").
_ADD_VERBS = frozenset(("add", "adds", "include", "includes", "give", "gives",
                        "put", "puts", "spawn", "spawns"))


#: Words that join two actors into one compound subject.
_COORDINATORS = frozenset(("and", "or", "nor", "plus"))


def _coordinated_subjects(lower: Sequence[str],
                          entities: Sequence[Tuple[int, str, str]],
                          action_index: Optional[int]) -> List[str]:
    """Entities joined to the subject by "and" before the verb.

    "the box and the coin collide" has two actors and no way to tell which one
    the request is about; "make a game with a player and some enemies to avoid"
    has one actor (the player, avoiding) and one thing acted on.  Only the
    first is ambiguous, and the difference is whether the verbs follow the
    conjunction or sit between the entities.
    """
    if action_index is None:
        return []
    before = [e for e in entities if e[0] < action_index]
    if len(before) < 2:
        return []
    joined = []
    for (i, lemma_a, _), (j, lemma_b, _) in zip(before, before[1:]):
        if any(word in _COORDINATORS for word in lower[i + 1:j]):
            joined.extend([lemma_a, lemma_b])
    return list(dict.fromkeys(joined))


def _scope_negation(lower: Sequence[str],
                    action_index: Optional[int]) -> Tuple[bool, str]:
    """Decide whether a negator binds to this clause's action.

    A negator binds to the action when it precedes it, or when it is the
    "not" in "make X not <action>".  A negator in a preceding clause about a
    different verb does not reach forward.
    """
    if action_index is None:
        for index, word in enumerate(lower):
            if _is_negator(word):
                return True, f"negator {word!r} with no action in clause"
        return False, ""

    for index in range(0, action_index):
        word = lower[index]
        if _is_negator(word):
            # "without enemies" negates the *entity*, not the action
            if word == "without":
                return True, "without <entity>"
            return True, f"negator {word!r} before action"
    # "enemies not attack" -- negator directly before the action
    if action_index > 0 and _is_negator(lower[action_index - 1]):
        return True, "negator immediately before action"
    # a negator after the action negates the *object* ("add enemies but not
    # three") only when a contrast marker is present; treat it as advisory
    for index in range(action_index + 1, len(lower)):
        if _is_negator(lower[index]):
            return True, f"negator {lower[index]!r} after action"
    return False, ""


#: Verbs that need an object to mean anything in a game.
_TRANSITIVE_ACTIONS = frozenset((
    "attack", "collect", "hit", "touch", "affect", "interact", "chase", "swap",
    "destroy", "damage", "kill", "shoot", "push", "pull", "carry", "throw",
    "follow", "collide", "react", "hit", "hurt", "jump"))


def _is_transitive(action: str) -> bool:
    return (action or "") in _TRANSITIVE_ACTIONS


#: Entities that cannot be the one performing an action.  A coin is collected,
#: never collecting; a heart is lost, never losing.
_NON_ACTING_LEMMAS = frozenset({"collectible", "resource"})


#: Lemmas that stand for a pronoun rather than a named entity.
#: Words that are pronouns, not named things.  Checked on the surface form,
#: because the entity table maps "you" to the "player" lemma just like the noun
#: does.
_PRONOUN_SURFACES = frozenset({"you", "it", "they", "them", "this", "that",
                               "these", "those", "he", "she", "him", "her"})


def _role_confidence(clause: Clause,
                     entities: Sequence[Tuple[int, str, str]],
                     action_index: Optional[int],
                     prep_index: Optional[int],
                     lower: Sequence[str]) -> float:
    """How strongly does the word order determine who does what.

    This is the score that makes "player enemy jump" ask a question instead of
    guessing.  Two entities before the verb, with no preposition, is
    genuinely undetermined English.
    """
    score = 1.0
    if action_index is None:
        # no verb: an entity list, not a relation.  Fine for "add three coins",
        # but the caller decides whether that matters.
        return 0.75 if entities else 0.5
    before = [e for e in entities if e[0] < action_index]
    after = [e for e in entities if e[0] > action_index]
    final_action = clause.action
    # Every noun follows one preposition and the verb precedes it ("make a game
    # with three hearts and enemies"): that is a list of things to include, not
    # a relation between them, so there is no who-does-what to be unsure about.
    if (not clause.subject and prep_index is not None and before == []
            and all(e[0] > prep_index for e in after)):
        return 0.75
    if not clause.subject:
        # No actor found.  Common and harmless in a rule ("if you hit the wall
        # you don't die") and in a negated list ("don't add enemies and don't
        # add a boss"), so this stays a mild penalty; the detector decides when
        # it matters.
        score -= 0.25
    elif not clause.target and len(before) < 2 \
            and not clause.relationship.endswith(("_over", "_on")):
        # An intransitive verb with one actor ("the player jumps", "the player
        # and some enemies to avoid") is complete English.  Penalising the
        # missing object as an ambiguity made the engine ask "who does what?"
        # for perfectly clear requests.
        score -= 0.1
    # Two candidate subjects before one verb, no preposition to disambiguate,
    # AND the verb needs an object.  "the box and the coin collide" is
    # undetermined; "a player and some enemies to avoid" is not, because the
    # trailing verb's subject is the player and nothing acts on the enemies.
    # A verb right after a relativizer belongs to the relative clause that
    # modifies the noun before it: "enemies that hurt you" says exactly who
    # hurts whom, and no other noun is competing to be the subject.
    relative_clause_verb = action_index > 0 and lower[action_index - 1] in (
        "that", "who", "which", "where", "so")
    # ...and a relative clause cuts the clause in two: in "could you put
    # together a game where the character can jump", "you" is the person being
    # asked, not a second candidate subject for "jump".
    relative_cut = relative_clause_verb
    if not relative_cut and action_index is not None:
        # "so" opens a complement clause the same way "that" does: "make it so
        # the player can jump" has one actor, and "it" is the game.
        # Anything before the marker belongs to the matrix clause and is not a
        # rival subject for the verb after it, so the marker alone is enough.
        for marker in ("where", "that", "which", "who", "so"):
            if marker in lower[:action_index]:
                relative_cut = True
                break
    if len(before) >= 2 and prep_index is None \
            and _is_transitive(clause.action) and not relative_cut:
        # ...unless the nouns form a relative clause: "the coin the player
        # collects" has the object first and the actor second, which English
        # only allows when a relative clause is doing the work.  Both nouns
        # must carry "the" and nothing may separate them -- a list with a verb
        # between the nouns ("three hearts and enemies") is not that.
        relative_clause = (
            len(before) == 2
            and all(lower[e[0] - 1] == "the" for e in before if e[0] > 0)
            and before[1][0] - before[0][0] == 2
            # The noun in front is the object: either it stayed the subject by
            # position (and the roles read object-first) or the acting-noun rule
            # already moved it to the target.  Both mean the roles are settled.
            and (clause.subject == before[0][1]
                 or (clause.target_surface or "").lower()
                 == (before[0][2] or "").lower())
        )
        if not relative_clause:
            score -= 0.45
    # A preposition in front of the verb is either a fronted phrase or a
    # postponed one -- the difference decides whether the roles are in doubt.
    if prep_index is not None and prep_index < (action_index or 0):
        if prep_index == 0 and len(before) >= 2:
            # "over the enemy the player jumps": the phrase opens the clause and
            # the actor follows it, which is the standard fronted reading.  The
            # note records that the roles were read that way.
            pass
        else:
            score -= 0.45
    # entity order does not match the usual subject-first reading
    if len(before) >= 2 and len(after) == 0 and prep_index is not None \
            and prep_index != 0:
        score -= 0.2
    if prep_index is not None and not after and prep_index > action_index:
        score -= 0.2
    return round(max(0.0, min(1.0, score)), 3)
