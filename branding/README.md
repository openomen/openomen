# OpenOMEN branding

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="openomen-logo-dark.svg">
  <img src="openomen-logo-light.svg" alt="OpenOMEN" width="360">
</picture>

## The mark

A cut-corner **O** whose top wall is opened by a red slash. The cuts are the
chamfer the desktop app uses on its instrument panels, the slash is the
slanted bar from its top bar, and together they read as a power button.

The geometry lives in [`src/openomen/gui/brand.py`](../src/openomen/gui/brand.py).
The app paints it from there, and every file in this folder is generated from
it, so change the shape in `brand.py` and rebuild instead of editing SVGs:

```bash
nix-shell --run 'QT_QPA_PLATFORM=offscreen python branding/build.py'
```

Any Python with PySide6 works too. The build also writes the app icon to
`src/openomen/gui/icons/openomen-desktop.{svg,png}`.

## Files

| File | Use |
| --- | --- |
| `openomen-logo-dark.svg` / `.png` | Mark + wordmark on dark backgrounds |
| `openomen-logo-light.svg` / `.png` | Mark + wordmark on light backgrounds |
| `openomen-mark-dark.svg` / `.png` | Mark alone, on dark backgrounds (avatars, favicons) |
| `openomen-mark-light.svg` | Mark alone, on light backgrounds |
| `openomen-icon-512.png` | App icon at 512 px (store listings, the website) |
| `social-preview.png` | GitHub social preview, 1280 × 640 |

The wordmark is set in Chakra Petch Bold and converted to outlines, so it
looks the same where the font isn't installed.

## Colors

| | Hex | Used for |
| --- | --- | --- |
| Black | `#000000` | Backgrounds |
| Gunmetal | `#16171A` | Raised areas, the icon tile, ink on light backgrounds |
| Etch | `#2C2D32` | Hairlines, the icon's edge |
| Steel | `#A2A4AC` | Secondary text |
| White | `#F2F2F0` | The O and the wordmark on dark backgrounds |
| Red | `#E4002B` | The slash. The only accent color |

## Type

- **Chakra Petch** (SemiBold, Bold) for the wordmark, headings and numbers.
- **Barlow** (Regular, Medium, SemiBold) for everything else.

Both are under the SIL Open Font License and ship with the app in
`src/openomen/gui/fonts`.

## Using the mark

- Keep the slash red. On a red background, use the dark version instead of recoloring it.
- Don't rotate, outline or add effects to it, and don't put it in a circle.
- Leave clear space around the mark of at least the slash's width.
- Write the name as **OpenOMEN**, one word.

OpenOMEN isn't affiliated with HP Inc. "OMEN" and "Victus" are HP trademarks;
don't combine the OpenOMEN mark with HP's logos.
