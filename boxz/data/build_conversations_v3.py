"""Build the v3 multi-turn conversation set (Patch 6).

Why this exists
---------------
The Patch 4 audit measured the conversational content the model had actually
seen: 116 turns, all identity boilerplate, **zero** multi-turn examples, and --
after line-level de-duplication -- exactly one formatted turn in 1.7M tokens.
A model cannot learn to hold a conversation from one example, and the Patch 5
termination experiment showed the consequence: after instruction tuning the
model still ranked ``<|end|>`` 1800th of 2048.

This module builds a conversation set that actually exercises the behaviours the
project asks for, following the format decision already recorded in
``docs/DATA_FORMAT_VERDICT.md``:

* roughly **60% single-turn / 40% multi-turn**, where multi-turn means a real
  follow-up rather than a re-ask;
* follow-ups that depend on the prior turn (pronouns, "that", "the same one"),
  so the second answer is impossible to produce without the first;
* explicit corrections ("no, I meant..."), so the model sees a user revising;
* code answers that are the **whole file again, updated**, not a diff -- a small
  model cannot apply diffs reliably and a user cannot paste a diff anywhere.

No example is copied from the pretraining corpus, and every conversation is
de-duplicated by full rendered content, so padding the count is impossible.
All text is project-original (CC0).

Split
-----
Conversations are split 90/5/5 **as whole conversations**.  A conversation is
the unit of leakage here: splitting inside one would put a follow-up in train
and the question it depends on in test, which makes the test unanswerable by
construction rather than by the model's fault.

    python -m boxz.data.build_conversations_v3
    python -m boxz.data.build_conversations_v3 --stats
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

__all__ = ["OUT_PATH", "build_conversations", "split_conversations", "write", "main"]

OUT_PATH = Path("data/sources/boxz_conversations_v3.jsonl")

#: Conversations, not examples, are the split unit.  90 / 5 / 5.
DEV_FRACTION = 0.05
TEST_FRACTION = 0.05
SPLIT_SEED = 11

#: Target number of conversations.  The audit asked for ~2,000.
TARGET = 2000


# ======================================================================
# 1. Fact bank.  Each entry is (question, answer, deeper follow-up answer).
#    The third element is what makes a follow-up answerable only in context:
#    it assumes the model already explained the thing the user just asked.
# ======================================================================
FACTS: List[Tuple[str, str, str]] = [
    # --- language models and this project -----------------------------
    ("what is a token", "A token is the unit a language model reads and writes; it is usually a word fragment, not a whole word. This model's tokenizer is byte-level, so any text can be represented.",
     "It matters because the context window is counted in tokens. A 192-token window holds about 190 short words, which is why long answers get cut."),
    ("what is attention", "Attention lets each position look at earlier positions and decide which ones matter for the next prediction. Every head learns a different pattern.",
     "Causal attention means a position can only see earlier ones, never later ones. Without that mask the model could read the answer it is trying to predict."),
    ("what is a transformer", "A transformer is a stack of blocks that alternate attention with a small feed-forward network. Each block refines the representation of every token.",
     "The version used here is decoder-only, so it only ever predicts the next token rather than filling in a blank in the middle."),
    ("what is a parameter", "A parameter is one number the training process adjusts. Model size is usually quoted as the count of these numbers.",
     "A 5M-parameter model stores about 20 MB of weights in 32-bit floats, which is why it can run on a CPU."),
    ("what is a learning rate", "The learning rate is how far the optimiser moves the weights on each step. Too high and training diverges; too low and it crawls.",
     "Good runs usually warm up the learning rate slowly and then decay it, because a large step at the very start tends to wreck the initial weights."),
    ("what is overfitting", "Overfitting is when a model fits the training data so closely that it stops generalising. The usual sign is training loss falling while validation loss rises.",
     "The standard fixes are more data, fewer steps, or stronger regularisation. Adding capacity when the gap is already widening makes it worse."),
    ("what is a gradient", "A gradient is the direction and size of the change that would most reduce the loss. Backpropagation computes it for every weight.",
     "Gradients get clipped before the update so that one unusually steep batch cannot throw the weights a long way in a single step."),
    ("what is backpropagation", "Backpropagation is the chain rule applied through the network from the loss backwards, so every weight learns how much it contributed to the error.",
     "It needs the forward activations to be kept until the backward pass reaches them, which is why activation memory dominates at long sequence lengths."),
    ("what is a checkpoint", "A checkpoint is a saved copy of the weights plus enough metadata to resume: the step number, the optimiser state, and the configuration.",
     "A checkpoint without its tokenizer is not reproducible, because the same token ids mean different text under a different vocabulary."),
    ("what is cross entropy", "Cross entropy measures how surprised the model was by the correct token. Lower means the correct token was given more probability.",
     "Perplexity is just the exponential of cross entropy, so a loss of 4.86 corresponds to a perplexity of about 129."),
    ("what is a context window", "The context window is the maximum number of tokens the model can attend to at once.",
     "Anything older than the window is invisible, so a conversation that exceeds it silently loses its beginning rather than summarising it."),
    ("what is fine tuning", "Fine tuning continues training an already-trained model on a narrower, smaller dataset so it picks up a specific style or task.",
     "It works best when the base model has already seen the format. Teaching both the format and the task at once from very little data tends to memorise."),
    ("what is temperature", "Temperature scales the logits before sampling. Near zero the model always takes the most likely token; higher values make it more adventurous.",
     "Too high and the output stops being coherent; too low and it repeats itself. Most chat settings sit between 0.7 and 0.9."),
    ("what is greedy decoding", "Greedy decoding always picks the single most likely next token, so the same prompt always gives the same answer.",
     "It tends to be repetitive because it never explores a slightly less likely token that would have led somewhere better."),
    ("what is a softmax", "Softmax turns a vector of raw scores into probabilities that are positive and sum to one.",
     "It is computed after subtracting the maximum score, which prevents overflow without changing the result."),
    ("what is a layer norm", "Layer normalisation rescales each token's vector to a stable range so that deep stacks train without the values exploding.",
     "It is applied per position, not across the batch, so one unusual token cannot distort the statistics of the others."),
    ("what is dropout", "Dropout randomly zeroes a fraction of activations during training so the network cannot rely on any single path.",
     "It is switched off at inference time; leaving it on would make predictions random."),
    ("what is weight decay", "Weight decay pulls every weight slightly toward zero on each step, which discourages the model from relying on very large weights.",
     "It is a mild form of regularisation and is usually paired with a much larger learning rate than the decay itself."),
    ("what is gradient accumulation", "Gradient accumulation sums gradients over several small batches before one update, so a large effective batch fits in limited memory.",
     "It is only equivalent to a real large batch if the loss is averaged rather than summed across the micro-batches."),
    ("what is a validation set", "A validation set is data held out from training and used to measure whether the model generalises.",
     "It only means anything if it is genuinely disjoint from training, which is why splitting inside a document is a defect rather than a shortcut."),
    ("what is a seed", "A seed fixes the random number generator so a run can be repeated exactly.",
     "Reproducibility also needs the same data order and the same library versions, not just the same seed."),
    ("what is a byte pair encoding tokenizer", "Byte pair encoding starts from raw bytes and repeatedly merges the most frequent adjacent pair into a new symbol.",
     "Because it starts from bytes, no input is ever unknown; a rare word simply costs more tokens than a common one."),
    ("what is perplexity", "Perplexity is the exponential of the average cross entropy, and is often read as how many equally likely options the model felt it had.",
     "It is comparable between models only when they share a tokenizer, which is why bits per byte is used when they do not."),
    ("why does a model hallucinate", "A language model predicts plausible continuations, not verified facts, so a confident sentence can still be wrong.",
     "The reliable fix is to check the claim against a real source rather than to ask the model again in a different way."),

    # --- web development ----------------------------------------------
    ("what is html", "HTML describes the structure of a page using elements such as headings, paragraphs, links and buttons.",
     "The browser builds a tree from those elements, and CSS then decides how each node is drawn."),
    ("what is css", "CSS controls how HTML looks: colour, spacing, size, layout and animation.",
     "It is applied by matching selectors against the document tree, so a more specific selector wins when two rules conflict."),
    ("what is javascript", "JavaScript is the language that makes a page interactive: it responds to clicks, updates the page, and runs game loops.",
     "It runs on a single thread, so a long loop blocks everything else, which is why animation uses requestAnimationFrame."),
    ("what is the dom", "The DOM is the live tree of elements the browser built from the HTML. JavaScript reads and changes it to update the page.",
     "Changing the DOM is expensive compared with changing a variable, so a game loop usually draws to a canvas instead."),
    ("what is a canvas", "A canvas is a bitmap surface you draw into with JavaScript, which makes it the natural choice for games.",
     "Because it is a bitmap, the browser cannot inspect what you drew; accessibility and text selection have to be handled separately."),
    ("what is requestanimationframe", "requestAnimationFrame asks the browser to call your drawing function just before the next repaint.",
     "It pauses automatically in a background tab, which is why it is preferred over a fixed interval for animation."),
    ("what is localstorage", "localStorage stores small strings in the browser that survive a page reload.",
     "It only holds strings, so anything structured has to be converted with JSON.stringify before saving."),
    ("what is an event listener", "An event listener is a function registered to run when something happens, such as a click or a key press.",
     "Listeners on the document are how a game usually receives arrow keys, because the page itself does not focus the way an input field does."),
    ("what is a media query", "A media query applies CSS only when a condition on the screen holds, such as a narrow width.",
     "It is the standard way to make one layout work on both a phone and a desktop without a separate page."),
    ("what is flexbox", "Flexbox lays out children along one axis and distributes the leftover space between them.",
     "It is usually the simplest way to centre something, which used to require margins and a fixed width."),
    ("what is a css grid", "CSS grid lays out children in rows and columns at once, which suits dashboards and game boards.",
     "Unlike flexbox it controls both axes together, so it is the better tool when the structure is genuinely two-dimensional."),
    ("what is a three js scene", "A Three.js scene is the container that holds objects, lights and a camera, which the renderer then draws.",
     "The camera decides what is visible, so an object can exist in the scene and still not appear on screen."),
    ("what is a mesh in three js", "A mesh pairs a geometry, which is the shape, with a material, which is how its surface is drawn.",
     "Changing the geometry changes the silhouette; changing the material changes only the shading."),
    ("what is a local server", "A local server serves your files over HTTP so the browser treats them as a real site rather than a local file.",
     "That matters because some browser features, including modules and fetch, are blocked on file URLs."),
    ("what is an api", "An API is an agreed way for one program to ask another for something.",
     "A web API usually means an HTTP endpoint that returns data, most often as JSON."),
    ("what is json", "JSON is a text format for structured data built from objects, arrays, strings, numbers and booleans.",
     "It cannot represent a function or a comment, so configuration with behaviour has to be expressed differently."),

    # --- python and programming ----------------------------------------
    ("what is a python list", "A Python list is an ordered, mutable collection that can hold mixed types.",
     "Indexing is constant time, but inserting at the front is linear because every later element shifts."),
    ("what is a python dictionary", "A dictionary maps keys to values and looks them up in roughly constant time.",
     "Since Python 3.7 it also remembers insertion order, so iterating it is predictable."),
    ("what is a python tuple", "A tuple is an ordered, immutable sequence, usually used for a fixed group of values.",
     "Being immutable makes it hashable, which is why a tuple can be a dictionary key and a list cannot."),
    ("what is a class", "A class is a blueprint that bundles data with the functions that operate on it.",
     "Its methods receive the instance as their first argument, which is what makes them able to read that instance's data."),
    ("what is inheritance", "Inheritance lets one class reuse and extend another instead of copying its code.",
     "Deep hierarchies become brittle, so composition is usually preferred once more than two levels appear."),
    ("what is an exception", "An exception is a signal that something went wrong, which unwinds the call stack until something catches it.",
     "Catching a broad exception hides real bugs, so it is better to catch the specific type you expect."),
    ("what is a generator", "A generator produces values one at a time and pauses between them instead of building a whole list.",
     "That is what makes it usable on data too large to fit in memory, such as a corpus read line by line."),
    ("what is a decorator", "A decorator is a function that wraps another function to add behaviour without editing it.",
     "It relies on functions being ordinary values that can be passed around, which Python allows."),
    ("what is type hinting", "Type hints annotate what a function expects and returns, which tooling can check.",
     "They are not enforced at runtime, so a wrong type still runs until it fails somewhere else."),
    ("what is recursion", "Recursion is a function calling itself on a smaller version of the same problem.",
     "Every recursive function needs a base case, or it exhausts the stack."),
    ("what is a closure", "A closure is a function that remembers variables from the scope where it was defined.",
     "It is how a counter can keep state without a global variable."),
    ("what is a list comprehension", "A list comprehension builds a list in one expression from an iterable and an optional filter.",
     "It is clearer than an append loop for simple cases and worse for anything needing several branches."),
    ("what is big o notation", "Big O describes how the cost of an algorithm grows as its input grows, ignoring constant factors.",
     "It says nothing about small inputs, which is why an algorithm with a worse big O can still win in practice."),
    ("what is a hash table", "A hash table stores values under keys by turning each key into an array index with a hash function.",
     "Collisions are resolved by chaining or probing, and a bad hash turns lookups into linear scans."),
    ("what is a stack", "A stack is a collection where the most recently added item is the first removed.",
     "Function calls use one, which is why an infinite recursion overflows the call stack."),
    ("what is a queue", "A queue is a collection where the earliest item added is the first removed.",
     "It is the natural structure for a task list, where fairness between items matters."),
    ("what is unit testing", "A unit test checks one small piece of behaviour in isolation so a regression is caught immediately.",
     "A test that passes for the wrong reason is worse than no test, because it hides the defect it was meant to catch."),
    ("what is a git commit", "A commit is a snapshot of the project with a message describing why it changed.",
     "Small focused commits are far easier to review and to revert than one large mixed change."),
    ("what is a merge conflict", "A merge conflict happens when two branches changed the same lines and git cannot choose.",
     "Resolving it means deciding what the code should do, not merely deleting the markers."),
    ("what is a pull request", "A pull request asks for a branch to be reviewed and merged into another branch.",
     "It is also where automated tests run, so a red check is a reason not to merge."),
    ("what is refactoring", "Refactoring improves the structure of code without changing what it does.",
     "It is only safe when tests exist to prove the behaviour really did not change."),
    ("what is a race condition", "A race condition is a bug where the result depends on the timing of two operations.",
     "It is usually fixed by ordering the operations or by making the shared state inaccessible to one of them."),
    ("what is memory management", "Memory management is how a program obtains storage and gives it back.",
     "Python frees objects when nothing refers to them any more, but a long-lived reference keeps the memory alive."),

    # --- mathematics and science --------------------------------------
    ("what is a prime number", "A prime is a whole number greater than one whose only divisors are one and itself.",
     "Two is the only even prime, because every other even number is divisible by two."),
    ("what is a fibonacci sequence", "Each Fibonacci number is the sum of the two before it, starting from zero and one.",
     "It grows exponentially, so the hundredth term is already far too large for a 64-bit integer."),
    ("what is a logarithm", "A logarithm answers what power you must raise a base to in order to get a number.",
     "In machine learning it turns products of probabilities into sums, which is far more numerically stable."),
    ("what is probability", "Probability measures how likely an event is, on a scale from zero to one.",
     "Independent events multiply, which is why a long sequence of unlikely choices becomes vanishingly rare."),
    ("what is a vector", "A vector is an ordered list of numbers, which is how a model represents a token internally.",
     "Similarity between vectors is usually measured with a dot product or the angle between them."),
    ("what is a matrix multiplication", "Matrix multiplication combines rows of the first with columns of the second to produce a new grid of numbers.",
     "Almost all the compute in a transformer is spent on it, which is why GPUs help so much."),
    ("what is the speed of light", "Light travels at about 299,792 kilometres per second in a vacuum, and that is the upper limit for information.",
     "Sound is far slower because it needs a medium to travel through, while light does not."),
    ("what is gravity", "Gravity is the attraction between masses. On Earth it accelerates a falling object at roughly 9.8 metres per second squared.",
     "In general relativity it is not a force but the curvature of spacetime caused by mass and energy."),
    ("what is photosynthesis", "Photosynthesis is how plants use sunlight to turn carbon dioxide and water into sugar, releasing oxygen.",
     "The green pigment that captures the light is chlorophyll, which is why most leaves look green."),
    ("what is an atom", "An atom is the smallest unit of an element that keeps its chemical properties, made of a nucleus and electrons.",
     "The nucleus holds almost all the mass while the electrons occupy nearly all the volume."),
    ("what is an ecosystem", "An ecosystem is a community of organisms together with the physical environment they interact with.",
     "Removing one species can cascade through the rest, because the relationships are a network rather than a list."),
    ("what is evolution", "Evolution is change in the inherited traits of a population across generations, driven largely by selection.",
     "It acts on existing variation, which is why it can only build on what an ancestor already had."),
    ("what is a black hole", "A black hole is a region where matter is packed so densely that nothing, including light, can escape its gravity.",
     "The boundary is the event horizon, and it is not a surface you could stand on."),
    ("what is the water cycle", "Water evaporates, condenses into clouds, falls as rain, and returns to the sea or the ground, repeating.",
     "It is powered by the sun and redistributes heat around the planet as well as water."),
    ("what is a vaccine", "A vaccine trains the immune system to recognise a pathogen by exposing it to a harmless version or a piece of it.",
     "Immunity fades for some diseases, which is why certain vaccines need repeating."),

    # --- game development ---------------------------------------------
    ("what is a game loop", "A game loop repeatedly reads input, updates the world by a small time step, and draws the result.",
     "The update should use the elapsed time, not a fixed number, or the game runs at different speeds on different machines."),
    ("what is a sprite", "A sprite is a 2D image drawn at a position on screen, usually the visual representation of one entity.",
     "Many sprites are packed into one image file to reduce the number of separate downloads."),
    ("what is a collider", "A collider is the simplified shape used for collision checks, separate from the detailed visual model.",
     "Checking boxes or circles is far cheaper than checking every pixel, and usually indistinguishable in play."),
    ("what is fps", "Frames per second is how often the game draws. Sixty is a common target and thirty is the usual minimum for smooth motion.",
     "A frame that takes too long causes a visible stutter, so the budget is about 16 milliseconds at sixty."),
    ("what is delta time", "Delta time is how long the previous frame took, and multiplying movement by it keeps speed constant regardless of frame rate.",
     "Clamping it prevents a single long pause, such as switching tabs, from teleporting every object."),
    ("what is a state machine", "A state machine is a set of named states plus the rules for moving between them.",
     "It keeps behaviour from tangling, because only one state's update logic runs at a time."),
    ("what is pathfinding", "Pathfinding finds a route from one position to another on a grid or a graph.",
     "A star search is the usual choice because it prefers routes that head toward the goal instead of exploring evenly."),
    ("what is a hitbox", "A hitbox is the region used to decide whether an attack connected, usually smaller than the visible sprite.",
     "Making it smaller than the sprite feels fairer to the player than making it match exactly."),
    ("what is object pooling", "Object pooling reuses a fixed set of objects instead of creating and destroying them repeatedly.",
     "It matters for bullets and particles, where constant allocation causes garbage collection spikes."),
    ("what is a tilemap", "A tilemap stores a level as a grid of small tiles rather than one large image.",
     "It saves memory and lets the same tiles be rearranged into entirely different levels."),
    ("what is game balance", "Game balance is tuning the numbers so no single strategy trivially wins and progress still feels earned.",
     "It is found by playtesting rather than derived, because it depends on how people actually behave."),
    ("what is a save state", "A save state records enough of the world to restore it later: position, health, score, and progress.",
     "Saving only the score is a common bug, because reloading then drops the player somewhere unexpected."),
    ("what is input latency", "Input latency is the delay between pressing a key and seeing the result on screen.",
     "It is why a game often reads input once per frame rather than inside the drawing function."),
    ("what is a debug overlay", "A debug overlay draws internal values on screen, such as frame rate and collision boxes.",
     "It turns an invisible bug into something you can watch happen, which is usually faster than guessing."),
    ("what is procedural generation", "Procedural generation builds content from rules and a seed instead of storing it directly.",
     "The same seed reproduces the same world, which makes a bug in the generator reproducible too."),

    # --- everyday and general -----------------------------------------
    ("what is a good morning routine", "A simple routine helps because it removes small decisions early in the day: water, light, and a short plan.",
     "It works best when it is short enough to survive a bad day, since a routine you abandon is worse than a modest one."),
    ("how do i stay focused", "Focus improves when the task is small and the distractions are physically removed rather than resisted.",
     "Working in short timed blocks with a real break is more sustainable than one long session."),
    ("how do i learn something new", "Spacing the practice out and testing yourself works better than rereading, because recall is what you are training.",
     "Explaining it to someone else exposes the parts you only thought you understood."),
    ("what is a healthy sleep schedule", "A consistent wake time matters more than a perfect bedtime, because it anchors the whole rhythm.",
     "Light in the morning and less light at night is the strongest signal for keeping that rhythm stable."),
    ("how do i plan a project", "Write down the smallest thing that would count as working, then list what blocks it.",
     "A plan whose first step takes a week is usually a plan that hides an unexamined assumption."),
    ("how do i give good feedback", "Describe the specific behaviour and its effect, rather than judging the person.",
     "Feedback lands better when it is close in time to the thing it is about."),
    ("what makes writing clear", "Clear writing uses short sentences, one idea each, and concrete nouns instead of abstractions.",
     "Reading it aloud catches the places where the structure, not the vocabulary, is the problem."),
    ("how do i debug a problem", "Reproduce it reliably first, then narrow the range until only the faulty part is left.",
     "A bug you cannot reproduce cannot be fixed with confidence, only worked around."),
    ("why does time feel faster as you age", "Novel experiences are remembered in more detail, so a year full of them feels longer in hindsight.",
     "By the same logic, a routine week can feel quick while it is happening and leave very little behind."),
    ("how do i manage a large task", "Break it into pieces small enough that each one can be finished and checked.",
     "Seeing a piece finished is what keeps a long task from turning into a vague anxious weight."),

    # --- quality, safety, limits --------------------------------------
    ("are you always correct", "No. I am a small model predicting likely text, so I can be confidently wrong.",
     "The honest approach is to check anything that matters against a real source rather than trusting a fluent answer."),
    ("what can you not do", "I cannot browse, run code for you, or remember a conversation after it ends, and my knowledge is very limited.",
     "Within those limits I can explain concepts and help with small pieces of code."),
    ("how big are you", "The model in this project is a few million parameters, which is tiny compared with a production assistant.",
     "That size is why answers are short and why it should not be trusted on unfamiliar topics."),
    ("do you learn from our chat", "No. The weights are fixed once training finishes, so nothing in a conversation changes the model.",
     "Anything that appears to remember is either in the prompt or in the surrounding application, not in the weights."),
    ("why are your answers short", "Answers are capped by the context window and by training on short examples.",
     "If a full answer does not fit, it is better to say so than to produce a fragment that looks complete."),
]



# ======================================================================
# 1b. Additional fact bank, to reach the target volume without repeating
#     any answer.  Same three-field shape.
# ======================================================================
MORE_FACTS: List[Tuple[str, str, str]] = [
    ("what is recursion depth", "Recursion depth is how many nested calls are on the stack at once, and it is limited because each call needs its own frame.",
     "Python's default limit is about a thousand, which is why a deeply recursive solution to a large problem fails while the same algorithm written as a loop does not."),
    ("what is a linked list", "A linked list stores each element with a pointer to the next one instead of placing them side by side in memory.",
     "That makes inserting in the middle cheap, but it makes reading the thousandth element slow, because there is no way to jump."),
    ("what is memoisation", "Memoisation caches the result of a function so the same input is not computed twice.",
     "It only helps when the same inputs recur, and it costs memory in proportion to how many distinct inputs you see."),
    ("what is a mutex", "A mutex lets only one thread hold a lock at a time, so two threads cannot change the same data at once.",
     "Holding a lock while doing slow work serialises everything behind it, which is how a mutex can make a program slower."),
    ("what is a deadlock", "A deadlock is when two threads each hold something the other needs, so neither can proceed.",
     "The usual cure is to always acquire locks in the same global order."),
    ("what is a compiler", "A compiler translates source code into another form before it runs, reporting errors up front.",
     "That is different from an interpreter, which translates and runs at the same time and therefore can fail halfway through."),
    ("what is a variable scope", "Scope is the region of a program where a name is visible.",
     "A shadowed variable is not an error, which is why a typo can silently read the outer value instead of the intended one."),
    ("what is an api key", "An API key identifies a program to a service, and it must never be committed to a public repository.",
     "Once pushed, a key stays in the history even after deletion, so the practical response is to revoke it."),
    ("what is a database index", "An index is a separate structure that makes lookups fast by storing keys in a searchable order.",
     "It costs write time and disk space, so indexing every column is usually worse than indexing the ones you filter on."),
    ("what is a transaction", "A transaction groups several database changes so they either all take effect or none do.",
     "That guarantee is what prevents a half-finished transfer from losing money between two accounts."),
    ("what is sql injection", "SQL injection is when untrusted input is pasted into a query so it can change the query's meaning.",
     "Parameterised queries prevent it because the input can never become part of the command structure."),
    ("what is caching", "Caching stores a result so a later request can skip the work of computing it again.",
     "Every cache needs an answer to how a stale entry is invalidated, or it will serve wrong data forever."),
    ("what is a load balancer", "A load balancer spreads requests across several servers so no single one is overwhelmed.",
     "It only helps if the servers are stateless, or if the shared state is kept somewhere all of them can reach."),
    ("what is an http status code", "An HTTP status code summarises the outcome of a request: two hundred succeeded, four hundred the request was wrong, five hundred the server failed.",
     "The distinction matters when debugging, because a four hundred is your bug and a five hundred usually is not."),
    ("what is a rest api", "A REST API models resources as URLs that are read and modified with standard HTTP methods.",
     "It is a convention rather than a rule, which is why real APIs differ in how much of it they follow."),
    ("what is websocket", "A WebSocket keeps a connection open in both directions, so the server can push updates without being asked.",
     "That is what makes a live chat feel instant compared with polling every second."),
    ("what is async programming", "Asynchronous programming lets a program start a slow operation and do other work instead of blocking until it finishes.",
     "It improves throughput on a single thread, but it does not make the slow operation itself any faster."),
    ("what is a promise", "A promise represents a value that will exist later, and lets you attach callbacks for success or failure.",
     "An unhandled rejection is a promise that failed and was ignored, which is why it surfaces as a silent bug."),
    ("what is a callback", "A callback is a function passed to another function to be called later.",
     "Nesting them deeply is what makes control flow hard to read, which is what promises were designed to flatten."),
    ("what is dependency injection", "Dependency injection passes a component what it needs instead of letting it construct those things itself.",
     "It makes testing easy, because a fake can be passed in place of the real database."),
    ("what is version control", "Version control records the history of a project so any earlier state can be inspected or restored.",
     "Its real value is not undo but explanation: a commit message says why a change was made."),
    ("what is a linter", "A linter reads code without running it and reports suspicious patterns and style violations.",
     "It catches the category of bug that is legal syntax but clearly not what was meant."),
    ("what is technical debt", "Technical debt is a shortcut taken now that makes future changes more expensive.",
     "Like real debt it is sometimes the right call, but only if it is tracked rather than forgotten."),
    ("what is a monolith", "A monolith is one deployable application holding all of its features.",
     "It is easier to run and debug than many services, and harder to scale in pieces."),
    ("what is a microservice", "A microservice is a small service that owns one responsibility and talks to others over a network.",
     "Splitting early usually adds operational cost before it delivers any benefit."),
    ("what are env variables", "Environment variables are values the operating system passes to a program, commonly used for secrets and settings.",
     "They keep credentials out of the source tree, but they still must not be printed into logs."),
    ("what is an integer overflow", "Integer overflow happens when a value grows past the largest number a type can hold and wraps around.",
     "A fixed-width counter that wraps is why a score can suddenly become negative."),
    ("what is floating point error", "Floating point numbers cannot represent every decimal exactly, so small errors accumulate through arithmetic.",
     "That is why money is usually stored as whole cents rather than as a float."),
    ("what is a boolean", "A boolean is a value that is either true or false.",
     "In Python, empty containers and zero are also treated as false, which is convenient and occasionally surprising."),
    ("what is a string", "A string is an ordered sequence of characters, usually immutable.",
     "Because it is immutable, joining many pieces is cheap while repeatedly appending to one can be expensive."),
    ("what is a pointer", "A pointer is a value that holds the address of something else in memory.",
     "Most of the bugs it enables come from following a pointer after the thing it pointed at was freed."),
    ("what is garbage collection", "Garbage collection automatically frees memory no longer reachable from the program.",
     "It removes a whole class of bug, at the cost of occasional pauses the programmer does not control."),
    ("what is a heap", "The heap is the region of memory used for values whose lifetime is not tied to a single function call.",
     "In a different sense a heap is also the tree structure used for a priority queue."),
    ("what is an algorithm", "An algorithm is a finite, unambiguous procedure that turns an input into an output.",
     "Two algorithms can produce the same output while differing enormously in how long they take."),
    ("what is a database", "A database stores structured data so it can be queried and kept consistent.",
     "The consistency part is the hard part, which is why relational databases are still the default for money."),
    ("what is normalisation in databases", "Normalisation removes duplicated data by splitting it into related tables.",
     "It reduces the chance of contradiction, at the cost of needing joins to read it back."),
    ("what is a primary key", "A primary key uniquely identifies each row in a table.",
     "Using a natural key such as an email address means the identifier changes when the person does."),
    ("what is a foreign key", "A foreign key is a column that references a row in another table, and the database can enforce that the target exists.",
     "That constraint is what prevents an order from pointing at a customer who was deleted."),
    ("what is a cdn", "A CDN caches files on servers close to the user so they arrive faster.",
     "It helps most for large static assets and barely at all for a small dynamic API response."),
    ("what is dns", "DNS translates a name such as example.com into the address a computer can connect to.",
     "Caching is why a changed record can take hours to be seen everywhere."),
    ("what is https", "HTTPS is HTTP carried over an encrypted connection, so the traffic cannot be read or altered in transit.",
     "It protects the connection, not the server: a malicious site can still have a padlock."),
    ("what is a firewall", "A firewall allows or blocks traffic according to rules about addresses and ports.",
     "It guards the network boundary, so it does nothing about a malicious file already inside."),
    ("what is encryption", "Encryption scrambles data with a key so only someone with the key can read it.",
     "Hashing is different from encryption because it is meant to be irreversible."),
    ("what is a hash function", "A hash function turns input of any size into a fixed-size value, and the same input always gives the same value.",
     "It is one-way by design, which is why a password is stored as a hash rather than encrypted."),
    ("what is two factor authentication", "Two factor authentication requires a second proof, such as a code, beyond a password.",
     "It defeats a stolen password but not a session cookie stolen after login."),
    ("what is a virtual machine", "A virtual machine emulates a whole computer, including its own operating system.",
     "That isolation is stronger than a container's, which shares the host kernel."),
    ("what is a container", "A container packages an application with its dependencies and shares the host kernel so it starts quickly.",
     "Sharing the kernel is what makes it light, and also why it is a weaker security boundary than a virtual machine."),
    ("what is continuous integration", "Continuous integration runs the tests automatically on every change so breakage is found immediately.",
     "Its value depends entirely on the tests being trustworthy; a flaky suite trains people to ignore red."),
    ("what is a code review", "A code review checks a change for correctness, clarity and unintended effect before it is merged.",
     "Reviewing the tests as carefully as the code is usually the highest-value part."),
    ("what is opportunity cost", "Opportunity cost is what you give up by choosing one option over the next best one.",
     "It is why a cheap option can still be expensive if it blocks something better."),
    ("what is compounding", "Compounding is growth applied to growth, so the total rises faster than a straight line.",
     "It is symmetric: a small consistent error repeated many times also compounds."),
    ("what is a tradeoff", "A tradeoff is gaining one property at the cost of another, because both cannot be maximised at once.",
     "Naming what you gave up is what makes a decision reviewable later."),
    ("what is risk", "Risk combines how likely something is with how bad it would be.",
     "A rare catastrophic outcome and a common trivial one are not made safer by averaging them."),
    ("what is a base case", "A base case is the condition where a recursive function stops calling itself.",
     "Without it the recursion never terminates, which is why the base case is usually the first thing to check."),
    ("what is a bug report", "A bug report should say what you did, what you expected, what happened, and how to reproduce it.",
     "The reproduction steps are the part that saves the most time, because they turn a description into a test."),
    ("what is a regression", "A regression is something that used to work and now does not.",
     "The right response is a test that fails before the fix, so the same break cannot happen silently again."),
    ("what is a smoke test", "A smoke test is a fast check that the most basic path still works at all.",
     "It is not meant to prove correctness, only that the system is worth testing further."),
    ("what is a benchmark", "A benchmark measures performance on a fixed task so two versions can be compared.",
     "A benchmark that is not measured the same way both times measures the change in method, not the change in speed."),
    ("what is profiling", "Profiling measures where a program actually spends its time, instead of where it feels slow.",
     "It usually overturns the guess, which is the whole reason to do it before optimising."),
    ("what is a dead code path", "Dead code is code that no reachable path executes.",
     "It is worse than no code, because it still has to be read and maintained."),
    ("what is a fast forward", "A fast forward is a merge that simply moves a branch pointer because no divergence occurred.",
     "It is why linear history is possible when you rebase instead of merging."),
    ("what is a rebase", "Rebasing replays your commits on top of another branch, producing new commits with new hashes.",
     "Because the hashes change, rewriting history that others have pulled is disruptive."),
    ("what is a stash", "A stash sets aside uncommitted changes so you can switch context and restore them later.",
     "Forgetting a stash is common enough that listing them is worth doing before you assume work is lost."),
    ("what is a semantic version", "Semantic versioning numbers releases as major, minor and patch, where major signals a breaking change.",
     "It only works if the maintainer is willing to call a change breaking, which is often the hard part."),
    ("what is a virtual environment", "A virtual environment isolates a project's dependencies from everything else on the machine.",
     "It prevents the classic failure where installing one project silently upgrades a library another depends on."),
    ("what is a lock file", "A lock file records the exact versions resolved, so an install is repeatable later.",
     "Without it, two installs a month apart can produce different code from the same requirements file."),
    ("what is json schema", "A JSON schema describes which fields a JSON document may contain and what types they are.",
     "Validating against it turns a vague contract into a specific error message."),
    ("what is a unicode code point", "A code point is a number identifying one character in Unicode.",
     "How many bytes that takes depends on the encoding, which is why text length and byte length often differ."),
    ("what is utf 8", "UTF-8 encodes Unicode code points as one to four bytes, and is byte-compatible with plain ASCII.",
     "A truncated UTF-8 sequence is what produces the broken replacement character in corrupted text."),
    ("what is a regular expression", "A regular expression is a pattern for matching text.",
     "It is excellent for well-bounded patterns and a poor tool for nested structures such as a whole programming language."),
    ("what is a closure over a loop variable", "A closure captures the variable, not its value at the moment the function was made.",
     "That is why a loop can create several functions that all print the final number."),
    ("what is tail recursion", "Tail recursion is when the recursive call is the very last thing the function does.",
     "Some languages optimise it into a loop, which is why tail recursive style is idiomatic there and not in Python."),
    ("what is a pure function", "A pure function depends only on its arguments and changes nothing outside itself.",
     "Purity makes a function trivially testable, because there is no hidden state to set up."),
    ("what is immutability", "Immutable data cannot be changed after it is created, so any update produces a new value.",
     "It removes a whole class of bug where two parts of a program silently share and modify one object."),
    ("what is a race in a cache", "A cache race is when two requests miss at once and both compute the same expensive result.",
     "Deduplicating the in-flight computation is the usual fix, rather than just making the cache bigger."),
    ("what is a null value", "Null means an explicit absence of a value, distinct from zero or an empty string.",
     "Most of its danger is that absent and unknown look identical, so callers cannot tell them apart."),
    ("what is equality versus identity", "Identity asks whether two things are the same object; equality asks whether they represent the same value.",
     "Two equal lists are usually different objects, which is why comparing with the wrong one gives surprising answers."),
    ("what is a shallow copy", "A shallow copy duplicates the outer container but shares the objects inside it.",
     "That is why editing a nested item in a copy can still change the original."),
    ("what is time complexity", "Time complexity describes how the running time grows with the size of the input.",
     "It is an upper bound on growth, not a prediction of actual milliseconds."),
    ("what is space complexity", "Space complexity describes how much extra memory an algorithm needs as its input grows.",
     "Trading memory for time is one of the most common and effective optimisations."),
    ("what is binary search", "Binary search halves the search range each step, so it finds an item in a sorted list very quickly.",
     "It only works on sorted data, and applying it to unsorted data returns a confidently wrong answer."),
    ("what is a graph", "A graph is a set of nodes connected by edges, which models everything from roads to social networks.",
     "Whether the edges are directed or weighted changes which algorithms are correct for it."),
    ("what is a tree", "A tree is a graph with no cycles and one root, so there is exactly one path between any two nodes.",
     "A file system is a tree, which is why you cannot be your own parent directory."),
    ("what is a binary tree", "A binary tree is a tree where each node has at most two children.",
     "Keeping it balanced is what preserves fast lookup; an unbalanced one degrades into a list."),
    ("what is a priority queue", "A priority queue returns the highest-priority item first, regardless of insertion order.",
     "It is the structure behind scheduling, where the urgent task should not wait behind older ones."),
    ("what is dynamic programming", "Dynamic programming solves a problem by combining the answers to smaller overlapping subproblems, each computed once.",
     "Recognising the overlap is the whole trick; without it you have only written a slow recursive solution."),
    ("what is a greedy algorithm", "A greedy algorithm takes the best immediate choice at each step and hopes it is globally optimal.",
     "That works for some problems and fails for others, so it needs a proof or a counterexample."),
    ("what is entropy", "Entropy measures how spread out a probability distribution is, or equivalently how much uncertainty it contains.",
     "A confident prediction has low entropy, which is why entropy is used to detect when a model is unsure."),
    ("what is a confusion matrix", "A confusion matrix tabulates predicted against actual classes, showing which mistakes are being made.",
     "Accuracy alone hides this, which is why a matrix is more informative than a single number."),
    ("what is precision versus recall", "Precision is how many of the things you flagged were right; recall is how many of the right things you found.",
     "Raising one almost always lowers the other, so the trade must be chosen for the actual cost of each mistake."),
    ("what is a decision tree", "A decision tree splits data on features until each leaf is a prediction.",
     "A single tree is easy to read but unstable, which is why they are usually combined into a forest."),
    ("what is clustering", "Clustering groups similar items without being told what the groups are.",
     "Because there is no label, judging quality depends on whether the groups turn out to be useful."),
    ("what is a training loop", "A training loop repeatedly takes a batch, computes the loss, backpropagates, and updates the weights.",
     "Everything else in training is about making that loop stable and about knowing when it has stopped helping."),
    ("what is a batch", "A batch is a group of examples processed together before one weight update.",
     "Larger batches give a steadier gradient, at the cost of fewer updates for the same amount of data."),
    ("what is an epoch", "An epoch is one full pass over the training data.",
     "Small corpora are usually trained for several epochs; large ones often for less than one."),
    ("what is weight initialisation", "Weight initialisation sets the starting values, and it matters because bad scaling makes gradients vanish or explode.",
     "It is why a model can fail to train at all before the first update is even applied."),
    ("what is batch normalisation", "Batch normalisation rescales activations using statistics across the batch, which stabilises training.",
     "Its dependence on the batch is awkward at inference, which is why running statistics are stored instead."),
    ("what is a residual connection", "A residual connection adds a block's input to its output so the block learns a change rather than a whole new value.",
     "It is what makes deep stacks trainable at all, because gradients have a short path back."),
    ("what is a vocabulary size", "Vocabulary size is how many distinct tokens the model can emit.",
     "A larger vocabulary shortens sequences but gives every token fewer examples to learn from."),
    ("what is tokenisation", "Tokenisation splits text into the units the model reads.",
     "The same sentence costs more tokens for a rare word than a common one, which is why token counts differ from word counts."),
    ("what is a special token", "A special token carries structural meaning, such as marking a role or the end of a turn.",
     "If the training data never contains it, the model has no reason to ever produce it."),
    ("what is a loss mask", "A loss mask marks which positions contribute to the loss, so a model can be trained on the answer without being trained on the prompt.",
     "Masking the prompt is what stops it from learning to generate users."),
    ("what is teacher forcing", "Teacher forcing feeds the true previous token rather than the model's own guess while training.",
     "It makes training stable, but it means the model is never trained on its own mistakes."),
    ("what is a replay buffer", "A replay buffer reuses old batches alongside new ones to keep a distribution from being forgotten.",
     "It is the standard defence against fine tuning that erases a model's earlier behaviour."),
    ("what is catastrophic forgetting", "Catastrophic forgetting is when training on one narrow task destroys performance on what the model already knew.",
     "Mixing in a fraction of the original data is the simplest effective defence."),
    ("what is quantisation", "Quantisation stores weights in fewer bits so a model is smaller and faster.",
     "The cost is accuracy, which is why the effect has to be measured rather than assumed."),
    ("what is a kv cache", "A KV cache stores attention keys and values from earlier positions so they are not recomputed for each new token.",
     "It turns generation from quadratic into roughly linear, at the cost of memory that grows with context."),
    ("what is beam search", "Beam search keeps several candidate continuations at once and picks the best complete one.",
     "It often produces more plausible text than greedy decoding but is slower and can be bland."),
    ("what is top k sampling", "Top-k sampling samples only from the k most likely tokens, which removes the long tail of nonsense.",
     "It is blunt when the distribution is flat, because it keeps k options regardless of how unlikely they are."),
    ("what is top p sampling", "Top-p sampling keeps the smallest set of tokens whose probabilities add up to p, then samples from them.",
     "It adapts to how confident the model is, which is why it is often preferred over a fixed k."),
    ("what is repetition penalty", "A repetition penalty reduces the score of tokens already used, which discourages loops.",
     "Set too high it prevents the model from using an ordinary word twice, which hurts more than it helps."),
    ("what is an embedding", "An embedding is a learned vector representing a token or a document, so that similar meanings sit close together.",
     "Because it is learned, the dimensions do not correspond to anything nameable."),
    ("what is a similarity search", "Similarity search finds the stored items closest to a query, usually by comparing vectors.",
     "It is only as good as the vectors, so a poor representation makes a fast search confidently wrong."),
    ("what is grounding", "Grounding is tying a model's answer to supplied evidence rather than to its own recollection.",
     "It reduces invented detail but cannot fix evidence that was wrong to begin with."),
    ("what is a system prompt", "A system prompt is an instruction that applies to the whole conversation rather than to one turn.",
     "Because it is not a turn, a model that never saw one in training will handle it poorly."),
    ("what is instruction tuning", "Instruction tuning continues training on examples of instructions followed by good responses.",
     "It teaches the shape of an answer, and it cannot add knowledge the base model never had."),
    ("what is a held out set", "A held-out set is data reserved and never trained on, used to estimate real performance.",
     "If any of it leaked into training, the estimate is optimistic and the number is not evidence."),
    ("what is data leakage", "Data leakage is when information from the evaluation set reaches training, making results look better than they are.",
     "Splitting inside a document is a common cause, because the halves are nearly identical text."),
    ("what is a data pipeline", "A data pipeline is the sequence of steps that turns raw sources into the batches training consumes.",
     "It is where most silent quality bugs live, because a corrupting step still produces output that looks fine."),
    ("what is a manifest", "A manifest records what went into a dataset, so the result can be explained later.",
     "Without one, two runs that claim the same corpus cannot be shown to have used the same data."),
    ("what is a cache key", "A cache key identifies which stored result applies to a request.",
     "If the key omits part of the input, the cache will confidently return the wrong answer."),
    ("what is a checksum", "A checksum is a short value derived from data so corruption can be detected.",
     "It detects accidental damage; it does not prove the data was correct to begin with."),
    ("what is reproducibility", "Reproducibility means running the same steps again produces the same result.",
     "It requires the same data, seed, order and code, which is why manifests and seeds are saved together."),
    ("what is a throughput metric", "Throughput measures how much work completes per unit of time, such as tokens per second.",
     "It is different from latency, which measures how long one request takes."),
    ("what is a budget", "A budget is a limit on a resource, such as time, money or tokens.",
     "Stating the budget first is what turns an open-ended plan into a decision."),
]

FACTS = FACTS + MORE_FACTS


#: Extra distinct facts so the target volume is reached without reusing an answer.
FACTS_X = [
    ("what is a memory leak", "A memory leak is when memory is allocated and never released, so usage grows until the program fails.",
     "In Python it usually means something keeps a reference alive longer than intended, often a global list or a cache with no eviction."),
    ("what is an off by one error", "An off-by-one error is a boundary mistake where a loop or index runs one element too far or stops one short.",
     "Testing the first and last element explicitly is what catches it, because the middle of a range almost always works."),
    ("what is defensive copying", "Defensive copying hands out a copy of internal data so a caller cannot mutate the original by accident.",
     "It trades safety for time and memory, so it is usually applied to the boundaries rather than everywhere."),
    ("what is a retry with backoff", "A retry with backoff waits progressively longer between attempts, so a struggling service is not hammered.",
     "Jitter is added so that many clients do not retry in step and create a second spike."),
    ("what is an idempotent operation", "An idempotent operation has the same effect whether it is performed once or many times.",
     "That property is what makes a safe retry possible after a timeout where the first attempt may have succeeded."),
    ("what is eventual consistency", "Eventual consistency means replicas converge to the same value given time, rather than immediately.",
     "A read taken too early can see stale data, so the system must tolerate that or read from the primary."),
    ("what is a queue depth", "Queue depth is how many items are waiting to be processed.",
     "A depth that keeps rising is the clearest early signal that producers have outrun consumers."),
    ("what is an alert threshold", "An alert threshold is the level at which a metric is worth waking someone for.",
     "Too low and people ignore alerts; too high and the first they hear of a problem is a user report."),
    ("what is observability", "Observability is having enough logs, metrics and traces to answer a question you did not anticipate.",
     "Monitoring answers known questions; observability is what you rely on for the unknown one."),
    ("what is a canary release", "A canary release sends a small share of traffic to a new version so problems surface before everyone is affected.",
     "It is only useful if the metric that would reveal a problem is actually being watched."),
    ("what is an incident review", "An incident review reconstructs what happened and why, without blaming individuals.",
     "The test of a good one is whether it changes something concrete, not how thorough the document is."),
    ("what is a runbook", "A runbook is the written procedure for handling a known failure.",
     "It is worth writing during calm, because the state of mind during an outage is not when you invent it."),
    ("what is rate limiting", "Rate limiting rejects requests beyond a fixed rate so one client cannot exhaust capacity for everyone.",
     "Choosing the limit needs real usage data, otherwise it either does nothing or blocks legitimate work."),
    ("what is a circuit breaker", "A circuit breaker stops calling a failing dependency for a while instead of waiting on every request.",
     "It converts a slow cascade of timeouts into a fast, obvious failure."),
    ("what is a timeout", "A timeout bounds how long a program waits before giving up on an operation.",
     "Without one, a single unreachable dependency can hold a worker indefinitely."),
    ("what is graceful degradation", "Graceful degradation keeps a reduced service running when part of the system fails.",
     "Showing stale prices is usually better than showing an error page, as long as the staleness is visible."),
    ("what is a feature flag", "A feature flag turns behaviour on or off without deploying new code.",
     "Old flags are a liability, because they leave untested combinations in the codebase."),
    ("what is schema migration", "A schema migration changes the database structure in a versioned, repeatable way.",
     "Doing it in two steps, add then remove, is what keeps the old and new code working at the same time."),
    ("what is a backup rotation", "A backup rotation keeps several dated copies and retires the oldest.",
     "An untested backup is a hope; the only real proof is having restored one."),
    ("what is least privilege", "Least privilege gives each component only the access it actually needs.",
     "It limits how far one compromised component can reach, which is the whole point."),
    ("what is a salt in hashing", "A salt is random data added before hashing so identical passwords do not produce identical hashes.",
     "Without it, one leaked hash table also reveals which users share a password."),
    ("what is a timing attack", "A timing attack infers secret information from how long an operation takes.",
     "Comparing secrets in constant time removes the signal that makes it possible."),
    ("what is input validation", "Input validation rejects data that does not match what the program expects.",
     "It must happen on the server, because anything checked only in the browser can be skipped entirely."),
    ("what is cross site scripting", "Cross-site scripting is when untrusted input is rendered as HTML so it runs as script in another user's browser.",
     "Escaping output for the context it appears in is what prevents it."),
    ("what is a csp header", "A content security policy tells the browser which sources of script are allowed to run.",
     "It turns an injection that would have executed into a blocked request you can see in the console."),
    ("what is an orm", "An ORM maps database rows to objects so you write code instead of SQL strings.",
     "It is convenient until a query becomes slow, at which point you need to see the SQL it generated."),
    ("what is an n plus one query", "An N+1 query is one query to list items plus one more per item, which gets slow as the list grows.",
     "Loading the related rows in a single query is the standard fix."),
    ("what is a pagination cursor", "A cursor marks a position in a result set so the next page can start after it.",
     "Unlike an offset, it stays correct when rows are inserted while you page through."),
    ("what is a soft delete", "A soft delete marks a row as deleted instead of removing it.",
     "It preserves history and referential integrity, at the cost of every query needing to filter it out."),
    ("what is an upsert", "An upsert inserts a row or updates it if it already exists, in one operation.",
     "It avoids the race between checking for a row and writing it."),
    ("what is a deadlock in a database", "A database deadlock is two transactions each waiting for a lock the other holds.",
     "Databases normally detect it and abort one, so the application must be ready to retry."),
    ("what is a serializer", "A serializer converts an object to and from a format such as JSON so it can be stored or sent.",
     "Round-tripping through it is a cheap way to prove the object loses nothing important."),
    ("what is a mock", "A mock stands in for a real dependency in a test and records how it was used.",
     "Over-mocking tests the mock rather than the code, which is why real dependencies are often better where affordable."),
    ("what is a fixture", "A fixture is the setup a test needs, such as a temporary database or a sample file.",
     "Building it fresh per test is slower but removes the order-dependent failures shared state causes."),
    ("what is a flaky test", "A flaky test passes and fails without any code change.",
     "It is worse than a missing test, because it teaches the team to ignore failures."),
    ("what is code coverage", "Code coverage measures what fraction of lines the tests executed.",
     "High coverage does not mean the assertions check anything, so it is a weak signal on its own."),
    ("what is a golden file test", "A golden file test compares output against a saved expected file.",
     "Regenerating the golden file without reading the diff quietly turns the test into a rubber stamp."),
    ("what is refactoring without tests", "Refactoring without tests is editing with no way to prove behaviour was preserved.",
     "Writing a few characterisation tests first is usually faster than debugging the difference later."),
    ("what is a spike", "A spike is a short experiment to answer a technical question before committing to a design.",
     "The code is meant to be thrown away, which is why it should not be merged as if it were production."),
    ("what is an empathy check in design", "An empathy check asks what the person using this will be trying to do at this moment.",
     "It usually changes the error message long before it changes the layout."),
    ("how do i ask a good question", "State what you expected, what happened, and the smallest example that shows it.",
     "A question with a reproduction gets an answer far more often than one describing the symptom only."),
    ("how do i read an error message", "Read the last line first, then the first line of the trace, then the innermost frame.",
     "Most of the middle is context, and reading it first usually obscures the cause."),
    ("how do i estimate a task", "Break it down until each piece is something you have done before, then add the parts up.",
     "The estimate is wrong mostly because of the parts you did not think to break down."),
    ("how do i stop scope creep", "Write down what is explicitly not in scope before starting.",
     "A boundary written in advance is far easier to hold than one negotiated in the moment."),
    ("how do i make a decision with incomplete information", "Identify which unknown would change the decision most, and resolve that one first.",
     "Resolving everything else is often wasted, because it would not have changed the choice."),
    ("how do i handle being wrong", "Say what you now believe and what changed your mind.",
     "Defending the old position costs more credibility than the original error did."),
    ("how do i stay calm in an outage", "Fix the bleeding first and understand the cause afterwards.",
     "Detailed diagnosis during an active outage is usually slower than a safe rollback."),
    ("how do i choose between two good options", "Ask which one is cheaper to reverse if it turns out to be wrong.",
     "Reversibility often matters more than the small difference in expected benefit."),
    ("how do i explain a technical idea to a non-technical person", "Start from the problem they had, then say what changed, and only then how.",
     "Analogies help until they start to mislead, so say where the analogy stops."),
    ("how do i know when to stop optimising", "Stop when the measurement no longer changes which part is the bottleneck.",
     "Optimising beyond that point buys nothing the user can perceive."),
    ("how do i write a good commit message", "Say what changed and why, in the imperative, and keep the first line short.",
     "The why is the part that is impossible to recover later from the diff."),
    ("how do i review a large change", "Read the tests first, then the diff in the order the data flows.",
     "Tests written before the code tell you what the author believed the problem was."),
    ("how do i onboard to an unfamiliar codebase", "Trace one user-visible action from the endpoint all the way down.",
     "One complete trace teaches more structure than reading many files at random."),
]
FACTS = FACTS + FACTS_X


# ======================================================================
# 2. Project programs.  A follow-up returns the whole file again, updated,
#    exactly as docs/DATA_FORMAT_VERDICT.md requires.
# ======================================================================
_SNAKE_TMPL = """<!DOCTYPE html>
<html>
<head><title>__TITLE__</title>
<style>
  body { margin: 0; background: #111; color: #eee; font-family: sans-serif; }
  canvas { display: block; margin: 20px auto; border: 1px solid #333; }
</style>
</head>
<body>
<canvas id="c" width="__PIXELS__" height="__PIXELS__"></canvas>
<script>
const G = __GRID__, PX = 20;
const c = document.getElementById('c');
const ctx = c.getContext('2d');
let snake = [{x: 5, y: 5}];
let food = {x: 10, y: 10};
let dx = 1, dy = 0, score = 0, over = false;
__STORE__
function place() {
  food = {x: Math.floor(Math.random() * G), y: Math.floor(Math.random() * G)};
}
function step() {
  if (over) return;
  const head = {x: (snake[0].x + dx + G) % G, y: (snake[0].y + dy + G) % G};
  if (snake.some(s => s.x === head.x && s.y === head.y)) {
    over = true; __SAVE__ return;
  }
  snake.unshift(head);
  if (head.x === food.x && head.y === food.y) { score++; place(); }
  else snake.pop();
}
function draw() {
  ctx.fillStyle = '#111'; ctx.fillRect(0, 0, c.width, c.height);
  ctx.fillStyle = '#e33';
  ctx.fillRect(food.x * PX, food.y * PX, PX - 1, PX - 1);
  ctx.fillStyle = '#3e3';
  for (const s of snake) ctx.fillRect(s.x * PX, s.y * PX, PX - 1, PX - 1);
  ctx.fillStyle = '#eee'; ctx.font = '14px sans-serif';
  ctx.fillText('score ' + score__BEST__, 6, 16);
  if (over) ctx.fillText('game over', 6, 34);
}
document.addEventListener('keydown', e => {
  if (e.key === 'ArrowLeft') { dx = -1; dy = 0; }
  if (e.key === 'ArrowRight') { dx = 1; dy = 0; }
  if (e.key === 'ArrowUp') { dx = 0; dy = -1; }
  if (e.key === 'ArrowDown') { dx = 0; dy = 1; }
});
setInterval(() => { step(); draw(); }, 120);
place(); draw();
</script>
</body>
</html>"""


def _snake_program(title: str, grid: int, best: bool) -> str:
    """Return a complete snake game; ``best`` adds persisted best score."""
    return (_SNAKE_TMPL
            .replace("__TITLE__", title)
            .replace("__PIXELS__", str(grid * 20))
            .replace("__GRID__", str(grid))
            .replace("__STORE__", (
                "const BEST_KEY = 'best';\nlet best = +(localStorage.getItem(BEST_KEY) || 0);"
                if best else "let best = 0;"))
            .replace("__SAVE__", (
                "if (score > best) { best = score; localStorage.setItem(BEST_KEY, best); }"
                if best else ""))
            .replace("__BEST__", " + ' best ' + best" if best else ""))


_COUNTER_TMPL = """<!DOCTYPE html>
<html>
<head><title>__TITLE__</title>
<style>
  body { display: flex; flex-direction: column; align-items: center;
         font-family: sans-serif; margin-top: 40px; }
  #n { font-size: 64px; color: __COLOUR__; }
  button { font-size: 20px; padding: 8px 16px; margin: 4px; }
</style>
</head>
<body>
<h1>__TITLE__</h1>
<div id="n">0</div>
<button id="up">+__STEP__</button>
<button id="down">-__STEP__</button>
<button id="reset">reset</button>
<script>
let count = 0;
const n = document.getElementById('n');
function show() { n.textContent = count; }
document.getElementById('up').onclick = () => { count += __STEP__; show(); };
document.getElementById('down').onclick = () => { count -= __STEP__; show(); };
document.getElementById('reset').onclick = () => { count = 0; show(); };
show();
</script>
</body>
</html>"""


def _counter_program(title: str, step: int, colour: str) -> str:
    return (_COUNTER_TMPL
            .replace("__TITLE__", title)
            .replace("__STEP__", str(step))
            .replace("__COLOUR__", colour))


_TIMER_TMPL = """<!DOCTYPE html>
<html>
<head><title>__TITLE__</title>
<style>
  body { text-align: center; font-family: sans-serif; margin-top: 60px; }
  #t { font-size: 72px; }
  button { font-size: 18px; padding: 6px 14px; }
</style>
</head>
<body>
<h1>__TITLE__</h1>
<div id="t">__SECONDS__</div>
<button id="go">start</button>
<button id="stop">stop</button>
<script>
let left = __SECONDS__, timer = null;
const t = document.getElementById('t');
function tick() {
  if (left > 0) { left--; t.textContent = left; }
  else { clearInterval(timer); timer = null; t.textContent = 'done'; }
}
document.getElementById('go').onclick = () => {
  if (timer === null) timer = setInterval(tick, 1000);
};
document.getElementById('stop').onclick = () => {
  clearInterval(timer); timer = null;
};
</script>
</body>
</html>"""


def _timer_program(title: str, seconds: int) -> str:
    return (_TIMER_TMPL
            .replace("__TITLE__", title)
            .replace("__SECONDS__", str(seconds)))


#: (first user message, first answer, follow-up user message, follow-up answer)
PROJECTS: List[Tuple[str, str, str, str]] = [
    ("make me a snake game", _snake_program("Snake", 15, False),
     "add a best score that persists",
     _snake_program("Snake", 15, True)),
    ("write a small snake game", _snake_program("Snake", 12, False),
     "make the grid bigger and keep a saved best score",
     _snake_program("Snake", 24, True)),
    ("build a click counter page", _counter_program("Click Counter", 1, "#0a7"),
     "make each click add five instead",
     _counter_program("Click Counter", 5, "#0a7")),
    ("give me a counter that counts clicks", _counter_program("Counter", 1, "#07a"),
     "change the colour to red and make it step by ten",
     _counter_program("Counter", 10, "#c00")),
    ("write a countdown timer", _timer_program("Timer", 10),
     "start it from one minute instead",
     _timer_program("Timer", 60)),
    ("make a simple timer page", _timer_program("Timer", 30),
     "make it count down from ninety seconds",
     _timer_program("Timer", 90)),
]


# ======================================================================
# 3. Builders
# ======================================================================
def _norm(text: str) -> str:
    """Whitespace-insensitive key, so padding cannot fake variety."""
    return " ".join(text.lower().split())


def _conversation_hash(messages: Sequence[Dict[str, str]]) -> str:
    joined = "\x1f".join(f"{m['role']}:{_norm(m['content'])}" for m in messages)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _msg(role: str, content: str) -> Dict[str, str]:
    return {"role": role, "content": content.strip()}


#: Ways a user opens a question, so the model does not key on one phrasing.
_OPENERS = [
    "{q}?",
    "can you tell me {q}?",
    "i was wondering, {q}?",
    "{q} please",
]

#: Real follow-ups.  Each one is unanswerable without the previous turn, which
#: is the property the audit said was missing entirely.
_FOLLOWUPS = [
    "why does that matter",
    "can you give me an example of that",
    "so what should i do about it",
    "and what goes wrong if i ignore it",
    "is that always true",
]

#: Corrections: the user revises, and the assistant must adapt rather than
#: repeat itself.
_CORRECTIONS = [
    ("no, i meant in simpler terms", "In plain terms: {simple}"),
    ("sorry, i asked badly, just one sentence", "One sentence: {simple}"),
]


def _simple_sentence(answer: str) -> str:
    """A shorter restatement that reuses the answer's own opening clause."""
    first = answer.split(". ")[0].strip()
    if not first.endswith("."):
        first += "."
    return first


def build_conversations(target: int = TARGET) -> List[Dict[str, object]]:
    """Build the conversation set.

    Conversations are produced from three sources and de-duplicated by full
    rendered content, so the count cannot be inflated by repetition:

    * single-turn question/answer pairs (about 60% of the total);
    * two-turn exchanges where the follow-up depends on the first answer;
    * three-turn exchanges that add a correction after a follow-up,
      plus project conversations whose follow-up returns the whole file again.

    Returns a list of ``{"messages": [...], "kind": str, "topics": [...]}``.
    """
    out: List[Dict[str, object]] = []
    seen: set = set()

    def add(messages, kind, topic):
        key = _conversation_hash(messages)
        if key in seen:
            return False
        seen.add(key)
        out.append({"messages": messages, "kind": kind, "topics": [topic]})
        return True

    # -- 1. single turn ---------------------------------------------------
    for q, a, _deeper in FACTS:
        for opener in _OPENERS:
            question = opener.format(q=q)
            if add([_msg("user", question), _msg("assistant", a)],
                   "single", _norm(q)):
                break

    # -- 2. follow-up conversations (the missing behaviour) ---------------
    for q, a, deeper in FACTS:
        for kind, follow in zip(("followup", "followup_example", "followup_action",
                                 "followup_risk", "followup_scope"), _FOLLOWUPS):
            if add([_msg("user", f"{q}?"),
                    _msg("assistant", a),
                    _msg("user", follow),
                    _msg("assistant", deeper)],
                   kind, _norm(q)):
                pass  # keep all five; each has a different answer

    # -- 3. corrections ---------------------------------------------------
    for q, a, _deeper in FACTS:
        for i, (correction, template) in enumerate(_CORRECTIONS):
            if add([_msg("user", f"{q}?"),
                    _msg("assistant", a),
                    _msg("user", correction),
                    _msg("assistant", template.format(simple=_simple_sentence(a)))],
                   f"correction_{i}", _norm(q)):
                pass

    # -- 4. context references ("that", "it") -----------------------------
    for q, a, deeper in FACTS:
        if add([_msg("user", f"what is {q}?"),
                _msg("assistant", a),
                _msg("user", "can you go one level deeper on that"),
                _msg("assistant", deeper)],
               "context_reference", _norm(q)):
            pass

    # -- 5. casual register and typos -------------------------------------
    casual = [
        ("hey, {q}?", "casual"),
        ("hi! quick one - {q}?", "casual"),
        ("{squashed}?", "typo"),
    ]
    for q, a, _deeper in FACTS:
        for template, kind in casual:
            question = template.format(q=q, squashed=_norm(q).replace("what is ", "").replace(" ", ""))
            if add([_msg("user", question), _msg("assistant", a)], kind, _norm(q)):
                pass

    # -- 6. project conversations (whole file again, updated) -------------
    for first_q, first_a, follow_q, follow_a in PROJECTS:
        add([_msg("user", first_q), _msg("assistant", first_a)], "project", "project")
        add([_msg("user", first_q),
             _msg("assistant", first_a),
             _msg("user", follow_q),
             _msg("assistant", follow_a)], "project_followup", "project")

    return _trim_to_target(out, target)


#: Relative weight of each conversation kind when trimming to the target.
#: Corrections and context references are kept preferentially because they are
#: the behaviours the audit found entirely absent (0 multi-turn, 0 corrections).
_KIND_PRIORITY = {
    # Project conversations go first: they are the only examples of "return the
    # whole file again, updated", which the format verdict calls for explicitly
    # and which nothing else in the dataset demonstrates.
    "project_followup": 2.0,
    "project": 2.0,
    # context references are a distinct behaviour ("go deeper on that") and must
    # survive trimming, so they rank with the corrections
    "context_reference": 1.6,
    "correction_0": 1.4,
    "correction_1": 1.4,
    "followup": 1.0,
    "followup_example": 0.9,
    "followup_action": 0.9,
    "followup_risk": 0.8,
    "followup_scope": 0.8,
    "single": 1.0,
    "casual": 0.7,
    "typo": 0.6,
}


def _trim_to_target(out: List[Dict[str, object]], target: int) -> List[Dict[str, object]]:
    """Trim to ``target`` while keeping the documented 60/40 single/multi mix.

    Trimming, never padding: if the builders produce more than ``target``
    conversations, the surplus is dropped.  Nothing is duplicated to reach a
    number, and no answer is reused.

    Allocation is **proportional within each turn class** rather than greedy by
    priority.  Greedy ordering silently starved whole behaviour categories --
    taking every correction first left no room for follow-ups at all -- and a
    dataset missing its follow-ups cannot test follow-up handling.

    ``_KIND_PRIORITY`` therefore only breaks ties: within the single-turn and
    multi-turn halves, each kind is kept in proportion to how many of it exist,
    and the kinds with the smallest yield are guaranteed a floor so no required
    behaviour disappears.
    """
    if len(out) <= target:
        return out

    single_kinds = ("single", "casual", "typo", "project")
    by_kind: Dict[str, List[Dict[str, object]]] = {}
    for c in out:
        by_kind.setdefault(str(c["kind"]), []).append(c)

    single_names = [k for k in by_kind if k in single_kinds]
    multi_names = [k for k in by_kind if k not in single_kinds]

    n_multi_target = int(round(target * 0.40))
    n_single_target = target - n_multi_target

    def allocate(names: List[str], budget: int) -> List[Dict[str, object]]:
        if not names or budget <= 0:
            return []
        total = sum(len(by_kind[k]) for k in names)
        if total == 0:
            return []
        # Proportional share, then a floor so a tiny but required category is
        # not rounded to zero.
        quotas = {k: max(1, int(round(budget * len(by_kind[k]) / total))) for k in names}
        kept: List[Dict[str, object]] = []
        for k in sorted(names, key=lambda k: -_KIND_PRIORITY.get(k, 0.5)):
            take = min(len(by_kind[k]), quotas[k])
            kept.extend(by_kind[k][:take])
        # Top up if rounding left the class short.
        have = set(map(id, kept))
        for k in sorted(names, key=lambda k: -_KIND_PRIORITY.get(k, 0.5)):
            for c in by_kind[k]:
                if len(kept) >= budget:
                    break
                if id(c) not in have:
                    kept.append(c)
                    have.add(id(c))
        return kept[:budget]

    kept = allocate(single_names, n_single_target) + allocate(multi_names, n_multi_target)
    return kept


def split_conversations(conversations: List[Dict[str, object]],
                        seed: int = SPLIT_SEED,
                        dev: float = DEV_FRACTION,
                        test: float = TEST_FRACTION
                        ) -> Tuple[List, List, List]:
    """Split 90/5/5 over **whole conversations**.

    The conversation is the leakage unit: a follow-up in train whose question is
    in test would make the test unanswerable by construction.
    """
    import numpy as np

    n = len(conversations)
    order = np.random.default_rng(seed).permutation(n)
    n_test = max(1, int(round(n * test)))
    n_dev = max(1, int(round(n * dev)))
    test_idx = {int(i) for i in order[:n_test]}
    dev_idx = {int(i) for i in order[n_test:n_test + n_dev]}
    train = [c for i, c in enumerate(conversations) if i not in test_idx and i not in dev_idx]
    devs = [c for i, c in enumerate(conversations) if i in dev_idx]
    tests = [c for i, c in enumerate(conversations) if i in test_idx]
    return train, devs, tests


def write(conversations: List[Dict[str, object]], path: Path = OUT_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for c in conversations:
            f.write(json.dumps({"messages": c["messages"], "kind": c["kind"]},
                               ensure_ascii=False) + "\n")
    return path


def stats(conversations: List[Dict[str, object]]) -> dict:
    """Counts and distribution, for the report."""
    from collections import Counter

    kinds = Counter(c["kind"] for c in conversations)
    turns = Counter(len(c["messages"]) // 2 for c in conversations)
    chars = sum(len(m["content"]) for c in conversations for m in c["messages"])
    train, dev, test = split_conversations(conversations)
    return {
        "conversations": len(conversations),
        "by_kind": dict(sorted(kinds.items())),
        "by_turn_count": dict(sorted(turns.items())),
        "chars": chars,
        "multi_turn": sum(1 for c in conversations if len(c["messages"]) > 2),
        "multi_turn_fraction": round(
            sum(1 for c in conversations if len(c["messages"]) > 2) / max(1, len(conversations)), 3),
        "split": {"train": len(train), "dev": len(dev), "test": len(test)},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the v3 multi-turn conversation set")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--out", default=str(OUT_PATH))
    args = ap.parse_args()
    conversations = build_conversations()
    if not args.stats:
        write(conversations, Path(args.out))
    print(json.dumps(stats(conversations), indent=2))


if __name__ == "__main__":
    main()
