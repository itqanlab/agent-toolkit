# What to check

Every fault below happened in a real run. Check each take frame by frame, at 2 frames a second or more, with frames at least 320 pixels wide. Faults that are obvious at full size vanish in small thumbnails.

For every action, ask: could real hands do this to real cloth?

## Images

- Every logo is on the same side as in the photo, with the same words and the same number of stars.
- Small text under a logo is often wrong. Zoom in. If it stays wrong, tell the user.
- The hang tag is gone.
- `folded` is flat and thin, with the top of the product intact. If it looks like a sleeveless vest, redo it.
- `bagged` has an open top with the top of the product sticking out, and a closed bottom edge.
- `zip-open` has a slider on the chest, a V above it and a closed zip below it.
- The colors of the sleeves and cuffs match the photo. Models like to invent contrast cuffs.

## Clips

| Look for | Fix |
|---|---|
| A third hand, or more than five fingers | Use the other take, or cut those seconds out |
| A face, head or body entering the frame | Cut those seconds out |
| Hands wearing the product's own sleeves | Use the other take. The prompt asks for bare forearms |
| The plastic vanishes, or slides out from under a hand | Use the other take |
| The product hangs in the air in a shape cloth cannot take | Cut those seconds out and jump from the lift to the landing |
| Hands look like different people from clip to clip | Remake the odd one out. The prompt describes the same hands every time, but clips are made separately |
| A lining or fabric changes color | Use the other take, or remake the clip |
| The product swells, shrinks or changes shape | Use the other take, or remake the clip |
| Sleeves appear from nowhere, or lose a color halfway | Cut those seconds out. A jump cut is fine here |
| The zip slider goes back up, or the product flies open | Remake the clip. Do not cut around it |
| A new seam appears | Remake the clip |
| A logo changes or swims while still | Remake the clip. Blur during fast movement is acceptable |
| Sleeves shorter than in the master, often in the last second | Keep those seconds out. If it is the end of `wide`, use `--hold unfold` |
| The slider ends lower than in the last frame | Stop the first range before the slider passes that point, so the jump to the end does not move it back |

## Final film

- Read `final-sheet.jpg` from start to end.
- The zoom jumps at the end hold the last frame of the clip. It must have no hands in it.
- Look at each join between clips.
- Someone must listen to it. An agent can measure loudness and read a transcript, but it cannot hear whether the mix is right.
