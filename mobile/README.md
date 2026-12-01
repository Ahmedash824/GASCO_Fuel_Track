# FuelTrack Driver App (Flutter, Android)

Arabic-first driver app for fuel receipt and odometer capture.
Phase 1 contains only the scaffold: localisation (ar/en, RTL) and a home screen.
Capture screens arrive in Phase 5.

Run the checks inside Docker (no host Flutter install needed). See `../docs/SETUP.md`:

```powershell
docker run --rm -v "${PWD}\mobile:/mobile" -w /mobile ghcr.io/cirruslabs/flutter:stable sh -c "flutter pub get && dart format --output=none --set-exit-if-changed lib test && flutter analyze && flutter test"
```

- Android package: `com.gasco.fueltrack_driver`
- Release builds are still signed with the debug key. Real signing is set up in Phase 6 (pilot release).
