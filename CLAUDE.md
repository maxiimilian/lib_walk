# LibWalk

Clusters a Zotero library of ~1150 items (atmospheric turbulence, boundary-layer meteorology,
optical propagation, weather/climate ML; ~200 are books) by research facet:
- `goal`: what a paper studies
- `method`: how
- `datasets`: named datasets, campaigns and benchmarks, a few words each
- `data_and_regime`: the kind of data, setup, scales and physical regime, described conceptually
- `findings`: what it found

Each paper gets an LLM-written summary per facet. Clustering runs on embeddings of those summaries
only, one facet at a time, tuned by hand in an interactive UI.

## Goals and decisions

- Purpose: interactively browse the library one facet at a time and find synergies between papers
  that are not directly linked (e.g. the same method used in unrelated fields).
- Separate clusterings per facet; no combined clustering for now.
- `findings` is mostly metadata, but clustering it can still surface papers with similar
  conclusions. Books, manuals and software (`NO_FINDINGS_TYPES` in step 4) are left out of
  `findings` but kept in every other facet.
- The library will grow. Once the pipeline is stable it should rerun incrementally on new papers.
- Vocabulary purpose: bge-m3 sees bare acronyms as unrelated to their expansions (cosine ~0.3),
  so summaries name each concept the same way. The vocabulary must only unify names of the same
  concept, never generalize: bge already scores distinct concepts such as stable vs. unstable
  stratification above 0.8.
- Vocabulary ablation (100 papers): without it, 10-23 percentage points more of each paper's
  nearest neighbours change than with a plain rerun, and canonical names appear half as often (27%
  vs. 59%). Neighbours do not agree better with the papers' own text either way, and acronyms are
  written out equally well without it (step 3's prompt rule). So it keeps wording consistent across
  the library; it is kept, but frozen, so new papers need no rebuild.
- Contribution: whether a paper proposes a new method (parameterization, scheme, formula, code,
  instrument, ...) or only uses one is labelled separately (step 3b), not via the summaries.
  Summaries describe a method the same way either way, and bge-m3 scores "we propose a
  parameterization of X" and "we use a parameterization of X" (0.69-0.82) closer than two proposals
  on different topics (0.59). In hand checks of 50 papers, labels from the summaries were clearly
  worse than from the paper text, and the start and end of the paper (~6k tokens) did as well as the
  full text. The prompt judges by what a paper delivers, not by its verbs: classic papers present
  new schemes as "testing" or "a simulation of" a data set. Asking for contributed datasets in the
  same prompt made the method answers worse, so datasets are left out for now.
- Method names (step 3e, December 2026): step 3b names a paper's methods as the paper words them, so one method had
  many names ('MYNN PBL scheme', 'MYNN turbulence closure', 'Mellor-Yamada-Nakanishi-Niino'). The names should stay as
  specific as the papers' (Businger-Dyer stability functions, GraphCast; never 'similarity relationships' or 'ML global
  weather model'), only aligned: a hand-kept list (`data/curated/methods.yaml`) gives each method one name and lists
  its other names; kind (closure, instrument, ...) and variant (level 2.5) are kept apart from the name. Sonic
  anemometry and eddy covariance stay two entries: 14 of 17 papers labelled only with sonic anemometers never mention
  eddy covariance. Prototype on the library (`data/drafts/methods/`): mentions of a method shared with another paper
  rose from 19% to 39%, papers sharing a method from 43% to 73%; of 100 random merges ~93 right. Step 3b's five labels
  miss methods a paper also uses (MYNN in 14 more papers, ERA5 in 69), so the text is searched for the list's names
  and the LLM tells the role from up to three passages: of 22 new 'used'/'evaluated' labels 19 right; 'explained'
  (textbooks and reviews) was added after they came out as 'used'. Acronyms clash (EFB: Exclusive Feature Bundling,
  or energy and flux budget): a match that is only an acronym the paper spells out as something else is dropped in
  code, as showing the LLM the full name did not stop it. The aligned labels are the default everywhere (pop-up,
  search, Topics filter and grouping, contribution search, step 3d, MCP); step 3b's wordings stay, behind "As written"
  in the pop-up and as `methods_as_written` in `get_paper`. Citations by author and year ('Businger et al. 1971') are
  not searched.
- Topic tree: three levels of research subjects (`data/curated/topic_tree.yaml`, kept by hand): domains (Atmosphere,
  Optics, Space, Methods, Other; Ocean maybe later), their topics, and the topics' subtopics. It gives the drill-down
  named top levels that do not move when papers are added. Subjects only: how a paper works (measurement, modelling,
  ML) and what it contributes are separate axes, so 'boundary layer > modelling' is topic > subtopic plus a
  contribution level, in any order. Like Zotero collections, a paper can be in several places: one primary subtopic
  and up to three tags (more got messy), each a domain, topic, or subtopic. The primary is what the paper advances,
  not where it applies: a new Cn2 parameterization for the atmosphere advances knowledge of atmospheric turbulence
  (primary under Atmosphere, Optics a tag); optical propagation theory that names the atmosphere only as an
  application goes under Optics. Methods holds work whose subject is a method itself (Attention Is All You Need,
  PINNs, circular statistics); ML applied to weather goes under Atmosphere. Forecasting means a model that itself
  advances time; mapping inputs to a quantity at the same time is estimation (regression), whatever the paper calls it,
  and Cn2 computed from a weather model's run is estimation, even for an operational forecast (MOSE, Meso-NH and WRF
  forecasts at observatories), so the optical turbulence topic splits Cn2 profile estimation, near-surface Cn2
  estimation, and Cn2 forecasting. Two levels until December 2026: 220 papers sat in 'Other', 198 with a poor fit,
  two thirds of them general methods.
- Rework of the tree (December 2026), tried on every paper before building it (`data/drafts/`, scratch prompts and
  results): run 1 979 good, 152 partial, 17 poor fits, and its `missing` answers named the gaps (non-ML S2S, forecast
  post-processing and verification, climate change and extremes, dynamics and predictability, remote sensing, optical
  turbulence physics, atmospheric transmission and refraction); run 2 with those 1077 good, 67 partial, 4 poor, 'Other'
  43. Qwen followed titles ('forecast') until a `time` field (forecast, estimation, neither) was asked before the
  primary.
- Model components: a second hand-kept axis (`data/curated/components.yaml`, step 3d): which part of a model a paper develops,
  modifies, evaluates or compares (turbulence scheme, microphysics, radiation, land surface, dynamical core, ..., and
  optical turbulence parameterizations), a main one or none plus up to two more. Grouped by the tree's domains;
  for now only Atmosphere has any. 'Optical propagation models' was dropped in December 2026: it repeated the Optics ›
  Optical Propagation topic (all ten papers with Propagation Simulation as primary had it), and the parameterization's
  definition now rules out propagation, scintillation, and channel models (otherwise half of those papers moved there). Not a third
  tree level: in 'NWP Model Development' 42 of 92 papers name two or more components, and the same component (e.g.
  turbulence schemes) sits under several topics. Not from what exists already: vocabulary terms name single schemes
  (MYNN, YSU, WSM6) without their family, and method-facet clusters of the subtopic mix components and are unnamed.
  Papers that study a process without a model's representation of it, measure it, or analyse engineering systems with
  standard formulas get none (about 57% of the library). Combined with intent this answers e.g. "NWP papers that
  propose a cloud scheme".
