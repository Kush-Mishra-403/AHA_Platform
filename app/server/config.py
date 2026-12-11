"""Where things are, and how the pipeline is set up for the live version.

Environment
  ANTHROPIC_API_KEY   the model key. Never stored by this program.
  CT_DATA             folder for the database, uploaded files, page pictures and saved answers (default real/data)
  CT_PORT             port to listen on (default 8790)
  CT_SECRET           signs the sign-in cookie. If unset, one is made and kept in the data folder.
  CT_HTTPS            set to 1 when served over https, so the sign-in cookie is https-only
  CT_SMTP_PASSWORD    password for the mail account that sends alerts (the other mail settings are in the app)
  CT_PROVIDER         "mock" runs the pipeline with the offline stand-in in place of the model: the mock version, and the tests.
  CT_STANDALONE       set to 1 when the mock runs inside a web page (no threads, no PDF reader, no network)
  CT_STANDIN_DELAY    seconds the stand-in waits per call, so a person can watch a mock run progress
  CT_STANDIN_READINGS a file listing what the sample scans say, for the stand-in, which cannot see
"""
from __future__ import annotations

import copy
import os
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent

# Settings may be kept in real/.env (KEY=value lines). The real environment wins over the file, except for the model
# key: a key written in real/.env is this project's own key, and is used in place of any key set for the whole computer.
# It changes nothing outside this program.
_env = REPO / "real" / ".env"
KEY_SOURCE = "the computer's environment" if os.environ.get("ANTHROPIC_API_KEY") else ""
if _env.exists():
    for _line in _env.read_text(encoding="utf-8").splitlines():
        _key, _sep, _value = _line.partition("=")
        _key, _value = _key.strip(), _value.strip().strip('"')
        if not _sep or not _key or _key.startswith("#") or not _value:
            continue
        if _key == "ANTHROPIC_API_KEY":
            os.environ[_key] = _value
            KEY_SOURCE = "real/.env (this project's own key)"
        else:
            os.environ.setdefault(_key, _value)
sys.path.insert(0, str(REPO / "pipeline"))

from commonthread.config import load_all  # noqa: E402
from commonthread.live import LIVE_ROUTING  # noqa: E402

DATA = Path(os.environ.get("CT_DATA") or REPO / "real" / "data")
FILES, PAGES, TEXT, STATE = DATA / "files", DATA / "pages", DATA / "text", DATA / "state"
WEB = HERE.parent / "web" / "dist"
PORT = int(os.environ.get("CT_PORT", "8790"))
MOCK = os.environ.get("CT_PROVIDER") == "mock"
STANDALONE = os.environ.get("CT_STANDALONE") == "1"
HTTPS = os.environ.get("CT_HTTPS") == "1"

MODELS = {       # models a person may choose for a comparison run
    "claude-haiku-5-5": "Claude Haiku 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
    "claude-opus-5-5": "Claude Opus 5.5",
} if not MOCK else {"mock-second": "Second stand-in (misses about one finding in four)"}
# The model that classifies pages. A person may change it in Settings. The strongest one is also the one that
# reads unsure passages before a person does, so that setting is only offered when another model classifies.
CODING_MODELS = {"claude-haiku-5-5": "Claude Haiku 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5", "claude-opus-5-5": "Claude Opus 5.5"}
DEFAULT_CODING, STRONGEST = "claude-sonnet-5-5", "claude-opus-5-5"
# What a person can switch on and off, in Settings. The first six change how a hospital is run (the pipeline reads
# them); the rest change what the server does with the results.
FEATURES = {
    "page_gate": False, "argue_against": False, "neighbour_pages": True, "stronger_pass": False, "verify_gaps": True,
    "community_needs": "leave_out",
    "batch": False,                # send the classifying calls of a run as one batch, at half price, answered within a day
    "repeat_decisions": True,      # a decision is applied to identical passages in the same hospital and its sister hospitals
    "blind_check": True,           # a random share of AI-accepted and AI-rejected passages is reviewed without the AI's label
    "feedback_check": True,        # new review feedback is tested on held-out passages before the AI is given it
    "adaptive_audit": True,        # the audit share of a domain follows what its audits have found
}
RUN_FEATURES = ("page_gate", "argue_against", "neighbour_pages", "stronger_pass", "verify_gaps", "community_needs")
# In the mock, each stand-in call is priced as this model would be. Nothing is spent.
PRICE_AS = {**{task: route["model"] for task, route in LIVE_ROUTING.items() if route["provider"] == "anthropic"},
            "wording": "claude-sonnet-5-5", "ask": "claude-sonnet-5-5", "report": "claude-sonnet-5-5"}


