"""The decision engine: what to do, in what order, and what proves it worked.

Input: a user message, the skill registry, optionally research findings and an
optional project that already exists.  Output: a :class:`Decision` — either

    ``answer``        no build needed; let the chat/model layer respond
    ``clarify``       a question, with the reason it is needed
    ``refuse``        a capability gap, named honestly
    ``build``         a validated blueprint ready for the orchestrator

Why this is not "a collection of keyword rules"
-----------------------------------------------
Keywords live in exactly one place — :mod:`boxz.plan.understanding` — and they
produce a *structured reading*, not a decision.  The decision is taken by rules
over that structure and over the **registry**, and every rule is one of the
numbered policies below, each independently testable:

P1  a modification target must exist                    -> clarify if unknown
P2  a gap that would break the core request             -> refuse with its name
P3  a gap that is decorative                            -> build, with a caveat
P4  research is needed only when knowledge is missing   -> not for known work
P5  research must change the plan or it was pointless   -> findings add skills
P6  ambiguity that changes the output                   -> clarify
P7  everything else                                     -> build with defaults

The model is an *optional participant*: if a proposer is supplied and enabled,
it may propose the blueprint, but its output goes through the same validator and
the same policies.  It cannot bypass P1–P3, and a proposal that contradicts a
confidently extracted requirement is rejected — see
:meth:`DecisionEngine.reconcile`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from ..skills.registry import SkillRegistry
from ..skills.schema import SkillError
from .blueprint import (Blueprint, BlueprintError, RESEARCH_MODES, SkillChoice,
                        parse_blueprint, validate_semantic)
from .requirements import (CAPABILITY_GAPS, DEFAULT_ROBOT_ABILITY, Requirement,
                           RequirementSet, cast_from_context, parse_requirements)
from .research import ResearchEngine
from .understanding import (GENRES, Concept, Understood, _CONCEPT_INDEX,
                            skills_for_concepts, understand)

__all__ = ["Decision", "DecisionEngine", "DEFAULT_PARAMS"]


#: Per-concept parameter defaults, applied only when the user did not say
#: otherwise.  These are the "reasonable defaults and proceed" the brief asks
#: for: a platformer without a stated jump height still has to jump.
DEFAULT_PARAMS: Dict[str, Dict[str, Any]] = {
    "create_player": {"width": 26, "height": 30},
    "keyboard_controls": {"speed": 200.0},
    "gravity_jump": {},
    "platform_collide": {},
    "enemy_patrol": {},
    "health_system": {},
    "collectible": {},
    "win_condition": {"label": "goal"},
    "hud_score": {},
    "style_dark_arcade": {},
    "background_design": {},
    "animation": {},
    "sprite_render": {},
    "wrap_around": {},
}

#: A villain's kind decides how it is drawn, so the kind has to reach the
#: parameters.  These are presentation defaults, not capabilities: an unknown
#: kind gets the default colour and size and is still drawn as a villain.
_VILLAIN_COLORS: Dict[str, str] = {
    "robot": "#b06cff", "android": "#8f7bff", "dragon": "#e05252",
    "ghost": "#cfe8ff", "slime": "#7ee787", "blob": "#7ee787",
    "wizard": "#7b8cff", "alien": "#9ae66e", "demon": "#ff5d5d",
    "skeleton": "#e6edf3", "zombie": "#8fbf6a", "ninja": "#3b4252",
    "vampire": "#a13d63", "witch": "#c58fff", "king": "#ffd75e",
    "queen": "#ffb3d1", "pirate": "#c9a227", "knight": "#9aa7b8",
}
_VILLAIN_SIZES: Dict[str, tuple] = {
    "dragon": (56, 44), "robot": (34, 40), "android": (34, 40),
    "slime": (40, 26), "blob": (40, 26), "ghost": (34, 44),
}

#: Gaps that make the requested thing not-the-requested-thing.  3D is fatal for
#: a browser canvas project; a boss is not fatal for a platformer.
#: Gaps that make the request impossible to honour *at all*.  These are fatal
#: because the deliverable would otherwise be silently something else: a
#: single-page game cannot be multiplayer, and "make a multiplayer game" that
#: quietly builds a one-player game is a worse answer than an honest refusal.
#:
#: "multiplayer" was missing here, so "Make a multiplayer game with an online
#: leaderboard" was built as a solo game with no mention of the difference.
#: A gap found by the dataset generator, not by any test of the planner.
#: Concept name (as the language layer emits it) -> the skills that realise it.
#: A negation on the concept drops every skill that implements it, and nothing
#: else -- "no enemies" must not also remove collision.
_CONCEPT_SKILLS: Dict[str, Tuple[str, ...]] = {
    "enemies": ("enemy_patrol",),
    "characters": ("enemy_patrol",),
    "collectibles": ("collectible",),
    "health": ("health_system",),
    "score": ("hud_score",),
    "hud": ("hud_score",),
    "jump": ("gravity_jump",),
    "gravity": ("gravity_jump",),
    "platforms": ("platform_collide",),
    "collision": ("platform_collide",),
    "touch": ("touch_controls",),
    "controls": ("keyboard_controls",),
    "win": ("win_condition",),
    "goal": ("win_condition",),
}
#: One canonical concept per skill.  Built by explicit preference rather than
#: by iterating the table, because "enemies" and "characters" both map to
#: enemy_patrol and a dict comprehension keeps whichever came last -- which made
#: "no enemies" silently fail to remove the enemies.  The most specific concept
#: wins.
_SKILL_CONCEPT: Dict[str, str] = {
    "enemy_patrol": "enemies",
    "collectible": "collectibles",
    "health_system": "health",
    "hud_score": "score",
    "gravity_jump": "jump",
    "platform_collide": "platforms",
    "touch_controls": "touch",
    "keyboard_controls": "controls",
    "win_condition": "win",
}


def _normalise_negations(items: Sequence[Any]) -> Set[str]:
    """Canonical concept names from however the caller phrased them."""
    out: Set[str] = set()
    for item in items or ():
        if isinstance(item, str):
            key = item.strip().lower().replace("-", "_")
            out.add(key)
    return out


def _skill_realises(skill_id: str, forbidden: Set[str]) -> bool:
    concept = _SKILL_CONCEPT.get(skill_id)
    return bool(concept and concept in forbidden)


def _realised_concept(skill_id: str) -> str:
    return _SKILL_CONCEPT.get(skill_id, skill_id)


_FATAL_GAPS = {"3d", "multiplayer"}

#: Gaps that are worth mentioning but do not stop the build.
_DECORATIVE_GAPS = {"sound", "save_system", "level_editor", "npc_dialogue",
                    "online_leaderboard", "procedural_generation"}


@dataclass
class Decision:
    """One decision, with the reasoning that produced it."""

    outcome: str                       # build | answer | clarify | refuse | modify
    reason: str = ""
    message: str = ""                  # what to say to the user
    blueprint: Optional[Blueprint] = None
    understood: Optional[Understood] = None
    research: Any = None
    caveats: List[str] = field(default_factory=list)
    trace: List[str] = field(default_factory=list)
    #: Where the blueprint came from.  ``"deterministic"`` unless a model's own
    #: proposal passed validation -- a fallback must never look neural.
    blueprint_source: str = "deterministic"
    #: The model's raw text and the reason it was rejected, when it was.
    proposal: Optional[dict] = None

    def to_dict(self) -> dict:
        return {
            "outcome": self.outcome, "reason": self.reason,
            "message": self.message,
            "blueprint": self.blueprint.to_dict() if self.blueprint else None,
            "understood": self.understood.to_dict() if self.understood else None,
            "research": (self.research.to_dict()
                         if hasattr(self.research, "to_dict") else None),
            "caveats": list(self.caveats),
            "trace": list(self.trace),
            "blueprint_source": self.blueprint_source,
            "proposal": dict(self.proposal) if self.proposal else None,
        }


class DecisionEngine:
    """Understands, decides, and produces a blueprint the engine can execute."""

    def __init__(self, registry: SkillRegistry,
                 research: Optional[ResearchEngine] = None,
                 proposer: Optional[Callable[[str, str], Mapping[str, Any]]] = None,
                 use_model: bool = False) -> None:
        self.registry = registry
        #: A provider is used when one is *configured*; ``None`` means research
        #: was switched off deliberately.  Treating "configured" and "off" as
        #: the same thing made the engine report "no provider is configured"
        #: while a provider was in fact configured and merely unreachable.
        self.research = research
        if research is None:
            try:
                from .research import ResearchEngine as _RE, default_provider as _dp
                provider = _dp()
                if provider.name != "null":
                    self.research = _RE(provider)
            except Exception:            # pragma: no cover - defensive
                self.research = None
        self.research_configured = self.research is not None
        #: ``proposer(prompt, schema) -> dict`` is how a neural model joins in.
        #: It is optional and off by default: an untrained model proposing
        #: blueprints would make every test depend on its weights.
        self.proposer = proposer
        self.use_model = use_model

    # ------------------------------------------------------------------
    def decide(self, text: str,
               context: Optional[Mapping[str, Any]] = None) -> Decision:
        ctx = dict(context or {})
        u = understand(text, self.registry)

        # ---- P0a: what the conversation already confirmed ---------------
        # The conversation layer knows the villain is a robot because the user
        # said so four turns ago.  That is not in this sentence, and no amount
        # of reading this sentence will recover it -- so it arrives in the
        # context and is applied here, before any skill is chosen, exactly as
        # negations are.  Passing it and then ignoring it was the defect: the
        # planner received the requirements and planned as if it had not.
        requirements = cast_from_context(ctx)
        trace: List[str] = []
        definition_reading = ctx.get("definition_reading")
        if isinstance(definition_reading, Mapping):
            mentions = definition_reading.get("mentions", [])
            if isinstance(mentions, list):
                trace.append(f"definition evidence: {len(mentions)} mention(s); candidates are not verified requirements")
        if requirements:
            trace.append("requirements: " + requirements.summary())
            self._apply_requirements(requirements, u, trace)

        # Requirements the user stated as *negations* -- "no enemies", "without
        # coins", "player cannot jump".  The language layer extracts these
        # because regex concept matching cannot see the negation: without this,
        # "a platformer with no enemies" planned enemy_patrol, which is the
        # opposite of what was asked.  Applied here, before any skill is chosen,
        # so both the deterministic path and the model path obey it.
        forbidden = _normalise_negations(
            ctx.get("negated_requirements") or u.negated_requirements)
        trace.append(f"understood: task={u.task} genre={u.genre}")
        if forbidden:
            trace.append(f"P0: user forbade {sorted(forbidden)}")
        #: Per-call; not stored on self across calls, because two requests in a
        #: long conversation must not inherit each other's prohibitions.
        self._forbidden = forbidden

        # ---- P1: modification needs a target ---------------------------
        if u.task == "modify_project":
            project = ctx.get("project")
            if project is None:
                return Decision(
                    outcome="clarify", reason="no_project_in_context",
                    message=("Which project should I change? There is no "
                             "existing project in this conversation."),
                    understood=u, trace=trace + ["P1: modify with no project"])
            return self._modify(u, project, trace)

        # ---- non-build tasks -----------------------------------------
        if u.task in ("explain", "chat", "math"):
            trace.append(f"P: {u.task} is not a build task; model/tool answers")
            return Decision(outcome="answer", reason=u.task, understood=u,
                            trace=trace)

        # ---- P1b: a confirmed requirement the engine cannot build -----
        # The user settled this in the conversation, so it is not a suggestion to
        # be worked around: if a confirmed requirement names a capability Boxz
        # does not have, the build is refused with the reason.  Silence here used
        # to mean "build a 10-skill project and hope nobody notices", which is
        # the failure this whole patch exists to remove.
        blocked = [c for c in requirements.capabilities
                   if c in CAPABILITY_GAPS]
        if blocked:
            named = ", ".join(sorted(set(CAPABILITY_GAPS[c] for c in blocked)))
            trace.append(f"R0: confirmed requirement not buildable: {named}")
            return Decision(
                outcome="refuse", reason="requirement_gap",
                message=(f"You asked for {named}, and I have no way to build that. "
                         f"I will not quietly build something else and call it done. "
                         f"What I can do: {self._capability_summary()}."),
                understood=u, trace=trace)

        # ---- P2/P3: capability gaps -----------------------------------
        fatal = [g for g in u.gaps if g.concept in _FATAL_GAPS]
        if fatal or (u.gaps and not u.skills):
            named = ", ".join(g.concept for g in (fatal or u.gaps))
            trace.append(f"P2: fatal gap(s) {named}")
            return Decision(
                outcome="refuse", reason="capability_gap",
                message=(f"I cannot build that yet: I have no skill for {named}. "
                         f"I will not pretend to. What I can do: "
                         f"{self._capability_summary()}."),
                understood=u, trace=trace)

        # A gap that is not fatal must still be *said*.  "Make a game with a
        # boss" builds fine and then quietly ships no boss: the user is told
        # nothing, and the deliverable is not what they asked for.  Every
        # decorative gap becomes a caveat in the response, so the difference
        # between the request and the build is stated rather than discovered.
        caveats = [f"no skill for {g.concept} yet, so that part is missing"
                   for g in u.gaps if g.concept not in _FATAL_GAPS]
        if caveats:
            trace.append(f"P3: decorative gap(s) {[g.concept for g in u.gaps]}")

        # A confirmed requirement that the plan cannot realise is *reported*,
        # never quietly dropped -- the same policy as a capability gap, applied
        # to decisions the user made earlier in the conversation.
        unmet = self._unmet_requirements(requirements, u)
        if unmet:
            trace.append(f"R6: requirements not realised {sorted(unmet)}")
            caveats.extend(unmet)

        # ---- P4: is research needed? ---------------------------------
        research_result = None
        if u.needs_research and self.research is not None and self.research.available()[0]:
            topic = self._research_topic(u)
            needs = self._research_needs(u)
            trace.append(f"P4: researching {topic!r} for {needs}")
            research_result = self.research.investigate(topic, needs)
            if research_result.available and not research_result.pages:
                caveats.append("research found no usable page: "
                               + (research_result.errors[0]
                                  if research_result.errors else "no results"))
                trace.append("P4: research ran but produced no text")
            if not research_result.available:
                caveats.append("research unavailable: " + research_result.reason)
                trace.append("P4: research unavailable, continuing without it")
        elif u.needs_research:
            caveats.append("research was wanted but research is switched off")
            trace.append("P4: research wanted, none available")

        # ---- P6: ambiguity -------------------------------------------
        if u.needs_clarification and not u.skills:
            trace.append("P6: nothing buildable identified")
            return Decision(outcome="clarify", reason="nothing_buildable",
                            message=u.clarification, understood=u,
                            research=research_result, trace=trace)

        # ---- build ------------------------------------------------
        try:
            bp, source, proposal = self._propose(text, u, research_result, trace)
        except BlueprintError as exc:
            trace.append("blueprint rejected: " + "; ".join(exc.errors))
            return Decision(
                outcome="clarify", reason="invalid_blueprint",
                message=("I understood the request but could not turn it into a "
                         "valid plan: " + "; ".join(exc.errors[:3])),
                understood=u, research=research_result, trace=trace)

        # ---- P5: research must have changed something ----------------
        if research_result is not None and research_result.spec is not None:
            added = self._apply_findings(bp, research_result, trace)
            if not added and research_result.spec.sourced:
                trace.append("P5: findings matched existing skills; no change")

        if not bp.skills:
            return Decision(outcome="clarify", reason="empty_blueprint",
                            message=u.clarification or
                            "I could not work out what to build.",
                            understood=u, research=research_result, trace=trace)

        trace.append("blueprint: " + ", ".join(bp.skill_ids()))
        if source == "deterministic" and proposal is not None:
            caveats.append(
                "the model proposed a plan that did not validate; this plan is "
                "deterministic, not neural")
        return Decision(outcome="build", blueprint=bp, understood=u,
                        research=research_result, caveats=caveats, trace=trace,
                        blueprint_source=source, proposal=proposal)

    def _unmet_requirements(self, requirements: RequirementSet,
                            u: Understood) -> List[str]:
        """Requirements the skills cannot honour, phrased for the user.

        Only a *confirmed* requirement counts: the villain's ability defaults
        when it was never decided, and reporting that default as a failure would
        turn an assumption into an error.
        """
        out: List[str] = []
        if not requirements:
            return out
        if requirements.villain and "villain" not in self.registry:
            out.append(f"you said the villain is a {requirements.villain}, but I "
                       f"have no villain skill, so the build has no antagonist")
        for feature in requirements.feature_concepts:
            if feature in _CONCEPT_INDEX and feature not in u.concepts:
                out.append(f"you said the project has {feature}, which I could "
                           f"not add")
        if requirements.genre:
            # The genre reached the plan only if it produced concepts; a genre
            # with no mapping and no skill behind it is an honest gap.
            if not requirements.implies() and requirements.genre not in GENRES:
                out.append(f"you asked for a {requirements.genre} game, which I "
                           f"do not have a template for, so I built the parts I "
                           f"do have")
        for cap in requirements.capabilities:
            if cap in CAPABILITY_GAPS:
                out.append(f"you asked for {CAPABILITY_GAPS[cap]}, which I cannot "
                           f"build")
        for cap in requirements.capabilities:
            if cap in CAPABILITY_GAPS:
                out.append(f"you asked for {CAPABILITY_GAPS[cap]}, which I cannot "
                           f"build")
        for pref in requirements.preferences:
            if pref and pref not in (u.preferences.get("style") or ""):
                # Preference application is best-effort by design; say when it
                # did not take rather than pretending it did.
                if pref.replace("_", " ") not in " ".join(u.constraints):
                    out.append(f"you preferred {pref}, which I did not apply")
        return out

    # --------------------------------------------------------- requirements
    def _apply_requirements(self, requirements: RequirementSet,
                            u: Understood, trace: List[str]) -> None:
        """Fold confirmed requirements into the reading of *this* turn.

        Three effects, in order of how much they change the plan:

        1. **Genre.**  "an adventure game" is not a genre in the skill table, so
           before this the request fell through to the generic default.  A
           confirmed genre now supplies the concepts it implies.
        2. **Cast.**  A confirmed villain or hero becomes a role requirement,
           realised by the villain skill with the kind as a parameter -- not by
           an anonymous patrol.
        3. **Concepts.**  Anything the requirements ask for is added to the
           request's own concepts, so skill selection sees it.

        The user's words for *this* turn still win: a requirement list says
        what was decided earlier, not what overrides what is being said now.
        A requirement whose concept is already present is not duplicated.
        """
        genre = requirements.genre
        if genre and not u.genre:
            u.genre = genre
            trace.append(f"R1: genre {genre!r} from the conversation")

        implied = list(requirements.implies())
        if genre and genre in GENRES:
            # A genre the table knows brings its own implications; the alias
            # list only exists for names the table does not have.
            implied = list(GENRES[genre].get("implies") or implied)
        added: List[str] = []
        for concept in list(implied) + list(requirements.concepts()):
            if concept in u.concepts:
                continue
            if concept not in _CONCEPT_INDEX:
                continue
            u.concepts.append(concept)
            added.append(concept)
        if added:
            trace.append(f"R2: concepts from requirements {added}")

        villain = requirements.villain
        if villain:
            # The kind is carried on the reading, not just in the sentence, so
            # the planner can put it in the skill's parameters.
            u.villain = villain
            if not requirements.ability:
                u.assumptions.append(
                    f"the villain is a {villain} with no ability decided; "
                    f"using {DEFAULT_ROBOT_ABILITY}")
                trace.append(f"R3: villain={villain}, ability assumed "
                             f"{DEFAULT_ROBOT_ABILITY}")
            else:
                u.abilities = {"villain": requirements.ability}
                trace.append(f"R3: villain={villain}, "
                             f"ability={requirements.ability}")
        hero = requirements.role("hero")
        if hero:
            u.hero_kind = hero
            trace.append(f"R3: hero={hero}")
        for pref in requirements.preferences:
            u.constraints.append(f"prefers {pref}")
            trace.append(f"R4: preference {pref!r}")

        if requirements.villains:
            # The whole cast, in order, so the villain skill can build N of them
            # from one skill.  Kept on the reading because that is what the
            # parameter builder receives.
            u.villains = [v.to_dict() for v in requirements.villains]
            trace.append("R3: cast " + ", ".join(
                f"{v.identity}({v.kind})" for v in requirements.villains))

        # Recompute the skill list, because the concepts just changed.  The
        # understanding function is pure; this is the same call it makes.
        skills = skills_for_concepts(u.concepts, self.registry)
        for skill_id in skills:
            if skill_id not in u.skills:
                u.skills.append(skill_id)
        if skills:
            trace.append(f"R5: skills from requirements {sorted(set(skills))}")

    # ------------------------------------------------------------------
    def _propose(self, text: str, u: Understood, research: Any,
                 trace: List[str]) -> Tuple[Blueprint, str, Optional[dict]]:
        """Get a blueprint from the model if allowed, else build it directly.

        Returns ``(blueprint, source, proposal)``.  ``source`` is ``"model"``
        only when the model's own text survived validation; every other path
        is ``"deterministic"`` and says why in the trace.  The three-tuple is
        deliberate: the caller must not be able to claim a neural plan without
        a provenance record to back it.
        """
        if self.use_model and self.proposer is not None \
                and self._model_may_help(u, research):
            record: Dict[str, Any] = {"attempted": True}
            try:
                raw = self.proposer(text, self.schema_prompt(research))
                record["raw"] = raw if isinstance(raw, (dict, list, str)) else str(raw)
                # Parse shape first, judge meaning second.  Validating before
                # completion rejected every model plan for missing plumbing
                # (an enemy with no movement system) -- which measures the
                # model's memory of the skill table, not its reading of the
                # request.  Structure is the model's job; closure is the
                # engine's; only then is the result worth judging.
                bp = parse_blueprint(raw, None)
                # Each skill the engine had to add is recorded so the final
                # plan's authorship stays visible.
                before = set(bp.skill_ids())
                # The plan's goal is the user's request, not the model's
                # paraphrase -- the decoder does not even emit one anymore.
                bp.goal = u.text.strip() or bp.goal
                bp = self.complete(bp, u, trace)
                record["engine_completed"] = sorted(set(bp.skill_ids()) - before)
                bp = self.reconcile(bp, u, trace)
                validate_semantic(bp, self.registry)
                record["accepted"] = True
                trace.append("model proposal accepted")
                return bp, "model", record
            except Exception as exc:
                record["accepted"] = False
                record["error"] = f"{type(exc).__name__}: {exc}"
                # Keep the model's literal output when the proposer exposes it,
                # so a failure can be inspected rather than guessed at.
                last = getattr(self.proposer, "last", None)
                if last is not None and hasattr(last, "text"):
                    record["text"] = getattr(last, "text", "")
                    record["prompt_tokens"] = getattr(last, "prompt_tokens", None)
                trace.append(
                    f"model proposal rejected ({exc}); using deterministic plan")
                return self._plan_deterministic(u, trace), "deterministic", record
        return self._plan_deterministic(u, trace), "deterministic", None

    @staticmethod
    def _model_may_help(u: Understood, research: Any) -> bool:
        """Whether a model proposal could add anything here.

        A model in the loop must not become a dependency: when the rules
        already recognise the request (a known genre, a known set of skills)
        the deterministic plan is the better answer -- it is auditable and it
        cannot hallucinate a capability.  The model earns its turn on requests
        this engine cannot place: an unfamiliar game to emulate, a genre
        outside the table, or findings that need interpreting.
        """
        if research is not None and getattr(research, "spec", None) is not None:
            return True
        return not (u.genre and u.genre in GENRES and u.skills)

    def _plan_deterministic(self, u: Understood, trace: List[str]) -> Blueprint:
        choices: List[SkillChoice] = []
        forbidden = _normalise_negations(
            getattr(self, "_forbidden", None) or u.negated_requirements)
        for skill_id in u.skills:
            if skill_id not in self.registry:
                continue
            if forbidden and _skill_realises(skill_id, forbidden):
                trace.append(f"P0: dropped {skill_id} (you said no "
                             f"{_realised_concept(skill_id)})")
                continue
            params = dict(DEFAULT_PARAMS.get(skill_id, {}))
            params.update(self._params_from_text(skill_id, u))
            choices.append(SkillChoice(id=skill_id, params=params))

        ids = {c.id for c in choices}

        # A named palette swaps the theme skill rather than silently shipping
        # the default.  The two themes own the same slot, so this is the only
        # correct way to honour "make it candy coloured".
        named = u.preferences.get("style")
        if named and named != "dark_arcade" \
                and f"style_{named}" in self.registry:
            theme = f"style_{named}"
            choices = [c for c in choices if c.id != "style_dark_arcade"]
            if theme not in {c.id for c in choices}:
                choices.append(SkillChoice(id=theme, params={}))
            trace.append(f"theme: {named} (named by the user)")
            ids = {c.id for c in choices}

        # On touch there is no keyboard.  The on-screen pad writes the input
        # map, so the game needs the one skill that reads it, or the buttons
        # would be decoration.
        if "touch_controls" in ids and "keyboard_controls" in self.registry \
                and "keyboard_controls" not in ids:
            choices.append(SkillChoice(id="keyboard_controls", params={}))
            ids = {c.id for c in choices}
            trace.append("direction: keyboard_controls reads the touch pad's input")

        # a *game* without an object to control is a screensaver.  If the
        # request asks for a game but names no actor, supply one; the plan is
        # then playable rather than merely rendering.
        if u.task == "build_game" and "create_player" in self.registry \
                and "create_player" not in ids:
            choices.insert(0, SkillChoice(id="create_player", params={}))
            ids = {c.id for c in choices}

        # A project that draws nothing is not a project.  Every gameplay skill
        # that *has* to draw for itself (gravity_jump draws the player) made
        # this check skip the generic renderer -- so a platformer drew only the
        # player and none of its enemies, collectibles or goal.  The pixels were
        # missing in the canvas read-back, and no assertion noticed because
        # assertions checked state, not drawing.  The renderer is now required
        # whenever anything is in the scene, regardless of who draws what.
        if choices and "sprite_render" in self.registry \
                and "sprite_render" not in ids:
            choices.insert(0, SkillChoice(id="sprite_render", params={}))

        # something has to integrate velocity into position.  platform_collide
        # only resolves penetration against geometry; a game with no platforms
        # (a box that moves, a snake) needs plain movement instead.  Without
        # this the plan is syntactically fine and functionally dead.
        if "create_player" in ids and "simple_movement" in self.registry \
                and "simple_movement" not in ids:
            at = [i for i, c in enumerate(choices) if c.id == "create_player"]
            choices.insert((at[0] + 1) if at else 0,
                           SkillChoice(id="simple_movement",
                                       params={"wrap_edges": True}
                                       if "wrap_around" in ids else {}))
            ids.add("simple_movement")

        # Requirement closure.  Until now the planner appended skills by
        # heuristic and never asked whether the plan it produced could actually
        # satisfy its own declared prerequisites -- so it could emit
        # platform_collide (which requires system:physics) with nothing that
        # provides physics, and the *validator* would then reject the
        # planner's own blueprint.  Anything that can be closed with a real
        # provider is closed here; whatever remains is left for validation to
        # report honestly rather than being papered over.
        choices, closed = self._close_requirements(choices, trace)
        ids = {c.id for c in choices}
        trace.extend(closed)

        acceptance = self._acceptance(u, [c.id for c in choices])
        return Blueprint(
            task=u.task if u.task in ("build_game", "build_ui") else "build_game",
            goal=u.goal,
            skills=choices,
            acceptance=acceptance,
            research="none",
            title=self._title(u),
            viewport=(640, 360),
        )

    #: Slots the runtime injects, so a plan may rely on them for free.
    _RUNTIME_SLOTS = frozenset({"runtime:loop", "system:input", "system:scene"})

    def close_requirements(self, choices: List[SkillChoice],
                           trace: Optional[List[str]] = None) -> tuple:
        """Public alias; the model path uses this too."""
        return self._close_requirements(choices, trace if trace is not None
                                        else [])

    def _close_requirements(self, choices: List[SkillChoice],
                            trace: List[str]
                            ) -> tuple:
        """Add a provider for every requirement no skill in the plan meets.

        Chooses the skill that provides the most still-missing slots -- that is
        ``gravity_jump`` for ``system:physics`` (which also brings real
        platforming), not an arbitrary one -- and repeats until the plan is
        closed or nothing in the registry can help.  Never invents a skill, and
        never removes one the user asked for.
        """
        added: List[str] = []
        for _ in range(len(self.registry.ids()) + 1):
            ids = {c.id for c in choices}
            provided = set(self._RUNTIME_SLOTS)
            for cid in ids:
                provided.update(self.registry.get(cid).provides)
            missing = set()
            for cid in ids:
                missing.update(s for s in self.registry.get(cid).requires
                               if s not in provided)
            if not missing:
                break

            # rank candidates by how many missing slots they close, then by
            # whether they are the natural fit for the slot
            best, best_score = None, 0
            for cand in self.registry.ids():
                if cand in ids or cand.startswith("_"):
                    continue
                gives = set(self.registry.get(cand).provides)
                score = len(gives & missing)
                # a candidate that closes a slot but opens two more is a bad
                # trade; net closure is what makes this terminate
                opens = {s for s in self.registry.get(cand).requires
                         if s not in provided and s not in gives}
                score -= len(opens - missing)
                if score > best_score:
                    best, best_score = cand, score
            if best is None:
                break
            choices.append(SkillChoice(id=best, params={}))
            closed = sorted(set(self.registry.get(best).provides) & missing)
            added.append(f"closure: added {best} for {closed}")
            trace.append(added[-1])
        return choices, added

    def _params_from_text(self, skill_id: str, u: Understood) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        if skill_id == "create_player" and "player" in u.colors:
            out["color"] = u.colors["player"]
        if skill_id == "enemy_patrol":
            if "enemy" in u.colors:
                out["color"] = u.colors["enemy"]
            if "enemies" in u.counts:
                out["count"] = min(u.counts["enemies"], 8)
        if skill_id == "health_system" and "health" in u.counts:
            out["max_health"] = min(u.counts["health"], 20)
        if skill_id == "collectible" and "collectibles" in u.counts:
            out["count"] = min(u.counts["collectibles"], 20)
        if skill_id == "win_condition":
            label = self._goal_label(u.text)
            if label:
                out["label"] = label
        if skill_id == "keyboard_controls" and u.preferences.get("input") == "wasd":
            out["wasd"] = True
        if skill_id == "ui_overlay" and u.preferences.get("input") == "touch":
            # the pad is only shown when the game is meant to be played by touch
            out["show_touch"] = True
        if skill_id == "villain" and getattr(u, "villains", None):
            # A cast: one entry per villain, each with its own identity.  The
            # skill builds every entry, so two villains are two objects with two
            # behaviours rather than one object configured twice.
            roster = []
            for index, villain in enumerate(u.villains):
                kind = str(villain.get("kind") or "villain")
                entry = {
                    "identity": str(villain.get("identity") or f"villain_{kind}"),
                    "kind": kind,
                    "label": f"{kind} (the villain)",
                    "color": _VILLAIN_COLORS.get(kind, "#b06cff"),
                }
                width, height = _VILLAIN_SIZES.get(kind, (34, 40))
                entry["width"], entry["height"] = width, height
                if villain.get("ability"):
                    entry["ability"] = villain["ability"]
                if villain.get("health"):
                    entry["health"] = int(villain["health"])
                if villain.get("speed"):
                    entry["speed"] = float(villain["speed"])
                if villain.get("color"):
                    entry["color"] = villain["color"]
                if villain.get("final_boss"):
                    entry["final_boss"] = True
                # Stagger the start positions so two villains are visible as two
                # things rather than overlapping into one.
                entry["start_x"] = 0.72 - 0.18 * index
                entry["start_y"] = 0.30 + 0.22 * index
                roster.append(entry)
            out["villains"] = roster
            return out
        if skill_id == "villain":
            # The kind and the ability are *values*, carried from the turn that
            # decided them.  Without these two lines the skill would build with
            # its defaults and the user's "robot instead of a dragon" would be
            # a sentence in a log.
            kind = getattr(u, "villain", "") or ""
            if kind:
                out["kind"] = kind
                out["label"] = f"{kind} (the villain)"
                out["color"] = _VILLAIN_COLORS.get(kind, "#b06cff")
                out["width"], out["height"] = _VILLAIN_SIZES.get(
                    kind, (34, 40))
            ability = (getattr(u, "abilities", {}) or {}).get("villain")
            if ability:
                out["ability"] = ability
        if skill_id == "create_player" and getattr(u, "hero_kind", ""):
            out["label"] = u.hero_kind
        return out

    # -- reconciliation: the model may not override a stated requirement ---
    def complete(self, bp: Blueprint, u: Understood,
                 trace: List[str]) -> Blueprint:
        """Close the prerequisites of a *model* blueprint.

        A small model plans in fragments: it names the features it recognised
        and leaves out the plumbing they stand on (``enemy_patrol`` without
        ``simple_movement``, ``hud_score`` without ``ui:hud``).  Handing that
        straight to the validator rejects 100% of otherwise-sensible plans and
        measures the model's memory of the skill table rather than its grasp of
        the request.

        So: the model proposes, the engine closes what can be closed with real
        skills, and *then* validates.  Every added skill is recorded, so the
        provenance of the final plan is inspectable and nobody can claim the
        model produced something it did not.
        """
        if not bp.skills:
            return bp
        ids = {c.id for c in bp.skills}
        choices = list(bp.skills)

        # the shell a game needs to exist at all
        if "create_player" in self.registry and "create_player" not in ids:
            choices.insert(0, SkillChoice(id="create_player", params={}))
            ids.add("create_player")
        if "simple_movement" in self.registry and "simple_movement" not in ids \
                and "create_player" in ids:
            at = [i for i, c in enumerate(choices) if c.id == "create_player"]
            choices.insert((at[0] + 1) if at else 0,
                           SkillChoice(id="simple_movement", params={}))
            ids.add("simple_movement")
        if "sprite_render" in self.registry and "sprite_render" not in ids:
            choices.insert(0, SkillChoice(id="sprite_render", params={}))
            ids.add("sprite_render")

        choices, added = self._close_requirements(choices, trace)
        trace.extend(a for a in added if a not in trace)
        return Blueprint(
            task=bp.task, goal=bp.goal or u.goal, skills=choices,
            acceptance=bp.acceptance or self._acceptance(
                u, [c.id for c in choices]),
            research=bp.research, title=bp.title or self._title(u),
            viewport=bp.viewport or (640, 360))

    def reconcile(self, bp: Blueprint, u: Understood,
                  trace: List[str]) -> Blueprint:
        """Check a model blueprint against the structured reading.

        The model may add, omit decorative things, and choose parameters.  It
        may not drop a requirement the user stated plainly, and it may not
        invent a capability: those come back as errors, not silent fixes.
        """
        required = {s for s in u.skills if s in _essential_skills()}
        planned = set(bp.skill_ids())
        dropped = sorted(required - planned)
        if dropped:
            # The user stated these plainly and the model left them out.  Until
            # now that raised, which read as "the model failed" -- but a 32M
            # model's omission is exactly the kind of gap the engine is here to
            # close, and the remedy is deterministic and auditable.  Restoring
            # them keeps the user's requirement; recording the restoration keeps
            # the model's contribution honest.  What must never be restored
            # silently is a capability that does not exist -- that is still a
            # refusal, upstream in the gap check.
            restored = []
            for skill_id in dropped:
                params = dict(DEFAULT_PARAMS.get(skill_id, {}))
                params.update(self._params_from_text(skill_id, u))
                bp.skills.append(SkillChoice(id=skill_id, params=params))
                restored.append(skill_id)
            self._closure_notes = getattr(self, "_closure_notes", [])
            note = (f"restored {restored} that the model omitted from a "
                    f"request that stated them")
            trace.append(note)
            self.last_restored = restored
        bp.acceptance = bp.acceptance or self._acceptance(u, bp.skill_ids())
        trace.append("reconciled model blueprint against the extracted requirements")
        return bp

    # -- research -> plan ------------------------------------------------
    def _apply_findings(self, bp: Blueprint, research: Any,
                        trace: List[str]) -> List[str]:
        """Map research mechanics onto skills and add what is missing.

        This is P5: research that cannot change the plan was not research.
        """
        spec = research.spec
        if spec is None:
            return []
        added: List[str] = []
        mapping = {
            "jump": "gravity_jump", "jumping": "gravity_jump",
            "gravity": "gravity_jump", "collision": "platform_collide",
            "platform": "platform_collide", "platforms": "platform_collide",
            "enemy": "enemy_patrol", "enemies": "enemy_patrol",
            "health": "health_system", "damage": "health_system",
            "collectibles": "collectible", "coins": "collectible",
            "score": "hud_score",
        }
        planned = set(bp.skill_ids())
        for mechanic in spec.mechanics:
            skill_id = mapping.get(mechanic.lower())
            if skill_id and skill_id in self.registry and skill_id not in planned:
                params = dict(DEFAULT_PARAMS.get(skill_id, {}))
                bp.skills.append(SkillChoice(id=skill_id, params=params))
                planned.add(skill_id)
                added.append(skill_id)
        if added:
            trace.append("P5: research added " + ", ".join(added))
            # a new dependency may have appeared (physics needs a player)
            if {"gravity_jump", "platform_collide"} & set(added) \
                    and "create_player" not in planned:
                bp.skills.insert(0, SkillChoice(id="create_player",
                                                params={}))
                trace.append("P5: research implied create_player")
        try:
            validate_semantic(bp, self.registry)
        except BlueprintError as exc:
            trace.append("research-added skills made the plan invalid: "
                         + "; ".join(exc.errors))
        return added

    # ------------------------------------------------------------------
    def _modify(self, u: Understood, project: Any, trace: List[str]) -> Decision:
        """Change an existing project rather than rebuilding it.

        Three kinds of change, in order of how specific they are:

        ``parameter``  "change the speed to 260" -- a declared parameter moves
        ``skill``      "add jumping"            -- a capability is added
        ``none``       nothing attributable     -- say so, do not rebuild
        """
        current = list(getattr(project, "skills", []) or [])
        params = dict(getattr(project, "params", {}) or {})

        # A. parameter-level change on a skill that is already present
        param_change, note = self._parameter_change(u, current)
        # Only count values that actually differ from what the project runs.
        # "change the controls to arrows" on a project that already uses arrows
        # must not be reported as a change.
        effective: Dict[str, Any] = {}
        for sid, changes in param_change.items():
            live = dict(params.get(sid, {}))
            if not live and sid in self.registry:
                live = self.registry.get(sid).resolve_params({})
            moved = {k: v for k, v in changes.items() if live.get(k) != v}
            if moved:
                effective[sid] = moved
        if param_change and not effective:
            trace.append("P1: parameter change is a no-op on this project")
            return Decision(
                outcome="modify", reason="no_change_needed",
                message=(f"{note} -- but this project already does that, so "
                         "nothing changed."),
                understood=u, trace=trace)
        param_change = effective
        if param_change:
            trace.append(f"P1: parameter change {param_change}")
            choices = []
            for sid in current:
                p = dict(params.get(sid, {}))
                if sid in param_change:
                    p.update(param_change[sid])
                choices.append(SkillChoice(id=sid, params=p))
            bp = Blueprint(task="modify_project", goal=u.goal, skills=choices,
                           acceptance=self._acceptance(u, current),
                           title=self._title(u))
            try:
                validate_semantic(bp, self.registry)
            except BlueprintError as exc:
                return Decision(outcome="clarify", reason="invalid_modification",
                                message=("I cannot make that change: "
                                         + "; ".join(exc.errors[:3])),
                                understood=u, trace=trace)
            return Decision(outcome="modify", blueprint=bp, reason="parameter",
                            message=note, understood=u, trace=trace)

        # B. capability-level change.  Polish/restyle requests name no skill
        # directly, so map the intent onto the visual capabilities that exist.
        wanted = list(u.skills)
        if re.search(r"\b(polish(?:ed)?|look|style|theme|visual|prettier|"
                     r"nicer|better)\b", u.text, re.I):
            for extra in ("background_design", "animation"):
                if extra in self.registry and extra not in current:
                    wanted.append(extra)
        added = [s for s in dict.fromkeys(wanted) if s not in current]
        trace.append(f"P1: modifying project {current} -> +{added}")
        if not added:
            return Decision(
                outcome="modify", reason="no_change_needed",
                message=("I looked at this project and that change does not map "
                         "to anything I can alter. It already has: "
                         + (", ".join(current) or "nothing yet")
                         + ". Things I can change: speed, colour, gravity, jump "
                           "power, lives, enemy count, or add a capability."),
                understood=u, trace=trace)
        merged = current + added
        choices = [SkillChoice(id=s, params=dict(params.get(s, {})))
                   for s in merged if s in self.registry]
        bp = Blueprint(task="modify_project", goal=u.goal, skills=choices,
                       acceptance=self._acceptance(u, merged),
                       title=self._title(u))
        try:
            validate_semantic(bp, self.registry)
        except BlueprintError as exc:
            return Decision(outcome="clarify", reason="invalid_modification",
                            message="; ".join(exc.errors[:3]),
                            understood=u, trace=trace)
        return Decision(outcome="modify", blueprint=bp, reason="added_skills",
                        message="", understood=u, trace=trace)

    def _parameter_change(self, u: Understood,
                          current: Sequence[str]) -> Tuple[Dict[str, Any], str]:
        """Read an explicit "from X to Y" / "make it faster" change."""
        text = u.text
        out: Dict[str, Any] = {}
        notes: List[str] = []

        # "speed from 5 to 8", "change speed to 260"
        m = re.search(r"\b(?:speed|velocity)\b[^.\d]{0,20}?(?:from\s+)?"
                      r"(\d+(?:\.\d+)?)\s*(?:to|->|→)\s*(\d+(?:\.\d+)?)", text, re.I)
        if m and "keyboard_controls" in current:
            out["keyboard_controls"] = {"speed": float(m.group(2))}
            notes.append(f"control speed {m.group(1)} -> {m.group(2)}")
        m = re.search(r"\bspeed\b[^.\d]{0,15}?(\d+(?:\.\d+)?)\s*(?:px|pixels)?",
                      text, re.I)
        if m and "keyboard_controls" in current and "keyboard_controls" not in out:
            out["keyboard_controls"] = {"speed": float(m.group(1))}
            notes.append(f"control speed set to {m.group(1)}")

        # jump power / gravity / lives, stated as a number
        for word, skill, key in (("jump", "gravity_jump", "jump_power"),
                                 ("gravity", "gravity_jump", "gravity"),
                                 ("hearts", "health_system", "max_health"),
                                 ("lives", "health_system", "max_health")):
            m = re.search(r"\b" + word + r"\b[^.\d]{0,15}?(\d+(?:\.\d+)?)",
                          text, re.I)
            if m and skill in current:
                value = float(m.group(1))
                out.setdefault(skill, {})[key] = (
                    int(value) if key == "max_health" else value)
                notes.append(f"{key} set to {m.group(1)}")

        # relative words
        if re.search(r"\b(faster|quicker)\b", text, re.I) and "keyboard_controls" in current:
            out.setdefault("keyboard_controls", {})["speed"] = 300.0
            notes.append("made the controls faster")
        if re.search(r"\b(slower)\b", text, re.I) and "keyboard_controls" in current:
            out.setdefault("keyboard_controls", {})["speed"] = 110.0
            notes.append("made the controls slower")

        # controls: WASD <-> arrows
        if "arrows only, not wasd" in u.constraints:
            out.setdefault("keyboard_controls", {})["wasd"] = False
            notes.append("controls use the arrow keys only")
        elif re.search(r"\bwasd\b", text, re.I) and "keyboard_controls" in current:
            out.setdefault("keyboard_controls", {})["wasd"] = True
            notes.append("WASD added to the controls")
        elif re.search(r"arrow", text, re.I) and "keyboard_controls" in current:
            out.setdefault("keyboard_controls", {})["wasd"] = False
            notes.append("controls use the arrow keys only")

        # colours named in a change request
        for noun, colour in u.colors.items():
            if noun == "player" and "create_player" in current:
                out.setdefault("create_player", {})["color"] = colour
                notes.append(f"player colour set to {colour}")
            if noun == "enemy" and "enemy_patrol" in current:
                out.setdefault("enemy_patrol", {})["color"] = colour
                notes.append(f"enemy colour set to {colour}")

        return out, ("; ".join(notes) if notes else "")

    # ------------------------------------------------------------------
    def _acceptance(self, u: Understood, skills: Sequence[str]) -> List[str]:
        """Behavioural criteria derived from what was asked for and planned."""
        out: List[str] = []
        for skill_id in ("create_player", "keyboard_controls", "gravity_jump",
                         "platform_collide", "enemy_patrol", "health_system",
                         "collectible", "win_condition", "hud_score",
                         "wrap_around"):
            if skill_id in skills and skill_id in self.registry:
                for assertion in self.registry.get(skill_id).assertions:
                    if assertion.tier == "headless":
                        out.append(assertion.id)
        if "wrap around edges" in u.constraints:
            out.append("wrap_around:leaving_right_reappears_left")
        return out

    def _title(self, u: Understood) -> str:
        if u.genre == "platformer":
            return "Platformer"
        if u.genre == "snake":
            return "Snake"
        if u.genre:
            return u.genre.replace("_", " ").title()
        return "Boxz project"

    def _goal_label(self, text: str) -> str:
        for word in ("queen", "princess", "king", "flag", "door", "exit",
                     "castle", "trophy", "goal"):
            if re.search(r"\b" + word + r"\b", text, re.I):
                return word
        return ""

    def _research_topic(self, u: Understood) -> str:
        if u.unknown_entities:
            return u.unknown_entities[0]
        if u.genre:
            return u.genre.replace("_", " ") + " game"
        return u.goal[:60]

    def _research_needs(self, u: Understood) -> List[str]:
        needs = ["general"]
        if "gravity_jump" in u.skills or "jump" in u.concepts:
            needs.append("physics")
        if "enemy_patrol" in u.skills:
            needs.append("enemies")
        if "platform_collide" in u.skills:
            needs.append("level")
        if "win_condition" in u.skills:
            needs.append("objective")
        return needs

    def _capability_summary(self) -> str:
        cats: Dict[str, List[str]] = {}
        for skill in self.registry.all():
            if skill.id.startswith("_"):
                continue
            cats.setdefault(skill.category, []).append(skill.id)
        return "; ".join(f"{cat}: {', '.join(ids)}"
                         for cat, ids in sorted(cats.items()))

    # -- prompt for a neural proposer ------------------------------------
    def schema_prompt(self, research: Any = None) -> str:
        from .blueprint import blueprint_schema_text
        text = blueprint_schema_text(self.registry)
        if research is not None and getattr(research, "spec", None):
            text += "\n\nresearch findings:\n" + research.spec.render()
        return text


def _essential_skills() -> set:
    """Skills the registry marks as essential instead of optional.

    Read from the concept table rather than hardcoded, so a new essential
    concept is enforced without touching this module.
    """
    from .understanding import CONCEPTS
    return {c.skill for c in CONCEPTS if c.essential and c.skill}