- The hand-kept lists live in `data/curated/`, in git (only they of `data/`), so edits show as diffs: `topic_tree.yaml`,
  `components.yaml`, `methods.yaml`, `renames.json`, `not_duplicates.yaml`, and `ignore.txt`. They are edited where the app runs and committed there;
  `lw pull`/`lw push` carry them between machines, the newer file winning. (Before December 2026 they sat first in
  `data/` with the pipeline's outputs, then in `curated/` at the top of the repository.)
  YAML (`yaml_io.py`): lists of entries with `name` and `definition` (domains with `topics`, topics with `subtopics`;
  components grouped under domains), definitions written as folded blocks (`>-`), where colons, quotes, and '#' need no
  escaping. They were Markdown outlines (`## Topic`, `- Name: definition`) until December 2026.
- `data/curated/ignore.txt` (`pipeline/.../ignored.py`): attachment keys every step leaves out, one per line, comments
  after `#`. Steps list their papers with `papers_in()`; step 1, step 6, and the status check `ignored()`. A line that is
  not one key stops the step. Existing outputs stay in `data/work/`, so removing a line brings the paper back; the app
  follows after step 4 and a bundle. Plain text rather than YAML, where a key like `2345E678` would read as a number.
- Zotero metadata comes from the live library through the web API: step 0 keeps a copy (`data/work/0_zotero.json`)
  that `zotero_db.load_metadata()` reads (`zotero.metadata = "api"`). A copied zotero.sqlite fell behind within days
  (one paper and its PDF missing after five days); `"sqlite"` (`paths.zotero_db`) remains for a machine with Zotero
  desktop, and is the fallback while there is no copy. The PDFs do not come through the API (WebDAV files cannot be
  downloaded through it): `paths.pdfs` is a pathlib glob for them, `data/local/webdav/*.zip` for a copy of the WebDAV
  storage or `~/Zotero/storage/*/*.pdf` for a local Zotero's live files (uncompressed, one folder per attachment).
- Layout (December 2026): three uv projects. `app/` (the UI server with the MCP server, the web UI) runs on the user's laptop
  (a Mac) for now; later again on the user's VPS, in Docker behind the user's own reverse proxy, with the MCP server on
  the Tailscale address only (the VPS was too full in December 2026). `pipeline/` (steps 0-6, the `lw` command) runs on
  demand on the laptop (a few new papers: docling in-process, Qwen through OpenRouter) or the GPU workstation. `core/` holds what both import
  (config, facets and labels, the hand-kept lists, the bundle's format, the LLM client). Separate projects rather than a
  uv workspace, so the app's environment has no docling, UMAP or CUDA: torch comes from the CPU index there (image
  1.3 GB) and from the cu126 one for the pipeline.
- The bundle (`core/src/libwalk_core/bundle.py`) is the only thing the app reads of the pipeline: papers.json, step 3c,
  3d, and 3e labels as stored (topics.json, components.json, methods.json), the vocabulary, the facet and contribution embeddings, the
  pipeline's status for the status page, and a manifest (~30 MB). Labels are named at load time with the current
  curated lists, so an edit there shows without a pipeline run.
- Bundles (`pipeline/.../bundles.py`): every machine keeps them alike, `data/bundles/<UTC time>/` behind the link
  `data/bundle`. A new one (`lw bundle`, or one pulled or pushed) is written in full first, then the link moves (a
  rename: atomic; `ln -sfn` and perl's `rename` on a remote, as BSD mv has no `-T`), and the newest `bundles.keep`
  stay; unchanged files are hard links to the previous bundle (three bundles take ~29 MB). A plain `data/bundle`
  directory from before is adopted under its manifest's time. The app watches the manifest and the curated files every
  5 s and reloads (`mcp_server.watch`, `server.sync`), no restart.
- New papers (December 2026): the app marks the papers in a Zotero collection (`zotero.inbox_collection`, here `_INBOX`)
  as new; taking a paper out there ends its mark. Read live (`app/.../inbox.py`, `/api/inbox`): the browser asks every
  15 s while on screen and at once when it gets the focus; the server sends one request for the collection's item keys
  (0.4 s) with the version it has, at most every 10 s. It does not use pyzotero's shared client, which keeps state
  between calls. When Zotero does not answer, the marks stay as they were; without a key or the collection there are
  none, and the status page says why. Subcollections do not count. Before, for a day, a bundle listed the papers the one
  before it lacked (`new.json`), which no one could check off. Marks: a blue star at the paper's upper right on the map
  ("New · N" next to the zoom buttons switches them; rings already mean search hits, the project, and the selection, and
  a dot looked like one more paper; in the top bar the button squeezed the search), a "New" tag in the Topics list and
  the paper pop-up, "Only new" in the Topics page's first menu (all papers, only new, only the project's, or only the
  bookmarks'; the tree's counts follow it), and a "New papers" section on the
  status page, which also counts the collection's items without a paper on the map.
- Sync (`pipeline/.../sync.py`, December 2026; it replaced a hub on the VPS with a lock for whole runs): `remotes.<name>`
  in the config (an ssh host and the checkout's directory there); `lw pull <remote>` and `lw push <remote>` move any of
  `curated` (`data/curated/`), `work` (`data/work/`: Zotero metadata, the papers' text, vocabulary, summaries, labels,
  embeddings with their cache; ~260 MB) and `bundle`, all three by default, only in the direction asked for. curated
  and work go with rsync `--update` (per file the newer copy wins, nothing is deleted), the bundle only if newer than the
  receiver's. No lock: two machines must not run the same papers at once. `lw run --pull X --push Y` wraps a run; if a
  step fails it still pushes curated and work, but not the bundle. In a terminal rsync draws its
  progress (`--info=progress2`). Needs rsync >= 3.1 on both ends (on a Mac Homebrew's, not the system's openrsync).
  Tested through a stand-in ssh against a scratch remote: push, pull, newest-wins both ways, pruning, hard links,
  adoption.
  PDFs never travel (each machine has its own copy of the Zotero storage; on the laptop Zotero syncs them from the
  WebDAV storage on the VPS), nor do converted documents: step 1 also saves each paper's text (markdown and a title
  guess, `data/work/1_text`, 183 MB for the library against 2.7 GB of DoclingDocument JSON, 1.1 GB compressed), and every later step reads only
  that. Checked when it was introduced: steps 3-4 and the status page gave identical results from it.

## Conventions

- Write 'and', never '&': in names (topics, subtopics, short names, components, facets, group names) and in text (docs,
  UI, prompts, commits). Group names from the LLM are rewritten (`cluster_labels.no_ampersand`), cached ones included.
- Use the Oxford comma in lists of three or more ('a, b, and c'), in the same places.
- Both rules go to the LLM as `llm.STYLE`, appended to the system prompts of steps 3, 3b, 3c (assignment and draft), 3d,
  and the assistant. Not to step 2's prompts, which key its caches, nor the group names' prompt, whose change would
  reset the name cache.

## Pipeline

Each step is a module of `pipeline/src/libwalk_pipeline/` (`step_<n>_<name>.py`) with the settings that define its
results as constants at the top; settings that depend on the machine (paths, LLM, devices, hosts) are in the config
(see Configuration). Steps skip work whose output already exists, so they can be stopped and rerun. `lw run` runs
steps 0-4 and 6 in order (3e before 3c, as step 3d reads it) (`--from 3`, `--only 3c 3d`), each in its own process, stops early if the LLM does not
answer, and builds the bundle (with `--pull`/`--push` around it); `lw step 3 --limit 20` runs one step with its
options. Paths below are under `data/work/` unless they start with `data/`.

`data/` (`paths.data_dir`, config.py; reorganised in December 2026, when the folders were renumbered by the step that
writes them): `data/curated/` (the hand-kept lists, in git; always in the checkout), `local/` (stays on this machine:
`webdav/` the WebDAV copy's zips, `zotero.sqlite`, `1_docling/` step 1's DoclingDocuments, zstd-compressed), `work/` (the pipeline's
state, what machines share), `bundle/` (what the app reads), `app/` (what the app writes).

| Step | Script | Input → output | Needs |
|---|---|---|---|
| 0 | `lw step 0 [--full]` | Zotero web API → `0_zotero.json` (top-level items and attachments, incremental by library version) | `ZOTERO_API_KEY` |
| 1 | `lw step 1 [--dry-run] [--pipeline standard]` | the files `paths.pdfs` matches (WebDAV zips or a local Zotero's `storage/*/*.pdf`) → `data/local/1_docling/<key>.json.zst` (DoclingDocument, stays on this machine) and `1_text/<key>.json` (markdown and title guess, what later steps read) | `start_vllm.sh` + `start_docling.sh` (standard: docling-serve only) |
| 2 | `lw step 2 [--rebuild]` | text → `2_vocab/` (`raw_terms_cache.json`, `canonical_cache.json`, `vocabulary.json`) | `start_vllm_qwen.sh` |
| 3 | `lw step 3 [--limit N]` | text + vocabulary → `3_summaries/<key>.json` (facet texts, `datasets` list, canonical `terms`) | `start_vllm_qwen.sh` |
| 3b | `lw step 3b [--limit N]` | text → `3b_contributions/<key>.json` (new method, whether it is the main contribution, kind of knowledge, method roles, quoted evidence) | `start_vllm_qwen.sh` |
| 3c | `lw step 3c [--draft] [--limit N]` | `data/curated/topic_tree.yaml` + summaries + contributions → `3c_topics/<key>.json` (primary subtopic, up to 3 tags at any level, time, fit, a missing subtopic's name, tree hash) | `start_vllm_qwen.sh` |
| 3e | `lw step 3e [--draft-list] [--recheck NAME...] [--limit N]` | contributions + text + `data/curated/methods.yaml` → `3e_methods/<key>.json` (step 3b's methods split into single methods, a hash of what they were split from; methods found in the text with role, mentions, and passage; the list's hash); `--draft-list` writes a first list | `start_vllm_qwen.sh` |
| 3d | `lw step 3d [--limit N] [--redo]` | `data/curated/components.yaml` + summaries + contributions + step 3e → `3d_components/<key>.json` (main component or none, up to 2 more, what it works on, list hash) | `start_vllm_qwen.sh` |
| 4 | `lw step 4` | summaries + contributions + topics + Zotero metadata → `4_embeddings/<facet>.npz` (bge-m3; consensus tree over 8 UMAP 15-D seeds, UMAP 2-D), `contribution.npz` (search only) + `papers.json` | GPU optional |
| 6 | `lw step 6 [--dry-run]` | step 3c topics and step 3d components → the Zotero collections "TOPICS (auto)" and "MODEL COMPONENTS (auto)" (web API) | `ZOTERO_API_KEY` with write access |
| — | `lw bundle`, `lw pull`, `lw push` | the outputs above → `data/bundles/<UTC time>/` (bundle.py) behind the link `data/bundle`; to and from other checkouts | ssh and rsync |
| app | `libwalk-server` + `app/web/` | the bundle → browser UI on :8050, saves `data/app/<facet>.json` (an open group: `<facet>_drill_<group>.json` or `<facet>_flat_<group>.json`) | — |

- LLM steps (2, 3, 3b, 3e, 3c, 3d), the group names and the assistant call their LLM through `llm.py`. The config names
  any number of LLMs under `llms` (until December 2026 a fixed pair, `llm.local` and `llm.openrouter`), each with a
  `provider`, "local" (any OpenAI-style server, e.g. `pipeline/scripts/start_vllm_qwen.sh`; Qwen's thinking turned
  off) or "openrouter" (one key, in the variable `api_key_env` names), a `model`, and whatever differs from the
  provider's settings in `llm.providers.<provider>` (base_url, api_key_env, concurrency, OpenRouter's reasoning and
  routing). Defaults: `qwen` (local), `qwen_or` (the same model, `routing: {quantizations: [fp8]}` like ours:
  in December 2026 the cheapest providers ran it in FP4), `deepseek_or`, and `gpt-terra_or` (GPT-6.1 Terra, for harder
  questions to the assistant: of eight models asked three questions about the library in December 2026, it was careful
  and brief at ~$0.08 a question, against under $0.01 for DeepSeek, which found as many papers but was the wordiest).
  `llm.steps` and `llm.chat` (the assistant's
  first choice) name one, "" for off: workstation `qwen`, laptop `qwen_or` and `deepseek_or`, vps `deepseek_or`. The
  app offers every LLM that is set up (a local one always, an OpenRouter one once its key is set), by name; on an
  OpenRouter one any other model can be typed. Group names use the LLM the assistant has chosen in the app.
  `concurrency` caps requests in flight.
  Answers are pydantic models decoded with a JSON schema; on OpenRouter `provider.require_parameters` keeps requests
  on providers with structured outputs, and reasoning is off (`reasoning` sets the effort; reasoning counts against
  max_tokens, so it adds headroom). A model that takes no temperature (GPT-6, Claude 5.5) is asked again without one. Each run prints the tokens
  used (and OpenRouter's cost). Outputs do not record the model, and summaries from a different model word things
  differently, so switching models for new papers alone would split clusters by model.
- Step 0: the first run fetched 2746 items in 59 s; later runs ask only for what changed since the stored library
  version (`since`, trashed items included so that trashing shows up; `deleted` for removed ones) and take seconds.
  With the copy in use, step 4 leaves out papers whose attachment is no longer in the library (trashed or deleted),
  e.g. an old PDF of a paper whose current one has another key.
- Step 1 stores each DoclingDocument zstd-compressed (`<key>.json.zst`, Python 3.14's `compression.zstd`, level 3;
  `paper_text.write_document` and `read_document`): 2.7 GB became 1.1 GB in December 2026, when the existing files were
  compressed as they were (each checked by decompressing it) and no reader of plain JSON was kept. Only 2.3x: more than
  half the bytes are embedded page images (base64 PNG); the rest compresses to 8%, and higher levels gain nothing.
- Step 1: the key of a file `paths.pdfs` matches is the zip's name, or else the PDF's folder; the first file per key
  is converted. `docling.mode = "server"`: granite-docling VLM pipeline; docling-serve renders pages, a vLLM server runs
  the VLM. `"local"`: docling's standard pipeline in the step's own process (CPU: ~1.5 s per page on 2 cores, 3 GB),
  for machines without docling-serve; same JSON output.
- Step 2: Qwen extracts up to 15 terms per facet per paper. Terms are pre-clustered with bge-m3 and
  Qwen splits each group into vocabulary entries (canonical, aliases, definition), merging only
  spelling variants, abbreviations and true synonyms. A second pass checks every alias against its
  canonical term and drops anything narrower, broader or merely related (about 75% of aliases;
  "when in doubt, reject"). Entries need at least 2 papers. Unmapped terms keep the paper's wording.
  Once `vocabulary.json` exists, it is frozen: a rerun only extracts terms for new papers and prints
  the share of their terms that have an entry next to the library's. `--rebuild` recomputes the
  vocabulary from all papers (~1.5 h); worth it when new papers' coverage drops well below the
  library's (~43%), but it also changes the wording of later summaries relative to earlier ones.
- Terms map to entries by exact match or, failing that, a spelling variant (hyphens, plurals, an
  acronym in parentheses) that points to only one entry (`entry_lookup` in step 2).
- Step 3: each prompt carries only the vocabulary entries for that paper's own step 2 terms. The
  full vocabulary is ~160k tokens. Papers are cut to 24k tokens, keeping the start and the end.
- Paper text (`paper_text.py`, steps 2, 3, 3b): the reference list is cut off at its last heading only if at least
  4000 characters and 15% of the text come before it. The old rule cut at the very start of five documents, which then
  went to the LLM empty, and it invented summaries (one became a Cn2 paper). Texts under 400 characters are skipped,
  and so are attachments that are only a book's reference list (they open with a reference heading and are at least
  30% citation-like paragraphs; five in the library, e.g. `References_2019_Sub-Seasonal-to-Seasonal-Prediction.pdf`).
- Step 3b: ~2 h for the library on one GPU (prompt-bound). Step 4 merges its 'case' (one site or
  event) into 'understanding'; the prompt asks for it separately because that keeps evaluation papers
  out of 'understanding', but hand labels did not distinguish the two.
- Step 3c: edit the tree in `data/curated/topic_tree.yaml` where the app runs, by hand (the app's tree editor, `/tree`, was dropped in
  December 2026). Any node can have a `short:` name, shown on the app's tags (the full name on hover); it is
  display only: labels, step 3c's prompt, Zotero, and the tree's hash use the full names, so changing one reassigns
  nothing. Assignments store full paths ('Domain › Topic › Subtopic'; tags also 'Domain' or 'Domain › Topic');
  topic names are unique across domains. A `data/curated/renames.json` (per assignment tree version,
  `{old path: new path}`, by hand) keeps listing papers under renamed or moved nodes until step 3c reassigns them.
  `--draft` writes a first `topic_tree.yaml` (domains, topics, subtopics) from step 4's goal clusters (40 clusters'
  terms and sample titles) and refuses to overwrite one. Assignment reads the title and item type, the goal, method,
  and data/regime summaries, and step 3b's new method and kind of knowledge (what a paper advances is close to what it
  contributes); it answers `subject`, `advances`, `time`, `primary`, `tags`, `fit`, and `missing` (a name for the
  subtopic that would fit, when the fit is not good: how the gaps of the first draft were found). Every output stores
  a hash of the tree; any edit to names or definitions makes all assignments stale, so the next run redoes the library
  (~8 min on three A6000s, ~20 on one), and labels from before the domains count as not assigned.
