import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Persistent storage for the refresh token and this installation's random ID.
abstract class TokenStore {
  Future<String?> readRefreshToken();
  Future<void> writeRefreshToken(String? token);

  /// Random ID created on first use and kept for the life of the installation.
  /// Identifies the phone to the server's device registry without collecting any
  /// hardware identifier (IMEI, serial, Android ID).
  Future<String> installId();

  /// Cached profile (JSON) of the signed-in driver, for offline start-up.
  Future<String?> readUser();
  Future<void> writeUser(String? json);
}

/// Android Keystore-backed encrypted storage.
class SecureTokenStore implements TokenStore {
  SecureTokenStore([FlutterSecureStorage? storage])
      : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;
  static const _refreshKey = 'refresh_token';
  static const _installKey = 'install_id';
  static const _userKey = 'user';

  @override
  Future<String?> readUser() => _storage.read(key: _userKey);

  @override
  Future<void> writeUser(String? json) => json == null
      ? _storage.delete(key: _userKey)
      : _storage.write(key: _userKey, value: json);

  @override
  Future<String?> readRefreshToken() => _storage.read(key: _refreshKey);

  @override
  Future<void> writeRefreshToken(String? token) => token == null
      ? _storage.delete(key: _refreshKey)
      : _storage.write(key: _refreshKey, value: token);

  @override
  Future<String> installId() async {
    final existing = await _storage.read(key: _installKey);
    if (existing != null) return existing;
    final id = newInstallId();
    await _storage.write(key: _installKey, value: id);
    return id;
  }
}

/// 128 random bits as 32 hex characters (matches the server's fingerprint format).
String newInstallId([Random? random]) {
  final rng = random ?? Random.secure();
  return List.generate(
      16, (_) => rng.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
}

/// In-memory store for tests.
class MemoryTokenStore implements TokenStore {
  MemoryTokenStore(
      {this.refreshToken, this.id = '0123456789abcdef0123456789abcdef'});

  String? refreshToken;
  String? user;
  final String id;

  @override
  Future<String?> readUser() async => user;

  @override
  Future<void> writeUser(String? json) async => user = json;

  @override
  Future<String?> readRefreshToken() async => refreshToken;

  @override
  Future<void> writeRefreshToken(String? token) async => refreshToken = token;

  @override
  Future<String> installId() async => id;
}
