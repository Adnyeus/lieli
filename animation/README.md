# Lieli product animation (Blender 5.3, EEVEE)

The 50-second product video in [`media/video/Lieli_product.mp4`](../media/video/Lieli_product.mp4) is built entirely by
[`lieli_animation.py`](lieli_animation.py): studio, cameras, exploded assembly, callouts, LED ring and OLED eyes,
colour montage, the logo that sketches itself, and the sound mix.

| File | What it is |
|---|---|
| `lieli_animation.py` | Builds the whole scene in Blender 5.3. Settings are in the CONFIG block at the top. |
| `logo_strokes.json` | Outlines of the Loculie logo (from `LoculieB.svg`), used for the draw-on effect |
| `loculie_logo.png` | Full-colour logo for the intro and outro |
| `voiceover_timed.wav` | ElevenLabs narration, cut at each pause and re-spaced to match the shots |
| `preview_frames.jpg` | Test frames |
| `INSTRUCTIONS.txt` | Step-by-step guide: setup, rendering, adding music, making the final MP4 |

Also needed, not in this folder: the full assembly `assembley_final.glb` (from the CAD model) and, optionally,
a background track saved as `music.mp3`.

**Quick start:** put everything in one folder, save a new `.blend` there, run the script from the Scripting tab,
then Render Animation (PNG frames). Set `FINAL_VIDEO = True`, run the script again and render once more to join the
frames, voice and music into `Lieli_final.mp4`. Rendering takes about 1.5 to 2.5 hours on an NVIDIA T1200.

Voice: ElevenLabs.