- Step 3e (`step_3e_methods.py`; the list and `align()` in core's `methods.py`): three parts. Split: per paper, once
  (again when its step 3b methods change), the LLM splits each step 3b wording into the specific methods it names
  ('WRF with YSU and MRF schemes': WRF, YSU, MRF), with variant and whether it is established or the paper's own
  description (~14 min for the library on chaos). The list: `--draft-list`, once, groups the established names with
  bge-m3 (cosine distance 0.33) and shared acronyms, has the LLM split each group into entries and check each other
  name, then near-duplicate entries pair by pair; two names split from one wording of one paper are never merged
  ('RMSE and bias': it blocked 22 wrong merges in the prototype); entries need two papers; each gets a kind
  (`methods.KINDS`), and names in more than a quarter of the papers' texts get `search: false`. After that the list is
  kept by hand and frozen: a name may belong to one entry only (`parse_methods` refuses the file otherwise), and names
  two papers use that no entry has are listed on the status page. Text search: each searched entry's names (kind words
  dropped where what is left is still specific; a bare acronym left over, 'TKE' of 'TKE closure', is not searched;
  word-like acronyms in `STOP`) are matched in the paper's text without references; where the paper's step 3b labels
  lack a method named at least twice, the LLM reads up to three passages (indexes and tables skipped) and answers
  proposed, modified, used, evaluated, explained, mentioned, or other meaning; 12 methods per call. A paper is searched
  again when the list's hash changes, but the LLM is asked again only for entries whose own hash changed; `--recheck`
  names entries to ask about anew everywhere, after a change of how names are searched (a year in parentheses was
  once searched as an acronym and found every 1971 citation for Businger-Dyer). Labels are
  aligned at load time (`library.load_library`), so renaming or merging entries shows without a run; a paper's name
  that adds a level, version, or acronym to its entry's name gives the variant (`methods.name_variant`: 'Mellor-Yamada
  level 2.5' under 'Mellor-Yamada', 'WRF-ARW' under WRF; not kind words or kind acronyms such as PBL), so levels need
  no entries of their own (Mellor-Yamada levels 2, 2.5, and 3 were three entries in the draft); 'mentioned' and
  'other meaning' are stored, not shown.
