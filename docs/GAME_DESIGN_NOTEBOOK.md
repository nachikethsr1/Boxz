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
