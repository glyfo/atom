"""The command `atom`: parsers and dispatch."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional
from atom_media.checks import LocalSkillError
from atom_media.scene import PATTERNS, SceneError
from atom_media.renderer import RenderError
from atom_media.hyperframes import hyperframes_executable
from atom_media.effects import MediaEffectsError, RECIPES as MEDIA_EFFECT_RECIPES
from atom_media.style import StyleError, available_profiles
from atom_media.profiles import COMPOSITION_DIR, FORMAT_DIR, QUALITY_DIR
from media_motion import MotionDesignError
from atom_media.brand import BrandFactoryError, create_candidate as create_brand_candidate, approve_candidate as approve_brand_candidate
from atom_media.assets import SceneAssetError
from atom_media.audio_files import MediaAudioError
from atom_media.tts import MediaTtsError
from atom_media.voice import VoiceRuntimeError, install as install_voice_models, status as voice_models_status
from atom_media.review import MediaReviewError
from atom_media.packaging import MediaPackageError, VARIANTS as MEDIA_VARIANTS
from atom_media.storyboard import DEFAULT_DURATION_SECONDS, StoryboardError
from atom_skill_registry import AtomSkillRegistryError, SkillRequest

from atom_cli import skills as skills_cli
from atom_capabilities.atom_server import AtomClient, AtomClientError, DEFAULT_MODEL, client_for, client_home, connection_url, decide, default_client_name, extract, generate_code, generate_image, generate_text, generate_video, keychain_store, load_connections, pair_node, remote_hyperframes_render, save_connections, wait_until_ready
from atom_cli.registry import atom_skill_registry
from atom_cli.server_tests import TEST_PROFILES, format_elapsed_ms, gpu_test_summary, run_gpu_test, run_prompt_to_motion_test, run_skill_test, skill_test_summary
from atom_cli.settings import CLIENT_PACKAGE, CLIENT_VERSION, DEFAULT_PORT, factory_runs_root
from atom_media.composition import local_skills_status, run_cpu_media_test


def agents_report(explicit: str | None) -> dict[str, Any]:
    """The agent CLIs that the routing uses: their binary and version. A CLI that nothing uses is not checked, so a missing one is not a failure."""
    from factory_adapters import agents as agent_routing
    from factory_adapters.produce import DEFINITION_SETS

    try:
        if explicit or os.environ.get(agent_routing.ENVIRONMENT_VARIABLE):
            configs = [agent_routing.resolve(explicit, None)]
        else:
            configs = [agent_routing.resolve(None, root) for _name, root in sorted(DEFINITION_SETS.items())]
    except agent_routing.AgentsConfigError as error:
        return {"result": "failed", "error": str(error), "clis": []}
    clis = agent_routing.check_clis(agent_routing.uses(configs))
    return {"result": "failed" if any(entry["result"] != "passed" for entry in clis) else "passed", "sources": sorted({config.source for config in configs}), "clis": clis}


def factory_doctor(agents: str | None = None) -> dict[str, Any]:
    """Inspect the agent CLIs and the Atom Server infrastructure without reading Factory definitions."""
    infrastructure: dict[str, Any] = {}
    failures: list[str] = []
    agents_result = agents_report(agents)
    try:
        client = client_for(None)
        status = client.require("GET", "/status")
        infrastructure["status"] = status
    except (AtomClientError, AtomSkillRegistryError) as exception:
        return {
            "result": "blocked",
            "scope": "Atom Server infrastructure and runtime",
            "connected": False,
            "agents": agents_result,
            "infrastructure": {},
            "error": str(exception),
        }
    for name, endpoint in (("system", "/system"), ("models", "/models")):
        try:
            infrastructure[name] = client.require("GET", endpoint)
        except AtomClientError as exception:
            failures.append(f"{endpoint}: {exception}")
    for name, endpoint in (("graphics", "/graphics/status"), ("skills", "/skills")):
        try:
            infrastructure[name] = client.require("GET", endpoint)
        except AtomClientError as exception:
            infrastructure[name] = {"status": "unavailable", "error": str(exception)}
    return {
        "result": "blocked" if failures else "passed",
        "scope": "Atom Server infrastructure and runtime",
        "connected": True,
        "agents": agents_result,
        "infrastructure": infrastructure,
        "error": "; ".join(failures) or None,
    }


def skills_status(client: AtomClient) -> dict[str, Any]:
    remote = client.require("GET", "/status").get("capabilities", {})
    image_ready = remote.get("image") == "ready"
    try:
        catalog = client.require("GET", "/skills").get("skills", [])
    except AtomClientError:
        catalog = []
    by_id = {item.get("id"): item for item in catalog if isinstance(item, dict)}
    remote_skills = {"prompt-to-image": {"status": "ready" if image_ready else "blocked", "location": "windows-gpu", "backend": "stable-diffusion.cpp/cuda"}}
    for skill_id, command in {
        "motion.typography": "motion-typography", "motion.transition": "motion-transition",
        "motion.camera": "motion-camera", "motion.composition": "motion-composition",
        "motion.graphics": "motion-graphics", "motion.effects": "motion-effects",
        "motion.choreography": "motion-choreography", "motion.scene": "motion-scene",
        "motion.synchronization": "motion-synchronization", "motion.image": "motion-image",
    }.items():
        item = by_id.get(skill_id)
        if item:
            remote_skills[command] = {key: item.get(key) for key in ("status", "location", "backend")}
        else:
            remote_skills[command] = {"status": "blocked", "location": "server-update-required", "backend": "Atom Server 0.4.26"}
    local_skills = local_skills_status()
    local_skills.update(remote_skills)
    return {"skills": {
        **local_skills,
    }}


def status_details(client: AtomClient) -> dict[str, Any]:
    report = {"status": client.require("GET", "/status"), "system": client.require("GET", "/system"), "models": client.require("GET", "/models")}
    try:
        report["graphics"] = client.require("GET", "/graphics/status")
    except AtomClientError:
        report["graphics"] = {"status": "not-installed", "gpu_accelerated": False, "reason": "Update Atom Server to enable remote GPU motion."}
    # Probe first so the following catalog request can report motion.image accurately
    # on the first status-details call instead of requiring a second refresh.
    report.update(skills_status(client))
    return report


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="atom")
    parser.add_argument("--version", action="version", version=f"{CLIENT_PACKAGE} {CLIENT_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)
    hyperframes_parser = sub.add_parser("hyperframes", help="Use the pinned HyperFrames CLI and component catalog")
    hyperframes_parser.add_argument("arguments", nargs=argparse.REMAINDER, help="HyperFrames command and options")
    connect = sub.add_parser("connect"); connect.add_argument("name", nargs="?"); connect.add_argument("--url"); connect.add_argument("--host"); connect.add_argument("--port", type=int, default=DEFAULT_PORT); connect.add_argument("--code")
    status = sub.add_parser("status"); status.add_argument("name", nargs="?"); status.add_argument("--details", action="store_true")
    node = sub.add_parser("node", help="What the Atom Server offers, what the Lines take from it, and how busy it is, in words"); node.add_argument("name", nargs="?")
    definitions = sub.add_parser("definitions", help="Take a set of definitions to tune it without releasing Atom: its instructions, its profiles and its rules are files")
    definitions_sub = definitions.add_subparsers(dest="definitions_command", required=True)
    export = definitions_sub.add_parser("export", help="Copy a set of definitions (for example newsletter-video) into a folder, to edit it and use it with `atom factory produce --definitions FOLDER`")
    export.add_argument("name"); export.add_argument("destination", type=Path)
    voice = sub.add_parser("voice", help="Install and inspect local voice models")
    voice_sub = voice.add_subparsers(dest="voice_command", required=True)
    voice_sub.add_parser("install", help="Install local CPU narration and transcription models")
    voice_sub.add_parser("status", help="Show local voice model readiness")
    skills = sub.add_parser("skill", help="List or execute an Atom Skill"); skills.add_argument("--name")
    skills_sub = skills.add_subparsers(dest="skill_command")
    skills_sub.add_parser("list", help="List the Skills of the definitions: id, kind, the Stages that use it")
    skills_sub.add_parser("status", help="Show the legacy Skills and where they run (this machine or the Atom Server)")
    skill_run = skills_sub.add_parser("run", help="Run one executable Skill alone, as the executor does, and print its outputs, verdicts and cost")
    skill_run.add_argument("skill_id"); skill_run.add_argument("--input", action="append", default=[], metavar="ARTIFACT=PATH"); skill_run.add_argument("--produced", action="append", default=[], metavar="ARTIFACT=PATH")
    skill_run.add_argument("--workspace", type=Path)
    skill_new = skills_sub.add_parser("new", help="Write the folder, the definition, the entry point and the test of a new Skill")
    skill_new.add_argument("path", help="<group>/<id>"); skill_new.add_argument("--kind", choices=("executable", "instructional"), required=True); skill_new.add_argument("--definitions", default="short-video")
    skills_sub.add_parser("check", help="Validate the definitions and the structure of every Skill")
    factory = sub.add_parser("factory", help="Run an AI Factory Line through Atom Skills")
    factory_sub = factory.add_subparsers(dest="factory_command", required=True)
    doctor = factory_sub.add_parser("doctor", help="Check the agent CLIs, local skills and the paired Atom Server")
    doctor.add_argument("--agents", metavar="PATH", help="Check the CLIs of this agents.yaml (by default: ATOM_AGENTS, or the agents.yaml of each set of definitions)")
    factory_sub.add_parser("list", help="List Lines available in the associated Factory")
    factory_sub.add_parser("profiles", help="List shared composition, format, and quality profiles")
    factory_run = factory_sub.add_parser("run", help="Run the Brand Factory: turn a brand source into a Brand Profile candidate (media videos use `produce`)")
    factory_run.add_argument("factory", help="Factory id; only 'brand' runs this way")
    factory_run.add_argument("line", help="Line id declared by that Factory")
    factory_run.add_argument("--brand-source", type=Path)
    factory_run.add_argument("--brand-brief", type=Path)
    factory_run.add_argument("--output-dir", type=Path, help="Brand: candidate output directory")
    produce = factory_sub.add_parser("produce", help="Start or resume a production with a Factory in the Core format, until it waits for a person or ends")
    produce.add_argument("production_id")
    produce.add_argument("--definitions", help="A set of definitions: a known name or the path of a directory with factories/ (needed to start)")
    produce.add_argument("--recipe", help="The recipe of the Factory (needed to start)")
    produce.add_argument("--input", action="append", default=[], metavar="ARTIFACT=PATH", help="An input Artifact of the production")
    produce.add_argument("--choose", action="append", default=[], metavar="SLOT=OPTION", help="A choice of the recipe")
    produce.add_argument("--agents", metavar="PATH", help="The agents.yaml that says which CLI (claude or codex) and model run each agent Stage (read once, when the production starts)")
    decide = factory_sub.add_parser("decide", help="Record the decision of a person on what a production waits for, and continue it")
    decide.add_argument("production_id")
    decide.add_argument("--role", required=True, help="The role in which the person decides")
    decide.add_argument("--reject", action="store_true", help="Reject instead of approve")
    decide.add_argument("--reason", default="")
    decide.add_argument("--output", action="append", default=[], metavar="ARTIFACT=FILE", help="A document that the approval gives, one for each output of the Stage, when it has several inputs or outputs")
    decide.add_argument("--stage", help="The Stage to decide, when more than one waits")
    decide.add_argument("--finding", action="append", default=[], metavar="TARGET:DEFECT[:NOTE]", help="What was found, one per defect (for example scene-2:text-in-image), so that defects can be counted across productions")
    for command, help_text in (("progress", "Show where a production is and what it waits for"), ("cost", "Show what the Skills of a production reported as cost")):
        item = factory_sub.add_parser(command, help=help_text)
        item.add_argument("production_id")
    evidence = factory_sub.add_parser("evidence", help="Show the Evidence records of a production: all of them, of one Run or about one Artifact")
    evidence.add_argument("production_id")
    evidence.add_argument("--run")
    evidence.add_argument("--artifact")
    variants = factory_sub.add_parser("variants", help="Draw a finished production again in the other looks of its composition profile: same voice, music and pictures, no model called")
    variants.add_argument("production_id")
    variants.add_argument("--variant", action="append", default=[], help="A variant of layout.finishing; by default all of them")
    variants.add_argument("--profile", type=Path, help="A composition profile to take the finishing from, instead of the one the production used")
    variants.add_argument("--productions-dir", type=Path)
    revise = factory_sub.add_parser("revise", help="Make again the Line that a person rejected, as a new Run, and continue the production")
    revise.add_argument("production_id")
    revise.add_argument("--line", help="The Line to make again, when more than one failed")
    revise.add_argument("--reason", default="", help="Why; by default, the reason of the rejection")
    correct = factory_sub.add_parser("correct", help="Say what is wrong in the video and where; the Line that answers for it, and what follows it, are made again")
    correct.add_argument("production_id")
    correct.add_argument("--role", required=True, help="The role in which the person decides")
    correct.add_argument("--fix", action="append", required=True, metavar="WHERE:KIND:NOTE", help="One per defect: the second of the video or the scene id, the kind (picture, script, design) and what is wrong")
    correct.add_argument("--show", action="append", default=[], metavar="WHERE:DESCRIPTION", help="For a picture: what it should show instead, in English (without it, another take of the same description)")
    board = factory_sub.add_parser("board", help="Every Factory, Line and Stage of the productions that are not finished, and the command for what waits for a person")
    board.add_argument("--all", action="store_true", help="The finished productions too")
    board.add_argument("--json", action="store_true")
    board.add_argument("--productions-dir", type=Path)
    for item in (decide, correct, revise):
        item.add_argument("--factory", help="The Factory that the command acts on; checked against the production")
    for item in (decide, correct):
        item.add_argument("--line", help="The Line that the command acts on; checked before anything is done")
    trace = factory_sub.add_parser("trace", help="The chain of a production, attempt by attempt: who did it, under what limits, what it cost and why it failed"); trace.add_argument("production_id"); trace.add_argument("--productions-dir", type=Path); trace.add_argument("--json", action="store_true")
    usage = factory_sub.add_parser("usage", help="How much of the Atom Server a production used and what it asked of Claude, stage by stage"); usage.add_argument("production_id"); usage.add_argument("--productions-dir", type=Path); usage.add_argument("--json", action="store_true")
    rate = factory_sub.add_parser("rate", help="Say what you think of a finished video: five scores from 1 to 5 (hook, clarity, pacing, imagery, brand)")
    rate.add_argument("production_id")
    for criterion in ("hook", "clarity", "pacing", "imagery", "brand"):
        rate.add_argument(f"--{criterion}", type=int, required=True)
    rate.add_argument("--note", default="")
    rate.add_argument("--role", default="editor")
    report = factory_sub.add_parser("report", help="One line for each production: cost, time, pictures made again and why, what a person found, and the rating")
    report.add_argument("production_ids", nargs="*")
    report.add_argument("--productions-dir", type=Path)
    for item in (produce, decide, revise, correct, rate, *(factory_sub.choices[name] for name in ("progress", "cost", "evidence"))):
        item.add_argument("--productions-dir", type=Path, help="Where productions live (defaults to <atom-run>/productions)")
    approve_brand = factory_sub.add_parser("approve-brand-profile", help="Approve and store a reviewed Brand Profile candidate")
    approve_brand.add_argument("candidate", type=Path)
    skill_prompt = skills_sub.add_parser("prompt-to-image", help="Generate an image on the Windows GPU node")
    skill_prompt.add_argument("--prompt", required=True)
    skill_prompt.add_argument("--output", type=Path, default=Path("atom-image.png"))
    skill_prompt.add_argument("--width", type=int, default=1024)
    skill_prompt.add_argument("--height", type=int, default=576)
    skill_prompt.add_argument("--steps", type=int, default=12)
    skill_gpu_motion = skills_sub.add_parser("motion-image", help="Render image-motion frames on the Windows GPU and save them as a reusable frame sequence")
    skill_gpu_motion.add_argument("--input", required=True, type=Path)
    skill_gpu_motion.add_argument("--output-dir", type=Path, default=Path("atom-gpu-motion"))
    skill_gpu_motion.add_argument("--width", type=int, default=720)
    skill_gpu_motion.add_argument("--height", type=int, default=1280)
    skill_gpu_motion.add_argument("--frames", type=int, default=48)
    skill_gpu_motion.add_argument("--fps", type=int, default=24)
    skill_gpu_motion.add_argument("--motion", choices=("static", "slow_push", "slow_pull", "pan_left", "pan_right", "drift"), default="slow_push")
    skill_motion = skills_sub.add_parser("image-to-motion", help="Animate an existing image locally on this Mac")
    skill_motion.add_argument("--input", required=True, type=Path)
    skill_motion.add_argument("--output", type=Path, default=Path("atom-motion.mp4"))
    skill_motion.add_argument("--duration", type=float, default=8)
    skill_motion.add_argument("--preset", choices=("cinematic", "gentle", "static"), default="cinematic")
    compose = skills_sub.add_parser("scene-compose", help="Draft and compose a newsletter into a LinkedIn scene project")
    compose_input = compose.add_mutually_exclusive_group(required=True)
    compose_input.add_argument("--newsletter", type=Path, help="Newsletter source in Markdown or plain text")
    compose_input.add_argument("--storyboard", type=Path, help="Edit and recompose an existing project storyboard")
    compose.add_argument("--scene-plan", type=Path, help="Apply the Factory Director's per-scene layout decisions")
    compose.add_argument("--source", type=Path, help="Newsletter source for a storyboard outside its project folder")
    compose.add_argument("--source-url")
    compose.add_argument("--duration", type=int, default=DEFAULT_DURATION_SECONDS, help="Target video length from 30 to 60 seconds")
    compose.add_argument("--audience", default="LinkedIn professionals")
    compose.add_argument("--tone", default="clear, informed, and conversational")
    compose.add_argument("--model", default=DEFAULT_MODEL)
    compose.add_argument("--factory-stage", help=argparse.SUPPRESS)
    compose.add_argument("--pattern", choices=PATTERNS)
    compose.add_argument("--style", help="Visual profile name or resolved style JSON generated by the Media Factory")
    compose.add_argument("--output-dir", type=Path, default=Path("newsletter-video"))
    content_extract = skills_sub.add_parser("content-extract", help=argparse.SUPPRESS)
    content_extract.add_argument("--newsletter", required=True, type=Path)
    content_extract.add_argument("--output", required=True, type=Path)
    content_extract.add_argument("--name")
    content_adapt = skills_sub.add_parser("content-adapt", help=argparse.SUPPRESS)
    content_adapt.add_argument("--request", type=Path)
    content_adapt.add_argument("--source", required=True, type=Path)
    content_adapt.add_argument("--content-brief", required=True, type=Path)
    content_adapt.add_argument("--treatment", required=True, type=Path)
    content_adapt.add_argument("--output-dir", required=True, type=Path)
    scene_plan = skills_sub.add_parser("scene-plan", help=argparse.SUPPRESS)
    scene_plan.add_argument("--project-dir", required=True, type=Path)
    scene_plan.add_argument("--duration", type=int, required=True)
    scene_components = skills_sub.add_parser("scene-components", help=argparse.SUPPRESS)
    scene_components.add_argument("--project-dir", required=True, type=Path)
    for command in ("scene-preview", "sequence-preview"):
        preview = skills_sub.add_parser(command, help=argparse.SUPPRESS)
        preview.add_argument("--project-dir", required=True, type=Path)
        preview.add_argument("--output-dir", required=True, type=Path)
        preview.add_argument("--provider", default="remote.gpu")
        preview.add_argument("--quality", default="low")
        preview.add_argument("--name")
    for command in ("scene-review-submit", "sequence-review-submit"):
        review = skills_sub.add_parser(command, help=argparse.SUPPRESS)
        review.add_argument("--project-dir", required=True, type=Path)
        review.add_argument("--evidence-path", required=True, type=Path)
        review.add_argument("--output", required=True, type=Path)
    style_preview = skills_sub.add_parser("style-preview", help="Render both local visual directions for review")
    style_preview.add_argument("--style", action="append", choices=tuple(available_profiles()), help="Render one or more styles; omit to render all")
    style_preview.add_argument("--output-dir", type=Path, default=Path("style-preview"))
    for command_name, help_text in (
        ("motion-typography", "Compose reusable kinetic typography tracks"),
        ("motion-transition", "Add a frame-based scene transition track"),
        ("motion-camera", "Add a bounded CPU camera move to scene tracks"),
        ("motion-composition", "Set safe-area and layout rules for motion scenes"),
        ("motion-graphics", "Set animation rules for charts and diagrams"),
        ("motion-effects", "Set deterministic CPU texture and lighting effects"),
        ("motion-choreography", "Compile scene timing into a shared frame timeline"),
        ("motion-scene", "Declare persistent and scene-scoped motion elements"),
        ("motion-synchronization", "Align scene motion with narration and caption cues"),
    ):
        motion_skill = skills_sub.add_parser(command_name, help=help_text)
        motion_skill.add_argument("--input-dir", required=True, type=Path)
        motion_skill.add_argument("--scene", help="Limit this component to one scene id")
        motion_skill.add_argument("--config", type=Path, help="Validated atom.motion-skill-config/v1 JSON")
    motion_evaluate = skills_sub.add_parser("motion-evaluate", help="Inspect rendered motion frames and save quality evidence")
    motion_evaluate.add_argument("--input-dir", required=True, type=Path)
    motion_evaluate.add_argument("--video", required=True, type=Path)
    motion_evaluate.add_argument("--output-dir", type=Path)
    assets = skills_sub.add_parser("scene-assets", help="Generate optional stills for selected storyboard scenes")
    assets.add_argument("--input-dir", required=True, type=Path)
    asset_action = assets.add_mutually_exclusive_group(required=True)
    asset_action.add_argument("--generate-missing", action="store_true", help="Generate missing selected-image scenes, up to five per command")
    asset_action.add_argument("--scene", help="Generate or regenerate one generated_image scene")
    asset_action.add_argument("--mark-reviewed", action="store_true", help="Approve the current images after opening asset-review.html")
    assets.add_argument("--force", action="store_true", help="Regenerate one Atom-generated still; requires --scene")
    assets.add_argument("--width", type=int, default=1024)
    assets.add_argument("--height", type=int, default=576)
    assets.add_argument("--steps", type=int, default=12)
    effects = skills_sub.add_parser("scene-effects", help="Apply reusable effects or a composition recipe to a scene project")
    effects.add_argument("--input-dir", required=True, type=Path)
    effect_choice = effects.add_mutually_exclusive_group(required=True)
    effect_choice.add_argument("--recipe", choices=MEDIA_EFFECT_RECIPES)
    effect_choice.add_argument("--effects", type=Path, help="JSON file with scene effect components")
    kinetic = skills_sub.add_parser("kinetic-type", help="Animate a scene title with a reusable text treatment")
    kinetic.add_argument("--input-dir", required=True, type=Path); kinetic.add_argument("--scene", help="Scene ID. Omit to apply to every scene")
    kinetic.add_argument("--entrance", choices=("rise", "fade", "pop"), default="rise")
    kinetic.add_argument("--emphasis", choices=("none", "underline", "highlight"), default="underline")
    parallax = skills_sub.add_parser("image-parallax", help="Add layered CPU parallax to one scene")
    parallax.add_argument("--input-dir", required=True, type=Path); parallax.add_argument("--scene", required=True)
    parallax.add_argument("--background", required=True, help="Aligned background image under the project directory")
    parallax.add_argument("--foreground", required=True, help="Aligned foreground image under the project directory")
    parallax.add_argument("--direction", choices=("left", "right"), default="right"); parallax.add_argument("--intensity", type=float, default=0.035)
    image_motion = skills_sub.add_parser("image-motion", help="Set bounded CPU motion for a scene still")
    image_motion.add_argument("--input-dir", required=True, type=Path); image_motion.add_argument("--scene", required=True)
    image_motion.add_argument("--mode", choices=("static", "slow-push", "slow-pull", "horizontal-drift"), required=True)
    image_motion.add_argument("--direction", choices=("left", "right"), default="right")
    callout = skills_sub.add_parser("stat-callout", help="Add an animated metric to one scene")
    callout.add_argument("--input-dir", required=True, type=Path); callout.add_argument("--scene", required=True)
    callout.add_argument("--value", required=True); callout.add_argument("--label", required=True); callout.add_argument("--source")
    brand = skills_sub.add_parser("brand-motion-kit", help="Set project colors for the scene renderer")
    brand.add_argument("--input-dir", required=True, type=Path); brand.add_argument("--background"); brand.add_argument("--foreground"); brand.add_argument("--accent"); brand.add_argument("--muted")
    pacing = skills_sub.add_parser("editorial-pacing", help="Set scene entrance pacing")
    pacing.add_argument("--input-dir", required=True, type=Path); pacing.add_argument("--scene", help="Scene ID. Omit to apply to every scene")
    pacing.add_argument("--tempo", choices=("calm", "balanced", "energetic"), default="balanced")
    lower = skills_sub.add_parser("lower-third", help="Add an attributed lower-third label")
    lower.add_argument("--input-dir", required=True, type=Path); lower.add_argument("--scene", required=True)
    lower.add_argument("--label", required=True); lower.add_argument("--detail"); lower.add_argument("--source")
    quote = skills_sub.add_parser("quote-card", help="Display an exact source quote as a card")
    quote.add_argument("--input-dir", required=True, type=Path); quote.add_argument("--scene", required=True)
    quote.add_argument("--quote", required=True); quote.add_argument("--attribution")
    captions = skills_sub.add_parser("kinetic-captions", help="Add timed, animated caption cues")
    captions.add_argument("--input-dir", required=True, type=Path); captions.add_argument("--scene", required=True)
    captions.add_argument("--cues", required=True, type=Path, help="JSON file with a cues array")
    counter = skills_sub.add_parser("number-counter", help="Animate a numeric metric")
    counter.add_argument("--input-dir", required=True, type=Path); counter.add_argument("--scene", required=True)
    counter.add_argument("--value", required=True, type=float); counter.add_argument("--label", required=True)
    counter.add_argument("--prefix", default=""); counter.add_argument("--suffix", default="")
    counter.add_argument("--decimals", type=int, default=0); counter.add_argument("--duration-seconds", type=float, default=1.2)
    bars = skills_sub.add_parser("bar-chart", help="Animate labeled values as horizontal bars")
    bars.add_argument("--input-dir", required=True, type=Path); bars.add_argument("--scene", required=True)
    bars.add_argument("--title", required=True); bars.add_argument("--data", required=True, type=Path, help="JSON file with an items array")
    line = skills_sub.add_parser("line-chart", help="Animate a labeled time series")
    line.add_argument("--input-dir", required=True, type=Path); line.add_argument("--scene", required=True)
    line.add_argument("--title", required=True); line.add_argument("--data", required=True, type=Path, help="JSON file with a points array")
    flow = skills_sub.add_parser("flow-diagram", help="Reveal connected process steps")
    flow.add_argument("--input-dir", required=True, type=Path); flow.add_argument("--scene", required=True)
    flow.add_argument("--steps", required=True, help='JSON array, for example ["Read","Review","Publish"]')
    section = skills_sub.add_parser("section-label", help="Add an editorial label above a scene title")
    section.add_argument("--input-dir", required=True, type=Path); section.add_argument("--scene", required=True); section.add_argument("--text", required=True)
    treatment = skills_sub.add_parser("image-treatment", help="Apply a CPU color treatment to a scene image")
    treatment.add_argument("--input-dir", required=True, type=Path); treatment.add_argument("--scene", required=True)
    treatment.add_argument("--style", choices=("cinematic", "warm", "cool", "mono"), default="cinematic")
    transition = skills_sub.add_parser("scene-transition", help="Add a short fade or wipe at a scene entrance")
    transition.add_argument("--input-dir", required=True, type=Path); transition.add_argument("--scene", required=True)
    transition.add_argument("--mode", choices=("cut", "dissolve", "wipe", "push", "none"), default="wipe")
    transition.add_argument("--duration-seconds", type=float, default=0.45)
    render = skills_sub.add_parser("scene-render", help="Render a composed LinkedIn scene project to MP4")
    render.add_argument("--input-dir", required=True, type=Path)
    render.add_argument("--output", type=Path, default=Path("linkedin-video.mp4"))
    render.add_argument("--preset", choices=("linkedin",), default="linkedin")
    render.add_argument("--provider", choices=("local.cpu", "remote.cpu", "remote.gpu"), default="local.cpu", help="Render locally or on the paired Atom Server")
    review = skills_sub.add_parser("scene-review", help="Check source/style evidence and create scene review images")
    review.add_argument("--input-dir", required=True, type=Path)
    review.add_argument("--video", type=Path, help="Optional final video to sample instead of the browser scene project")
    review.add_argument("--output-dir", type=Path)
    package = skills_sub.add_parser("video-package", help="Package a reviewed video, poster, subtitles, and optional cropped versions")
    package.add_argument("--input", required=True, type=Path)
    package.add_argument("--subtitles", required=True, type=Path, help="SRT subtitles to include in the delivery package")
    package.add_argument("--review-dir", required=True, type=Path)
    package.add_argument("--output-dir", type=Path, default=Path("video-package"))
    package.add_argument("--thumbnail-at", type=float, default=1.0)
    package.add_argument("--alternate", action="append", choices=tuple(MEDIA_VARIANTS), help="Optional output aspect ratio: square, portrait, or landscape")
    package.add_argument("--human-reviewed", action="store_true", help="Confirm you reviewed the full video and scene report")
    for name, help_text in (
        ("script-to-captions", "Write an SRT file from timed cue JSON"),
        ("linkedin-render-plan", "Create a vertical render plan from scene JSON"),
    ):
        item = skills_sub.add_parser(name, help=help_text)
        item.add_argument("--input", required=True, type=Path)
        item.add_argument("--output", required=True, type=Path)
    audio_inspect = skills_sub.add_parser("audio-inspect", help="Inspect a local audio file")
    audio_inspect.add_argument("--input", required=True, type=Path)
    audio_mix = skills_sub.add_parser("audio-mix", help="Mix supplied narration and optional music into a silent MP4")
    audio_mix.add_argument("--input", required=True, type=Path, help="Silent scene-render MP4")
    audio_mix.add_argument("--voice", required=True, type=Path, help="Recorded narration WAV, MP3, or M4A")
    audio_mix.add_argument("--music", type=Path, help="Optional user-supplied music WAV, MP3, or M4A")
    audio_mix.add_argument("--output", required=True, type=Path)
    audio_mix.add_argument("--duration-policy", choices=("strict", "fit"), default="strict", help="Reject mismatched narration or explicitly trim/pad it to the video duration")
    audio_mix.add_argument("--music-gain", type=float, default=0.16, help="Music bed gain from 0 to 0.5")
    voice_generate = skills_sub.add_parser("voice-generate", help="Generate a local narration WAV from an approved narrative")
    voice_generate.add_argument("--narrative", required=True, type=Path)
    voice_generate.add_argument("--output", required=True, type=Path)
    voice_generate.add_argument("--voice", help="Kokoro voice (af_heart, ef_dora, em_alex), or macOS voice when models are not installed")
    voice_generate.add_argument("--language", choices=("en", "es"), default="en", help="Narration language (default: en)")
    voice_generate.add_argument("--rate", type=int, default=180)
    voice_generate.add_argument("--provided-voice", type=Path, help="Copy a reviewed narration instead of synthesizing it")
    audio_transcribe = skills_sub.add_parser("audio-transcribe", help="Transcribe speech locally and create timed SRT captions")
    audio_transcribe.add_argument("--input", required=True, type=Path, help="Audio file with speech")
    audio_transcribe.add_argument("--output", required=True, type=Path, help="SRT output path")
    audio_transcribe.add_argument("--language", choices=("en", "es"), help="Speech language; omit for automatic detection")
    video_validate = skills_sub.add_parser("video-validate", help="Validate a local MP4 video file")
    video_validate.add_argument("--input", required=True, type=Path)
    audio_evaluate = skills_sub.add_parser("audio-evaluate", help="Evaluate final-video audio measurements")
    audio_evaluate.add_argument("--input", required=True, type=Path)
    captions_verify = skills_sub.add_parser("captions-verify", help="Verify SRT timing against final video")
    captions_verify.add_argument("--input", required=True, type=Path)
    captions_verify.add_argument("--video", required=True, type=Path)
    thumbnail_generate = skills_sub.add_parser("thumbnail-generate", help="Extract a validated vertical poster from a video")
    thumbnail_generate.add_argument("--input", required=True, type=Path)
    thumbnail_generate.add_argument("--output", required=True, type=Path)
    thumbnail_generate.add_argument("--timestamp", type=float, default=1.0)
    release_record = skills_sub.add_parser("release-record", help="Record approval evidence for a delivery package")
    release_record.add_argument("--package", required=True, type=Path)
    release_record.add_argument("--output", required=True, type=Path)
    test = sub.add_parser("test", help="Validate one Atom Skill or a Skill sequence")
    test.add_argument("target", choices=("all", "prompt-to-motion", "cpu", "gpu", "render", "render-speed"))
    test.add_argument("--name")
    test.add_argument("--output-dir", type=Path)
    test.add_argument("--runs", type=int, default=1)
    test.add_argument("--profile", choices=tuple(TEST_PROFILES), default="quick")
    test.add_argument("--project", type=Path, help="render-speed: the project to render (the `project` folder of an approved timeline); by default the newest production's")
    test.add_argument("--workers", default="1,2,4", help="render-speed: the numbers of workers to try, separated by commas")
    test.add_argument("--capture", default="screenshot,fast", help="render-speed: the ways of capturing to try (screenshot, fast)")
    test.add_argument("--quality", choices=("draft", "standard", "high"), default="high", help="render-speed: the quality of the render")
    logs = sub.add_parser("logs", help="Fetch diagnostic logs from the Windows node"); logs.add_argument("name", nargs="?")
    image = sub.add_parser("image"); image.add_argument("prompt"); image.add_argument("--name"); image.add_argument("--output", type=Path, default=Path("atom-image.png")); image.add_argument("--width", type=int, default=1024); image.add_argument("--height", type=int, default=1024); image.add_argument("--steps", type=int, default=8)
    video = sub.add_parser("video"); video.add_argument("prompt"); video.add_argument("--name"); video.add_argument("--input-image", type=Path, help="Condition video generation on a PNG or JPEG image"); video.add_argument("--output", type=Path, default=Path("atom-video.webm")); video.add_argument("--width", type=int, default=832); video.add_argument("--height", type=int, default=480); video.add_argument("--frames", type=int, default=33); video.add_argument("--fps", type=int, default=16); video.add_argument("--steps", type=int, default=20)
    text = sub.add_parser("text"); text.add_argument("prompt"); text.add_argument("--name"); text.add_argument("--model", default=DEFAULT_MODEL)
    code = sub.add_parser("code"); code.add_argument("prompt"); code.add_argument("--name"); code.add_argument("--model", default=DEFAULT_MODEL)
    decision = sub.add_parser("decide"); decision.add_argument("state"); decision.add_argument("--questions", required=True, help="JSON object with System One typed questions"); decision.add_argument("--model", default="d1-3b"); decision.add_argument("--name")
    extraction = sub.add_parser("extract"); extraction.add_argument("document"); extraction.add_argument("--template", required=True, help="JSON object describing the fields to extract"); extraction.add_argument("--name")
    sub.add_parser("version")
    args = parser.parse_args(argv)
    if args.command == "skill" and skills_cli.deprecation(str(args.skill_command)):
        print(skills_cli.deprecation(str(args.skill_command)), file=sys.stderr)
    skill_registry = atom_skill_registry()
    try:
        if args.command == "hyperframes":
            if args.arguments and args.arguments[0] == "remote-render":
                remote_parser = argparse.ArgumentParser(prog="atom hyperframes remote-render")
                remote_parser.add_argument("--project-dir", required=True, type=Path)
                remote_parser.add_argument("--output", type=Path, default=Path("hyperframes-video.mp4"))
                remote_parser.add_argument("--provider", choices=("remote.cpu", "remote.gpu"), default="remote.cpu")
                remote_parser.add_argument("--fps", type=int, default=30)
                remote_parser.add_argument("--quality", choices=("draft", "standard", "high"), default="high")
                remote_parser.add_argument("--max-render-seconds", type=int, default=900)
                remote_parser.add_argument("--name")
                remote_args = remote_parser.parse_args(args.arguments[1:])
                result = remote_hyperframes_render(remote_args.project_dir, remote_args.output, remote_args.provider, name=remote_args.name, fps=remote_args.fps, quality=remote_args.quality, max_render_ms=remote_args.max_render_seconds * 1000)
                print(f"HyperFrames render complete on {result['provider']}.")
                print(f"File: {result['path']} · {result['width']} × {result['height']} · {format_elapsed_ms(result['render_elapsed_ms'])}")
                print(f"Manifest: {result['manifest']}")
                return 0
            executable = hyperframes_executable()
            if not executable:
                raise AtomClientError("Pinned HyperFrames is not installed. Run `cd hyperframes && npm ci && npx hyperframes browser ensure`.")
            environment = dict(os.environ)
            environment["HYPERFRAMES_NO_TELEMETRY"] = "1"
            try:
                return subprocess.run([executable, *args.arguments], env=environment, check=False).returncode
            except OSError as error:
                raise AtomClientError(f"Could not start the pinned HyperFrames CLI: {error}") from error
        elif args.command == "voice":
            if args.voice_command == "install":
                try:
                    output = install_voice_models(client_home(), progress=print)
                except VoiceRuntimeError as error:
                    raise AtomClientError(str(error)) from error
            else:
                output = voice_models_status(client_home())
        elif args.command == "factory":
            if args.factory_command == "doctor":
                output = factory_doctor(args.agents)
            elif args.factory_command == "list":
                from factory_adapters.produce import list_definitions
                output = list_definitions()
            elif args.factory_command == "profiles":
                def catalog(directory: Path) -> list[dict[str, Any]]:
                    values = []
                    for path in sorted(directory.glob("*.json")):
                        payload = json.loads(path.read_text(encoding="utf-8"))
                        item = {"id": str(payload.get("id", path.stem)), "version": str(payload.get("version", "")), "description": str(payload.get("description", ""))}
                        channel = payload.get("channel")
                        if isinstance(channel, dict):
                            item["channel"] = str(channel.get("id", ""))
                            item["placement"] = str(channel.get("placement", ""))
                        if isinstance(payload.get("target_duration_seconds"), int):
                            item["target_duration_seconds"] = payload["target_duration_seconds"]
                        values.append(item)
                    return values
                output = {
                    "compositions": catalog(COMPOSITION_DIR),
                    "formats": catalog(FORMAT_DIR),
                    "quality": catalog(QUALITY_DIR),
                }
            elif args.factory_command == "trace":
                from factory_adapters import chain
                folder = (args.productions_dir or factory_runs_root() / "productions") / args.production_id
                if not (folder / "production.json").is_file():
                    raise AtomClientError(f"There is no production '{args.production_id}'")
                rows = chain.chain(folder)
                if not args.json:
                    print(chain.as_text(rows))
                    return 0
                output = {"production": args.production_id, "attempts": rows}
            elif args.factory_command == "usage":
                from factory_adapters import usage as production_usage
                folder = (args.productions_dir or factory_runs_root() / "productions") / args.production_id
                if not (folder / "production.json").is_file():
                    raise AtomClientError(f"There is no production '{args.production_id}'")
                report_of = production_usage.usage(folder)
                print(json.dumps(report_of, indent=2) if args.json else production_usage.render(report_of))
                return 0
            elif args.factory_command == "board":
                from factory_adapters import board as production_board
                found = production_board.board((args.productions_dir or factory_runs_root() / "productions").expanduser().resolve(), args.all, usual_root=(factory_runs_root() / "productions").resolve())
                print(json.dumps(found, indent=2) if args.json else production_board.as_text(found))
                return 0
            elif args.factory_command == "report":
                from factory_adapters import rating as production_rating
                output = {"productions": production_rating.report(args.productions_dir or factory_runs_root() / "productions", args.production_ids or None)}
            elif args.factory_command == "rate":
                from factory_adapters import rating as production_rating
                try:
                    folder = (args.productions_dir or factory_runs_root() / "productions") / args.production_id
                    if not (folder / "production.json").is_file():
                        raise production_rating.RatingError(f"There is no production '{args.production_id}'")
                    saved = production_rating.rate(folder, {name: getattr(args, name) for name in production_rating.CRITERIA}, args.note, args.role)
                except production_rating.RatingError as error:
                    raise AtomClientError(str(error)) from error
                output = {"rated": args.production_id, "file": str(saved), "ratings": production_rating.ratings(folder)}
            elif args.factory_command == "variants":
                from atom_media import variants as production_variants
                try:
                    output = production_variants.make((args.productions_dir or factory_runs_root() / "productions") / args.production_id, args.variant, args.profile)
                except (production_variants.MediaError, OSError, ValueError) as error:
                    raise AtomClientError(str(error)) from error
            elif args.factory_command in ("produce", "decide", "revise", "correct", "progress", "cost", "evidence"):
                from factory_adapters.produce import ProduceError, Workbench, parse_pairs
                try:
                    bench = Workbench(args.productions_dir or factory_runs_root() / "productions", args.production_id)
                    bench.version = CLIENT_VERSION
                    if args.factory_command in ("decide", "revise"):
                        bench.expect(args.factory, args.line, waiting=args.factory_command == "decide")
                    elif args.factory_command == "correct":
                        bench.expect(args.factory, None)
                    if args.factory_command == "produce":
                        if not bench._setup_path.is_file() and not (args.definitions and args.recipe):
                            raise ProduceError("Starting a production needs --definitions and --recipe")
                        output = bench.produce(args.definitions or "", args.recipe or "", {name: Path(value) for name, value in parse_pairs(args.input, "input").items()}, parse_pairs(args.choose, "choice"), args.agents)
                    elif args.factory_command == "decide":
                        findings = []
                        for text in args.finding:
                            target, _, rest = text.partition(":")
                            defect, _, note = rest.partition(":")
                            if not target.strip() or not defect.strip():
                                raise ProduceError(f"A finding is TARGET:DEFECT[:NOTE]; '{text}' is not")
                            findings.append({"target": target.strip(), "defect": defect.strip(), **({"note": note.strip()} if note.strip() else {})})
                        given = {name: Path(value) for name, value in parse_pairs(args.output, "output").items()}
                        output = bench.decide(not args.reject, args.role, args.reason, args.stage, findings, given)
                    elif args.factory_command == "correct":
                        shows = dict(parse_pairs([text.replace(":", "=", 1) for text in args.show], "show"))
                        fixes = []
                        for text in args.fix:
                            where, _, rest = text.partition(":")
                            kind, _, note = rest.partition(":")
                            if not where.strip() or not kind.strip() or not note.strip():
                                raise ProduceError(f"A correction is WHERE:KIND:NOTE; '{text}' is not")
                            fixes.append({"where": where.strip(), "kind": kind.strip(), "note": note.strip(), **({"show": shows.pop(where.strip())} if where.strip() in shows else {})})
                        if shows:
                            raise ProduceError(f"--show {', '.join(shows)} has no --fix at the same place")
                        output = bench.correct(fixes, args.role, args.line)
                    elif args.factory_command == "revise":
                        output = bench.revise(args.line, args.reason)
                    elif args.factory_command == "evidence":
                        output = bench.evidence_of(args.run, args.artifact)
                    elif args.factory_command == "progress":
                        output = bench.progress()
                    else:
                        output = bench.cost()
                except (ProduceError, ValueError) as error:
                    raise AtomClientError(str(error)) from error
            elif args.factory_command == "approve-brand-profile":
                try:
                    approved_path = approve_brand_candidate(args.candidate, client_home() / "brand-profiles")
                except BrandFactoryError as error:
                    raise AtomClientError(str(error)) from error
                output = {"status": "approved", "brand_profile": str(approved_path)}
            elif args.factory_command == "run" and args.factory == "brand" and args.line == "identity-to-profile":
                if args.brand_source is None:
                    raise AtomClientError("Brand Factory needs --brand-source DIR")
                brief = args.brand_brief or args.brand_source / "brand-brief.json"
                target = args.output_dir or (client_home() / "brand-profiles" / "candidates" / args.brand_source.name)
                try:
                    candidate = create_brand_candidate(args.brand_source, brief, target)
                except BrandFactoryError as error:
                    raise AtomClientError(str(error)) from error
                output = {"status": "candidate", "brand_profile": str(candidate), "next_step": f"Review the candidate, then run: atom factory approve-brand-profile {candidate}"}
            else:
                raise AtomClientError(f"There is no runner for {args.factory}/{args.line}. A video is made with `atom factory produce`; the Brand Factory runs with `atom factory run brand identity-to-profile`")
        elif args.command == "connect":
            name = args.name or default_client_name()
            url = connection_url(args.url, args.host, args.port)
            code = args.code or input("Pairing code: ").strip()
            token = pair_node(url, name, code)
            client = AtomClient(url, token); client.require("GET", "/health")
            keychain_store(name, token); connections = load_connections(); connections["nodes"][name] = {"url": url.rstrip("/")}; connections["default"] = name; save_connections(connections)
            print(f"Connected to Atom server at {url.rstrip('/')}.\nTest Atom Skills: atom test all")
            return 0
        elif args.command == "version":
            print(f"{CLIENT_PACKAGE} {CLIENT_VERSION}"); return 0
        elif args.command == "skill" and args.skill_command in skill_registry.names:
            output = skill_registry.invoke(args.skill_command, SkillRequest(dict(vars(args)))).payload
        elif args.command == "skill" and args.skill_command == "list":
            output = skills_cli.list_skills()
        elif args.command == "skill" and args.skill_command == "run":
            from factory_adapters.produce import parse_pairs
            output = skills_cli.run_skill(args.skill_id, parse_pairs(args.input, "--input"), parse_pairs(args.produced, "--produced"), workspace=args.workspace)
        elif args.command == "skill" and args.skill_command == "new":
            output = skills_cli.new_skill(args.path, args.kind, args.definitions)
        elif args.command == "skill" and args.skill_command == "check":
            output = skills_cli.check_skills()
            if output["result"] != "passed":
                print(json.dumps(output, indent=2)); return 1
        elif args.command == "skill" and args.skill_command in (None, "status"):
            try:
                output = skills_status(client_for(args.name))
            except AtomClientError:
                output = {"server": "not connected", "skills": local_skills_status()}
        elif args.command == "definitions":
            from factory_adapters.produce import DEFINITION_SETS
            if args.name not in DEFINITION_SETS:
                raise AtomClientError(f"'{args.name}' is not a set of definitions of this Atom: {', '.join(sorted(DEFINITION_SETS))}")
            if args.destination.exists():
                raise AtomClientError(f"{args.destination} exists: choose a folder that does not")
            shutil.copytree(DEFINITION_SETS[args.name], args.destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            print(f"Copied {args.name} to {args.destination}. Edit its SKILL.md files and the profiles of its examples, then: atom factory produce ID --definitions {args.destination} ...")
            return 0
        elif args.command == "test" and args.target == "cpu":
            if args.runs != 1:
                raise AtomClientError("The local CPU media check runs once; omit --runs or use --runs 1")
            output = run_cpu_media_test(args.output_dir or Path("atom-cpu-test"), progress=print)
        else:
            client = client_for(args.name)
            if args.command == "node":
                from atom_cli import node_guide
                print(node_guide.render(client.require("GET", "/status")))
                return 0
            if args.command == "status": output = status_details(client) if args.details else client.require("GET", "/status")
            elif args.command == "skill": output = generate_image(client, args.prompt, args.output, args.width, args.height, args.steps)
            elif args.command == "test":
                wait_until_ready(client, on_wait=print)
                if args.target == "prompt-to-motion":
                    if args.runs != 1: raise AtomClientError("prompt-to-motion test uses exactly one run")
                    print("Testing prompt-to-image and image-to-motion.")
                    output = run_prompt_to_motion_test(client, args.output_dir or Path("atom-skills-test"))
                elif args.target == "render-speed":
                    from atom_cli.render_speed import newest_timeline, run_render_speed
                    project = args.project or newest_timeline(args.productions_dir if hasattr(args, "productions_dir") and args.productions_dir else factory_runs_root() / "productions")
                    if project is None or not project.is_dir():
                        raise AtomClientError("There is no project to render: give `--project` (the `project` folder of an approved timeline)")
                    try:
                        counts = [int(part) for part in args.workers.split(",") if part.strip()]
                    except ValueError as error:
                        raise AtomClientError("--workers is a list of numbers, for example 1,2,4") from error
                    print(f"Rendering {project} with workers {counts} and capture {args.capture}: about 2 minutes for each.")
                    output = run_render_speed(project, args.output_dir or Path(f"atom-render-speed-{time.strftime('%Y%m%d-%H%M%S')}"), counts, [part.strip() for part in args.capture.split(",") if part.strip()], args.quality, progress=print)
                elif args.target == "render":
                    from atom_cli.render_test import run_render_test
                    if args.runs != 1: raise AtomClientError("The render test runs once; omit --runs or use --runs 1")
                    print("Rendering a short video on the CPU and the GPU of the node, and checking each one.")
                    output = run_render_test(args.output_dir or Path(f"atom-render-test-{time.strftime('%Y%m%d-%H%M%S')}"), progress=print)
                elif args.target == "gpu":
                    default_output = Path(f"atom-gpu-test-{time.strftime('%Y%m%d-%H%M%S')}")
                    print(f"Measuring text and still-image performance with {args.runs} run(s); no video workload will be sent.")
                    output = run_gpu_test(client, args.output_dir or default_output, args.runs, progress=print)
                else:
                    noun = "run" if args.runs == 1 else "runs"
                    print(f"Testing text, code, decision, extraction, and image inference with {args.runs} {args.profile} {noun}.")
                    output = run_skill_test(client, args.output_dir or Path("atom-skills-test"), args.runs, progress=print, profile_name=args.profile)
            elif args.command == "logs": output = client.require("GET", "/logs")
            elif args.command == "image": output = generate_image(client, args.prompt, args.output, args.width, args.height, args.steps)
            elif args.command == "video": output = generate_video(client, args.prompt, args.output, args.width, args.height, args.frames, args.fps, args.steps, input_image=args.input_image)
            elif args.command == "text": output = generate_text(client, args.prompt, args.model)
            elif args.command == "code": output = generate_code(client, args.prompt, args.model)
            elif args.command == "decide":
                try: questions = json.loads(args.questions)
                except json.JSONDecodeError as error: raise AtomClientError("--questions must be valid JSON") from error
                if not isinstance(questions, dict): raise AtomClientError("--questions must be a JSON object")
                output = decide(client, args.state, questions, args.model)
            elif args.command == "extract":
                try: template = json.loads(args.template)
                except json.JSONDecodeError as error: raise AtomClientError("--template must be valid JSON") from error
                if not isinstance(template, dict): raise AtomClientError("--template must be a JSON object")
                output = extract(client, args.document, template)
            else: parser.error(f"unknown command: {args.command}")
        if args.command == "test":
            if args.target == "prompt-to-motion":
                print(json.dumps(output, indent=2))
            elif args.target == "render-speed":
                from atom_cli.render_speed import summary as speed_summary
                print(speed_summary(output))
            elif args.target == "render":
                from atom_cli.render_test import summary as render_summary
                print(render_summary(output))
                if output.get("result") != "passed":
                    return 2
            elif args.target == "gpu":
                print(gpu_test_summary(output))
                if output.get("result") != "passed":
                    return 2
            elif args.target == "cpu":
                print("CPU media skills passed.")
                print("Components: " + ", ".join(output["components"]))
                print(f"MP4: {output['render']['path']} · {output['render']['width']} × {output['render']['height']} · {format_elapsed_ms(round(output['render']['duration_seconds'] * 1000))}")
                print(f"CPU render: {format_elapsed_ms(output['render']['render_elapsed_ms'])}")
                print(f"Report: {output['report_file']}")
            else:
                print(skill_test_summary(output))
        elif args.command == "skill" and args.skill_command == "scene-compose":
            print("Newsletter scene project created.")
            print(f"Style: {output['style']} · {output['scenes']} scenes · {output['duration_seconds']} s")
            for attempt in output.get("validation_attempts", []):
                state = "passed" if attempt.get("status") == "passed" else "rejected"
                detail = f": {attempt['validation_error']}" if attempt.get("validation_error") else ""
                print(f"Storyboard model attempt {attempt['attempt']}: {state}{detail}")
                for normalization in attempt.get("normalizations", []):
                    print(f"Storyboard evidence normalization: {json.dumps(normalization, ensure_ascii=False, sort_keys=True)}")
            print(f"Review: {output['storyboard']}")
            print(f"Project: {output['project_dir']}")
            print(f"Apply storyboard edits: atom skill scene-compose --storyboard {output['storyboard']} --output-dir {output['project_dir']}")
            print(f"Render: atom skill scene-render --input-dir {output['project_dir']} --output linkedin-video.mp4")
        elif args.command == "skill" and args.skill_command == "style-preview":
            print("Style previews rendered locally on CPU.")
            for style in output["styles"]:
                print(f"{style['style_id']}: {style['path']}/contact-sheet.png")
                print(f"  Mobile scenes: {style['path']}/scene-1.png through scene-5.png")
                print(f"  Contrast: {style['contrast_ratio']}:1 · Profile SHA-256: {style['sha256']}")
        elif args.command == "skill" and args.skill_command == "scene-assets":
            if output.get("review_status") == "approved_by_operator":
                print("Scene images approved for recomposition.")
                print(f"Asset trace: {output['plan']}")
                print(f"Rebuild: atom skill scene-compose --storyboard {args.input_dir / 'storyboard.json'} --output-dir {args.input_dir}")
            else:
                print(f"Scene images generated: {output['generated']}")
                print(f"Review: {output['review']}")
                print(f"Asset trace: {output['plan']}")
                print(f"After review, approve and rebuild: atom skill scene-assets --input-dir {args.input_dir} --mark-reviewed")
        elif args.command == "skill" and args.skill_command == "scene-render":
            print("LinkedIn video rendered.")
            print(f"File: {output['path']} · {output['width']} × {output['height']} · {format_elapsed_ms(output['render_elapsed_ms'])}")
            print(f"Provider: {output.get('provider', 'local.cpu')}")
            print(f"Manifest: {output['manifest']}")
        elif args.command == "skill" and args.skill_command == "scene-review":
            print(f"Deterministic review: {output['result']} · {output['scenes']} scenes · style {output['style'].get('id', 'unverified')}")
            for check in output["checks"]:
                print(f"  {'passed' if check['passed'] else 'review'}  {check['id']}")
            print(f"Contact sheet: {output['contact_sheet']}")
            print(f"Report: {output['review_dir']}/report.md")
            print("Source matching does not prove semantic support; review the images, narrative, and audio manually.")
        elif args.command == "skill" and args.skill_command == "video-package":
            print(f"Video package created: {output['output_dir']}")
            for item in output["files"]:
                details = f"{item['width']} × {item['height']}" if "width" in item and "height" in item else f"{item.get('bytes', 0)} bytes"
                print(f"  {item['role']}: {item['path']} · {details}")
            print(f"Manifest: {output['manifest']}")
        elif args.command == "voice":
            if args.voice_command == "install":
                print("Local voice models installed.")
                print("Narration: Kokoro-82M · English and Spanish · CPU")
                print("Transcription: faster-whisper-small · English and Spanish · CPU")
                print(f"Install report: {output['install_report']}")
            else:
                for name, model in output["models"].items():
                    print(f"{name}: {'ready' if model['ready'] else 'missing'} · {model['id']} · {model['license']}")
                if output["ready"]:
                    print("Execution: local CPU")
                else:
                    print("Install local speech models with: atom voice install")
        else:
            print(json.dumps(output, indent=2))
        return 0
    except (AtomClientError, AtomSkillRegistryError, MotionDesignError) as error:
        print(f"atom: {error}", file=sys.stderr); return 2
    except (StoryboardError, SceneError, RenderError, MediaEffectsError, LocalSkillError, SceneAssetError, MediaAudioError, MediaTtsError, MediaReviewError, MediaPackageError, VoiceRuntimeError, OSError) as error:
        print(f"atom: {error}", file=sys.stderr); return 2
    except StyleError as error:
        print(f"atom: {error}", file=sys.stderr); return 2
