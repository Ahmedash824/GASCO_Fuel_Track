/// Build-time configuration, set with --dart-define.
///
///   flutter run --dart-define=API_BASE_URL=https://fueltrack.example.internal
///
/// The default targets the Android emulator's alias for the development PC
/// (docker compose serves on port 8080). Release builds must pass an HTTPS URL;
/// cleartext HTTP is only permitted in debug builds (see android/app/src/debug).
const String apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://10.0.2.2:8080',
);

/// Reported to the server at sign-in (device registry). Keep in step with pubspec.yaml.
const String appVersion =
    String.fromEnvironment('APP_VERSION', defaultValue: '0.1.0');
