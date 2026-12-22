---
name: seer-pointer
description: Put the Seer mascot on a screenshot so that its hands point at one or more spots. Use when asked to annotate a screenshot with Seer, to make Seer point at something in an image, or to show a reader where to look in a screenshot. Also use when another skill or instruction refers to the seer-pointer skill.
---

# Seer pointer

The script `scripts/seer_point.py` draws the Seer mascot on a screenshot. Each target gets a hand, and the fingertip of that hand touches the target. A drawn arm connects each hand to the body.

It needs [uv](https://docs.astral.sh/uv/). The script installs its own dependencies (Pillow, NumPy) on the first run.

## Input

The caller is a person, or another skill or instruction that refers to this skill.

- **An image.** The path of a screenshot (PNG or JPEG).
- **What to point at, in words.** For example "the Refunded status" or "the two values that changed". The caller does not have to give coordinates: you find them in steps 1 and 2. If the caller gives coordinates or regions, use them.
- **No target named.** Pick the things in the image that matter most for the request in progress, 1 to 3 of them. Tell the caller which ones you picked.

## Output

- The path of the new image. By default, write a new file next to the input (`<name>-seer.png`). Write over the input only when the caller asks for it.
- The new image can be larger than the input: the script adds space when the Seer needs it. Tell the caller when the size changed.
- One line for each hand that points: what it points at.
- If you cannot place the Seer (there is nothing to point at, or there is no room and padding does not help), say so and give back the image with no change.

## Steps

1. **Look at the image.** Open the screenshot with Read. Find each spot that the reader must see. Use one target for each spot.
2. **Pick each target.** A target is a point in the pixels of the image file (`x,y`, with `0,0` at the top left). If your view of the image is scaled down, get the size of the file and scale your coordinates up. Put it just beside the text or the element, on the free side, so the fingertip touches it and covers nothing. For a row in a table, a few pixels after the end of the text is a good point.
3. **Mark the keep regions.** `--keep x0,y0,x1,y1` marks a region that the reader must see: the text or the element at the target. The body and the hands never cover a keep region, and the arms stay off it when they can. Use one `--keep` for each region. Also keep the labels that a reader needs to understand the target, for example the header of the column and the name of the row. Do not mark a row or a line only because it is next to a target. Each keep region takes room from the hands and the arms, and a keep region directly under a target stops a hand that points straight to the side.
4. **Run the script** from the directory of this skill. Use absolute paths for the images.

   ```bash
   uv run scripts/seer_point.py --in /path/to/shot.png --out /path/to/shot-seer.png \
     --target <x>,<y> [--target <x>,<y> ...] \
     --keep <x0>,<y0>,<x1>,<y1> [--keep ...]
   ```

   `--in` and `--out` can be the same file.
5. **Check the result.** Open the output with Read and compare it with the list below. If something is wrong, change the options and run the script again.

## Example

Request: "Make Seer point at the Refunded status in orders.png."

The text "Refunded" is at `596,150` to `664,178`, and the header of its column is at `596,66` to `652,90`. The target is a few pixels after the end of the text:

```bash
uv run scripts/seer_point.py --in /path/to/orders.png --out /path/to/orders-seer.png \
  --target 672,164 --keep 596,150,664,178 --keep 596,66,652,90
```

Answer: the path of `orders-seer.png`, the new size if it changed, and "The hand points at the Refunded status."

## What to expect

- The Seer always has at least 4 arms. The hands that do not point hold a magnifier or a wand, or are open.
- The Seer goes to free space first. When there is none, it can cover parts of the image that are not in a keep region.
- The script makes the image larger when the Seer needs room, and prints a note with the number of pixels.
- The script prints a warning when a hand has no room, an arm is long, or an arm turns sharply. Read the warnings before you check the image.
- The same input gives the same result.

## Options

| Option | Use |
| --- | --- |
| `--target X,Y` | A point for a fingertip. Repeat it for more targets. |
| `--keep X0,Y0,X1,Y1` | A region that the Seer must not cover. Repeat it for more regions. |
| `--pad-left`, `--pad-right`, `--pad-top`, `--pad-bottom` `PX` | Add free space on one side of the image. Targets and keep regions stay in the pixels of the input image. |
| `--no-expand` | Keep the size of the image. The script then only prints a warning when a part of the Seer leaves the image, and it does not add room behind a hand. |
| `--seed N` | Another random pose for the added hands. |
| `--body-size PX` | Width of the body. The default is 30% of the image height (padding does not count), held between 100 and 140 px. |
| `--body CX,CY` | Put the center of the body at this point. The default is `auto`. |
| `--angle DEG` | Direction of the hand for a target (0 is right, 90 is down). One value for each target, in the order of the targets. |
| `--extras auto\|none\|open,magnifier,wand` | Set the added hands by hand: a list of `open`, `magnifier`, and `wand`. `none` adds no hands. |

## When there is no room

- If the image has no free space near the targets, add padding. About 1.5 times the body width is sufficient.
- The hands point down or to the side. They do not point up by more than 30 degrees. So free space above or beside a target helps most: add the padding at the top, the left, or the right, on the side nearest to the targets. Padding at the bottom helps when the targets are in the lower part of the image: the Seer can then sit beside the targets and point straight to the side.
- If the script stops with a message that there is no room (for a hand, for the body, or for the added hands), add padding or use a larger capture.
- If a part of the Seer leaves the image, you do not have to add padding: the script makes the image larger on that side. Add padding yourself when you want the Seer in a different place.

## When an arm is long or lies on a keep region

- An arm that points must be short. The script prints a warning when such an arm is longer than 3 body widths.
- Do not use `--body` to move the Seer away from its targets. A Seer near its targets that covers a little of the other UI is better than a far Seer with long arms.
- First remove the keep regions that are not necessary. Then try another `--seed`. Then add padding near the targets.
- When the targets are far from each other, a long arm is correct. If it looks wrong, make one image for each target.

## Check the result

- Each fingertip touches its target.
- No hand and no part of the body covers a keep region.
- The Seer does not cover a label that the reader needs to understand a target. If it does, add a keep region for that label and run the script again.
- Each arm is one smooth piece and joins its hand with no visible line.
- No arm goes across the body.
- No arm turns sharply at its wrist (a short arm then looks like a leg and a foot). If the script prints a warning about a sharp turn, add padding on the side behind that hand, or remove `--no-expand` and `--body`.
- The Seer has one magnifier and one open hand, on opposite sides of the body. The magnifier is on the side where more hands point, unless it has no room there. If the script prints a warning that one has no room, add padding next to the body.
- No arm that points is longer than about 3 body widths, unless the targets are far from each other.
- It is clear at once which hands point. The added hands are close to the body on short arms.
- All of the Seer is inside the image: the body, each hand, and each arm.
- Where two limbs overlap, no hand is cut by the arm of the other limb.

If an added hand lies on a pointing arm or the pose looks stiff, try another `--seed` or more padding. Use `--body`, `--angle`, and `--body-size` only when the automatic result is wrong, and keep a `--body` place near the automatic place.
