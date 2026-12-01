import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:fueltrack_driver/api/api_client.dart';
import 'package:fueltrack_driver/auth/session.dart';
import 'package:fueltrack_driver/auth/token_store.dart';

import 'fakes.dart';

void main() {
  late FakeBackend backend;
  late MemoryTokenStore store;
  late SessionController session;

  setUp(() {
    backend = FakeBackend();
    store = MemoryTokenStore();
    session = sessionWith(backend, store);
  });

  test('login sends the install ID as device and stores the refresh token',
      () async {
    backend.on('POST /api/v1/auth/login', 200, tokensJson());
    await session.login(' D-001 ', 'secret');

    expect(session.status, SessionStatus.signedIn);
    expect(session.accessToken, 'access-1');
    expect(store.refreshToken, 'refresh-1');
    final body = backend.bodyOf('/api/v1/auth/login');
    expect(body['employee_no'], 'D-001');
    expect(body['device'], {
      'fingerprint': store.id,
      'platform': 'android',
      'app_version': '0.1.0',
    });
  });

  test('a one-time password leads to the change-password state', () async {
    backend.on('POST /api/v1/auth/login', 200, tokensJson(mustChange: true));
    await session.login('D-001', 'one-time');
    expect(session.status, SessionStatus.mustChangePassword);

    backend.on('POST /api/v1/auth/change-password', 200,
        tokensJson(refresh: 'refresh-2'));
    await session.changePassword('one-time', 'My-Own-Password-1');
    expect(session.status, SessionStatus.signedIn);
    expect(store.refreshToken, 'refresh-2');
    expect(backend.requests.last.headers['Authorization'], 'Bearer access-1');
  });

  test('non-driver accounts are signed out again', () async {
    backend.on('POST /api/v1/auth/login', 200, tokensJson(role: 'supervisor'));
    backend.on('POST /api/v1/auth/logout', 204);
    await expectLater(
      session.login('SUP-1', 'secret'),
      throwsA(
          isA<ApiException>().having((e) => e.code, 'code', 'drivers_only')),
    );
    expect(session.status, isNot(SessionStatus.signedIn));
    expect(store.refreshToken, isNull);
    expect(
        backend.bodyOf('/api/v1/auth/logout'), {'refresh_token': 'refresh-1'});
  });

  test('server errors surface as codes', () async {
    backend
        .on('POST /api/v1/auth/login', 401, {'detail': 'invalid_credentials'});
    await expectLater(
      session.login('D-001', 'bad'),
      throwsA(isA<ApiException>()
          .having((e) => e.code, 'code', 'invalid_credentials')),
    );
    backend.on('POST /api/v1/auth/login', 422, {
      'detail': {
        'code': 'weak_password',
        'problems': ['too_short']
      },
    });
    await expectLater(
      session.login('D-001', 'x'),
      throwsA(isA<ApiException>()
          .having((e) => e.problems, 'problems', ['too_short'])),
    );
  });

  test('restore rotates the stored refresh token', () async {
    store.refreshToken = 'old';
    backend.on(
        'POST /api/v1/auth/refresh', 200, tokensJson(refresh: 'rotated'));
    await session.restore();
    expect(session.status, SessionStatus.signedIn);
    expect(backend.bodyOf('/api/v1/auth/refresh'), {'refresh_token': 'old'});
    expect(store.refreshToken, 'rotated');
  });

  test('restore with a rejected token signs out and forgets it', () async {
    store.refreshToken = 'revoked';
    backend.on(
        'POST /api/v1/auth/refresh', 401, {'detail': 'invalid_refresh_token'});
    await session.restore();
    expect(session.status, SessionStatus.signedOut);
    expect(store.refreshToken, isNull);
  });

  test('restore while offline keeps the token for a later retry', () async {
    store.refreshToken = 'keep-me';
    final offline = SessionController(
      api: ApiClient(httpClient: offlineClient(), baseUrl: 'https://api.test'),
      store: store,
    );
    await offline.restore();
    expect(offline.status, SessionStatus.signedOut);
    expect(store.refreshToken, 'keep-me');
  });

  test('logout revokes on the server and clears local state', () async {
    backend.on('POST /api/v1/auth/login', 200, tokensJson());
    backend.on('POST /api/v1/auth/logout', 204);
    await session.login('D-001', 'secret');
    await session.logout();
    expect(session.status, SessionStatus.signedOut);
    expect(session.accessToken, isNull);
    expect(store.refreshToken, isNull);
    expect(
        backend.bodyOf('/api/v1/auth/logout'), {'refresh_token': 'refresh-1'});
  });

  test('offline start-up with a cached driver profile signs in offline',
      () async {
    store.refreshToken = 'saved';
    store.user =
        '{"id":"u-1","employee_no":"D-001","full_name_ar":"x","full_name_en":null,'
        '"role":"driver","must_change_password":false}';
    final offline = SessionController(
      api: ApiClient(httpClient: offlineClient(), baseUrl: 'https://api.test'),
      store: store,
    );
    await offline.restore();
    expect(offline.status, SessionStatus.signedIn);
    expect(offline.isOffline, isTrue);
    expect(store.refreshToken, 'saved');
  });

  test(
      'a revoked session ends at the next refresh; the profile cache is cleared',
      () async {
    backend.on('POST /api/v1/auth/login', 200, tokensJson());
    await session.login('D-001', 'secret');
    expect(store.user, isNotNull);
    backend
      ..on('GET /api/v1/me/driver-context', 401, {'detail': 'invalid_token'})
      ..on('POST /api/v1/auth/refresh', 401,
          {'detail': 'invalid_refresh_token'});
    await expectLater(
      session.authorized(session.api.driverContext),
      throwsA(
          isA<ApiException>().having((e) => e.code, 'code', 'session_expired')),
    );
    expect(session.status, SessionStatus.signedOut);
    expect(store.user, isNull);
  });

  test(
      'parallel calls share one refresh (refresh-token reuse would end the session)',
      () async {
    backend.on(
        'POST /api/v1/auth/refresh', 200, tokensJson(refresh: 'rotated'));
    store.refreshToken = 'old';
    backend.on('GET /api/v1/me/driver-context', 200, contextJson());
    await Future.wait([
      session.authorized(session.api.driverContext),
      session.authorized(session.api.driverContext),
    ]);
    expect(backend.calls('POST', '/api/v1/auth/refresh'), hasLength(1));
  });
  test('install IDs are 32 hex chars and random', () {
    final a = newInstallId(Random(1));
    final b = newInstallId(Random(2));
    expect(a, matches(RegExp(r'^[0-9a-f]{32}$')));
    expect(a, isNot(b));
  });
}
