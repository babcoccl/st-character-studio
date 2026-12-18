# Character Studio

A local FastAPI + React workbench for Option-A SillyTavern V2/V3 cards, ComfyUI datasets and OpenAI-compatible roleplay evaluation. Requires Python 3.11+ and Node.js 20.19+ with npm. Use a single server process per workspace.

## Windows 11 and PowerShell 5.1

From the extracted or cloned repository, try the isolated demo first.

```powershell
powershell.exe -ExecutionPolicy Bypass -File .\start.ps1 -Mock
```

Open http://127.0.0.1:8787. The launcher creates a virtual environment, installs dependencies, builds the UI and starts Uvicorn. Stop with Ctrl+C. Use `-Dev -Mock` for the Vite frontend at http://127.0.0.1:5173 with the API proxied to Uvicorn.

For live use, copy the defaults once, review paths, endpoints and server port, then launch.

```powershell
Copy-Item .env.example .env
notepad .env
powershell.exe -ExecutionPolicy Bypass -File .\start.ps1
```

## Linux / macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
MOCK_EXTERNAL=1 .venv/bin/python backend/serve.py
```

For live use, copy `.env.example` to `.env`, set absolute native paths and run `.venv/bin/python backend/serve.py` from the repository root.

## Workspace

- Environment variables override .env values. Settings saves path, ComfyUI and provider overrides in studio.config.json. Saved values take precedence on restart. Keys are stored locally in this ignored file and masked in the settings response. A blank key keeps the existing one for the same profile URL. Keep this unauthenticated app bound to loopback.
- Fresh installations route passes 1–3 to the Devin CLI example. Pass 4, playtesting, grading and fallback use the configured llama.cpp server. Phase 1 installations retain their existing creative, simulation and grading profiles. The first saved profile handles refinement and fallback. Select the CLI in Settings → Task routing to switch an existing installation.
- Mock mode redirects files to STUDIO_DATA_DIR/mock, seeds three fictional adult characters and six sample frames on first start, reads fixture rules, and simulates both services. Move the mock directory aside with the server stopped for a fresh demo.
- The canonical file is CARDS_DIR/&lt;Name&gt;.json. Use the filename stem as the API character identifier. Dataset directories use lowercase names with spaces replaced by underscores. Save JSON updates the visual prompt and preserves extension fields. Sync replaces only chara and ccv3 PNG text chunks. Upload or promote an avatar before syncing a blank card. Duplicate creates a separate card and avatar filename.
- The editor checks unsaved edits. Use the lint status button for details. The ethnicity and roster checks use text heuristics. Raw JSON shows the whole card. The drafter allows editing cumulative JSON between passes. Without a portrait preview the final draft gets a plain placeholder PNG.
- The API reference is at http://127.0.0.1:8787/docs. Background job status lives in memory for the current process. Cards, frames, captions, trash and grade reports persist across restarts.

## Providers and drafting

Settings → LLM providers supports OpenAI-compatible HTTP servers and local CLI programs. Check the example executable, model and arguments against your installed CLI, then use **Test provider** for a strict JSON echo. Mock mode simulates this check. Live CLI providers run with your user permissions. Use a trusted executable with a non-interactive text-only mode, one argument per row and no shell quoting. On Windows, point to the native executable or an interpreter with the script as its first argument. Batch shims require a shell.

- `prompt_file` writes a temporary UTF-8 prompt, substitutes `{prompt_file}` once and removes the file after execution. Prefer this mode for long prompts on Windows.
- `stdin` pipes the prompt to standard input. For short inline prompts, `arg` replaces `{prompt}` once.
- A failed CLI call can retry once on a different fallback provider. The drafter displays the reason and total latency. Selected providers receive the task context, which can include roster traits, the full draft, taste rules or transcripts. API keys and environment overrides are stored in the local configuration. Blank values retain existing secrets for the same provider and endpoint or executable.

Edit the six pools in Settings or in `STUDIO_DATA_DIR/concept_pools.json` after the first roll. Lock traits to keep them across rolls. The palette weights favor less common hair and eye combinations. Add a twist and pitch three concepts. The provider selector applies to the indicated pass. **Deep refinement** and **Local Gemma-4 Refine** review the current editable card. Select sections and propose changes, then review each field before applying. Save separately to write the card.

## ComfyUI and training

The built-in graph uses Z-Image-Turbo, a Lumina2 CLIP loader, AuraFlow sampling, UltralyticsDetectorProvider and FaceDetailer (Impact Pack and subpack). Set the diffusion model, encoder, VAE and detector filenames in Settings to match the installation. Stage 1 also expects ReActorFaceSwap, inswapper_128.onnx and codeformer-v0.1.0.pth. It uploads the saved avatar as the face reference. Fix black frames retries a black result once with face swapping bypassed. Stage 2 expects the trained stage-1 LoRA and optionally accepts a second style or anatomy LoRA. Graph node inputs follow the handoff description. Check custom-node versions and filenames with a single live frame first.

Generate 1–24 frames. Batch generation starts at 000 and replaces corresponding images and captions. Click a frame to open the lightbox. Use left/right arrows to move, D or Delete to trash the pair, Z to restore, R to reroll that frame with a new seed, and Escape to close. Use Save caption before moving on. Reroll preserves the existing caption. Undo refuses to overwrite another file with the same name.

Stage 1 writes a 900-step training config next to the dataset. Prune to a 60–70% stage-1 share, then merge. Merge includes every kept pair, prefixes names with s1_ and s2_, and writes a 1,000-step Z-Image config at 0.00012 learning rate. Previous merged folders are retained under .previous-* alongside the datasets. Replace user@ubuntu in the displayed transfer commands with your SSH destination. They assume AI Toolkit at ~/ai-toolkit with datasets and config subdirectories, its Python environment active, and access to the Tongyi-MAI model and Ostris training adapter.

## Grading

Choose a greeting and an editable test persona. A batch uses each character's first greeting. Runs default to eight turns with four two-turn pacing stages. The simulator uses the latest five messages for lore keyword matches, the card's repertoire with a tier-deck fallback and silent directions. The judge requires OpenAI-compatible strict JSON Schema support. Rules match global, tag/genre and character scopes. The craft score averages the model score and a deterministic score for opening diversity, echoes, length and label leaks. Voice, pacing, initiative, craft and taste carry 25%, 25%, 20%, 15% and 15%. Click a leaderboard row to inspect the transcript, compare runs or re-run the scenario after editing. Reports live in STUDIO_DATA_DIR/grader_runs.

## Offline verification

After installation and a frontend build, run from the root. Playwright needs a Chromium installation once. Set CHROME_PATH to an existing executable to use it instead of downloading Chromium.

```powershell
$env:MOCK_EXTERNAL = '1'
.\.venv\Scripts\python.exe -m pytest backend -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
.\frontend\node_modules\.bin\playwright.cmd install chromium
npm.cmd --prefix frontend run e2e
```

```sh
MOCK_EXTERNAL=1 .venv/bin/python -m pytest backend -q
npm --prefix frontend test
npm --prefix frontend run build
frontend/node_modules/.bin/playwright install chromium
npm --prefix frontend run e2e
```

Playwright starts its own isolated server on port 18787. The mock tests cover application behavior, graph assembly and serialization. Live GPU rendering, model quality, SillyTavern integration and training require the target installations.
