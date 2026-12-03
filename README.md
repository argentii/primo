# Primo

Cable labels for the Brother PT-E550W. Primo turns an AV signal-flow schematic into printed cable labels. Open the PDF (for example a Lucidchart export), check the cable list it finds, adjust how the labels look, and print them over Wi-Fi or USB. You can also type one-off labels by hand.

It runs the same way on macOS, Windows and Linux: a small Python server plus a web page in your browser, talking straight to the printer on TCP port 9100. No Brother driver or P-touch Editor needed.

- [Install](#install)
- [Run](#run)
- [Connect the printer](#connect-the-printer)
- [Using the app](#using-the-app)
- [Presets](#presets)
- [Label settings](#label-settings)
- [Fonts](#fonts)
- [Print quality](#print-quality)
- [Limitations](#limitations)
- [Development](#development)

## Install

You need **Python 3.11 or newer**. On macOS and Linux the command is `python3` (plain `python` usually doesn't exist until you activate the environment below). Check your version with `python3 --version`. On macOS, if it's older than 3.11, install a newer one with `brew install python@3.12` or from python.org.

Get the code and go into its folder:

```sh
git clone https://github.com/argentii/primo.git
cd primo
```

`git clone` downloads the repository into a new folder named `primo`. If you already have the code, just go to its top folder instead: the one with `requirements.txt` in it, not the `labelapp` package folder inside it.

Then set up Python:

```sh
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

- `python3 -m venv .venv`: `-m venv` runs Python's built-in environment tool, which creates an isolated environment in a folder named `.venv`, so these packages don't touch the rest of your system.
- `source .venv/bin/activate` (on Windows, `.venv\Scripts\activate`) switches this terminal to that environment. Do this again each time you open a new terminal.
- `pip install -r requirements.txt`: `-r` tells pip to install every package listed in that file. The file pins the exact version of every package, with checksums, so pip installs exactly those files and stops if anything doesn't match.

## Run

```sh
source .venv/bin/activate          # if this terminal isn't already using it
python -m labelapp
```

`-m` runs the `labelapp` package (Primo's code keeps that name) as a program. It starts the server and opens http://localhost:8000 in your browser. Press **Ctrl+C** in the terminal to stop it.

After you update the app's files, stop it with Ctrl+C, start it again, and reload the page.

Options for `python -m labelapp`:

| Flag | What it does |
|---|---|
| `--port 8080` | Serve the page on a different port (default 8000). |
| `--host 0.0.0.0` | Listen on every network interface, so other computers on your network can open the page. Primo has no login, so this mode requires an access code: a fresh random one is printed in the terminal at start-up, as part of the address to open (`http://<this-computer's-IP>:8000/?code=…`). The default, `127.0.0.1`, only allows this computer and needs no code. |
| `--no-browser` | Don't open a browser tab on start (useful on a server or Raspberry Pi). |

## Connect the printer

**Wi-Fi (recommended):**

1. Connect the PT-E550W to your Wi-Fi network from the printer's menu or with Brother's setup tool, and note its IP address. Reserving that address in your router keeps it from changing.
2. In the app, type the IP into **Printer address** and press **Test**. Primo connects and asks the printer for its status: the tape loaded and its width, and any problem such as no tape or the cover open. ✓ means it's ready; ✕ means it isn't, and the message says why. If the printer accepts the connection but doesn't report its status (some do this over Wi-Fi), Test says so and printing still works; Primo just can't check the tape first.

Before every print, Primo asks for the status again and stops with the printer's reason if it has no tape, the tape ran out, the cover is open, or the loaded tape isn't the width the labels were drawn for. It also refuses to send labels to a device that answers but isn't a Brother P-touch (useful on a network where the saved address now belongs to something else).

**USB:** type `usb` as the printer address. This needs libusb:

- macOS: `brew install libusb`
- Windows: the printer usually needs the WinUSB driver, installed with Zadig.
- Linux: add a udev rule for vendor `04f9`, product `2060` so your user can open the device.

## Using the app

The page has two modes, chosen at the top: **Cables from schematic** and **Quick label**.

### Cables from schematic

1. **Open a schematic.** Click the drop area or drag a PDF onto it. It needs a vector PDF exported from the drawing tool; scans and "print to image" PDFs won't work. You can also start with a blank list and add cables by hand.
2. **Check the cable list.** Each row is one cable. You can edit any cell, untick a cable to skip it, remove it, or add one with **Add cable**.
   - **Label text** is what prints. **Copies** sets how many of that cable's labels to print; blank means the preset's number (2 by default, one per end).
   - **Preset** shows which preset styles the cable. "Auto" means it was matched by its name (see [Presets](#presets)); pick another to override it for that cable.
   - Rows with a yellow note need a look: a name without a port, the same endpoint spelled two ways, a label sitting on a wire crossing, or more than one length note on one wire. **Needs review** shows only those.
   - **Filter cables** narrows the list. **Select all** and **None** tick or untick every cable shown.
   - **Export CSV** saves the list as a spreadsheet.
   - The table fades at an edge when there's more to scroll that way.
3. **Check the preview.** Click a row to preview that cable's label at its true shape, with each printed dot shown. **Show all** previews every selected label. **Move to cable list** puts the preview above the table so you can see it while changing settings (**Move back to sidebar** returns it). Notes under the preview say when text was shrunk, wrapped or sized to fit, and warnings say when something would be cut off.
4. **Adjust the look** in the **Presets** card (see [Label settings](#label-settings)).
5. **Print.** In the **Print** card:
   - **What to print**: every selected cable, or only the cables using one preset.
   - The summary lists how many labels each preset will print and on what tape.
   - **Print labels** sends them. **Download print job (.bin) instead** saves the exact bytes the printer would receive; you can send that file later with `nc <printer-IP> 9100 < labels.bin` (`nc`, netcat, opens a connection to the printer on port 9100, and `<` feeds it the file; if it doesn't exit after printing, press Ctrl+C).

### How the schematic is read

- **Cable names**: text shaped like `SRC.PORT-DST.PORT`, for example `SW1.HDMIOUT2-MONITOR.HDMI`.
- **Cable type**: from the wire's color, using the drawing's own cable color key when it has one.
- **Length and media**: notes like `(10ft UTP)` sitting on the same wire.

It follows the actual drawn wires (text placed on a line in Lucidchart sits in a gap in that line), so a note is attached to the wire it's on, not just to whatever text is nearby.

### Quick label

For a one-off label typed by hand, as if you were using the printer's keyboard.

- **Text** prints exactly as typed. Enter starts a new line. Blank lines count: a blank line at the end nudges the text up, one at the start nudges it down. Dashes don't split lines here.
- **Start from preset** loads a preset's settings. Changes you make in this form only affect this label; **Save these settings as a new preset** keeps them, and **Reset to the preset's settings** undoes them.
- Set **Copies** and press **Print label**. Margin, cutting and resolution come from the Default preset.
- Your last quick label (text and settings) is remembered in this browser.

## Presets

The **Presets** card holds your saved label styles, one tab per preset.

- **Default** applies to every cable that no other preset matches.
- Other presets store only what they change from Default, so a change to Default (a new font, say) carries through to them. Their changes show as chips; press × on a chip to go back to Default's value.
- A preset applies automatically to cables whose From or To end starts with one of its prefixes (**Use for cables with an end starting with**). Spaces and case are ignored, so `USER` matches both `USER HDMI` and `USERHDMI`.
- Feed margin, cutting and resolution apply to a whole print job, so only Default sets them.
- A preset can use a different tape from Default. One print job can only use one tape, so in that case print one preset at a time with **What to print** and swap the cassette between runs.
- **Reset Default to factory settings** puts Default back the way it shipped.

Presets are saved in `presets.json`, created on first run from `presets.default.json`. To start completely over, delete `presets.json`. When the app is updated it upgrades an older `presets.json` automatically and keeps the old one as `presets.backup-vN.json`.

Included presets:

- **Default (cable wraps)**: label type Cable Wrap, 6 pt Liberation Sans Narrow Bold on 18 mm tape. The label breaks after its first dash (keeping the dash), the text is turned 90° counter-clockwise so each line runs across the tape, and the whole label is stacked 3 times with a blank line after each copy. `first-second` prints as `first-` / `second` / blank, three times.
- **User cables**: cables with an end starting with `USER` or `CAM/MIC`. Prints only that end, as written in the drawing, twice on one line with five spaces between (`USER HDMI     USER HDMI`), unrotated, in 36 pt DejaVu Sans Condensed Bold with label type General.

## Label settings

**Tape & layout**

- **Label type**: named after the printer's own label modes.
  - **General**: the text as-is. **Times to print the text** repeats it along the label, separated by **Spaces between**.
  - **Cable Wrap**: **Times to print the text** stacks the whole label, with a blank line after each copy.
  - Both break a cable name after its first dash and keep the dash (`SW1.HDMIOUT2-` over `MONITOR.HDMI`).
  - Faceplate, Cable Flag, Patch Panel, Punch Block and Heat Shrink Tube are listed but not built yet.
- **Tape**: 18 mm is what this printer is used with. Other TZe and HSe widths are listed too.
- **Rotate text**: none, 90° counter-clockwise or 90° clockwise. Rotated, each line runs across the tape and the lines stack along it.
- **Text to print**: the full cable name, only the From or To end, or the end that matched the preset.
- **Add type & length line**: a smaller line under the name, like `HDMI · 10ft UTP`.

**Text**

- **Font**: see [Fonts](#fonts).
- **Size**:
  - **Fixed size**: the size in **Fixed size (pt)**.
  - **Largest that fits (each label)**: each label as big as its own text allows.
  - **Same size for all**: one size for every label using this preset, the largest at which none of them needs shrinking or wrapping. Labels look consistent across a whole job.
- **Character width (%)**: narrows or widens letters without changing their height, like the printer's own Width setting (67% is its "×2/3"). Narrow letters let long labels fit at a bigger size. The printer's built-in cable wraps look like roughly 75%.
- **Letter spacing**, **Line spacing**, **Info line size** (the type & length line).
- **If text would be cut off**:
  - **Shrink it until it fits** (the default): down to 3 pt at the smallest.
  - **Wrap long lines with "-"**: breaks a line that's too long with a `-` at the end and carries on below, the same way the dash rule does. This only helps rotated labels, where a line's length runs across the tape; unrotated labels are cut off because the text is too tall, so they're shrunk instead.
  - **Leave it and warn me**: prints as set; the preview warns about what will be cut off.
- **Border**, **White on black**.

**Spacing & length**: blank tape at each end, a fixed label length, alignment, and the repeat settings above.

**Printing** (Default only): copies of each label, feed margin, a half-cut between labels or a full cut after each, and high resolution.

**Preview colors**: tape and ink colors for the preview only.

## Fonts

The font menu has a **Monospaced** group and a **Proportional** group, with each family's weights from lightest to heaviest.

Bundled (all free to use and share; licenses are in `fonts/`):

- Monospaced: JetBrains Mono, Fira Code, IBM Plex Mono, Source Code Pro (Light to Bold or heavier), DejaVu Sans Mono.
- Proportional: Liberation Sans Narrow, DejaVu Sans, DejaVu Sans Condensed.

Monospaced fonts are wide, so for long cable wraps either lower the size or use **Character width** (at 75%, they all fit at 6.5 pt). For small text, SemiBold or heavier prints much more clearly than Regular or Light. Fira Code's joined characters (ligatures) aren't used; text prints exactly as typed.

**Adding fonts:** drop `.ttf`, `.otf` or Type 1 (`.pfb`, with its `.afm` file beside it for spacing) files into `fonts/` and restart the app.

**Matching the printer's own font:** the PT-E550W's monospaced built-in font is **Letter Gothic** (it shows as `LGO` on the printer's screen). The original is commercial. URW's version is free for non-commercial use under the Aladdin Free Public License: download `lettergothic.zip` from ctan.org/pkg/lettergothic and copy its `.pfb` and `.afm` files into `fonts/`. Because of that license, those files aren't included here and shouldn't be committed to a public copy of this app. URW's version is narrower and lighter than the printer's: its Bold strokes print about one dot wide at 6 pt, and every cable wrap fits at 5.75 pt at full width (7.75 pt at 75% width).

## Print quality

The print head has 180 dots per inch across the tape and nothing can change that. Along the tape the printer can do 180, or 360 in high-resolution mode (on by default, a little slower).

For rotated cable wraps, the width of each letter runs across the tape, the coarse direction. At 6 pt a letter is only about 7–9 dots wide, so small text looks pixelated up close. The preview draws every dot as a square so you see exactly what will print; on tape each dot is about 0.14 mm and looks smoother. To get crisper small text:

- Use a bold or SemiBold weight. Regular-weight strokes are a single dot wide.
- Use a narrow font (Liberation Sans Narrow) or a narrower **Character width**, so long labels fit at a bigger size.

Text is drawn with FreeType's hinting directly onto the printer's dot grid, rather than drawn large and scaled down, which is why it stays sharp at 6 pt.

## Security

Primo has no login, so it's built to be reachable only from the computer it runs on:

- It listens on `127.0.0.1` (this computer only) unless you start it with `--host`, and then it requires the access code printed at start-up.
- It only answers requests addressed to `localhost`, `127.0.0.1` or `[::1]`. Open it at `http://localhost:8000`; your computer's network name or IP won't work unless you used `--host`. This blocks *DNS rebinding*, a trick where a hostile website points its own domain at your computer to talk to Primo.
- Actions such as printing or saving presets are refused unless they come from Primo's own page, so another website open in your browser can't trigger them. Other sites can't show Primo inside a frame either.
- The server caps sizes and numbers it receives (2,000 cables per request, 200 pt text, 1 m labels, 50 presets), and exported CSV cells that would open as spreadsheet formulas are made plain text.

The printer is the more exposed part: anyone on the same network can send it print jobs on port 9100, which has no login. Keep it on a network only you use, keep its firmware up to date, and set an admin password in its web page.

## Limitations

- **Status is checked before printing, not during.** If the tape runs out partway through a job, the printer stops and shows it on its own screen, but the app still reports the job as sent. If your printer doesn't answer status requests over Wi-Fi, even the check before printing is skipped.
- The printer's own label modes (Cable Wrap and so on) can't be triggered from a computer: it only accepts raster images. The app draws the same layouts itself.
- One tape width per print job.

## Development

Run the tests:

```sh
pip install pytest httpx
python -m pytest tests -q
```

`pytest` runs the tests and `httpx` lets them call the web API without starting a server.

`-q` (quiet) prints a short summary instead of every test name. One test renders every cable in a real schematic, encodes the print job, decodes it back and checks it matches the rendered labels dot for dot. It uses the first PDF in `test_schematic/`, or the file named by the `LABELAPP_SAMPLE_PDF` environment variable, and is skipped if there's none.

Files:

```
labelapp/__main__.py  starts the server (python -m labelapp)
labelapp/app.py       web API (FastAPI)
labelapp/extract.py   PDF -> cable list (text, wire tracing, color key)
labelapp/render.py    label layout, sizing, wrapping and rendering
labelapp/text.py      hinted 1-bit text at separate across/along resolutions (FreeType)
labelapp/presets.py   presets: storage, upgrades, matching cables to presets
labelapp/printer.py   print job encoding and sending
static/               the web page
fonts/                bundled fonts and their licenses
tests/                tests
```

Printer protocol handling uses the open-source [`ptouch`](https://github.com/nbuchwitz/ptouch) library (LGPL-2.1), with the PT-E550W layout from Brother's Raster Command Reference.

**Updating packages:** Primo's own needs are in `requirements.in`; `requirements.txt` is generated from it with exact versions and checksums. To move to newer versions on purpose:

```sh
pip install pip-tools
pip-compile --generate-hashes --allow-unsafe --strip-extras --upgrade requirements.in
python -m pytest tests -q
```

`--generate-hashes` records each file's checksum, `--allow-unsafe` also pins pip's own tools if any package needs them, `--strip-extras` keeps the file plain, and `--upgrade` picks the newest versions allowed instead of keeping the current ones. Run the tests before committing the new `requirements.txt`.

Keep this README up to date: when a feature is added or changed, update the matching section here in the same change.
