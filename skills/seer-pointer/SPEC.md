# Seer Pointer Specification

## Intent

Show a reader where to look in a screenshot. The agent finds the spots and the regions that must stay visible. The script does the placement and the drawing, so each result has the same look and the agent does not have to compute a layout.

## Scope

In scope:
- one PNG or JPEG image, with one or more spots to point at
- direct requests, and calls from other skills or instructions

Out of scope:
- how to capture, redact, or upload screenshots (see `pr-screenshots`)
- other annotations, such as arrows, boxes, or text
- general illustrations of the Seer

## Users And Trigger Context

- Primary users: Sentry employees who share screenshots in PRs, docs, changelogs, and reports.
- Common user requests: "make Seer point at the Refunded status", "add Seer to this screenshot", "annotate this screenshot with Seer".
- Should not trigger for: a screenshot request that does not mention Seer or pointing, or questions about the Seer product.

## Runtime Contract

- Required first actions: open the image, then pick the targets and the keep regions.
- Required outputs: the path of the new image, a note when its size changed, and one line for each hand that points.
- Non-negotiable constraints: do not write over the input unless the caller asks for it. Look at the output before you give it back.
- Expected bundled files loaded at runtime: `scripts/seer_point.py`, which reads `assets/parts/`.

## Source And Evidence Model

Authoritative sources:
- the first version of this skill: https://github.com/andreiborza/seer-pointer (it also has example images)
- the Seer art, which belongs to Sentry

Useful improvement sources:
- negative examples: images in which the Seer covers a label, an arm looks wrong, or a fingertip misses its target

Data that must not be stored:
- screenshots with customer data, private URLs, or credentials

## Reference Architecture

- `SKILL.md` contains: the steps, the options, the fixes for a bad result, and the final check.
- `scripts/` contains: `seer_point.py`, which finds the layout and draws the Seer. `uv` installs Pillow and NumPy.
- `assets/parts/` contains: the bodies, the hands, the arm textures, and `manifest.json` with the wrist and the fingertip of each part.

## Layout Rules Of The Script

- **Place.** The Seer goes to free space first (the page background, or padding), and the arms stay off text, when the arms do not become much longer. When there is no free space, the Seer can cover parts of the image that are not in a keep region. The Seer also goes a little to the side of its targets, so that each hand points down and to the side, not straight down, and no two hands that point lie on each other.
- **Body.** The eye looks to the side where more hands point. When as many hands point to the left as to the right and the body is above all its targets, the script uses the front view, where the eye looks down.
- **Arms.** The Seer always has at least 4 arms. It always gets one hand with a magnifier and one open hand, on opposite sides of the body. The magnifier goes to the side where more hands point. It goes to the other side only when it has no room there.
  - 1 target: the script adds one hand with a magnifier, one open hand, and one hand with a wand.
  - 2 or more targets: the script adds one hand with a magnifier and one open hand.
  - With 3 or more targets, the Seer has 4 hands or more without these two. Then a hand that has no room is left out (first the open hand), and the script prints a warning.
- **Open hand and wand.** The open hand has its palm up, beside the body. The hand with the wand holds the wand up beside the body, with sparkles at the tip.
- **Arm shape.** Each arm goes straight down out of the base and then turns to its hand. A long arm has waves.
- **Wrist.** An arm comes into its hand from behind. An arm that would turn sharply before its wrist (more than about 50 degrees) is drawn with wide bends and a straight forearm, when this makes no loop and does not make the arm much longer.
- **Room behind a hand.** When an arm still turns sharply at its wrist (a short arm then looks like a leg and a foot), the script adds room behind that hand on that side of the image and finds the place again. This run takes about twice as long. If the sharp turn stays, the script prints a warning.
- **Overlaps.** An arm and its hand are one layer, so an arm never goes under a hand and then comes out on top of it. The layer order hides as little of the hands as possible.
- **Image size.** All of the Seer is in the result. When a part of the Seer leaves the image, or when the Seer needs room behind a hand, the script makes the image larger on that side, fills the new space with the background color, and prints a note with the number of pixels.
- **Pose.** The same input gives the same result. `--seed <n>` gives a different pose for the added hands.

## Validation

- Lightweight validation: `uv run skills/skill-writer/scripts/quick_validate.py skills/seer-pointer`.
- Deeper validation: run the script with 1, 2, and 3 targets on real screenshots, and compare each result with the check list in `SKILL.md`.
- Acceptance gates: each fingertip touches its target, and no hand and no part of the body covers a keep region.

## Known Limitations

- Hands do not point up by more than 30 degrees, so a target near the top edge needs padding.
- Targets that are far from each other give long arms.
- The agent finds the coordinates by sight. A scaled view of a large image can move a target by some pixels.

## Maintenance Notes

- When to update `SKILL.md`: an option changes, or a real run shows a bad result that the steps do not prevent.
- When to update this file: a layout rule of the script changes.
- A new part needs an entry in `manifest.json`. The script loads each part in the manifest on each run.
