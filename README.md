# garmin-ssf

Tool for filling SSF training plans with results from Garmin Connect.

## Quick start: Fill a training plan

You need a computer running Windows, macOS, or Linux, Python 3.12 or newer, a Garmin Connect account, and your training plan as an Excel file (`.xlsx`). If Python is not installed yet, download it from [python.org](https://www.python.org/downloads/). On Windows, make sure to select **Add Python to PATH** during installation.

### 1. Set up the project once

Open a terminal in the project directory. Run the commands for your operating system. This creates a dedicated Python environment for this project:

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

**macOS or Linux:**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

### 2. Review first, then fill

Replace the example path with the location of your Excel file and `27` with the calendar week you want to process. Use the command for your operating system:

**Windows (PowerShell):**

```powershell
.\garmin-ssf.cmd fill "C:\Users\Name\Documents\Training-plan.xlsx" --week 27 --dry-run
```

**macOS or Linux:**

```bash
.venv/bin/python -m garmin_ssf fill "$HOME/Documents/Training-plan.xlsx" --week 27 --dry-run
```

`--dry-run` shows the proposed changes without modifying the Excel file. If Garmin data needs to be downloaded, the program will ask for your Garmin credentials and, if required, an MFA code. Answer any prompts about training-plan notes as well. You do not need to run a separate `login` command for this workflow.

Review the proposed changes. If they look correct, run the same command without `--dry-run`:

**Windows (PowerShell):**

```powershell
.\garmin-ssf.cmd fill "C:\Users\Name\Documents\Training-plan.xlsx" --week 27
```

**macOS or Linux:**

```bash
.venv/bin/python -m garmin_ssf fill "$HOME/Documents/Training-plan.xlsx" --week 27
```

The selected week will be updated in the Excel file. The program automatically creates a backup before writing. To keep the source file unchanged, specify an output path instead:

**Windows (PowerShell):**

```powershell
.\garmin-ssf.cmd fill "C:\Users\Name\Documents\Training-plan.xlsx" --week 27 --output "C:\Users\Name\Documents\Training-plan-filled.xlsx"
```

**macOS or Linux:**

```bash
.venv/bin/python -m garmin_ssf fill "$HOME/Documents/Training-plan.xlsx" --week 27 --output "$HOME/Documents/Training-plan-filled.xlsx"
```

## Status

All four phases are implemented:

1. Excel parser and offline preview
2. Garmin login and activity retrieval
3. Matching, result formatting, and preview with Garmin data
4. Writing to Excel with backup, dry run, and race resolution

`fill` supports manual notes for Garmin activities and for planned sessions with no matching Garmin result.

### Validation

Validation covers Excel parsing, plan detection, and Garmin results:

- Worksheets, daily rows, and calendar weeks are detected.
- All column D cells are classified (`result`, `alternative`, `note`, `empty`).
- Race alternatives such as `Wenn Dortmund` are resolved using matching Garmin activities.
- Clearly inferred one-day shifts are referenced on the planned day; Garmin results stay on the actual activity day.
- The test suite contains 142 unit tests.
- `fill` has been validated with local Excel files and real Garmin data.

## Installation

Setup instructions for Windows, macOS, and Linux are in the [quick start](#quick-start-fill-a-training-plan). The detailed examples below use Windows commands. On macOS/Linux, replace `.\garmin-ssf.cmd` with `.venv/bin/python -m garmin_ssf` and adjust file paths for your system.

### Run the latest PyPI version with uv

After the package has been published to PyPI, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run the CLI without setting up a project environment:

```shell
uvx garmin-ssf@latest --help
uvx garmin-ssf@latest fill "path/to/training-plan.xlsx" --week 27 --dry-run
```

`@latest` asks uv to refresh its cached tool environment and use the latest
published version. This is the latest stable PyPI release, not unpublished
changes on GitHub.

## Excel preview

```powershell
.\garmin-ssf.cmd inspect "path\to\training-plan.xlsx"
.\garmin-ssf.cmd inspect "path\to\training-plan.xlsx" --week 53
.\garmin-ssf.cmd preview "path\to\training-plan.xlsx" --week 53
```

Without `--with-garmin`, `preview` runs entirely offline. Nothing is written.

## Garmin

### Login

```powershell
.\garmin-ssf.cmd login
```

- Email is prompted for or read from `GARMIN_EMAIL`.
- Password is prompted for using `getpass` or read from `GARMIN_PASSWORD`.
- If MFA is enabled, the tool prompts interactively for the code.
- Existing tokens are replaced by a fresh login.
- Tokens are stored in `.garmin/garmin_tokens.json` and are git-ignored.

To delete tokens:

```powershell
.\garmin-ssf.cmd logout
```

### List activities

```powershell
.\garmin-ssf.cmd activities --from 2026-05-18 --to 2026-05-24
.\garmin-ssf.cmd activities --plan "path\to\training-plan.xlsx" --week 21
```

- Without a date or plan, the last seven days are queried.
- Activities are fetched directly from Garmin Connect each time.

The separate `activities` command is optional. `fill` fetches the relevant activities directly from Garmin Connect.

Use `--laps` to also fetch and display the lap count for each activity:

```powershell
.\garmin-ssf.cmd activities --plan "path\to\training-plan.xlsx" --week 21 --laps
```

### Preview with Garmin data

```powershell
.\garmin-ssf.cmd preview "path\to\training-plan.xlsx" --week 21 --with-garmin
.\garmin-ssf.cmd preview "path\to\training-plan.xlsx" --week 53 --with-garmin
```

- Activities are assigned to a plan day using their Garmin local date; multiple activities on the same day are kept together in the result.
- Date, activity type, and planned distance help with matching. Activity-type mismatches and activities on unplanned days are marked in italics with `Abweichend vom Plan` (“Different from plan”).
- `--with-garmin` fetches current activities and lap data directly from Garmin Connect.
- `PROPOSE` = a proposal is available, `REVIEW` = no activity found, `KEEP` = existing content is kept.

Result formats:

```text
12,09 km · 4:51/km · HF 139
Langer DL - Splits:
1. 0,50 km · 1:41 · 3:22/km · HF 144
2. 0,50 km · 1:42 · 3:24/km · HF 162
Rad 42,50 km · 2:10:00 · HF 139

EL: 2,43 km
4x(400/500/300) - Splits:
1. 0,40 km · 1:18 · 3:15/km · HF 140
2. 0,50 km · 1:41 · 3:22/km · HF 145
3. 0,30 km · 55'' · 3:05/km · HF 150
AL: 1,64 km
```

The examples above show the current German result labels. When splits are available, the format is consistent: a short workout label before `- Splits:`, followed by each lap's distance, duration, pace, and—if available—heart rate. For intervals, work laps are listed and recovery laps are omitted.

### Training-plan abbreviations

- `Gym.` = gymnastics / stretching
- `Steig.` = acceleration / stride
- `BS` = acceleration sprint
- `GP` = walking recovery
- `TP` = jogging recovery

`GP` and `TP` describe recoveries within a session, not separate activities.
Strides and sprints/accelerations are normally parts of a run; they are not expected to be separate Garmin activities or laps.

Nothing is written to the Excel file in preview mode.

## Fill the Excel file

```powershell
# Review first; do not write changes
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 21 --dry-run

# Then write changes (with automatic backup)
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 21

# Create a separate output file; the source remains unchanged
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 21 --output "output\filled-plan.xlsx"
```

`fill` fetches current activities for the relevant plan dates and the lap data needed to format matched activities. Activity and lap data are not stored locally. Lap data is fetched through separate per-activity requests; `fill` and `preview --with-garmin` fetch it automatically where needed. The first online run prompts for your Garmin email, password, and, if required, MFA; the login token is saved for later runs. You do not need to run `login` or `activities` first.

With `--output PATH`, a copy of the source file is modified at the specified path; the source remains unchanged. If the output file already exists, it is backed up before being replaced by default.

`--email` or `GARMIN_EMAIL` can avoid the email prompt; `GARMIN_PASSWORD` can optionally be set in non-interactive environments.

Other options include `--week`, `--from`, `--to`, `--output`, `--dry-run`, `--no-backup`, `--race`, `--no-race`, and `--no-note-prompt`.

### Custom end-of-fill quotes

After a successful `fill` command, the CLI randomly displays one quote from `quotes.json` in the current directory. This also applies to dry runs. Add your own quote to the `quotes` list. The `author` field is optional:

```json
{
  "quotes": [
    {
      "text": "Add your quote here.",
      "author": "Author name"
    }
  ]
}
```

You can omit `author` if you do not want an attribution:

```json
{
  "quotes": [
    {
      "text": "A quote without an author."
    }
  ]
}
```

If the `quotes` list is empty or has no valid entries, no quote is displayed. To use a different file, pass `--quotes-file PATH`.

### Matching behavior

- `road_biking` is reliably identified as cycling (not as a run with pace).
- Cycling results include total ascent in meters (`HM`) when Garmin provides a positive value.
- Zwift and `virtual_ride` activities appear as `Rad indoor` (“Indoor cycling”) with duration, heart rate, and optional power—without distance.
- Unknown Garmin activities are not discarded.
- Activities on days without a planned session are entered and marked as unplanned.
- Clearly inferred workouts moved by one day get a reference in the original plan day's result cell; the Garmin result remains on the actual activity day and uses the original workout plan for formatting (such as interval splits). An unrelated activity on the original day is retained alongside the shift reference. A day with its own planned workout is not treated as a shift destination; ambiguous shifts are not marked.
- Intervals are reconstructed from matching Garmin laps; warm-ups and cool-downs remain identified as separate activities.
- Hill sprints (`BAL`) and stair runs are shown as separate splits when lap data is available, without replacing the preceding easy run.
- If warm-up, intervals, cool-down, and special efforts are recorded in one Garmin activity, the sections are separated using lap order.
- Recognized competitions are named in column C and formatted as race results in column D; inferred half-marathons require a race-distance activity and a same-name warm-up.
- Cycling activities do not show meaningless lap pace.
- Orange placeholder fonts in result cells are normalized to black for selected rows.
- Race results add distance, time, pace, and heart rate to the planned race name.

### Updating results

Each `fill` rebuilds column D for the selected eligible rows using current Garmin data. This prevents stale entries or placeholders from remaining:

| Column D cell | Behavior |
|---|---|
| Garmin activity found | The current result is entered |
| No Garmin activity | The cell is cleared or contains only the optional note |
| Clearly inferred one-day shift | A reference is entered on the planned day; Garmin data stays on the actual day |
| Future session | Remains unchanged in columns C and D, including formatting |
| Recognized plan text in D | Copied to C when a race alternative or a race title in D is detected for that week |
| Recognized manual note | Kept and appended to the result |
| Race alternative | Scenario is determined first; then the result is rebuilt |

### Race alternatives

Rows with hints such as `Wenn kein Wettkampf:` (“If there is no race”), `(kann auch mit GPS gemacht werden):` (“can also be done with GPS”), or `Wenn Dortmund` (“If Dortmund”) are resolved automatically. A standalone race title in column D (for example, `LVN-Cross Wesseling`) also activates the race scenario for that week if a Garmin activity is matched to that day. Other entries in column D that are recognized as planned workouts are then copied to column C. For a location/event hint, the name must appear in a Garmin activity during the same week:

```powershell
# Automatic: the activity name determines the scenario (e.g. "Silvesterlauf" => race completed)
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 53 --dry-run

# Override manually
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 53 --race --dry-run
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 53 --no-race --dry-run
```

In this workflow:

- Column **C** contains the session that was actually performed.
- Column **D** contains the result.
- `--race` and `--no-race` force the decision if automatic detection is uncertain.

### Manual activity notes

`fill` prompts for an optional note for each plan row matched to a Garmin activity. If no Garmin activity is found for a planned session, you can also add a note for the missed workout. The prompt shows the date and planned session:

```text
Zeile 8 · 2026-05-23 · Plan: Brühler Stadtlauf 5km
Garmin: Brühl Laufen (5,13 km)
Notiz [Enter=überspringen/beibehalten, -=löschen]:
```

The prompt above is shown in German, matching the current CLI.

- A short note is appended on a separate line in column **D**, without a prefix, in italic Arial.
- For a planned session without a Garmin result, the note is saved in column **D**.
- **Enter** skips the note or keeps an existing note.
- `-` deletes an existing note.
- Recognized manual notes are preserved when the result is rebuilt.

For races, only the result values are bold. For intervals, individual split lines are highlighted; warm-ups and cool-downs remain in regular type. All other result sections remain in regular type.
Intervals, timed runs, progressive runs, and races use the same `Splits:` structure for individual Garmin laps.
Multi-line results enable text wrapping and adjust row height when needed so notes remain visible.

Use `--no-note-prompt` to skip prompts in non-interactive runs:

```powershell
.\garmin-ssf.cmd fill "path\to\training-plan.xlsx" --week 21 --no-note-prompt
```

A new note appends to or replaces a recognized existing note.

### Backup / dry run

- `--dry-run` shows all planned cell changes and writes nothing.
- Unless `--no-backup` is specified, a copy named `<name>_backup_<timestamp>.xlsx` is created before writing (with `--output`, an existing destination file is backed up).

Example output (terminal colors are enabled automatically when supported and can be disabled with `NO_COLOR`):

```text
Fill summary
Mode         WRITE
File         path\to\training-plan.xlsx
Sheet        Tabelle1
Weeks        53
Activities   2
Changes      4 cell(s)

Branch decisions
  #1 week=53 scenario=race (race activity: Silvesterlauf 2026)

Proposed cell changes
ROW  COL  OLD                          NEW                          REASON
 53  D    Wenn kein Wettkampf: 10km~  10,02 km · 4:50/km · HF 1~  alternative
 54  D    (kann auch mit GPS gemach~  Silvesterlauf 2026 · 10,0~  alternative

Backup       ..._backup_20261220_161734.xlsx
OK  Wrote 4 cell(s); normalized 2 font(s); adjusted 1 row height(s).
```

## Security

The tool uses an unofficial Garmin Connect client. Credentials and MFA codes are sent directly to Garmin over HTTPS. The refresh token in `.garmin/garmin_tokens.json` is equivalent to a password: do not share or commit it.

Backup files and `output/garmin/` contain training data and are git-ignored (`output/`).

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
