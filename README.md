# Curbside SF

A local San Francisco parking guide for a passenger car without a permit or placard. Select a curb by map, coordinates or browser geolocation. Compare its opposite side and the nearest mapped curb on either bounding cross street.

## Public web app

Choose **Use my location** to center the curb map and load nearby parking rules, deadlines, mapped parking capacity, and the full-history citation heatmap. You can also select a curb on the map or enter coordinates. Choose **Refresh nearby from DataSF** for the latest published data around that curb, or **Save city map offline** to download the map and parking data into your browser. The analysis explorer serves rankings and charts for the complete source archive. [Open Curbside SF](https://blackjack-and-hookers.github.io/Curbside-SF/) · [Citation analysis](https://blackjack-and-hookers.github.io/Curbside-SF/analysis.html)

**My cars** requires no account. The public site stores saved plates, registration states, and VINs in IndexedDB in your browser. It does not transmit them with HTTP requests. Copy the plate and VIN ending to check for a citation on the official SFMTA portal. That lookup requires the portal’s CAPTCHA. [Open My cars](https://blackjack-and-hookers.github.io/Curbside-SF/garage.html)

Open **Parking reminders** to set a move-car or meter-payment alert from the mapped deadline or your own time. Enable device notifications and keep the web app open for browser delivery. To receive an alert after closing the app, use **Add to calendar**, open the downloaded event, and confirm its alert in your calendar.

## Start the parking guide

On Linux or macOS, install Git LFS, zstd, and uv. The commands below use the same dependency lock and database as the default CI build. Allow about 5 GB for the clone, LFS cache, expanded database and Python environment. A fresh full import needs additional space for downloads and a replacement database.

```sh
git lfs install
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/blackjack-and-hookers/Curbside-SF.git
cd Curbside-SF
uv sync --locked --python 3.13
scripts/prepare-data.sh snapshot
uv run --locked python app.py
```

Open [the local guide](http://127.0.0.1:8765). Click a curb or use your location, choose a time window, then enter any time already parked and minutes paid. The map marks the selected side. The verdict panel shows the first mapped restriction or payment deadline. Browser geolocation works on localhost or HTTPS. The OpenStreetMap basemap requests tiles for the visible area. Curb lines and the heat layer can render without tiles.

## Choose a data source

| Build mode | What it loads | When to use it |
| --- | --- | --- |
| `scripts/prepare-data.sh snapshot` | Expands the versioned Git LFS archive and installs its holiday calendar | Reproduce the checked-in release and its tests |
| `scripts/prepare-data.sh recent` | Fetches roughly 91 days of citations and full reference tables from the city | Bootstrap a new checkout from current city data |
| `scripts/prepare-data.sh full` | Downloads all five city exports and refreshes the SFMTA holiday calendar | Use the full history, including subsequently published corrections |

Snapshot and recent modes preserve an existing database. Use full mode to refresh an existing import. The full importer caches compressed exports by DataSF revision and publishes the replacement database after building its indexes. Runtime files, download caches, local garages, signing material and native build outputs stay outside Git.

### Published archive

The initial snapshot contains **24,223,264 citation rows**, of which **23,548,353** have a usable issue time and coordinates within the guide's SF bounds. Its latest mapped issue date is **November 22, 2026**. The archive includes **996,271 curb policy rows**, **37,878 sweeping records**, **38,847 meter inventory records** and **884,832 meter schedule rows**. Local imports can move these dates and counts forward.

The LFS object is `snapshots/parking.duckdb.zst`. It expands to `data/parking.duckdb`. The citation table includes `citation_number`, `vehicle_plate`, and `vehicle_plate_state` as published by DataSF. The packager excludes curb editor usernames, meter comments, and NFC keys from the reference tables. The local full importer reads the city's original schema. To prepare a new public snapshot from that schema, run `uv run --locked python scripts/package_snapshot.py`, copy `data/holidays.json` to `snapshots/holidays.json`, and stage the two snapshot files together. The packager creates a new DuckDB file and checks row counts before compressing it. Git LFS verifies the downloaded object's SHA-256. To obtain just the code, clone with `GIT_LFS_SKIP_SMUDGE=1`.

If you expanded an older snapshot, move `data/parking.duckdb` to a backup path before rerunning `scripts/prepare-data.sh snapshot`. The script preserves existing local databases.

| Table | Contents |
| --- | --- |
| `citations` | Citation number, issue time, violation, location, geography, fine, and published plate and state fields |
| `policies`, `sweeping` | Curb rules, geometry, street names, sweeping sides and recurrence |
| `meters`, `meter_policies` | Meter inventory, schedules, rates and stay limits |
| `zones`, `events` | Indexed curb geometry and mapped ticket events used by the guide |
| `sources`, `coverage` | Dataset IDs, revisions, row counts and mapped time coverage |

## Reading the result

- **Now** checks the current minute. **Overnight** ends at the next 8 AM Pacific. **Custom** accepts 1–4,320 minutes. All intervals exclude their end time.
- Confirm the highlighted curb, especially with coarse GPS. Opposite uses the same street segment and opposite side. The cross-street modes use the block's named endpoints and select the closest mapped curb on each intersecting street.
- Maximum-stay and no-parking cutoffs are distinct from payment deadlines. Enter minutes paid and time already parked for this space. The receipt expires in real time. The default assumes a new arrival with no recorded payment.
- The engine combines dated, recurring Digital Curb policies with side-specific Public Works sweeping and a nearby matched active meter's daily schedule. It checks continuous coverage minute by minute in Pacific time. An unmapped gap, alternate meter schedule or permit-only rule can require a sign check. Weekly Digital Curb data can omit certain week-specific exceptions. Event restrictions, temporary signs, driveway clearance, daylighting, permits, placards and a driver's actual payment require on-site confirmation. The SFMTA dated holiday table informs the meter and sweeping results.
- Counts use mapped tickets within 150 metres of the selected curb. Map cells are 30 metres wide. Some citations have missing, inconsistent or non-SF locations. A citation location may represent a nearby address. The display does not attribute a citation to an individual space, side of the street or officer.
- The peak is the highest historical count in the weekday/hour portions of the selected window. Each bucket uses only matching local minutes, including overnight transitions. Partial hours have less exposure. The chart lists all counts and identifies ties and sparse samples. All published violation codes are available, including an optional meter-related group based on descriptions containing METER or MTR. The map also accepts a month, a specific date, and a selected lookback. Selecting a bar in the monthly trend opens that month's geographic heatmap.
- **Check my car now** opens the official SFMTA owner lookup. The portal accepts a plate and the final five VIN characters and displays a CAPTCHA. **My cars** stores plates and full VINs only in IndexedDB in your browser profile, with no application limit on vehicles. Each entry supports edit, removal and copying the plate or VIN ending. The server receives none of these values. Opening the same app under a different host or port uses a separate browser store.
- DataSF publishes citations on a delay. The interface shows the actual first and latest mapped issue dates from the local snapshot.

### Block citation frequency

The guide compares 30 days, 90 days, six calendar months, and one, three, five, and ten calendar years side by side. It uses the selected violation type and interprets the timing filter as the selected parking window, an entire weekday, an hour each day, or an hour on a weekday. A matched historical window counts once if any citation point on the selected mapped street segment within 150 metres had an issue time inside that window. Both sides of the segment qualify. Citation locations can be approximate. The denominator counts matching calendar windows wholly within the covered period, through the day before the latest published issue date. Sparser dates before 2009 remain in counts and trends. Incomplete lookbacks show the number of available windows. The date and month fields narrow the map and history chart.

Block frequency is a historical share of windows with recorded citation activity. Estimating a specific vehicle's chance of receiving a ticket also requires data about how many vehicles violated the rule. Follow the meter and posted curb rules.

### Pay by phone

Open **Meter payment & arrival** for the SFMTA phone lines. Call HotSpot at 888-569-8864 or ParkMobile at 877-727-9991. The eight-digit payment location appears on the meter, pay station, or overhead sign. The app can identify a matched meter's DataSF post ID. SFMTA's public inventory does not identify that field as the payment location number. [SFMTA payment instructions](https://www.sfmta.com/getting-around/drive-park/parking-meters/pay-park-your-phone)

## Build and test

The GitHub workflow runs on pushes to main and on pull requests. A manual run accepts `snapshot`, `recent`, or `full` as its data input. The Linux job loads the data, exports the full-history offline pack and runs pytest, including a Chromium garage test and an offline-to-desktop count comparison. Android and iOS jobs consume that same pack. Download the debug-signed Android APK or the zipped iOS Simulator app from the workflow run. Device distribution on iOS requires Apple signing. [Actions builds](https://github.com/blackjack-and-hookers/Curbside-SF/actions/workflows/build.yml) · [Native build guide](mobile/README.md)

A scheduled build downloads the current DataSF exports daily and publishes the regenerated web archive. Successful builds on main also publish `dist/web/` through GitHub Pages. To preview that static build locally, prepare the database and run:

```sh
npm ci --prefix mobile
uv run --locked python mobile/prepare.py
uv run --locked python scripts/prepare_web.py
uv run --locked python -m http.server 8766 -d dist/web
```

To run the same tests locally after preparing the database:

```sh
uv run --locked python mobile/export.py
uv run --locked playwright install chromium
uv run --locked python -m pytest -q
```

## Data and analysis

SFMTA publishes citations through DataSF. The guide combines them with Digital Curb, Public Works sweeping, meter inventory, daily meter policies, and SFMTA's dated holiday enforcement calendar. The separate analysis repository refreshes charts and aggregate tables daily. [Citation analysis and visualizations](https://github.com/blackjack-and-hookers/Curbside-SF-Analysis)

| Source | Used for |
| --- | --- |
| [Parking citations](https://data.sf.gov/d/ab4h-6ztd) | Historical ticket counts |
| [Digital Curb](https://data.sf.gov/d/wntw-x37e) | Side-specific policies, curb geometry and mapped space counts |
| [Street sweeping](https://data.sf.gov/d/yhqp-riqs) | Sweeping windows by side and week |
| [Meter inventory](https://data.sf.gov/d/8vzz-qzz9) | Geographic meter matching |
| [Meter schedules](https://data.sf.gov/d/qq7v-hds4) | Payment and time limits |
| [Holiday enforcement](https://www.sfmta.com/getting-around/drive-park/holiday-enforcement-schedule) | Dated exceptions to recurring schedules |
