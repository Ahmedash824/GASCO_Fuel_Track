import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:fueltrack_driver/data/models.dart';
import 'package:fueltrack_driver/sync/sync_service.dart';
import 'package:http/http.dart' as http;

import 'fakes.dart';

/// The server side of POST /transactions: idempotent on client_uuid, like the real API.
class FakeServer {
  final Map<String, String> byClientUuid = {};
  int uploads = 0;

  (int, Object?) create(http.Request r) {
    final uuid =
        (jsonDecode(r.body) as Map<String, dynamic>)['client_uuid'] as String;
    final existing = byClientUuid[uuid];
    if (existing != null) return (200, _tx(existing, uuid));
    final id = 'tx-${byClientUuid.length + 1}';
    byClientUuid[uuid] = id;
    return (201, _tx(id, uuid));
  }

  (int, Object?) upload(http.Request r) {
    uploads++;
    return (201, {'id': 'att-$uploads', 'kind': r.url.queryParameters['kind']});
  }

  static Map<String, Object?> _tx(String id, String uuid) =>
      {'id': id, 'client_uuid': uuid, 'status': 'submitted'};
}

void main() {
  late Harness h;
  late FakeServer server;

  setUp(() async {
    h = Harness();
    server = FakeServer();
    await h.signIn();
    h.backend
      ..handle('POST /api/v1/transactions', server.create)
      ..handle('POST /api/v1/transactions/tx-1/attachments', server.upload)
      ..handle('POST /api/v1/transactions/tx-2/attachments', server.upload);
  });

  Future<QueueItem> enqueue(String uuid, {int odometer = 50_500}) =>
      h.sync.enqueue(h.payload(uuid, odometer: odometer), {
        'receipt': h.photo('r-$uuid'),
        'odometer': h.photo('o-$uuid'),
      });

  Future<QueueItem> stored(String uuid) async => (await h.store.get(uuid))!;

  test('captures offline, then sends everything once the signal returns',
      () async {
    h.backend.offline = true;
    await enqueue('c-1');
    await h.sync.syncNow();
    var item = await stored('c-1');
    expect(item.state, QueueState.pending);
    expect(item.attempts, 1);
    expect(item.nextAttemptAt, isNotNull);
    expect(h.sync.offline, isTrue);
    expect(h.sync.pendingCount, 1);
    // The photos are kept in the app folder, not lost.
    expect(item.photos.every((p) => File(p.path).existsSync()), isTrue);

    h.backend.offline = false;
    await h.sync.syncNow(force: true);
    item = await stored('c-1');
    expect(item.state, QueueState.done);
    expect(item.serverId, 'tx-1');
    expect(server.uploads, 2);
    expect(h.sync.pendingCount, 0);
    // Uploaded photos are removed from the phone.
    expect(item.photos.any((p) => File(p.path).existsSync()), isFalse);
  });

  test('a lost response never creates a duplicate', () async {
    var calls = 0;
    h.backend.handle('POST /api/v1/transactions', (r) {
      calls++;
      final reply = server.create(r); // the server stores it...
      if (calls == 1) {
        throw http.ClientException(
            'connection dropped'); // ...the answer is lost
      }
      return reply;
    });
    await enqueue('c-1');
    await h.sync.syncNow();
    expect((await stored('c-1')).state, QueueState.pending);
    await h.sync.syncNow(force: true);
    expect((await stored('c-1')).state, QueueState.done);
    expect(calls, 2);
    expect(server.byClientUuid.length, 1); // one record on the server
    final sent = h.backend.calls('POST', '/api/v1/transactions');
    expect(
        sent.map((r) => r.body).toSet().length, 1); // the same request, resent
  });

  test('a refusal that a retry cannot fix is shown, and can be removed',
      () async {
    h.backend
        .on('POST /api/v1/transactions', 409, {'detail': 'duplicate_receipt'});
    await enqueue('c-1');
    await h.sync.syncNow();
    final item = await stored('c-1');
    expect(item.state, QueueState.failed);
    expect(item.lastError, 'duplicate_receipt');
    expect(h.sync.failedCount, 1);
    expect(h.sync.pendingCount, 0);

    await h.sync.discard('c-1');
    expect(await h.store.get('c-1'), isNull);
    expect(Directory('${h.dir.path}/outbox/c-1').existsSync(), isFalse);
  });

  test('validation problems are kept with the reason', () async {
    h.backend.on('POST /api/v1/transactions', 422, {
      'detail': {
        'code': 'validation_failed',
        'problems': ['FUTURE_DATE']
      },
    });
    await enqueue('c-1');
    await h.sync.syncNow();
    expect((await stored('c-1')).lastError, 'validation_failed:FUTURE_DATE');
  });

  test('server errors are retried later without blocking other fills',
      () async {
    // Two fills captured without signal.
    h.backend.offline = true;
    await enqueue('c-1');
    await enqueue('c-2', odometer: 50_900);
    await h.sync.syncNow();
    // Back online, the server fails the first one only.
    h.backend
      ..offline = false
      ..handle('POST /api/v1/transactions', (r) {
        final uuid =
            (jsonDecode(r.body) as Map<String, dynamic>)['client_uuid'];
        return uuid == 'c-1'
            ? (503, {'detail': 'unavailable'})
            : server.create(r);
      });
    await h.sync.syncNow(force: true);
    expect((await stored('c-1')).state, QueueState.pending);
    expect((await stored('c-1')).lastError, 'unavailable');
    expect((await stored('c-2')).state, QueueState.done);
  });

  test('an expired access token is refreshed once and the send continues',
      () async {
    var first = true;
    h.backend
      ..on('POST /api/v1/auth/refresh', 200,
          tokensJson(refresh: 'refresh-2', access: 'access-2'))
      ..handle('POST /api/v1/transactions', (r) {
        if (first) {
          first = false;
          return (401, {'detail': 'invalid_token'});
        }
        expect(r.headers['Authorization'], 'Bearer access-2');
        return server.create(r);
      });
    await enqueue('c-1');
    await h.sync.syncNow();
    expect((await stored('c-1')).state, QueueState.done);
    expect(h.tokens.refreshToken, 'refresh-2');
  });

  test("another driver's fills on a shared phone are never sent", () async {
    await enqueue('c-1'); // captured by u-1
    await h.sync.syncNow();
    expect(server.byClientUuid.keys, contains('c-1'));

    h.backend.offline = true;
    await enqueue('c-2');
    await h.session.logout();
    h.backend.offline = false;
    await h.signIn(id: 'u-2'); // a different driver signs in on the same phone
    await h.sync.syncNow(force: true);
    expect(server.byClientUuid.keys, isNot(contains('c-2')));
    expect((await stored('c-2')).state, QueueState.pending);
    expect(h.sync.pendingCount, 0); // not counted as this driver's
  });

  test('driver context is cached for offline use and detects a wrong clock',
      () async {
    final serverTime =
        DateTime.now().toUtc().subtract(const Duration(minutes: 25));
    h.backend.on('GET /api/v1/me/driver-context', 200,
        contextJson(serverTime: serverTime));
    await h.sync.refreshContext();
    expect(h.sync.context!.vehicles.single.plateNo, 'ا ب ج 1234');
    expect(h.sync.context!.prices['diesel'], 15.5);
    expect(h.sync.context!.clockSkew.inMinutes, greaterThanOrEqualTo(24));

    // Offline: the cached context is still there after a restart.
    h.backend.offline = true;
    final restarted =
        SyncService(session: h.session, store: h.store, files: h.sync.files);
    await restarted.load();
    await restarted.refreshContext();
    expect(restarted.context!.vehicles, hasLength(1));
    expect(restarted.offline, isTrue);
  });

  test('backoff doubles from 30 seconds up to 30 minutes', () {
    expect(SyncService.backoff(1), const Duration(seconds: 30));
    expect(SyncService.backoff(2), const Duration(minutes: 1));
    expect(SyncService.backoff(4), const Duration(minutes: 4));
    expect(SyncService.backoff(20), const Duration(minutes: 30));
  });
}
