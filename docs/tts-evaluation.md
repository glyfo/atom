# Local TTS evaluation

## Decision

Atom accepts a supplied voice recording. It does not synthesize a voice. The current Mac has the built-in `say` command with English (US) and Spanish (Mexico) voices. A short sample renders to AIFF and ffprobe reports 5.79 seconds for the English script and 5.60 seconds for the Spanish script. File sizes were 259,524 and 251,058 bytes. These numbers describe synthesis output only; no listening review was performed, so they do not establish voice quality.

Piper is a second candidate for an offline CPU comparison, but it is not installed on this Mac and no model was downloaded. No TTS backend is selected or packaged. The recorded-voice path remains the production option until a reviewer approves a consistent English and Spanish voice and its model/license footprint.

## Reproduce the native sample

```bash
say -v Eddy -o sample-en.aiff \
  "On Friday, the team reviewed 12 reports and found a 3.5 percent drop."
say -v "Eddy (Spanish (Mexico))" -o sample-es.aiff \
  "El viernes, el equipo revisó 12 informes y encontró una caída del 3.5 por ciento."
ffprobe -v error -show_entries format=duration \
  -of default=noprint_wrappers=1:nokey=1 sample-en.aiff
ffprobe -v error -show_entries format=duration \
  -of default=noprint_wrappers=1:nokey=1 sample-es.aiff
```

`say -v '?'` lists the voices installed on the current Mac. Voice names and availability may differ between Macs.

## Comparison gate before adding a TTS Skill

Use the same English and Spanish scripts for each candidate. Include a person’s name, date, decimal, percentage, acronym, and sentence with a pause. Record synthesis time, output duration, sample rate, install steps, model size, license, offline behavior, and voice consistency. A human reviewer must listen for pronunciation, rhythm, artifacts, and suitability for short professional narration. Do not expose a TTS command in Atom until both languages pass that review.
