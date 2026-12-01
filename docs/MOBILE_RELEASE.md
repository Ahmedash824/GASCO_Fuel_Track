# Driver App: Build, Sign and Install

## 1. What the app needs

- Android 7.0 or newer (minimum set by Flutter), a rear camera, about 50 MB free.
- The FuelTrack server address, fixed at build time (`API_BASE_URL`).
- **Release builds only talk to HTTPS servers** (Android's default; cleartext is allowed
  only in debug builds). Until the server has TLS (Phase 6), test with the **debug** APK.

## 2. The release signing key

Android only installs updates signed with the **same key** as the installed app. Losing
the key means every driver must uninstall and reinstall (and loses unsent fills).

- Files: `mobile/android/keystore/fueltrack-release.jks` and `mobile/android/key.properties`
  (passwords). Both are **git-ignored** and must never be committed or emailed.
- **Back them up now** to two safe places (e.g. GASCO IT's password vault and an encrypted
  USB key kept by the project owner).
- A release build without `key.properties` stops with an error on purpose: it never falls
  back to the debug key.

To create a new key (only once per app, e.g. on a new build machine without a backup):

```powershell
docker run --rm -v "${PWD}\mobile:/mobile" -w /mobile/android ghcr.io/cirruslabs/flutter:stable `
  keytool -genkeypair -v -keystore keystore/fueltrack-release.jks -alias fueltrack `
  -keyalg RSA -keysize 4096 -validity 9125 -dname "CN=GASCO FuelTrack, O=GASCO, C=EG"
```

`key.properties`:

```
storeFile=keystore/fueltrack-release.jks
storePassword=...
keyAlias=fueltrack
keyPassword=...
```

## 3. Building

```powershell
# Debug APK for testing against the dev stack (plain HTTP allowed):
docker run --rm -v "${PWD}\mobile:/mobile" -v fueltrack-gradle-cache:/root/.gradle -w /mobile `
  ghcr.io/cirruslabs/flutter:stable sh -c "flutter pub get && flutter build apk --debug --dart-define=API_BASE_URL=http://<PC-IP>:8080"

# Signed release APK (HTTPS server, Phase 6). 64-bit ARM phones (almost all current ones):
docker run --rm --memory=5g -v "${PWD}\mobile:/mobile" -v fueltrack-gradle-cache:/root/.gradle -w /mobile `
  ghcr.io/cirruslabs/flutter:stable sh -c "flutter pub get && flutter build apk --release --target-platform android-arm64 --dart-define=API_BASE_URL=https://<fueltrack-server>"
```

**32-bit phones:** an arm64-only APK installs on a 32-bit-only phone but crashes at start.
If any pilot phone is 32-bit (Settings → About → processor "armeabi-v7a" only), build with
`--target-platform android-arm,android-arm64`. That needs more memory than an 8 GB Docker
VM can spare while other work runs: close other programs and run the build alone.

Output: `mobile/build/app/outputs/flutter-apk/app-debug.apk` / `app-release.apk`.

Raise `version:` in `mobile/pubspec.yaml` for every release. To force old apps to update,
set `FUELTRACK_MOBILE_MIN_VERSION` on the server; older apps then show "update required"
(captured fills stay on the phone and are sent by the new version).

## 4. Installing on a phone (pilot, no app store)

1. Copy the APK to the phone (USB cable, or a link on the GASCO intranet).
2. Open it; allow "Install unknown apps" for the file manager/browser when Android asks.
3. Open **GASCO FuelTrack**, allow the **camera** permission.
4. The driver signs in with the employee number and the one-time password from the fleet
   administrator, then chooses a personal password.
5. Check that the driver's vehicle appears on the home screen.

Updating: install the new APK over the old one (same key). Data and unsent fills are kept.

## 5. Revoking a lost phone

Web app → **Users** → the driver → **Devices** → *Revoke*. The phone is signed out at once
and cannot sign in again; issue the driver a new one-time password for the new phone.

## Server certificate (Phase 6)

The release APK only talks HTTPS, and Android checks the server certificate against the
**system** CAs:

- **Public CA certificate:** nothing to do.
- **GASCO internal CA:** Android 7+ ignores CAs installed by users.
  - Before building, add the CA certificate to `android/app/src/main/res/raw/`, and add a
    `network_security_config.xml` that trusts it for the FuelTrack host only.
  - This is a small change, made once GASCO IT names the CA (`docs/RUNBOOK.md` §2).
  - Without it, the app shows a connection error on every request.
