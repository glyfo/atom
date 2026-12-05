# Motion choreography

Compiles scene durations, camera paths, entrances, graphics, narration cues, and transitions into frame-bounded tracks. All components use the same frame clock and deterministic seed.

Run `atom skill motion-choreography --input-dir PROJECT`. It finalizes the versioned `motion-plan.json` after other motion components have composed their rules.

Limits: Timing is only as precise as the supplied scene and caption cues. Word-level speech alignment requires timed transcription data.
