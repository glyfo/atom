# Media delivery slice on the runtime core: results

Date: 2026-12-12. Machine: the development Mac that holds the Atom repository. One measurement per figure, not an average.

## What was tested

The delivery phase of the Media Factory, as a Line of four Stages in the Core format: validate the final video, take a still, record a person's approval, and package it with its subtitles and review evidence. It runs on `factory_core` with the real Atom Skills (`video-validate`, `thumbnail-generate`, `video-package`). The input is the real final video, subtitles and review evidence of a Run that had already finished: a 64 MB video of 35 seconds, 1080 by 1920, and 104 MB in total with the review directory.

The question: can Media run on the runtime core without any media code in the core, and what does the core cost?

## Results

| Question | Result |
| --- | --- |
| Does a Line of Media run end to end on the core? | Yes. Four Stages accepted, one human gate recorded with its role, status `done` |
| Does the core contain media code? | No. A test fails if `factory_core` names ffmpeg, a thumbnail, a video or the Atom client |
| What did Media need from the core? | Three generic changes, found by running real data (below), and no media code |
| Adapter size | 53 lines of adapter and 49 lines of Skill entrypoints for three Skills, plus 16 definition files |
| Time of the same three commands by hand | 10.23 s |
| Time of the Line on the core | 12.7 s, of which 10.7 s are the Skills |
| Overhead of the core | About 2.0 s: 0.95 s to copy the artifacts, 0.94 s to verify their digests, 0.03 s for 17 records |
| Overhead as a share of the Skill time | 19 percent (the threshold set before the test was 25) |
| Storage | 104 MB of input became 237 MB in the store: 2.3 times |
| Second Run on the same input | 12.1 s and another 237 MB. Nothing is reused between Runs |
| Records and trace | 17 record files, 9 spans, and the trace meets the minimum |
| Cost data | Unavailable. The Atom Skills report no cost, so the records leave it absent |
| A video of the wrong size | Rejected by its criterion, with the reason, and nothing downstream runs |

## What running real data found

Each of these was invisible to the toy Factory and to Brand.

1. **The store lost file names.** It kept every file as `content`, and a real Skill refuses a video without the `.mp4` extension. The store now keeps the name of the file or directory in the location of the instance. Generic.
2. **A directory could not be an output.** The result parser accepted files only, and the package is a directory. It accepts a directory now. Generic.
3. **The loader did not check that a Factory declares the outputs of its Lines.** The Core validator found it. Generic.
4. **A Skill tied its evidence to a path.** `video-package` required the review to name the absolute path of the video, and a runtime that keeps artifacts by reference changes the path. The review already carried the SHA-256 of the video, so the check now uses the digest alone. This is a change to Media, and it is stricter, not looser: the content is the proof.
5. **Not every Atom command prints JSON.** `video-package` prints text. The adapter calls its Python function instead of its command line.

## What this says about the model

- The model holds for this slice: the core stayed free of media, the adapter is small, and the overhead is within the limit that was set.
- The overhead is not free. It grows with the size of the artifacts and not with the work: a Stage that decodes in two seconds pays a copy and a hash of 64 MB each time. For a heavy Stage such as a render the share is small, and for a light check it dominates.
- Verification re-hashes the same video for each Stage that uses it. Seven verifications of 104 MB cost 0.94 s here.
- Variations by Run, the proposal for video ad variations, would repeat the whole cost for each variation, because nothing is shared between Runs: ten variations would be ten copies of 237 MB and about 2 minutes of overhead-heavy work. That needs a store shared by content, or hard links, before it is practical.

## Limits of this test

- It covers the delivery phase only. The 27 Stages of the full Line, the Stages that call a language model, the GPU render and the revision loops were not run.
- Only deterministic Skills and one human gate. An agent Stage was not run against a real model.
- A single machine, a single input and one measurement. The 19 percent has no error bar.
- The Skills report no cost, so the central question of the commercial plan, the cost of an accepted video, could not be measured here.

## Decision criteria checked

| Criterion | Result |
| --- | --- |
| The slice needs no media code in the core | Passed |
| The overhead of the core is at most 25 percent of the Skill time | Passed with 19 percent, and it grows with the size of the artifacts |
| The adapter stays small | Passed: about 100 lines |
| The records and the trace are valid | Passed |
| Variations by Run are practical | Not yet: they need a shared store |

## After the shared store

Phase 0 of the plan for the Media model (see [media-factory-plan.md](media-factory-plan.md)): the same slice, with the same real data, after the store became shared by content. Two measurements of the full experiment, with two Runs that share one store.

What changed:

- Content is kept once in `objects/<sha256>`, read-only, and an instance is a record whose files are hard links to the objects. The same bytes are stored once whatever the type, the name or the Run.
- A file is hashed while it is copied, in one read.
- An approval that carries a result forward is a record over the same content. Nothing is read and nothing is copied.
- A directory is stored file by file, so a package that holds the video shares the object of the video.
- A Run can start from instances that another Run made, and keeps their origin.
- The store remembers the digest of a file while its size, its time and its inode do not change, and checks again when any of them does. A store can be set to hash every time.
- The workspace of an accepted attempt can be removed after its outputs are stored. The workspace of a failed attempt stays.

| Figure | Before | After |
| --- | --- | --- |
| Disk used by the store for 104 MB of input | 237 MB, 2.3 times | 98.3 MB, 0.94 times |
| Disk used by the workspaces of the Skills | Not counted, 69 MB | 0 once accepted attempts are cleaned |
| Added by a second Run on the same input | 237 MB | about 3 KB, the records |
| Overhead of the core, first Run | 19 percent of the Skill time | 7.5 and 7.6 percent |
| Overhead of the core, second Run | 19 percent | 9.3 and 9.6 percent |
| Time to verify the digests | 0.94 s | 0.00 s first Run, 0.23 s second Run |
| Time to store the files | 0.95 s | 0.5 to 0.6 s |

The targets set before the work were: storage at most 1.2 times the input, overhead at most 10 percent of the Skill time, and no copy for a second Run. All three hold.

What the numbers do not say:

- The second Run is near the limit because it starts with a store that has not seen the files, so it hashes them once, and because it reads the input files again to find that they are the same. Starting a Run from instances that already exist, which is what the Lines of the model do, avoids both.
- The remembered check trusts a file whose size, time and inode are unchanged. A change that keeps all three is not noticed until the file is hashed again. The content is read-only, and a store set to hash every time notices it.
- Hard links need the objects and the instances on one disk. When they are not, the store copies and the savings in space are lost.
- Nothing removes content that no instance uses any more. A policy for that is needed before the store is used for long.
- Variations by Run: ten variations that start from the approved instances would add the records, and the render and the delivery of each. This was not measured.