def ensure_dirs() -> None:
    for d in (DATA, FILES, PAGES, TEXT, STATE):
        d.mkdir(parents=True, exist_ok=True)


def secret() -> str:
    if os.environ.get("CT_SECRET"):
        return os.environ["CT_SECRET"]
    path = DATA / "secret.key"
    if not path.exists():
        ensure_dirs()
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def has_key() -> bool:
    return MOCK or bool(os.environ.get("ANTHROPIC_API_KEY"))


def features(db) -> dict:
    """The switches as they stand: the defaults, with what a person has changed."""
    saved = db.setting("features", {}) or {}
    out = {**FEATURES, **{k: v for k, v in saved.items() if k in FEATURES}}
    if "blind_check" not in saved and "hidden_answer" in saved:     # the switch this one replaced
        out["blind_check"] = bool(saved["hidden_answer"])
    if coding_model(db) == STRONGEST:                 # the strongest model already classifies: there is no stronger one to ask
        out["stronger_pass"] = False
    return out


def coding_model(db) -> str:
    chosen = db.setting("coding_model", DEFAULT_CODING)
    return chosen if chosen in CODING_MODELS else DEFAULT_CODING


def pipeline_config(db, coding_model_for_run: str | None = None, batch: bool = False) -> tuple[dict, dict]:
    """(settings, cost_model) for a run. The codebook comes from the database, not from the file.
    coding_model_for_run: another model for this run only (a comparison). batch: hold the classifying calls for a batch."""
    settings, _, cost_model = load_all()
    settings = copy.deepcopy(settings)
    main = coding_model(db)
    if not MOCK:
        settings["routing"] = copy.deepcopy(LIVE_ROUTING)
        settings["routing"]["wording"] = {"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium", "batch": False, "max_tokens": 3000}
        settings["routing"]["ask"] = {"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium", "batch": False, "max_tokens": 5000}
        settings["routing"]["report"] = {"provider": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium", "batch": False, "max_tokens": 8000}
        for task in ("coding", "reconsider"):         # the first model, and the same model when it answers an argument
            settings["routing"][task]["model"] = coding_model_for_run or main
        analysis = db.setting("analysis_model")      # optional: every other task the default model does moves to this one
        if analysis in CODING_MODELS:
            for task, route in settings["routing"].items():
                if task not in ("coding", "reconsider") and route.get("provider") == "anthropic" and route.get("model") == DEFAULT_CODING:
                    route["model"] = analysis
    else:
        for task in ("wording",):
            settings["routing"][task] = {"provider": "mock", "model": "mock-coder", "effort": "low", "batch": False}
        if coding_model_for_run:
            settings["routing"]["coding"] = {**settings["routing"]["coding"], "model": coding_model_for_run}
    settings["routing"]["coding"]["batch"] = bool(batch)
    cap = db.setting("cap_usd")
    settings["budget"] = {"allow_paid_calls": True, "hard_stop": False, "monthly_usd": 0,
                          "cap_usd": cap, "state_dir": str(STATE)}
    if MOCK:
        settings["budget"]["price_as"] = {**PRICE_AS, "coding": "claude-haiku-5-5" if coding_model_for_run else main, "reconsider": main}
    settings["vision"]["mode"] = db.setting("vision_mode", settings["vision"]["mode"])
    on = features(db)
    settings["features"] = {k: on[k] for k in RUN_FEATURES}
    return settings, cost_model


def starting_codebook() -> dict:
    return load_all()[1]


def billed_as(settings: dict, task: str) -> str:
    """The model a call is priced as: the model itself, or in the mock the live model it stands in for."""
    return (settings["budget"].get("price_as") or {}).get(task) or settings["routing"].get(task, {}).get("model", "")
