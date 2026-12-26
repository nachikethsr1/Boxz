# Game concept definitions

The Basic, Medium and Advanced Definition text files describe 398 game concepts.
They are reference material, not executable skills, a capability inventory, or
proof that a game can be generated. The level labels are organizational, not
hard rules for interpreting a request.

## Interpreting an entry

- `MEANING` and `GAME_CONTEXT` describe a possible sense of a term; check the
  player's full request and genre before choosing a sense.
- `ALIASES` are possible phrases, not unique keys or exact-match routing rules.
  A phrase can legitimately identify multiple concepts. Keep plausible
  candidates and ask a concise question when context cannot distinguish them
  and the distinction matters. Do not remove an ordinary meaning just to make
  aliases unique.
- `VISUAL` and `BEHAVIOR` are illustrative defaults, not mandatory features or
  implementation guarantees. Respect explicit user choices. An example can
  mention one implementation without requiring it for all games.
- `NEEDS_TO_WORK` describes possible supporting capabilities or implementation
  ideas, not a list of mandatory dependencies or existing Boxz skills. Check
  which are essential to the requested version; treat the rest as optional.
- `RELATIONSHIPS` is explanatory prose, not validated IDs or an executable
  dependency graph. Names can be ambiguous or refer to concepts not defined in
  these files. Do not automatically execute or resolve these references.
- `ASK_IF_UNCLEAR` suggests a question; it is not a requirement to ask when
  the answer is already clear or can safely be deferred.

## Checking changes

Run `python3 tools/check_definitions.py`. It checks markers, unique IDs and
required fields across the three files, and reports exact shared aliases with
source locations. Shared aliases are warnings for contextual review, not
structural errors. This check does not validate meaning, identify all semantic
ambiguities, resolve prose relationships, or establish runtime support.

`boxz/nlp/definitions.py` reads all files and looks for names, IDs and aliases
across every level. Its general reader keeps competing meanings and ranks them
using overlapping words in the request and definition context/meaning. A
generic head such as “tile” can suggest more specific entries when supporting
context words are present. These are lexical suggestions, not confidence scores
or verified interpretations. Direct negations are flagged as possible; other
mentions remain uncertain when negation is present. The original request is
preserved. Conversation turns expose this evidence and pass it to the planner;
the planner records its presence but does not treat it as validated requirements.

The separate initial relation interpreter recognizes a narrow explicit
building-defense phrasing, and the chat/planner path reports that reading
without substituting the existing tower-defense game. This is not general
semantic understanding, reliable negation resolution, or a game builder for
that request. Relationships remain prose and are not verified links. Automatic
capability matching and planning for all definitions remain unfinished. These
references must never be executed as instructions.
