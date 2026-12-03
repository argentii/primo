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
- [Security](#security)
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
2. In the app's top bar, type the IP into **Printer** and press **Test**. Primo connects and asks the printer for its status: the tape loaded and its width, and any problem such as no tape or the cover open. The light beside it turns green when the printer is ready and orange when it isn't, and the text next to it says which and why. If the printer accepts the connection but doesn't report its status (some do this over Wi-Fi), Test says so and printing still works; Primo just can't check the tape first. The address is shared by both modes and remembered in this browser.

Before every print, Primo asks for the status again and stops with the printer's reason if it has no tape, the tape ran out, the cover is open, or it isn't a Brother P-touch (useful on a network where the saved address now belongs to something else). If the only problem is that the loaded tape isn't the width the labels were drawn for, it asks whether to **Print anyway**.

**USB:** type `usb` as the printer address. This needs libusb:

- macOS: `brew install libusb`
- Windows: the printer usually needs the WinUSB driver, installed with Zadig.
- Linux: add a udev rule for vendor `04f9`, product `2060` so your user can open the device.

## Using the app

The page has two modes, chosen in the top bar: **Cables** (from a schematic) and **Quick label**. Both share the top bar (open a PDF, printer address and Test), the settings panel on the right, and the print bar along the bottom.

### Cables

1. **Open a schematic.** Press **Open PDF** (or ⌘O / Ctrl+O), or drop a PDF anywhere on the page. It needs a vector PDF exported from the drawing tool; scans and "print to image" PDFs won't work. You can also start with a blank list and add cables by hand.
2. **Check the cable list.** Each row is one cable, shown as plain text so it's easy to scan.
   - **Print** ticks a cable in or out of the job. **Label text** is what prints. **Copies** is how many of that cable's labels to print; a grey number comes from its preset (2 by default, one per end).
   - **Preset** shows which preset styles the cable. "auto" means it was matched by its name (see [Presets](#presets)).
   - **Check** lists anything to look at: a name without a port, the same endpoint spelled two ways, a label sitting on a wire crossing, or more than one length note on one wire, tagged **Review**. Cables already sent to the printer are tagged **Printed**. **Needs review** (or the "… to review" link in the print bar) shows only the cables to review.
   - **From / To** shows the two ends as separate columns. They're hidden by default because the label text already holds them.
   - Click a column heading to sort by it (again to reverse). **Group by preset** splits the list under a heading per preset.
   - **Filter** (press `/` to jump there) narrows the list by name, type, length, media or preset.
3. **Edit cables.** Double-click a row, or select it and press Enter, to edit its cells; Enter saves, Escape cancels, Tab moves between cells. **Add cable** adds a blank row ready to type in.
4. **Change several at once.** Shift-click marks a range of rows, ⌘-click (Ctrl-click on Windows and Linux) marks single rows, and the bar that appears sets their preset or copies, turns printing on or off, or removes them.
5. **Undo.** **Undo** (or ⌘Z / Ctrl+Z) takes back the last change to the list: an edit, a removal, a change to marked rows, opening a new PDF, or clearing the job. A note after a removal also offers Undo.
6. **Check the preview.** Selecting a row previews its label at its true shape, with each printed dot shown.
   - **Label** shows the selected cable. **Whole job** shows every label in the job end to end, like the tape that comes out, with ×2 and so on for copies. **1:1** shows the selected label at roughly real size (how close depends on your screen).
   - **Big, on the left** moves the preview above the cable list, so it stays in view while you work in the settings on the right, which then scroll on their own. **Back to the side** returns it.
   - Notes under the preview are tagged by kind: **Shrunk**, **Wrapped**, or **Note** (such as the size chosen for the whole preset). **Cut off** marks text that won't fit on the tape.
7. **Adjust the look** in the settings panel (see [Presets](#presets) and [Label settings](#label-settings)).
8. **Print** from the print bar along the bottom.
   - The left side reads out what the button will print: the number of labels, the tape and how much of it, plus anything cut off.
   - **Print** chooses: everything selected, **Not printed yet** (once something has been printed), or only one preset's cables (needed when presets use different tapes).
   - **Print** (or ⌘P / Ctrl+P) sends the job. Big jobs ask first: by default more than 20 labels or 1 m of tape. Change those numbers under **Job** in the settings; they're kept in this browser.
   - The result stays in the print bar after the note about it goes away. Errors stay until you dismiss them.
   - **More** has **Download print job (.bin)**, which saves the exact bytes the printer would receive, and **Export cable list (CSV)**. You can send a saved job later with `nc <printer-IP> 9100 < labels.bin` (`nc`, netcat, opens a connection to the printer on port 9100, and `<` feeds it the file; if it doesn't exit after printing, press Ctrl+C).

The cable list, including which cables were printed, is kept in this browser, so closing the tab or restarting Primo picks up where you left off. **Clear job** empties it (you can undo that too).

**Keys in the cable list:** ↑ ↓ move between rows (Home, End, Page Up and Page Down jump), Shift+↑/↓ marks rows as it goes, Space turns printing on or off (for all marked rows if the row is marked), Enter edits, `X` marks or unmarks a row, Escape unmarks everything, Delete removes the row or the marked rows.

### How the schematic is read

- **Cable names**: text shaped like `SRC.PORT-DST.PORT`, for example `SW1.HDMIOUT2-MONITOR.HDMI`.
- **Cable type**: from the wire's color, using the drawing's own cable color key when it has one.
- **Length and media**: notes like `(10ft UTP)` sitting on the same wire.

It follows the actual drawn wires (text placed on a line in Lucidchart sits in a gap in that line), so a note is attached to the wire it's on, not just to whatever text is nearby.

### Quick label

For a one-off label typed by hand, as if you were using the printer's keyboard.

- **Text** prints exactly as typed. Enter starts a new line. Blank lines count: a blank line at the end nudges the text up, one at the start nudges it down. Dashes don't split lines here.
- The settings panel on the right works on this label only. **Start from preset** loads a preset's settings; **Save as a new preset** keeps your changes as a preset, and **Reset to the preset** undoes them.
- Set **Copies** and press **Print** in the print bar. Margin, cutting and resolution come from the Default preset.
- Your last quick label (text and settings) is remembered in this browser.

## Presets

The row of keys at the top of the settings panel chooses which preset you're editing. Each shows how many cables use it.

- **Default** applies to every cable that no other preset matches.
- Other presets store only what they change from Default, so a change to Default (a new font, say) carries through to them. Their changes show as chips; press × on a chip to go back to Default's value.
- A preset applies automatically to cables whose From or To end starts with one of its prefixes (**Use for cable ends starting with**). Spaces and case are ignored, so `USER` matches both `USER HDMI` and `USERHDMI`.
- Feed margin, cutting, resolution and the preview colors apply to a whole print job, so only Default sets them; they're hidden while you edit another preset.
- A preset can use a different tape from Default. One print job can only use one tape, so in that case print one preset at a time with the **Print** menu in the print bar and swap the cassette between runs.
- **Reset Default to factory settings** puts Default back the way it shipped.

Presets are saved in `presets.json`, created on first run from `presets.default.json`. To start completely over, delete `presets.json`. When the app is updated it upgrades an older `presets.json` automatically and keeps the old one as `presets.backup-vN.json`.

Included presets:

- **Default (cable wraps)**: label type Cable Wrap, 6 pt Liberation Sans Narrow Bold on 18 mm tape. The label breaks after its first dash (keeping the dash), the text is turned 90° counter-clockwise so each line runs across the tape, and the whole label is stacked 3 times with a blank line after each copy. `first-second` prints as `first-` / `second` / blank, three times.
- **User cables**: cables with an end starting with `USER` or `CAM/MIC`. Prints only that end, as written in the drawing, twice on one line with five spaces between (`USER HDMI     USER HDMI`), unrotated, in 36 pt DejaVu Sans Condensed Bold with label type General.

## Label settings

The settings are in four tabs: **Layout**, **Text**, **Spacing** and **Job** (Job is for the cable list only). A setting that doesn't apply right now is hidden rather than greyed out: for example the point size only shows when **Size** is **Fixed size**, and **Spaces between** only when the text repeats along a General label. A changed setting on a preset other than Default is tagged **changed**.

**Layout**

- **Label type**: named after the printer's own label modes.
  - **General**: the text as-is. **Times to print the text** repeats it along the label, separated by **Spaces between**.
  - **Cable Wrap**: **Times to print the text** stacks the whole label, with a blank line after each copy.
  - Both break a cable name after its first dash and keep the dash (`SW1.HDMIOUT2-` over `MONITOR.HDMI`).
  - Faceplate, Cable Flag, Patch Panel, Punch Block and Heat Shrink Tube are listed but not built yet.
- **Tape**: 18 mm is what this printer is used with. Other TZe and HSe widths are listed too.
- **Rotate text**: none, 90° counter-clockwise or 90° clockwise. Rotated, each line runs across the tape and the lines stack along it.
- **Text to print**: the full cable name, only the From or To end, or the end that matched the preset.
- **Add a type & length line**: a smaller line under the name, like `HDMI · 10ft UTP`, sized by **Info line size**.

**Text**

- **Font**: see [Fonts](#fonts).
- **Size**:
  - **Fixed size**: the size in **Size (pt)**.
  - **Largest that fits (each label)**: each label as big as its own text allows.
  - **Same size for all**: one size for every label using this preset, the largest at which none of them needs shrinking or wrapping. Labels look consistent across a whole job.
- **Character width (%)**: narrows or widens letters without changing their height, like the printer's own Width setting (67% is its "×2/3"). Narrow letters let long labels fit at a bigger size. The printer's built-in cable wraps look like roughly 75%.
- **Letter spacing**, **Line spacing**.
- **If text is cut off**:
  - **Shrink it until it fits** (the default): down to 3 pt at the smallest.
  - **Wrap long lines with "-"**: breaks a line that's too long with a `-` at the end and carries on below, the same way the dash rule does. This only helps rotated labels, where a line's length runs across the tape; unrotated labels are cut off because the text is too tall, so they're shrunk instead.
  - **Leave it and warn me**: prints as set; the preview warns about what will be cut off.
- **Border**, **White on black**.

**Spacing**: blank tape at each end, a fixed label length (0 fits the label to its text), the repeat settings above, and alignment.

**Job**: copies of each label, and on Default only: feed margin, cutting, high resolution, and the tape and ink colors used in the preview (they don't change what prints). **Ask before printing more than** sets when a big job asks first.

**Cut** (every job ends with a full cut):

- **Half-cut between labels, one strip**: the whole job comes out as one strip, scored between labels so they peel apart.
- **Cut after each cable's labels**: a cable's labels (its copies, and both ends if both print) are half-cut apart, then the tape is cut. A big batch comes out as one strip per cable, so nothing gets mixed up. The print bar says how many strips, and **Whole job** in the preview marks each cut with a dashed line.
- **Cut every label**: every label is cut off on its own.

## Fonts

The font menu has a **Monospaced** group and a **Proportional** group, with each family's weights from lightest to heaviest.

Bundled (all free to use and share; licenses are in `fonts/`):

- Monospaced: JetBrains Mono, Fira Code, IBM Plex Mono, Source Code Pro (Light to Bold or heavier), DejaVu Sans Mono.
- Proportional: Liberation Sans Narrow, DejaVu Sans, DejaVu Sans Condensed.

Monospaced fonts are wide, so for long cable wraps either lower the size or use **Character width** (at 75%, they all fit at 6.5 pt). For small text, SemiBold or heavier prints much more clearly than Regular or Light. Fira Code's joined characters (ligatures) aren't used; text prints exactly as typed.

The page itself uses IBM Plex Mono and DotGothic16 (for the preview's readouts), served from `static/fonts/` with their licenses, so it never loads anything from the internet.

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
- The cable list is kept in this browser only. Another browser, or a private window, starts empty; use **More → Export cable list (CSV)** to keep a copy elsewhere.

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
static/               the web page (static/fonts: the page's own fonts and licenses)
fonts/                label fonts and their licenses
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