- Step 3d: reads the title, the goal and method summaries and step 3b's method roles under step 3e's names (~1.1k tokens per paper; 7 min
  for the library on GPU 2), and sees the list grouped by domain; it also names a component the list lacks, if the
  work develops one (`missing`; in December 2026 only two, neither worth adding). Like step 3c, any edit to
  `components.yaml` makes every label stale. The bundle carries
  step 3c and 3d labels as stored, so a run of either needs no step 4 rerun, only a publish.
- Step 6 mirrors two things in Zotero through the web API (`zotero_api.py`, pyzotero), each as a top-level collection:
  the topic tree (`zotero.topic_collection`: a subcollection per domain, topic, and subtopic, each paper's parent item
  under its primary subtopic and, with `include_secondary` (on), its tags, which can be a domain's or a topic's
  collection itself; current names, as in the app) and the model
  components (`zotero.component_collection`: one subcollection per component of `components.yaml`, papers under their
  main and secondary components, not split by intent; papers on no component are not filed). The collections belong
  to the pipeline: each run makes them match (creates and deletes subcollections inside them, moves items between
  them) and touches nothing else; items keep every other collection (checked after both runs: all 1232 items with
  collections kept them). Both are planned in one pass (`plan()` over a list of `Mirror`s), since two passes would
  update the same items twice with stale versions. Writes are batched 50 items per request as partial updates (key, version, collections);
  items changed in Zotero meanwhile are refused by the API and left for the next run. Collections are deleted one at a
  time, since pyzotero's multi-delete sends an object's version where the API wants the library's. The planning
  (`plan()`) is pure and tested; a rerun without changes writes nothing. Two-level tree (until December 2026): 36
  collections, 1013 items; components: 16 collections, 445 items. The user id comes from the local zotero.sqlite when `zotero.library_id` is empty.
- Step 4 caches embeddings by model and text (`data/work/4_embeddings/embedding_cache.npz`) and recomputes a facet only
  when its papers or summaries changed (a hash in the npz): a run without new papers takes seconds; embedding the
  library takes ~4 min on this machine's CPUs and ~30 min on 2 cores.
- Step 4: facet texts that only say the field is missing ('No method is described in the provided
  text.', from book front matter and indexes) are left out of that facet; they formed one
  artificial cluster. Step 3 now asks for an empty field instead.
- Clustering: step 4 runs UMAP to 15-D with 8 seeds, cuts each run's ward tree at 10-40 clusters,
  and builds an average-linkage tree over how often two papers share a cluster (the consensus
  tree). It is the only clustering. Measured on goal/method (20 clusters): a single UMAP run keeps
  62-67% of the clustering when 10% of papers are dropped and 71-76% across seeds; the consensus
  tree 65-73% and 80-84%. PCA 50-D and the raw embeddings were less stable (34-53%) and were
  dropped: distances in that many dimensions barely separate clusters, so ward splits a
  near-continuum. Cluster only after strong reduction.
- Density-based clustering (HDBSCAN) was tested against the distance cut in December 2026 (goal and method; ARI between
  seeds 0-7 and 8-15, and after dropping 10% of papers) and not added. On one UMAP layout it is erratic: 31-37% noise at
  a minimum size of 5-10, and at 20 method fell into 2 groups, one of 1039 papers. On the consensus distances (min 10)
  its groups are as stable as a cut into 40 on the papers it clusters (0.83-0.93 between seeds), but 8-16% of papers
  are noise and which ones changes between runs: counting that, 0.65-0.82 against the cut's 0.71-0.86. The noise is
  mostly ordinary articles on rare subjects (free-space optical links, aerosol flux), not junk. Its gain, groups of
  different granularity per region (largest 60 papers instead of 84-181), is what opening a group in the distance cut gives by
  hand, e.g. the 181-paper boundary-layer group fell into Cabauw/SBL, mesoscale schemes and surface-layer turbulence
  either way.
- Other algorithms, tested the same way (ARI between seed sets / after dropping 10%, goal and method): k-means on one
  UMAP layout matches the cut at 20 groups (0.77-0.84 / 0.70-0.77) but falls to 0.67-0.68 at 40; k-means on the raw
  embeddings 0.34-0.58; Louvain on the raw embeddings' 15-nearest-neighbour graph 0.53-0.66 (8-17 groups). A consensus
  tree over k-means instead of ward cuts, and spectral clustering of the consensus, score like the distance cut
  (0.81-0.93 / 0.64-0.80), better on one facet and size and worse on another. The consensus over layouts brings the
  stability, not the algorithm, so the tree stays: it is the one that cuts instantly in the browser at any distance.
- The app: `app/src/libwalk_app/server.py` (`libwalk-server`, formerly step 5) is a Flask API (`/api/data` sends step
  4's consensus trees with the paper data once; `/api/search`, `/api/bridges`, `/api/save`, `/api/chat*`,
  `/api/cluster-labels`) and serves the app in `app/web/` (React + TypeScript + Vite, state in zustand;
  `web/src/lib/model.ts` holds the clustering logic; `web/` paths below are under `app/`). The
  browser cuts the trees and draws on a canvas, so every control updates instantly. Two modes, both on the
  same hierarchical clustering (the average-linkage consensus tree; neither is density-based), named in the app after
  how they cut it and in code and URLs `flat` and `drill`. In both, and in any mode added later, a click on a group (its
  name on the map or its entry in the cluster list) opens it into its subgroups (`openCluster`; until December 2026 a
  distance cut zoomed to it and had a Split button). Distance cut (`flat`): the tree cut at one distance, set by a
  slider or a click on the curve of groups per distance; an opened group's part of the tree
  is cut again at a distance of its own (its own curve; groups 1.1, 1.1.2, ...; each level's distance kept in the URL as
  `cut=`, and restored on the way back up; the distance of each facet's whole map and of each
  group, by facet and papers, is kept in one place (`cuts` in the store, remembered per browser), so switching facets or
  opening a group again restores the cut set there; a URL's `cut=` becomes the one set there, a level without one takes
  the remembered distance, then the default, which for an opened group is low enough for at least two groups if any distance gives them: of 244 groups of
  10 or more papers in all facets' first two levels, 104 instead of 133 do not split; in many of them every UMAP run kept the papers
  together, so no distance does). Top-down split (`drill`): splits the papers into a set number of groups
  level by level and opens any group into the next level. Esc, a click on the empty map (after 250 ms, as a double
  click zooms in; nothing at the top level), or the path above the map goes back up in both;
  switching modes closes the open groups. The levels are
  chosen in order (none by default, so the facet's own tree splits from the top; until December 2026 topic, subtopic,
  intent): labels (domain, topic, and subtopic from step 3c's primary; from step
  3b intent, new method main/besides/none, or kind of knowledge) and other facets' clusters
  among the open group's papers (e.g. goal, then the method tree inside each goal group); below them
  this facet's own tree splits further (named 2, 2.3, 2.3.1, ...). Intent is one verb per paper derived
  from step 3b: develops (new method is the main contribution), else evaluates / applies / provides
  data / reviews / documents from the kind of knowledge. Contribution is a hard split, not part of the
  embedding: bge-m3 barely separates proposing from using a method, and a weighted mix would either be
  drowned by topic or split by category anyway, only without names. Every tree level restricts a library-wide consensus tree to the group's papers (no re-run of
  UMAP).
- A facet's clusters are the same everywhere (`facetClusters` in `model.ts`, December 2026): another facet's clusters, as a
  level of the top-down split or to color by, are those of its own map's distance cut, at the distance set there (else
  the default), with the same numbers and colors. In an opened group that lies in a single one of them they are that
  cluster's subclusters (Method 1.1, 1.2), at the distance set there. "Groups per level" only splits the facet's own
  tree. Before, coloring cut the other facet into as many clusters as the map showed, and a level into "Groups per
  level", so neither matched the other facet's map. A distance is rounded to the URL's four decimals when it is set: a
  link rounded later could fall on the other side of a merge (6 clusters became 5).
