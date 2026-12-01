import '../api/api_client.dart';
import '../l10n/app_localizations.dart';

/// Translate an API error code into a message for the driver.
String errorText(AppLocalizations l10n, Object error) {
  if (error is! ApiException) return l10n.errorGeneric;
  return switch (error.code) {
    ApiException.network => l10n.errorNetwork,
    'invalid_credentials' => l10n.errorInvalidCredentials,
    'account_locked' => l10n.errorAccountLocked,
    'account_inactive' => l10n.errorAccountInactive,
    'device_revoked' => l10n.errorDeviceRevoked,
    'drivers_only' => l10n.errorDriversOnly,
    'invalid_current_password' => l10n.errorInvalidCurrentPassword,
    'password_unchanged' => l10n.errorPasswordUnchanged,
    'weak_password' => l10n.errorWeakPassword,
    'session_expired' => l10n.errorSessionExpired,
    _ => l10n.errorGeneric,
  };
}
