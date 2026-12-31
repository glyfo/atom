# Story writing

Write the Artifact `story`, one JSON object. Read only `content-brief`. You decide what is said and in which order; how it looks is decided later by someone else.

```json
{"protagonist": "A customer's quote request", "why_this_one": "It is the work the newsletter follows.",
 "beats": [
  {"id": "b1", "role": "hook", "message": "The quote is still waiting.", "evidence": ""},
  {"id": "b2", "role": "problem", "message": "Faster people do not make a faster quote.", "evidence": "exact sentence of the newsletter"},
  {"id": "b3", "role": "proof", "message": "80% are faster, only 37% see profit.", "evidence": "exact sentence"},
  {"id": "b4", "role": "turn", "message": "Redesign the work, not the step.", "evidence": "exact sentence"},
  {"id": "b5", "role": "action", "message": "Start with one outcome.", "evidence": "exact sentence"}]}
```

- 5 to 7 beats. The first is the `hook`: it states a concrete problem a viewer recognises, understood with the sound off. The last is the `action`.
- One `protagonist`: a concrete thing that the viewer follows. Every message is about what happens to it.
- A `message` is one idea in at most 12 words, as a whole sentence that stands alone. No two beats say the same thing.
- The beats read in order as an argument a stranger can follow: what is wrong, why, what to do, what to do first. Each one follows from the one before; no jumps, and no term that was not introduced.
- `evidence` is copied word for word from the newsletter for every beat that states a fact.