- UI layout: the map fills the window; the cluster list (left) and the search results and color legend
  (right) are floating panels (`web/src/components/Panel.tsx`: title, count, help, – folds a panel to its title and +
  or a tap on the title unfolds it, x closes it; fold states remembered per browser, and new search results unfold
  their panel). The cluster list's x hides it (a button on the map brings it back), the results' x clears the search,
  the legend's x ends the coloring, the selection's x clears it. On a phone they are sheets, one open at a time; a folded one is just a bar, so the
  results can stay as a bar over the map. Cmd+click (Ctrl+click) on a paper, on the map or in a list, selects it, and
  on a group's name selects all its papers (again: drops them); Shift+drag on the map adds the papers in a box, without
  those faded by a search or a legend category; on a phone, Select in the paper's details. Selected papers get an orange outer ring and keep their titles when zoomed in; the "Selected" panel lists
  them (Show zooms to them, Ask opens the assistant, "Add to" files them in Zotero), on the Topics page a bar at the
  bottom; kept per browser. `MapHints.tsx` lists the mouse and keyboard commands at the map's bottom left (folds to a "?"). Clicking a paper opens its details in a pop-up (contribution with quoted
  evidence; the methods under their aligned names with roles, those found in the text marked "text" with their passage
  a click away, and step 3b's wordings behind "As written"; topic, all summaries, "find similar by <facet>"); clicking a group's name
  on the map or in the list opens it. Every control has a (?) explaining it. Also cluster
  shading, "pull groups together" (gravity), a paper-type menu in the top bar (a funnel, with a dot while a type is hidden) that leaves Zotero item
  types out of the clustering, map, search and topic list (books hidden by default, remembered per browser), zoom and pan, paper titles when zoomed in (only
  the picked-out papers' while search results, the assistant's list or a legend category are shown). "Color points" in the Adjust panel (until December 2026 in the top bar, where it was little used) colors
  the points by a label or by another facet's clusters (shading keeps this facet's), shows each
  cluster's spread over them, and for facets lists "unexpected neighbours": pairs among each paper's 10
  nearest in this facet that are least similar in the other (z-scores; chapters of one book skipped).
  Search (`web/src/components/SearchBox.tsx`, matching in `web/src/lib/search.ts`; the same box in the top bar on the
  map and the Topics page, each with its own query) is Semantic or Keyword. Keyword finds papers with every word of
  the query in their names: title, authors, venue, the paper's methods with their roles (proposed, modified,
  evaluated, used, explained) under step 3e's names, the method list's other names, and the paper's wordings
  (`method_aliases` in `/api/data`), the new method, datasets, and vocabulary terms with their aliases (step 2; `aliases`
  in `/api/data`, ~70 kB); a word matches where a word starts ('les' finds LES, not 'particles'), and an acronym also
  its long form. Papers rank by the field matched (title 5, authors and proposed methods 4, modified 3, evaluated or
  used methods and datasets 2, explained methods and terms 1.5, venue 1; the whole phrase in one field adds twice its weight), and each
  result says where it matched when that is not the title. Intent, component and topic names are not searched: they
  are categories with long generic names ('turbulence' would match the whole turbulence-scheme component), and the
  chips filter by them. Semantic embeds the query with bge-m3 on CPU (~0.1 s) and ranks by cosine similarity, fused
  with a keyword ranking (hybrid; reciprocal rank fusion, k = 60): any of the query's words outside a stop list and in
  at most 15% of the papers, weighted by rarity and field. Checked on nine queries in December 2026: names embeddings
  miss come up ('MYNN' in the method facet: five MYNN papers into the top 10, among them the MYNN-EDMF updates;
  'Cabauw stable boundary layer': the Cabauw papers), others barely change (ERA5, GNN forecasting, LES); generic
  words ('new', 'model', 'method', ...) are stop words, since 'new scintillometer' lifted 'A New Moist Turbulence
  Parameterization'. An optional switch writes acronyms in the query out the way the summaries do ('LES' ->
  'large-eddy simulation (LES)'); `acronyms.py` mines ~790 short/long pairs from the summaries and vocabulary at
  startup (Schwartz-Hearst, with a most-common-phrase fallback for forms like Cn2 or S2S), also sent to the browser.
  The map searches the facet on screen. The Topics page searches the library (keyword by default) and lists the hits
  within the open node, best first, the tree's counts following them; in Semantic mode a menu picks what to rank by: a
  facet, Contribution or All facets, keeping the best 50 (20-200; in the URL as `q`, `by=semantic`, `in`, `n`; typing
  replaces the history entry). Contribution (`data/work/4_embeddings/contribution.npz`, step 4, 588 papers) embeds
  `library.contribution_text`: the new method and the other methods a paper proposes or modifies. It answers who
  proposed something, which the method facet cannot, as it describes proposed and used methods alike ('stochastic Cn2
  model': Cn2 model papers rather than papers using one). All facets (`mcp_server.target_scores`) ranks each paper by
  the mean of its two best targets (facets and contribution), each target's cosine taken relative to its mean for the
  query; a paper's single best target let one target with a long tail take over (data and regime held 4-9 of the top
  10 for 'stochastic Cn2 model' and 'LES of the stable boundary layer'), and z-scores did the same.
