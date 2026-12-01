# Local LinkedIn Skills Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic local Skills that prepare and validate LinkedIn video artifacts without a GPU or a model call.

**Architecture:** Atom CLI loads one local-skill module. Each Skill accepts a JSON request or media path, writes only declared artifacts, and returns JSON metadata. FFprobe validates media; captions and render plans use JSON input only.

**Tech Stack:** Python standard library, FFmpeg, FFprobe.

## Global Constraints

- No GPU, network, model, or remote Atom request.
- All successful commands print one JSON object.
- Media paths must be explicit and local.

---

### Task 1: Add local Skill contracts

**Files:**
- Create: `local_skills.py`
- Modify: `atom_client.py`
- Test: `tests/test_atom.py`

**Interfaces:**
- `script-to-captions`: timed cue JSON to SRT.
- `audio-inspect`: audio path to FFprobe metadata.
- `video-validate`: MP4 path to validated video metadata.
- `linkedin-render-plan`: scene JSON to composition JSON with 9:16 safe-area metadata.

- [ ] Write failing tests for valid and invalid inputs.
- [ ] Implement local contract parsers and FFprobe validation.
- [ ] Register the four Skills under `atom skill`.
- [ ] Run `python3 -m unittest discover -s tests -v`.

### Task 2: Document local Skills

**Files:**
- Modify: `README.md`

- [ ] Add each command, input and output to the Skills table.
- [ ] State that these Skills run locally and require no GPU.
- [ ] Run the CLI help output and verify every command appears.
