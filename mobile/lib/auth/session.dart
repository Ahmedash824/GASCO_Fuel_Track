import 'package:flutter/foundation.dart';

import '../api/api_client.dart';
import 'token_store.dart';

enum SessionStatus { starting, signedOut, mustChangePassword, signedIn }

/// Holds the signed-in driver and their tokens.
///
/// - Access token: memory only.
/// - Refresh token: [TokenStore] (encrypted storage), rotated on every refresh. The
///   server revokes the whole session if an old refresh token is ever reused.
class SessionController extends ChangeNotifier {
  SessionController({required this.api, required this.store});

  final ApiClient api;
  final TokenStore store;

  SessionStatus _status = SessionStatus.starting;
  Me? _user;
  String? _accessToken;

  SessionStatus get status => _status;
  Me? get user => _user;
  String? get accessToken => _accessToken;

  /// Resume a previous session using the stored refresh token.
  Future<void> restore() async {
    final saved = await store.readRefreshToken();
    if (saved == null) return _signedOut();
    try {
      await _accept(await api.refresh(saved));
    } on ApiException catch (e) {
      if (e.code == ApiException.network) {
        // Offline at start-up: keep the token and show the login screen; the driver
        // can retry. (Offline capture arrives in Phase 5.)
        return _signedOut(clearStore: false);
      }
      await _signedOut();
    }
  }

  Future<void> login(String employeeNo, String password) async {
    final tokens = await api.login(
      employeeNo: employeeNo.trim(),
      password: password,
      installId: await store.installId(),
    );
    if (!tokens.user.isDriver) {
      // This app is for drivers; other roles use the web application.
      await _bestEffortLogout(tokens.refreshToken);
      throw ApiException(403, 'drivers_only');
    }
    await _accept(tokens);
  }

  Future<void> changePassword(String current, String next) async {
    final token = _accessToken;
    if (token == null) throw ApiException(401, 'not_authenticated');
    await _accept(
      await api.changePassword(
          accessToken: token, currentPassword: current, newPassword: next),
    );
  }

  Future<void> logout() async {
    final saved = await store.readRefreshToken();
    if (saved != null) await _bestEffortLogout(saved);
    await _signedOut();
  }

  Future<void> _accept(Tokens tokens) async {
    await store.writeRefreshToken(tokens.refreshToken);
    _accessToken = tokens.accessToken;
    _user = tokens.user;
    _status = tokens.user.mustChangePassword
        ? SessionStatus.mustChangePassword
        : SessionStatus.signedIn;
    notifyListeners();
  }

  Future<void> _signedOut({bool clearStore = true}) async {
    if (clearStore) await store.writeRefreshToken(null);
    _accessToken = null;
    _user = null;
    _status = SessionStatus.signedOut;
    notifyListeners();
  }

  Future<void> _bestEffortLogout(String refreshToken) async {
    try {
      await api.logout(refreshToken);
    } on ApiException {
      // Server unreachable: the local session is still cleared.
    }
  }
}