- Topics page (Map | Topics in the top bar, `web/src/components/TopicsView.tsx`): the topic tree as a folding sidebar
  (domains, topics, subtopics, counts of primary subtopics, "Not assigned" for stale assignments;
  on a phone a drawer that stays open while you pick, closed by "Show N papers")
  and the open node's papers (title, byline, venue, goal summary, intent, model component; sort by year or title, or
  best match while searching; the top bar's search). Chip filters for intent, model component, methods (step 3e's listed names, by count damped by rarity), the most
  distinctive vocabulary terms and the most named datasets
  (any value within a row, all rows; each chip counts what it would leave; the tree's counts follow them), grouping by
  component, intent, method (a paper under each of its methods, the largest groups first; a method the list is grouped or filtered by
  shows on each row with its variant, 'MYNN · level 2.5'), subtopic or decade, and a table of components × intent whose cells filter to their papers.
  Labels are shaded by kind, not by value, everywhere through one component
  (`web/src/components/Label.tsx`: the filter chips, the paper list's tags, the paper pop-up; the table's headers use
  the same `--k-*` shades): a paper's primary subtopic, its tags, and its components are tags, one label each
  (`lib/topics.ts` `nodeTag`: short names, no domain, and nothing the open node already says; the open node is not
  repeated); intent teal, model component green, subtopic orchid, map group, terms and datasets grey.
  The hues avoid the contribution roles' (`--role-*`: new here red-orange, modified here amber, evaluated steel blue),
  the selection's orange and the accent purple. Per-value colors stay for coloring the map. Filters and grouping are in the URL. A node lists the papers whose primary is in it, then those tagged with it or a
  node below it, apart.
  The sheet icon at each group in the cluster list (every mode) and "Paper list" in the path bar (the open group) open this page limited to that group's papers (`?set=<name>&papers=<ids>`, a banner with Back to the map and ×):
  the tree's counts then show how the group spreads over the topics. Clicking a paper opens the same
  pop-up as on the map; its "Show on map" switches to the map, which applies the pending view once it has its size.
- Group names (`cluster_labels.py`, `/api/cluster-labels`, `web/src/lib/clusterNames.ts`) for every group without a
  name of its own: the clusters of a flat cut and, in drill-down, the groups split by a clustering tree (another facet's
  clusters or the facet's own levels 2, 2.3, ...), not those split by a label. A group is named from the facet whose
  tree made it, and an opened group's name (else its terms) shows in the path above the map; opened groups are looked
  up and named like those on screen. The LLM the assistant has chosen (⚙ in its
  panel: the local Qwen, or any OpenRouter model with structured outputs, e.g. DeepSeek V4.1 Flash, ~0.9 s for a group;
  sent with each request) names a group in 2-5 words through `llm.py`. Without a choice the app takes the configured
  default if it answers, else the first LLM that does, so names still work while Qwen is off. It sees the facet summaries of 10 papers spread over the group (the member nearest each of 10 k-means centres,
  each with the share of the group it stands for) and the vocabulary terms at least 1.5 times as common in the group as
  in the facet, with the share of papers using them; the name must fit about half the papers, else the broader family
  that does. The first version showed the 10 papers nearest the group's centre and terms ranked by tf-idf, and named
  groups after a dense subgroup: a deep-learning forecasting cluster (25 papers with CNNs, 31 transformers, 17 GNNs)
  became 'GNN weather forecasting architectures', as 7 of its 10 central papers and its top term were GNNs. Mixed
  groups now get broader names; one with diffusion models, neural PDE solvers and PINNs is still named after a part.
  Names are cached by facet and members in `data/app/llm_labels.json` (reset when the prompt changes); a group within
  Jaccard 0.8 of a named one keeps its name. A second after the groups stop changing the browser asks the cache only;
  the LLM runs only on request: "Name N groups" next to "Save clusters" below the cluster list names those the
  cache has none for, "Redo all" in the Adjust panel (second click to confirm) empties the whole cache (`DELETE /api/cluster-labels`, every
  facet and view) and names all groups on screen anew, e.g. with a better model. With Qwen about 0.8 s per new group on
  one A6000, mostly reading the prompts. Asking for a sentence on what the papers share before the
  label took 5 times as long without better names, so the answer is the label alone.
- Projects and bookmarks (`app/.../paper_lists.py`, `/api/lists/<project|bookmark>*`, `web/src/components/CollectionsMenu.tsx`):
  the collections directly under `zotero.projects_root` (here `PROJECTS`) are your paper projects, those under
  `zotero.bookmarks_root` (`BOOKMARKS`) your bookmark lists; both are matched ignoring case, spaces, and underscores.
  The "Collections" menu in the top bar (one menu for both, as the bar was full) highlights one of each: its papers (the
  collection and its subcollections, read live through the web API, the collection list cached for a minute) get a ring
  on the map that does not dim the rest (the project's in the accent, the bookmarks' in `--bookmark`, around the
  project's when a paper is in both), a tag in the topic list, and go to the assistant as a set each. "+ New bookmark
  list…" makes a collection under `bookmarks_root` (an existing one of that name is taken instead); the app renames and
  deletes none, and takes papers out of a list only to undo an add. "Add to" (`AddTo.tsx`) is one joined button with the highlighted lists'
  names, greyed out while there is none: below the "Selected" panel and in the Topics page's bar (`PickedBar`) it adds
  the whole selection, in the paper pop-up that paper. It adds the papers' parent items in batches of 50 (their other
  collections stay) and leaves out papers that are in the list or a subcollection of it already. Undo (next to
  the button while its papers are on screen, and in the Collections menu) takes out the latest add, again and again back
  to when the page was loaded: only the items the server reported as `added` by it, not those in the list before. The
  choices are remembered per browser. Needs `ZOTERO_API_KEY` in the server's environment; without it the menu explains why it is off.
  pyzotero's shared client keeps state between calls, so every use of it holds one lock (`zotero_live.client_lock`); a
  list's papers are read by key alone, one light request per collection (~0.5 s), without that client. "Reload" in the
  menu reads the collections anew, and a highlighted one that is gone from Zotero is no longer highlighted. Below 1600 px the brand and
  the Assistant button's text are hidden so search keeps its width.
- Installable (PWA, December 2026): `app/web/public/` (manifest, icons, `sw.js`), which vite copies next to index.html and
  the server serves by name (`PUBLIC_FILES`). The service worker keeps the page, its assets, and `/api/data`, always
  asking the server first, so the app also opens while the server is off: map, Topics, and keyword search then work
  from the library as last loaded, with an "Offline" button in the top bar; the rest needs the server. Browsers allow
  it on https and localhost only, so not over plain http on the Tailscale address. `npm run dev` runs without it. The
  desktop app's browser pane does not load service workers; it was tested in headless Chrome.
- UI texts: every user-facing string (labels, buttons, help pop-ups, titles, notes) is in `app/web/src/text.yaml`, by
  where it appears; `scripts/text.mjs` turns it into `src/text.gen.ts` (gitignored) before `dev`, `build`, and
  `typecheck`, so a wrong key fails tsc, and the dev server regenerates it when the YAML changes. `src/text.tsx`:
  `fmt` fills `{name}`, `rich` renders `code`, **bold**, and newlines, `plural` picks `{one, other}`. Server messages
  (errors, status hints from the pipeline) are not in it.
- Switching facet jumps straight to the new layout instead of animating the view: the layouts differ, so a glide
  from the old view would sweep every point across the screen.
- Every view has a URL and the browser's back and forward move through them (`web/src/router.ts`, History
  API): `/<facet>/<flat|drill>/<open group>/<open subgroup>...?color=<label or facet>&levels=<a,b,c>&cut=<d0,d1,...>`
  (a slider move replaces the history entry instead of adding one),
  `/topics[/<domain>[/<topic>[/<subtopic>]]]`, and
  `/paper/<attachment key>` for a paper's details. Every part is a lowercase slug (`web/src/lib/slug.ts`: 'Cn2 Profiling and
  Forecasting' -> `cn2-profiling-and-forecasting`; labels by name, e.g. `color=new-method`; facets by key, `data-and-regime`) and is
  found again by comparing slugs, so links with plain names or upper-case keys still work. Open groups are named by their short names and found
  again level by level, so a link reopens the same groups as long as the settings (and the item types
  shown in that browser) match. Closing a paper goes back to the view it was opened from. The server
  answers every other path with the app.
- Assistant (right sidebar, `web/src/assistant/`, `chat.py`): a chat with an LLM that uses the MCP server's tools. The
  library server does everything: the browser posts the conversation so far, the new message, a `<view>` note of what
  the app shows and the sets of papers it picks out to `/api/chat`; `chat.py` calls the LLM `llm.chat` names, or the one
  picked in the panel (the local server, or any OpenRouter model with tool calls, with a reasoning effort), runs its
  tool calls in-process (mcp_server's functions; not `get_embeddings`) and streams events back as JSON lines (text,
  tool calls and results, `show_papers`, done with the messages the exchange added). The server keeps no
  conversation: the browser keeps the added messages (OpenAI chat format, OpenRouter's reasoning details included,
  which models like Claude need back with tool results) and sends them again; an exchange that breaks off (Stop, an
  error) adds nothing, and another model starts over. API keys stay in the server's environment, and the MCP server
  need not be reachable from the browser. Up to four sets of papers go with the user's message, each in its own block so the
  LLM keeps them apart: papers selected by hand (`<selected_papers>`: the first 12 as full records, ~700 tokens each,
  as Qwen has 32k of context; up to 100 more by title, year and goal; the rest by id), the results list on the map
  (`<search_results>`: a word or meaning search, similar papers or the assistant's own list, with what produced it)
  the highlighted paper project (`<project_papers>`, with its name), and the highlighted bookmark list
  (`<bookmarked_papers>`, likewise); the last three by title, year and goal for the
  first 40, the rest by id. A set that went with an earlier message of the conversation unchanged goes as a one-line
  `unchanged` note. Chips above the message box show the sets and leave one out with a click.
  The panel's left edge drags to another width (arrow keys too, double-click for the default 400 px; `ResizeEdge`,
  remembered per browser); styles.css limits it so that the map keeps 560 px and the Topics page 800. As the window's
  width then says little about the map's, MapView sets `data-room` (wide, some, tight) on the stage for the panels' layout.
  Conversations are saved in the browser only (IndexedDB `libwalk`, `web/src/assistant/saved.ts`; a conversation with
  its tool results can take a few hundred kB, too much for localStorage) after every finished exchange: the messages
  for the server, the paper-set signatures and the panel's items (tool results cut to 4000 characters). The clock
  button lists them; one reopens to read or go on with, with the LLM chosen now (another model gets the messages
  without OpenRouter's reasoning details, which belong to the model that wrote them). Every "Showed papers on the map"
  step has "Show again", which lists its papers again from the call's own input, so it works in saved conversations
  too.
  Context: a question with a few searches and get_paper calls gathers ~70k characters of tool results (43-53k prompt
  tokens over 5 rounds, ~50 s on GPU 2), and 30 selected papers with a search set come to ~14.5k tokens. So when the
  conversation goes back to the LLM, tool results of earlier exchanges are cut to 600 characters (`shorten`; the model
  calls a tool again when it needs a detail), and before every call `fit` counts the prompt with the Qwen tokenizer
  (2.5% above vLLM's count, ~20 ms) against the model's context (vLLM's `max_model_len` from `/v1/models`, OpenRouter's
  context length): over it, this exchange's earlier tool results are shortened, then the oldest exchanges left out
  (with a note), and a message too large on its own gets an error asking to leave out a set of papers. The answer gets
  what room is left, up to 4096 tokens.
  How long answers get is set by rules in the system prompt (no text between tool calls, under 150 words, one sentence
  per paper, more than 8 papers go on the map), not by a token cap, which would cut answers off: with them DeepSeek
  wrote 1000 words instead of 2000 on three test questions and named 23 instead of 26 of 31 profile-model papers (one
  run each, December 2026). `vllm.max_model_len` is 131072: vLLM's KV cache on an A6000 holds ~160k tokens
  (only 16 of Qwen3.8's 64 layers are full attention, 64 KiB per token), shared by the requests in flight and filled on
  demand, so the longer limit costs the steps nothing. An
  app-side tool `show_papers` lists papers in the results panel and circles them (kept across facets, until the next
  search); answers link papers as `paper:<id>`, which open the pop-up. Each reply copies as Markdown (paper links
  become URLs of this server; the Clipboard API needs https, so over plain http it falls back to `execCommand`) and
  shows its tokens (and OpenRouter's cost). The local Qwen needs vLLM's tool-call parser (`--enable-auto-tool-choice
  --tool-call-parser qwen3_coder` in `pipeline/scripts/start_vllm_qwen.sh`). Before this, the browser called the providers itself
  with keys in localStorage; the app deletes such stored settings.
- Literature search (`app/.../literature.py`, December 2026): for "what is missing from my library?" the assistant has three
  more tools on OpenAlex. `related_literature` follows citations from up to 40 papers: the works they cite, or the works
  that cite at least two of them, ranked by how many of the papers they are linked to; `search_literature` searches
  titles and abstracts; `suggest_papers` shows the works an answer recommends as a list in the chat (DOI links, the
  counts, "Copy DOIs" for Zotero's "Add Item(s) by Identifier"; the exchange's last reply copies as Markdown with
  its lists below the text). The counting, and leaving out what the library has
  (DOI, or the same title: a preprint and its article differ in DOI; Zotero items without a PDF and hidden books
  count as owned), happen in code, and the list is built from OpenAlex's records, so the LLM can neither invent a paper
  nor a count; it picks ids and writes the reasons. Papers are found in OpenAlex by DOI, else by title and year (at most
  15 per call, each costs as much as a search). Only the assistant has these tools, not the MCP server: they send DOIs,
  titles, and search words out, and the prompt allows them only for questions about work outside the library. OpenAlex
  rather than Semantic Scholar, which refused most requests without a key. Key: `literature.api_key_env`
  (`OPENALEX_API_KEY`, free, $1 a day; without one $0.10 a day per network address; a search costs $0.001, a filter
  $0.0001), sent as a header so that it is in no URL or error.
- Topics in the UI come from the bundle's step 3c assignments with `data/curated/renames.json` applied (not from
  papers.json): when the bundle, `topic_tree.yaml`, `components.yaml` or `renames.json` changes, the server reloads the
  library within 5 s and rebuilds its payload, so a reload of the page shows the edit without a restart (the
  assistant's tools see it too).
- Status page (Map | Topics | Status, `/status`, `web/src/components/StatusView.tsx`, `/api/status`, cached 30 s): the
  pipeline's part is computed where the pipeline runs (`pipeline/.../status.py`, needs the text files) and published in
  the bundle (`status.json`, as of the last run); the app adds the duplicates (`app/.../status.py`). Counts (Zotero items, with a PDF, PDFs, files found, on the map); possible
  duplicates; every PDF attachment of a Zotero item (step 0's copy) under the first step it still lacks (file under
  `paths.pdfs` unless already converted, step 1, enough text, step 2 terms, 3, 3b, 3c for the current tree, 3d for the
  current list, step 4), with what to do; items without a PDF (web pages, software, datasets apart); files whose
  attachment is deleted or trashed in Zotero. Duplicates, among the papers on the map, from four signals checked on
  this library: the same DOI or the same title (letters and digits, LaTeX stripped) on two items; similar titles
  (difflib >= 0.9) with similar goal summaries (cosine >= 0.85), e.g. GraphCast's preprint title; two PDFs of one item
  with goal summaries >= 0.9 alike (book chapters and supplements stay below 0.87). Summaries alone are no signal: the
  same paper summarized twice reaches only 0.92-0.96, and look-alike titles of different papers fail one of the two
  (*Deep Learning with Python* / *PyTorch*: 0.90 and 0.70). 24 groups at first, nearly all real; groups whose
  papers should all stay (editions of a book, yearly IFS documentation, a preprint and its journal article, kept as two
  papers on purpose) go to `data/curated/not_duplicates.yaml` with the page's "Dismiss" (versioned like the other
  hand-kept lists). Each group lists the version worth keeping first (published, newer,
  with a DOI). First run: 120 PDFs in Zotero had no file in the WebDAV copy, 5 were reference lists only.

`app/src/libwalk_app/mcp_server.py` (`libwalk-mcp`) serves the same data read-only to LLM clients outside the app over
MCP (the app's assistant runs the tools in the UI server, which loads the library through this module; stdio by
default; `.mcp.json` registers it for Claude Code in this repo; streamable HTTP on `[mcp]` host:port/mcp, answering Host
headers of its own address, localhost and `mcp.allowed_hosts`, any port, from `libwalk-server`'s process, or alone with
`--http`).

The app's server (`app/.../serve.py`, `libwalk-server`, December 2026) runs `server.py` under gunicorn rather than
Flask's development server: one worker process (each would load its own bge-m3 and library) with `server.threads`
threads (gthread, whose worker keeps reporting alive while the assistant's answers stream; checked that chunks arrive
as written), and the MCP server's uvicorn in a thread of that worker, so the two share one model: 2.2 GB for both
where each had loaded its own. The master imports only the config (36 MB); the app loads in the worker after the fork.
gunicorn 27's control socket (`~/.gunicorn`) is turned off. Both servers read the library through
`core/.../library.py` (papers.json with current topic names and components), so they show the same topics.
Tools: `library_overview` (topic tree with counts of primaries and of tags, label counts, model components by domain,
the 60 most common methods), `search_papers` (semantic, per facet, contribution or all, with acronym expansion and
topic/component/method/contribution/year filters; `method` matches any name the method list has for it),
`similar_papers`, `find_papers` (words in titles, authors, new-method, method, and dataset names; label filters),
`get_paper` (full record: aligned methods with role and source, step 3b's as `methods_as_written`),
`compare_papers` (per-facet cosine with its percentile among all pairs, since raw cosines are hard to
read) and `get_embeddings` (raw vectors, also of given texts). It loads the bundle at startup and again when a new one
is published; bge-m3 runs on CPU.

Paper ids are Zotero attachment keys (the zip names, or the storage folders). `zotero_db.py` maps them to the parent
item's key, title, authors, year, venue, DOI and item type. Authors are the item's authors (editors only when it has
none: before, 36 chapters were listed under their book's editors); items in Zotero's trash are left out. When an
item is missing from the database, or there is no database, step 4 takes the title step 1 guessed from the document.

Code: `core/src/libwalk_core/` (`config.py`: settings and every path; `bundle.py`; `library.py`: facets, facet texts,
labels under current names; `topic_tree.py`, `components.py`, `yaml_io.py`, `llm.py`, `tokens.py`: the LLM's
tokenizer; `zotero_api.py`), `pipeline/src/libwalk_pipeline/` (the steps, `cli.py`: `lw`, `bundles.py`: the bundle and this machine's bundles, `sync.py`: pull and push,
`paper_text.py`, `vocabulary.py`, `zotero_db.py`, `status.py`) and `app/src/libwalk_app/` (`serve.py`: gunicorn, `server.py`,
`mcp_server.py`, `chat.py`, `literature.py`, `zotero_live.py`: reading Zotero collections live, for `inbox.py` and `paper_lists.py`, `cluster_labels.py`,
`acronyms.py`, `status.py`: duplicates). Steps do not import each other, and the app imports nothing of the pipeline. Each project has a short README.md (what it is, how to run it;
the root README.md sets up the machines) and its own `tests/` for the pure logic: `uv run
--with pytest pytest -q tests` in each (pytest is not a dependency, since `uv add` once broke the venv).

UI code (`app/web/src/`): `main.tsx` starts everything once (the library, the router, your Zotero lists, the inbox);
`store.ts` holds the state and its actions, `zotero.ts` those that talk to Zotero, `api.ts` the server's calls. Shared
helpers, to use rather than write again: `lib/storage.ts` (what a browser remembers), `lib/ui.ts` (phone width, plain
clicks, Zotero and DOI links), `lib/hash.ts`, and `openDetails`, `togglePicked`, `isShown` in the store (false for a
paper this page does not know: the server may have a newer library than an open page). Shared components:
`components/Menu.tsx` (a button with a pop-up; Esc closes only that), `Seg.tsx` (joined choice buttons), `Panel.tsx`,
`Label.tsx`. The Topics page is `TopicsView.tsx` with `TopicTree.tsx`, `TopicFilters.tsx`, and `PaperRow.tsx`. Do not
define a component inside another: it is a new one on every render, and its buttons lose the keyboard focus.

## Configuration

The repository is public (github.com/maxiimilian/lib_walk). Secrets live only in environment variables (`*_env`
settings name them) or in `.env` at the repository's root (gitignored), which `config.py` reads into the environment on
import, so the app, the MCP server, and every step have the keys; variables already set win. Each machine has its own
(`lw pull`/`lw push` leave it alone); compose hands the same file to the containers (`env_file`), and `--env-file .env` fills in the variables of compose.yml itself (`UI_BIND`, `HOST_UID`, ...). `.githooks/pre-commit` (enable per clone with `git config
core.hooksPath .githooks`) refuses staged changes that contain the value of any variable a `*_env` setting names (from the environment or `.env`),
API-key-like strings, `.env`, `config/local.yaml`, `zotero.sqlite` or anything in `data/`. Checked when the
repository went public: no secret in any of the first 60 commits (the Zotero key matched by value, key formats by
pattern). Public but not secret: the workstation's Tailscale address, the Zotero user id and the projects collection's
path in the config. Nothing is pushed from here; the user pushes.

The config is YAML (TOML until December 2026). `config.py` reads `config/default.yaml`, then the profile `ZC_CONFIG`
names (`ZC_CONFIG=vps` or a path), or else `config/local.yaml` (gitignored; here one line, `extends: workstation`; a
leftover `local.toml` is refused with a hint). Later files override key by key; a file can `extends` a profile.
`default.yaml` holds what is the same on every machine (and what defines results, e.g. the models); paths, GPUs,
servers and which LLM each use takes are in the profiles. PyYAML reads YAML 1.1: quote strings such as GPU lists
(`"2"`, `"0,1,2"`) and yes/no/on/off. It finds `config/` above its package or the working directory (`LIBWALK_ROOT` names it in the
container); relative paths are relative to that directory. Profiles: `workstation` (GPU 2 only, the WebDAV copy's zips, step 1
on docling-serve, the local Qwen, `vllm` and `docling_serve` for the start scripts, the UI on the Tailscale address),
`laptop` (the defaults: docling in-process and the local Zotero's files and database; the LLM on OpenRouter), `vps` (the
app in its Docker container: no GPU, the assistant on OpenRouter, listening on all the container's interfaces; compose
publishes them on the host's addresses; merged with the former `docker` profile in December 2026). Sections: `paths` (`data_dir`,
`pdfs`, `zotero_db`), `remotes` (by name: ssh host, the checkout's directory there), `bundles` (keep), `devices` (CUDA_VISIBLE_DEVICES for
torch; an explicit environment variable wins), `llm` (which LLM each use takes, providers' settings), `llms` (the LLMs by name), `embed`,
`docling`, `docling_serve` and `vllm` (workstation only, read by the start scripts through `python -m libwalk_core.config shell <section>`), `server` (host,
port, optional basic auth when the variable in `password_env` is set), `mcp` (localhost by default), `zotero` (web API: metadata source, library, key variable,
collection names, include_secondary, projects_root, bookmarks_root, inbox_collection), `literature` (OpenAlex: address, key variable). `paths.pdfs` is the glob for the papers' files. Secrets never go into the files: `*_env` settings name environment
variables. `uv run --project core python -m libwalk_core.config` prints the merged settings.

Docker, for the app on the server (`app/compose.yml`, `app/Dockerfile`, built from the repository's root): one image
(1.3 GB, torch from the CPU index through app/uv.lock) and one container, `app`, whose two ports are published on
`UI_BIND` and `MCP_BIND` from the root `.env` (two containers, `ui` and `mcp`, until December 2026: each loaded bge-m3,
~2.3 GB apiece). The checkout's `data/` (with `data/curated/`) and `config/` are mounted (the Hugging Face cache is a Docker volume, `hf`), so the containers
see a pushed bundle and an edited list at once; containers run as `HOST_UID:HOST_GID` (UID itself is read-only in
bash and zsh). The pipeline has no container any more (it ran in one, with a vLLM service, until December 2026): it
runs on machines with uv.

## Running

```bash
# in pipeline/
./scripts/start_vllm_qwen.sh                                      # Qwen on [vllm] gpus (here GPU 2), port 8001
uv run lw run                                                     # steps 0-4 and 6 on new papers, then the bundle
uv run lw run --from 3 --pull workstation --push vps              # with a pull before and a push after
uv run lw pull workstation [curated work bundle]                  # from a remote (all three by default); lw push alike
uv run lw bundles [vps]                                           # the bundles here or there, the one in use marked
uv run lw step 1 --dry-run                                        # the new PDFs a run would convert
uv run lw step 3 --limit 20                                       # one step on its own
ZC_CONFIG=laptop uv run lw step 3                                 # with another profile (Qwen on OpenRouter)
uv run lw step 3c --draft                                         # a first topic tree
uv run lw step 6 --dry-run                                        # the topic tree as a Zotero collection
CUDA_VISIBLE_DEVICES="" uv run lw step 4                          # on CPU while Qwen fills GPU 2
uv run lw bundle                                                  # the bundle for a local app
# in app/
./run.sh                                                          # builds the UI, starts both servers below
(cd web && npm install && npm run build)                          # UI, after every change in web/
uv run libwalk-server                                             # UI on [server] host:port, MCP on [mcp] host:port/mcp
./run_dev.sh                                                      # UI with live reload on :5173, API from :8050 (no MCP server)
uv run libwalk-mcp --http                                         # the MCP server alone (its own copy of the model)
docker compose --env-file .env -f app/compose.yml up -d --build   # on the server, from the checkout (README.md)
# in each of core/, pipeline/, app/
uv run --with pytest pytest -q tests
```

The granite-docling server (`scripts/start_vllm.sh`, port 8000) and the Qwen server both claim most of
each GPU's memory, so they cannot run at the same time.

## Environment

- Workstation: 3x RTX A6000 (48 GB, Ampere), NVIDIA driver 550 (CUDA ≤ 12.4). **Shared with other
  users. Use only GPU 2** (the `workstation` profile: `devices.cuda_visible_devices = "2"`, Qwen with one replica on
  GPU 2); GPUs 0 and 1 belong to others. Never touch other users' processes. When Qwen fills GPU 2, run small
  embedding jobs on CPU (`CUDA_VISIBLE_DEVICES=""`).
- uv projects:
  - `core/`, `pipeline/`, `app/`: Python 3.14 (`.python-version`; >= 3.12). The pipeline's torch comes from the cu126
    index on Linux, the app's from the CPU index. Their locks started from the single project's lock, so versions
    did not move.
  - `pipeline/vllm_server/`: Python 3.13, vLLM 0.32 cu129 wheel, torch/torchaudio/torchcodec from the
    cu129 index. PyPI builds of those need CUDA 13. (Moving a venv breaks its scripts' absolute paths: after the
    move to `pipeline/`, its `.venv/bin` was rewritten with sed rather than reinstalled.)
- Node 24 (nvm) for the UI in `app/web/`; `app/web/dist` is built locally and not committed.
- Models: `ibm-granite/granite-docling-258M` (step 1), `Qwen/Qwen3.8-27B-FP8` served as
  `qwen3.8-27b` (steps 2 and 3), `BAAI/bge-m3` (steps 2 and 4).

## Gotchas

- vLLM needs `VLLM_USE_FLASHINFER_SAMPLER=0`: the FlashInfer JIT fails with the system nvcc 12.4.
- Qwen3.8 has hybrid linear-attention layers whose state caps `--max-num-seqs`. 128 works; the
  default 256 fails at startup. vLLM's metrics (`curl localhost:8001/metrics | grep cache_config_info`) show the KV
  cache's size in tokens (`kv_cache_size_tokens`, 159744 on GPU 2 at 0.85 memory utilization).
- Qwen thinking must be off (`enable_thinking: false`), or the answer comes back empty.
- Qwen3.8 writes tool calls in an XML format (`<tool_call><function=...><parameter=...>`): vLLM needs
  `--enable-auto-tool-choice --tool-call-parser qwen3_coder`, else a request with tools fails with 400.
- vLLM enforces the JSON schema but does not show it to the model. Field instructions must be in
  the prompt (step 3 builds them from the pydantic field descriptions).
- docling-serve: scale with `DOCLING_SERVE_ENG_LOC_NUM_WORKERS`, never `UVICORN_WORKERS`. Several
  uvicorn processes break async task polling (404s).
- docling VLM output needs `skip_special_tokens: false` (DocTags), and the client must request
  `vlm_pipeline_preset="default"` to pick up the custom vLLM preset.
- `pkill -f "vllm serve"` also matches the shell running it. Use `pkill -f "[v]llm serve"`.
- `uv add`/`uv remove` once deleted `nvidia/cudnn` from the venv while the package stayed registered
  (torch: `libcudnn.so.9: cannot open shared object file`). Fix: `uv sync` with
  `--reinstall-package=<pkg>` for every `nvidia-*` package.
- The steps' thread pools must not import `transformers` concurrently: its lazy imports race ("cannot import name
  'AutoTokenizer'"). `paper_text.tokenizer()` loads it under a lock.
- The official vLLM Docker image is built for CUDA 13 (driver >= 580), so on this workstation (driver 550) vLLM runs
  from `pipeline/vllm_server/` on the host.
- The MCP server over stdio must print nothing to stdout (it is the protocol): its messages go to stderr.
- bge-m3's repository has only `pytorch_model.bin`; after loading it, transformers also downloaded the Hub's safetensors
  conversion (`refs/pr/130`, another 2.27 GB per cache) without ever loading it. `config.py` sets
  `DISABLE_SAFETENSORS_CONVERSION=1` (December 2026); caches from before still hold that copy.
- Throughput on GPU 2 alone: step 3 ~5.5 h for the library (bound by long prompts), step 2 ~1.5 h
  (extraction ~1 h, merging and alias check the rest).

## Known issues

- 11 PDFs fail inside docling's VLM pipeline every time; retry them with `--pipeline standard`.
- Step 2 only reads the first 12k characters of each paper.
- A vocabulary rebuild is not incremental: new papers change the term clusters and thus most
  canonicalization batches, so `--rebuild` recomputes most of the vocabulary (~1.5 h on one GPU).
- UMAP layouts and cluster numbers change when papers are added, so saved clusters are not stable
  as the library grows. The consensus tree reduces but does not remove this.
