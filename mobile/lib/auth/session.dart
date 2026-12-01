import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../api/api_client.dart';
import 'token_store.dart';

enum SessionStatus { starting, signedOut, mustChangePassword, signedIn }

/// Holds the signed-in driver and their tokens.
///
/// - Access token: memory only.
/// - Refresh token: [TokenStore] (encrypted storage), rotated on every refresh. The
///   server revokes the whole session if an old refresh token is ever reused, so
///   refreshes are single-flight.
/// - Offline: a driver who signed in before can open the app without a network
///   (the profile is cached). Fills are queued and sent once a refresh succeeds.
class SessionController extends ChangeNotifier {
  SessionController({required this.api, required this.store});

  final ApiClient api;
  final TokenStore store;

  SessionStatus _status = SessionStatus.starting;
  Me? _user;
  String? _accessToken;
  Future<String>? _refreshing;

  SessionStatus get status => _status;
  Me? get user => _user;
  String? get accessToken => _accessToken;

  /// Signed in from the cached profile, server not reached yet.
  bool get isOffline =>
      _status == SessionStatus.signedIn && _accessToken == null;

  /// Resume a previous session using the stored refresh token.
  Future<void> restore() async {
    final saved = await store.readRefreshToken();
    if (saved == null) return _signedOut();
    try {
      await _accept(await api.refresh(saved));
    } on ApiException catch (e) {
      if (e.code == ApiException.network) {
        final cached = await store.readUser();
        if (cached != null) {
          final user = Me.fromJson(jsonDecode(cached) as Map<String, dynamic>);
          if (user.isDriver && !user.mustChangePassword) {
            _user = user;
            _status = SessionStatus.signedIn; // offline mode
            notifyListeners();
            return;
          }
        }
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
    await authorized(
      (token) async => _accept(
        await api.changePassword(
            accessToken: token, currentPassword: current, newPassword: next),
      ),
    );
  }

  /// Run an API call with a valid access token, refreshing it once on 401.
  Future<T> authorized<T>(Future<T> Function(String token) call) async {
    final token = _accessToken ?? await _refreshAccess();
    try {
      return await call(token);
    } on ApiException catch (e) {
      if (e.statusCode != 401) rethrow;
      return call(await _refreshAccess());
    }
  }

  Future<String> _refreshAccess() =>
      _refreshing ??= _doRefresh().whenComplete(() => _refreshing = null);

  Future<String> _doRefresh() async {
    final saved = await store.readRefreshToken();
    if (saved == null) throw ApiException(401, 'session_expired');
    try {
      final tokens = await api.refresh(saved);
      await _accept(tokens);
      return tokens.accessToken;
    } on ApiException catch (e) {
      if (e.code == ApiException.network) {
        rethrow; // still offline: try again later
      }
      // Revoked or expired session (lock, password reset, phone revoked): sign in again.
      // Queued fills stay on the phone and are sent after the next sign-in.
      await _signedOut();
      throw ApiException(401, 'session_expired');
    }
  }

  Future<void> logout() async {
    final saved = await store.readRefreshToken();
    if (saved != null) await _bestEffortLogout(saved);
    await _signedOut();
  }

  Future<void> _accept(Tokens tokens) async {
    await store.writeRefreshToken(tokens.refreshToken);
    await store.writeUser(jsonEncode(tokens.user.toJson()));
    _accessToken = tokens.accessToken;
    _user = tokens.user;
    _status = tokens.user.mustChangePassword
        ? SessionStatus.mustChangePassword
        : SessionStatus.signedIn;
    notifyListeners();
  }

  Future<void> _signedOut({bool clearStore = true}) async {
    if (clearStore) {
      await store.writeRefreshToken(null);
      await store.writeUser(null);
    }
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
