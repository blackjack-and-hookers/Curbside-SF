# Curbside SF for iOS and Android

Both native apps include San Francisco curb geometry, schedules and a full-history citation heatmap with every published violation code and historical block frequency by lookback. The map, time-window checks, street comparisons and vehicle garage work without contacting a server. The parking results describe whether the mapped rules permit a stay for a passenger car without a permit or placard. Space counts come from the city's curb inventory. Live occupancy is unknown.

**Refresh nearby from DataSF** downloads the latest published curb policies, meter inventory, meter schedules, street sweeping and 90 days of geocoded citation history around the selected location. The app downloads a box extending about 760 metres in each direction so the opposite and cross-street comparisons have coverage. It uses that download when the selected point is within 100 metres of its centre. It combines the refreshed citations with the older part of the bundled archive. Outside saved areas the app uses the bundled citywide snapshot. Refresh additional areas before going offline. Each completed refresh is saved in one transaction. An interrupted download leaves the previous copy available. The holiday table ships with the citywide bundle.

**My cars** stores full VINs and plates in this app's private WebView storage. There is no app-imposed limit on the number of cars. Clearing the app's data removes them. Select a car to copy the plate and last five VIN characters for SFMTA's interactive portal. SFMTA requires a CAPTCHA for a lookup. The app does not offer unattended ticket polling.

## Android

The debug APK is signed for local testing. Install it on an Android 7 or later device with an up-to-date Android System WebView. The included offline Python runtime targets Chromium 112 or later.

To rebuild from the complete workspace, first run the desktop data import described in the root README. From the mobile directory run:

```sh
npm ci
npm run build
cd android
./gradlew assembleDebug
```

The APK is written to `app/build/outputs/apk/debug/app-debug.apk`. Use JDK 21 and Android SDK Platform 36, and set ANDROID_HOME to your SDK directory.

## iOS

The Xcode project uses Swift Package Manager. In a Git checkout, prepare the database from the root README first, then generate assets as shown below. On macOS with Xcode 26 or later, run the following from the mobile directory:

```sh
npm ci
npm run build
open ios/App/App.xcodeproj
```

Select the App scheme and an iOS 16.4 or later simulator. For installation on a physical device, select your development team in Signing & Capabilities. Xcode resolves the Capacitor Swift packages on the first build. The GitHub Actions simulator artifact already contains the offline assets. Unzip the simulator app and run `xcrun simctl install booted App.app` with a compatible simulator running.

## Refresh the bundled city snapshot

From the repository root run:

```sh
uv run python sync.py
cd mobile
npm run build
```

This regenerates the native assets from the new local archive. The mobile pack includes aggregate-use citation fields for the heatmap and excludes citation numbers, vehicle plates and VINs. Each phone can refresh its own nearby areas independently.
