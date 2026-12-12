# Reusable channel production line

## Goal

Use one newsletter-to-video workflow for multiple publishing channels. Keep editorial stages and Atom Skill bindings shared. Put channel-specific dimensions, safe areas, text limits, export settings, and target duration in reusable format profiles.

## Design

- A Factory Line describes the production work.
- Each Stage declares the Factory Skills required for that work.
- The Atom binding maps each Factory Skill to an existing Atom command.
- A format profile describes where the finished video will be published.
- A Run records the selected format and uses its target duration when the profile provides one.
- Add channel-specific Lines only when the production work or review gates differ, not when only delivery constraints change.

## Implementation

1. Add channel metadata and target duration to the format-profile contract.
2. Add LinkedIn, YouTube Shorts, and Instagram Reels format profiles.
3. Validate channel metadata and duration while resolving profiles.
4. Pass the selected format duration through every duration-dependent Factory Stage.
5. Document the skill mapping and the command for each channel.
6. Add tests for format validation, profile resolution, and duration propagation.

## Acceptance

- All three channel profiles load through the existing `--format` input.
- The selected channel and format version appear in resolved profile evidence.
- A format-specific target duration reaches narrative planning and scene planning.
- Existing Lines without a format duration keep using their Line duration.
- Channel changes do not duplicate the Line definition or Atom Skill binding.
- Definition validation and focused tests pass.

## Limits

These profiles provide conservative production settings. They do not claim formal platform certification or guarantee audience performance. A real Factory Run and visual review are still required to verify the resulting video.
