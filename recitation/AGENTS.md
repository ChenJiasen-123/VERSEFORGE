# Approved recitation baseline

- The only default voice is `xiamu-poetry` in `configs/voice.json`, using IndexTTS-2.5 and the bundled low/high references of the same speaker.
- The approved performance is `audio/jianggan-approved.wav`. Its four native takes, reference clips, model/source locks, and pitch measurements are the reproducibility baseline.
- Generate new performances natively with `scripts/synthesize.py`. Keep approved takes intact. Default postprocessing is constant gain and inter-line silence only; do not reintroduce pitch shifting, word splicing, uniform slow-motion, or PSOLA experiments as the production path.
- Expressive reference clips are separate from the fixed speaker references. A prose `role` explains the intent; it is not an instruction the current model directly executes. Do not claim exact word-level pitch or timing control.
- Full teaching audio is explicitly requested and belongs in Git LFS under `teaching/`. Keep runtime references small and available without LFS. Models, vendor trees, environments, caches and trial audio remain ignored.
- Preserve unrelated text-Agent work. Do not commit credentials. Do not operate or deploy to the robot as part of recitation maintenance.
- Verify asset hashes, approved-take replay, affected unit tests and a real native synthesis when changing the runtime. Document the actual platform tested.
- The user no longer uses web interfaces. Keep CLI and Python model calls; do not add frontend assets, HTTP servers or web-service deployment templates unless requested.
