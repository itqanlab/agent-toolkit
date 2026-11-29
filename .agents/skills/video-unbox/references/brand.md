# The brand file

Optional. Without it the film has no intro or end card. The host project owns this file and passes it with `--brand`.

```json
{
  "logo": "assets/logo.png",
  "slogan": ["FIRST LINE", "SECOND LINE."],
  "accent": "#A3161D",
  "background": "#FFFFFF",
  "ink": "#000000",
  "qr": "assets/qr.svg"
}
```

| Field | Meaning |
|---|---|
| `logo` | Path relative to the brand file. A transparent PNG works best |
| `slogan` | One or two lines. The second is drawn in the accent color. Latin text only, because the card font has no other scripts |
| `accent`, `background`, `ink` | Card colors |
| `qr` | Optional. An image of a QR code, shown on the end card |

Files are copied into the run when it is created, so changing the brand file later does not change a run.
