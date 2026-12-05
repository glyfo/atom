# Motion synchronization

Records narration and caption cue references and aligns title holds and scene transitions to the shared timeline. All resulting animation remains frame-driven and deterministic.

Run `atom skill motion-synchronization --input-dir PROJECT`. Pass `--scene ID` or `--config FILE` to alter one scene's cue behavior.

Limits: The skill does not claim word-level lip sync without word-aligned timestamps. It uses the available scene and caption cue boundaries.
