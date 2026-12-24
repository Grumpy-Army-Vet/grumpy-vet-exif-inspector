# CLAUDE.md

Briefing for Claude (and any other helper) working on this repo. Read it first.

## What this is

**Grumpy Vet EXIF Inspector**: a Python/Tkinter desktop app for bird photographers.
Open a photo and it shows the EXIF, grades the shot 1 to 10 (YOLO11 finds the bird;
pyiqa LAION-aesthetic and TOPIQ score it), names the bird (BioCLIP 2), saves the
results into the photo, writes a caption for bird groups, and keeps notes per outing.
Owner: Phil, credited as **"Grumpy Army Vet."** MIT license.

## Files

- `exif_inspector.py` is the whole app (one file). `VERSION` near the top shows in the title bar.
- `install_grader.sh` / `uninstall_grader.sh`: Linux (Zorin, Mint) and Mac.
- `install_windows.cmd` / `uninstall_windows.cmd` start `install_grader.ps1` / `uninstall_grader.ps1` on Windows.
- `README.md` is written in Phil's plain, "shoulder to shoulder" pastoral voice. Keep that tone.
- `screenshots/` holds the images used in the README.

## Where things live on a user's machine

- App copy that the desktop/Dock/Start-menu launcher runs: `~/GrumpyVetEXIF/exif_inspector.py`.
  **Updating the git folder is not enough**: copy the file there (or re-run the installer).
- Python environment: `~/venvs/exif-grader` (CPU PyTorch on Linux/Windows, MPS on the Mac).
- Models and caches: `~/.exif-grader` (YOLO weights, birds-only BioCLIP cache, ExifTool config),
  plus torch hub / CLIP / Hugging Face caches. The uninstallers remove all of it, never photos.
- Errors from a launcher start go to `last-run.log` in the app folder.

## Decisions already made (don't revisit without Phil)

- **JPEG-first.** Phil exports JPEGs from Lightroom CC; NEFs are his masters and are never touched.
  No raw (NEF) processing; TIFF is low priority.
- **Grade stays 1 to 10**, not stars. Bird names are **common name + Latin name**.
- **Save to Photo** writes four XMP fields in the app's own `GrumpyVet` namespace:
  `Grade`, `Bird`, `Latin`, `Raw` (via ExifTool, with a config the app writes to `~/.exif-grader`).
  Writes are lossless (`-overwrite_original -P`), with **no ExifTool backup files**: Phil keeps two backups.
  Older photos have a one-line `UserComment` ("Grade: ...; Bird: ...; Latin: ...; Raw: ...");
  the app still reads it and converts it on the next save.
- The **raw file name** is entered by Phil (pasted from Lightroom); the app may *suggest* one from the
  outing's `NEF` folder but never insists.
- Outing folders look like `Place MM-DD-YYYY/` with `NEF/`, `JPEG/`, `POST PROCESS/` inside.
  Captions take the place and date from that name; notes files live in the outing folder.
- Low-memory machines (under `LOW_MEMORY_GB`) run each AI job in a separate worker process;
  grading uses `IQA_SIZE` px input. These came from real out-of-memory crashes on a 7 GB box.

## How Phil works (follow this)

1. **Branch → PR → Phil reviews and merges.** Never commit to `main`, never merge, never force-push.
2. **Before pushing more to a branch, check its PR is still open.** (Once a PR was merged and later
   fixes were pushed to the closed branch; they never reached main.)
3. **Bump `VERSION`** with every change, so Phil can confirm which copy is running.
4. Commits are authored as Grumpy-Army-Vet (copy the author from existing commits).
5. Phil QAs on real hardware: Zorin and Mint (Linux), Mac Studio M5 Max, and a Windows 11 VM.
   Say plainly what was and wasn't tested, and give him the exact commands to try a branch.
6. Keep answers direct and practical. Phil is a retired field engineer and QA man: he will find
   the bugs, and he expects mistakes to be owned plainly.

## Testing without Phil's machines

- The UI runs under a virtual display: `Xvfb :99 &` then `DISPLAY=:99 python3 ...`, driving the
  app's methods directly (patch `filedialog`/`messagebox` to skip dialogs).
- Check Save to Photo with real ExifTool (`exiftool photo.jpg`) and confirm pixels are unchanged.
- Build small test photos with Pillow (EXIF via `Image.Exif()` and `get_ifd(0x8769)`); a mock outing
  folder with `NEF/`, `JPEG/`, `POST PROCESS/` covers the raw-name and caption logic.
- The AI models aren't needed for most UI work; grading/ID need the full environment.

## Backlog (Phil decides the order)

Regional bird list (stop foreign look-alikes, e.g. "Eastern Osprey"); batch grading of
`POST PROCESS` folders with a dry-run CSV; Denoise/grain calibration of the sharpness and noise
scores; small-aperture (f/16+) diffraction note; installer shouldn't overwrite a custom `icon.png`;
Mac Dock icon polish.
