"""Machine settings: where the data lives, which LLM, devices, hosts and ports to use.

Read from config/default.yaml, then from the file ZC_CONFIG names (a path, or a profile in config/, e.g.
'vps' for config/vps.yaml), or else from config/local.yaml if it exists (gitignored; e.g. one line
`extends: workstation`). A later file overrides an earlier one key by key, so a profile only lists what
differs on its machine. Settings that define the results (prompts,
clustering parameters, summary lengths) stay at the top of each step: they must be the same on every machine.
Secrets never go into these files: a setting ending in `_env` names the environment variable that holds one. Those
variables can be in .env at the repository's root (gitignored, `NAME=value` lines), which is read here into the
environment of everything that imports this module; variables that are already set win.

The repository (the directory with config/) is found above this file, or else above the working directory;
LIBWALK_ROOT names it explicitly (e.g. in a container).

  uv run python -m libwalk_core.config                  # the merged settings and the files they came from
  uv run python -m libwalk_core.config get vllm.port    # one value, e.g. for shell scripts
  eval "$(uv run python -m libwalk_core.config shell vllm)"   # a section as VLLM_PORT=... shell variables
"""

import os
from pathlib import Path
import re
import shlex
import sys
from types import SimpleNamespace

import yaml

def _root() -> Path:
    if env := os.environ.get("LIBWALK_ROOT"):
        return Path(env).expanduser().resolve()
    for start in (Path(__file__).resolve(), Path.cwd().resolve()):
        for d in (start, *start.parents):
            if (d / "config" / "default.yaml").exists():
                return d
    raise SystemExit("No config/default.yaml above this package or the working directory; set LIBWALK_ROOT.")


ROOT = _root()
CONFIG_DIR = ROOT / "config"
ENV_PATH = ROOT / ".env"


def read_env(path: Path) -> dict[str, str]:
    """The variables of a .env file: `NAME=value` lines (also `export NAME=value`), values bare or in quotes, comments
    after a '#' at the start of a line or after a space. No interpolation."""
    out = {}
    for line in path.read_text().splitlines() if path.is_file() else []:
        if m := re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.*)", line):
            name, value = m.groups()
            quoted = re.match(r"(['\"])(.*?)\1\s*(?:#.*)?$", value)
            out[name] = quoted[2] if quoted else re.sub(r"(^|\s+)#.*", "", value).strip()
    return out


# Before the settings are read, so that ZC_CONFIG can be in .env too
for _name, _value in read_env(ENV_PATH).items():
    os.environ.setdefault(_name, _value)


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def config_files() -> list[Path]:
    """The files read, in order: the defaults, then ZC_CONFIG's file or config/local.yaml."""
    if (CONFIG_DIR / "local.toml").exists() and not (CONFIG_DIR / "local.yaml").exists():
        raise SystemExit("config/local.toml is no longer read: write its settings as YAML to config/local.yaml "
                         "(e.g. `extends: workstation`) and delete it")
    files = [CONFIG_DIR / "default.yaml"]
    if chosen := os.environ.get("ZC_CONFIG"):
        path = Path(chosen) if chosen.endswith((".yaml", ".yml")) else CONFIG_DIR / f"{chosen}.yaml"
        if not path.is_absolute() and not path.exists():
            path = ROOT / path
        if not path.exists():
            raise SystemExit(f"ZC_CONFIG={chosen}: no such config file ({path})")
        files.append(path)
    elif (CONFIG_DIR / "local.yaml").exists():
        files.append(CONFIG_DIR / "local.yaml")
    return files


def _namespace(d: dict) -> SimpleNamespace:
    return SimpleNamespace(**{k: _namespace(v) if isinstance(v, dict) else v for k, v in d.items()})


def _read(path: Path, seen: tuple[Path, ...] = ()) -> dict:
    """A file's settings over those of the profile it names in `extends` (e.g. local.yaml: `extends: workstation`)."""
    if path in seen:
        raise SystemExit(f"{path.name} extends itself")
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as e:
        raise SystemExit(f"{path}: {e}") from None
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: expected settings (key: value), got {type(data).__name__}")
    base = data.pop("extends", None)
    return _merge(_read(CONFIG_DIR / f"{base}.yaml", (*seen, path)), data) if base else data


def load_settings() -> dict:
    settings: dict = {}
    for path in config_files():
        settings = _merge(settings, _read(path))
    return settings


SETTINGS = load_settings()
cfg = _namespace(SETTINGS)


def secret(env_name: str) -> str:
    """The value of the environment variable a `*_env` setting names ('' if it is unset or not named)."""
    return os.environ.get(env_name, "") if env_name else ""


def _path(p: str) -> Path:
    """Paths in the config are relative to the repository unless absolute."""
    path = Path(p).expanduser()
    return path if path.is_absolute() else ROOT / path


# GPUs for torch in this process (steps 2-4 and the servers). An explicit CUDA_VISIBLE_DEVICES still wins,
# e.g. CUDA_VISIBLE_DEVICES="" for a CPU-only run. Must happen before torch is imported, so every script
# imports this module first.
_gpus = getattr(cfg.devices, "cuda_visible_devices", None)  # not set: leave it to the environment
if _gpus is not None and "CUDA_VISIBLE_DEVICES" not in os.environ:
    os.environ["CUDA_VISIBLE_DEVICES"] = str(_gpus)

