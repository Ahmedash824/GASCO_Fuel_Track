import 'package:flutter_test/flutter_test.dart';
import 'package:fueltrack_driver/data/models.dart';
import 'package:fueltrack_driver/data/queue_store.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

/// The real SQLite outbox (via sqflite_common_ffi on the test machine).
void main() {
  late SqfliteQueueStore store;

  setUpAll(sqfliteFfiInit);
  setUp(() async {
    store = await SqfliteQueueStore.open(inMemoryDatabasePath,
        factory: databaseFactoryFfiNoIsolate);
  });
  tearDown(() => store.close());

  QueueItem item(String uuid, DateTime at) => QueueItem(
        clientUuid: uuid,
        ownerId: 'u-1',
        createdAt: at,
        payload: {'client_uuid': uuid, 'quantity': '40.00'},
        photos: [QueuedPhoto(kind: 'receipt', path: '/x/$uuid.jpg')],
      );

  test('stores, updates, lists newest first and deletes', () async {
    await store.put(item('a', DateTime.utc(2026, 12, 1, 8)));
    await store.put(item('b', DateTime.utc(2026, 12, 1, 9)));
    final b = (await store.get('b'))!
      ..state = QueueState.created
      ..serverId = 'tx-9'
      ..attempts = 2
      ..nextAttemptAt = DateTime.utc(2026, 12, 1, 9, 5)
      ..lastError = 'network';
    b.photos.single.uploaded = true;
    await store.put(b);

    final all = await store.all();
    expect(all.map((i) => i.clientUuid), ['b', 'a']);
    final again = (await store.get('b'))!;
    expect((again.state, again.serverId, again.attempts, again.lastError),
        (QueueState.created, 'tx-9', 2, 'network'));
    expect(again.photos.single.uploaded, isTrue);
    expect(again.payload['quantity'], '40.00');

    await store.delete('a');
    expect((await store.all()).map((i) => i.clientUuid), ['b']);
  });

  test('caches the driver context and clears everything', () async {
    await store
        .saveContext({'server_time': '2026-12-01T08:00:00Z', 'vehicles': []});
    expect((await store.loadContext())!['server_time'], '2026-12-01T08:00:00Z');
    await store.put(item('a', DateTime.utc(2026, 12, 1)));
    await store.clear();
    expect(await store.loadContext(), isNull);
    expect(await store.all(), isEmpty);
  });
}
