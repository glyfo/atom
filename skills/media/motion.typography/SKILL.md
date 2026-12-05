# Motion typography

Creates deterministic title and copy animation rules in the shared `atom.motion-plan/v1` artifact. The component supports line reveals, word staggering, controlled emphasis, and explicit minimum hold times. It keeps the supplied wording intact and never generates per-video React code.

Run `atom skill motion-typography --input-dir PROJECT`. Pass `--scene ID` or `--config FILE` to compose a narrower variant. Configuration files use `atom.motion-skill-config/v1`.

Limits: font choice and line breaks remain governed by the selected visual profile and the HyperFrames renderer. Review rendered frames for clipping and legibility.