# bge-m3's repository has only pytorch_model.bin, which transformers loads; it then also downloads the Hub's
# safetensors conversion (refs/pr/130, another 2.27 GB) "for next time", but goes on loading the .bin. Not that.
os.environ.setdefault("DISABLE_SAFETENSORS_CONVERSION", "1")

# ---------- where everything is ----------
# data/ holds everything that is not code:
#   curated/  the hand-kept lists, in git (always in the checkout, whatever paths.data_dir says)
#   local/    what stays on this machine: the WebDAV copy, a zotero.sqlite copy, step 1's DoclingDocuments
#   work/     the pipeline's state, folders numbered by the step that writes them; `lw pull`/`lw push` sync it
#   bundles/  the bundles the app can read (bundle.py), by build time; bundle is a link to the one in use
#   app/      what the app writes: saved clusters, cached group names
DATA_DIR = _path(cfg.paths.data_dir)

# Kept by hand: the topic tree (step 3c), the model components (step 3d), the methods (step 3e), subtopic renames since
# step 3c ran, groups the status page marked as not duplicates, and the PDFs every step leaves out.
CURATED_DIR = ROOT / "data" / "curated"
TOPIC_TREE_PATH = CURATED_DIR / "topic_tree.yaml"
COMPONENTS_PATH = CURATED_DIR / "components.yaml"
METHODS_PATH = CURATED_DIR / "methods.yaml"
RENAMES_PATH = CURATED_DIR / "renames.json"
NOT_DUPLICATES_PATH = CURATED_DIR / "not_duplicates.yaml"
IGNORE_PATH = CURATED_DIR / "ignore.txt"

LOCAL_DIR = DATA_DIR / "local"
ZOTERO_DB = _path(cfg.paths.zotero_db)
DOCLING_DIR = LOCAL_DIR / "1_docling"           # step 1: DoclingDocuments, <key>.json.zst (stay on the converting machine)

WORK_DIR = DATA_DIR / "work"
ZOTERO_CACHE_PATH = WORK_DIR / "0_zotero.json"  # step 0: the library's items from the Zotero web API
TEXT_DIR = WORK_DIR / "1_text"                  # step 1: each paper's markdown and title guess, what later steps read
VOCAB_DIR = WORK_DIR / "2_vocab"                # step 2
TERMS_PATH = VOCAB_DIR / "raw_terms_cache.json"
CANON_CACHE_PATH = VOCAB_DIR / "canonical_cache.json"
VOCAB_PATH = VOCAB_DIR / "vocabulary.json"
SUMMARY_DIR = WORK_DIR / "3_summaries"          # step 3
CONTRIBUTION_DIR = WORK_DIR / "3b_contributions"  # step 3b
TOPIC_DIR = WORK_DIR / "3c_topics"              # step 3c
COMPONENT_DIR = WORK_DIR / "3d_components"      # step 3d
METHOD_DIR = WORK_DIR / "3e_methods"            # step 3e: methods split from step 3b's names, and found in the text
EMBED_DIR = WORK_DIR / "4_embeddings"           # step 4
PAPERS_PATH = EMBED_DIR / "papers.json"
EMBED_CACHE_PATH = EMBED_DIR / "embedding_cache.npz"
CONTRIBUTION_EMBED_PATH = EMBED_DIR / "contribution.npz"  # step 4: what papers contribute, for search only

BUNDLES_DIR = DATA_DIR / "bundles"
BUNDLE_DIR = DATA_DIR / "bundle"                # a link to bundles/<UTC time>
STATE_DIR = DATA_DIR / "app"


def pdf_files() -> list[Path]:
    """The PDFs paths.pdfs matches (a pathlib glob; '~', absolute or relative to the repository; '**' for nesting)."""
    pattern = Path(cfg.paths.pdfs).expanduser()
    if not pattern.is_absolute():
        pattern = ROOT / pattern
    return sorted(Path(pattern.anchor).glob(str(pattern.relative_to(pattern.anchor))))


def paper_key(path: Path) -> str:
    """The paper id of a file paths.pdfs matches: the zip's name (WebDAV storage), else the PDF's folder (a local
    Zotero's storage/<key>/)."""
    return path.stem if path.suffix.lower() == ".zip" else path.parent.name


def _flat(d: dict, prefix: str = "") -> dict[str, object]:
    out = {}
    for k, v in d.items():
        out.update(_flat(v, f"{prefix}{k}.") if isinstance(v, dict) else {f"{prefix}{k}": v})
    return out


def main(args: list[str]) -> None:
    flat = _flat(SETTINGS)
    if not args:
        print("# from " + ", ".join(str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p) for p in config_files()))
        for k, v in flat.items():
            print(f"{k} = {v!r}")
    elif args[0] == "get" and len(args) == 2:
        if args[1] not in flat:
            raise SystemExit(f"No setting {args[1]}")
        v = flat[args[1]]
        print("" if v is None else str(v).lower() if isinstance(v, bool) else v)
    elif args[0] == "shell" and len(args) == 2:
        for k, v in flat.items():
            if k.startswith(args[1] + "."):
                name = k.upper().replace(".", "_")
                print(f"{name}={shlex.quote('' if v is None else str(v).lower() if isinstance(v, bool) else str(v))}")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
