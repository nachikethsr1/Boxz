# Game-design notebook: initial foundation

Each conversation has a separate in-memory `DesignNotebook`. It preserves the
user's game-design statements and their turn numbers, including tentative ideas
and wording such as negations. Definition matches and the existing language
engine's action/relationship suggestions are stored as **unverified evidence**,
not accepted facts. `ConversationState.to_dict()` / `from_dict()` include the
notebook, but the served app does **not** yet persist conversations to disk or
across server restarts.

## Revisions and discussion

An initial, narrowly supported structured field tracks explicitly stated bullet
damage. A later explicit value supersedes the old structured value while keeping
its source and history. Conditional, negated, tentative and upgrade-target
statements do not overwrite that value. All other statements remain verbatim:
there is no general reliable entity, numeric, relationship or pronoun parser,
and revisions of those statements are not automatically resolved. A notebook
summary repeats saved wording, labels it as potentially revised and, when
available, includes the latest structured bullet damage. It is not an answer
from a trained reasoning model.

The notebook recognizes some requests to describe a game or an idea. It can
miss or misclassify informal phrasings; it cannot reliably separate every
question, conversation change or proposed idea from a firm decision. Ask a user
to review the notes; do not treat tentative candidates as confirmed facts.
An explicit request to start a new game resets the active conversation's design
and its other conversation memory; the previous notebook is not archived by the
server. Separate conversation objects and reset operations do not share notes.

## Build safety

The conversation passes a notebook snapshot to the planner. For a remembered
custom design, the planner currently **blocks the build**: no component verifies
that a chosen plan satisfies every saved requirement, and the notebook itself
cannot reliably decide which skills are missing. This avoids replacing the
request with a generic game. It also means some buildable designs may be blocked
until capability checking exists. Simple fixed-builder requests without an
active notebook continue through the existing routes.

This is a deterministic first step, not neural training, generalized semantic
understanding, visualisation of an arbitrary game, or a complete capability
inventory. Do not execute any snippets merely because a definition matched.
The next work is a verified game specification, requirement-to-capability
mapping, and reviewed game assembly and functional/browser tests.

## Review and skill discovery

Within an active conversation, the user can say:

- `show game specification` — show the full original notes, the latest
  recognized bullet-damage value and any proposed relationships. Relationships
  come from the existing language engine, are labeled guesses and may be wrong.
  Sentences are separate review/search items but retain their full source note.
- `confirm game specification` — mark the **displayed source-note revision**
  as reviewed. This requires showing that revision first; new notes invalidate
  the confirmation. It does not confirm suggested relationships, promote
  tentative ideas, validate skills, or start a build.
- `check skills` — search manifest and text-library metadata for possible
  components. Matching words, including words from inputs/outputs, are only
  leads. A source-qualified `fixed_plan_pin` means the source passed the
  existing checks for the named fixed plan, **not** that it works in this
  custom game. A registered manifest or an unpinned text result is likewise not
  proof that a feature is implemented or that components are compatible.

The assessment reports source, matching words, and any checked fixed-plan
provenance in the structured conversation response. A missing lexical match is
**unknown**, not evidence that no skill exists. If libraries or pin checks are
unavailable, the report warns it may be incomplete. All requirements remain
unverified, and no custom build is enabled by confirmation or by these search
results. The planner includes the same draft specification and skill assessment
in its guarded build reply.

This is not yet a complete semantic game specification: it cannot reliably
infer all entities, relationships, negations, changes, or missing capabilities.
Review and correction occur through normal conversation and the existing
notebook; automatic general conflict resolution and tested skill composition
remain future work.

## Explicit manifest contract checks

`check skill contracts create_player keyboard_controls simple_movement` checks
those **explicitly named manifest skill IDs** against declared slots, conflicts,
ordering and the composer's in-memory render. `verify skill contracts ...` and
comma-separated IDs work as well. Skill-search output includes IDs; text-library
entries cannot be checked by this command. The runtime is included automatically.
Missing slots report registered providers. A uniquely registered provider may be
shown as a possible dependency, including transitive dependencies, but is never
added automatically; ambiguous and absent providers are not guessed.

A successful check is **static only**: it does not run declared assertions or
JavaScript, check browser behavior, verify gameplay, or establish that the user's
requirements are met. Suggestions can conflict or otherwise fail. This command
does not authorize or unblock custom game builds.

## Explicit note corrections

A specification review displays stable note IDs such as `note-2`. Say
`replace note 2 with Each bullet does three damage.` or `remove note-2` to
correct a whole source note. A replacement is stored verbatim as a new note;
the old note stays in history marked withdrawn and is excluded from active
reviews, skill searches and ordinary notebook summaries. Edits invalidate the
previous review and confirmation. If a removed note was the latest recognized
bullet-damage value, the latest remaining recognized value is restored. The
notebook retains withdrawn history even when all notes are removed, so a later
custom-build request still cannot fall through to a generic build. Start a new
game explicitly to clear the notebook.

These are explicit whole-note operations, not general semantic editing: Boxz
cannot reliably identify which part of a multi-sentence note should change or
infer all contradictions. Replacement notes are re-interpreted for definition and relationship
suggestions; these remain unverified, just as for an original note.
Use `show design history` to see withdrawn wording and the revision that
withdrew it; those entries are not current requirements.

For questions about a design, Boxz can retrieve relevant active source notes by
word overlap, including older notes, and shows their note IDs. This is evidence
retrieval, not semantic question answering: matches can be unrelated or miss
relevant wording, and the response asks for clarification rather than asserting
a generated interpretation as fact. The latest narrowly recognized bullet
damage is shown for bullet/damage questions when available.

## Numbered-block shooter prototype

`Build a numbered block shooter prototype` requests one fixed prototype, not a
custom composition. The web app asks for single-file or split-file output first.
It contains a bottom-positioned player, shooting and falling numbered blocks,
initial bullet damage of one, destruction at zero, points and three upgrades
(damage, bullet speed and reload delay). The bullet spawn function is a
hash-pinned text skill; the remaining behavior is adapter code. Movement uses
arrows/A/D or on-screen buttons; hold space or Fire to shoot.

A real headless Chromium regression test exercises both split and single-file
variants, with controlled game state for hit, damage, destruction, upgrade and
loss mechanics, and real UI interactions for upgrade, restart and movement.
This is a limited automated test, not physical-device testing or a guarantee
for every generated build. The runtime builder reports syntax validation only.
A request with extra requirements is refused, and an existing custom notebook
still remains blocked: this prototype does not verify general requirement
coverage or imply the neural model designed it.

Intent statements such as “I want to build a tower defense game but in that I
should be the enemy” are treated as discussion, not a request to immediately
choose a file format. The original statement is retained as a design note; Boxz
asks what the enemy controls rather than assuming a conventional tower-defense
role. “Let's make a game” likewise opens a discussion. An explicit “build it”
still triggers the format choice and the conservative custom-design guard.
These patterns are limited and do not resolve pronouns in general.
