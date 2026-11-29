# Making the images and clips

The tool must do three things: make an image from a reference image, make an 8 second 9:16 clip, and take a first and a last frame. Credits and menus change, so check the price the tool shows before spending.

## Google Flow

Flow has no public interface for programs. It is driven through a browser or by hand. Settings used in testing: Nano Banana 2.1 for images, Veo 3.1 Fast for clips at 9:16, Frames mode, two takes. That was 0 credits per image and 40 credits per clip.

- Check that Agent mode is off before generating. The prompt pill should say the model you expect.
- Video mode has Frames and Ingredients. Use Frames.
- The window height changes while you work, so positions move, and a click at an old position can open an image's page. Do not click by position. In page script, click the button whose text is exactly `Add to prompt`, `Start` or `End`, and focus the visible text box before typing. Click the `Add ingredients` and `Start generation` buttons by the element references your browser tool gives you.
- The picker moves recently used items to the top. Type the image's title in its search box, then check the large preview before pressing Add to prompt.
- Confirm the reference thumbnail is on the prompt box before pressing generate. If the Add click missed, the image is made with no reference.
- A browser action that waits longer than about 40 seconds can time out. Split long waits. After any timeout look at the grid first, so you do not pay twice.
- A batch's Download icon on the right of the grid saves both takes as one zip. That zip goes straight into `ingest`.
- A clip takes 90 seconds or so. You can queue the next one while one renders.

## Any other tool

Hand over `prompts.md` as it is. If the tool has no last-frame option, use the first frame and expect more retries on `open`, `unfold` and `zip`, which depend on it most.
