/// End-to-end check of the app's sync code against a RUNNING FuelTrack server with the
/// dev seed data. Skipped unless FUELTRACK_LIVE_API is set, e.g.:
///
///   docker run --network fueltrack_default -e FUELTRACK_LIVE_API=http://web ... flutter test test/live_api_test.dart
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:fueltrack_driver/api/api_client.dart';
import 'package:fueltrack_driver/auth/session.dart';
import 'package:fueltrack_driver/auth/token_store.dart';
import 'package:fueltrack_driver/data/models.dart';
import 'package:fueltrack_driver/data/queue_store.dart';
import 'package:fueltrack_driver/sync/photo_files.dart';
import 'package:fueltrack_driver/sync/sync_service.dart';
import 'package:fueltrack_driver/util/uuid.dart';
import 'package:http/http.dart' as http;

/// A real HTTP client with an "airplane mode" switch.
class SwitchableClient extends http.BaseClient {
  final http.Client _inner = http.Client();
  bool offline = false;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) {
    if (offline) throw http.ClientException('airplane mode');
    return _inner.send(request);
  }
}

void main() {
  final base = Platform.environment['FUELTRACK_LIVE_API'];

  test(
    'offline capture, then sync to the real API: one record, both photos, resend safe',
    () async {
      final net = SwitchableClient();
      final api = ApiClient(httpClient: net, baseUrl: base);
      final session = SessionController(
          api: api, store: MemoryTokenStore(id: uuidV4().replaceAll('-', '')));
      await session.login('DEMO-D01', 'Demo-Password-2026');
      final dir = Directory.systemTemp.createTempSync('fueltrack_live');
      final sync = SyncService(
          session: session, store: MemoryQueueStore(), files: PhotoFiles(dir));
      await sync.refreshContext();
      final vehicle =
          sync.context!.vehicles.firstWhere((v) => v.plateNo == 'DEMO 1001');

      // At the pump, no signal.
      net.offline = true;
      final uuid = uuidV4();
      final odometer = (vehicle.lastOdometerKm ?? 0) + 250;
      await sync.enqueue({
        'client_uuid': uuid,
        'vehicle_id': vehicle.id,
        'fueled_at': DateTime.now()
            .toUtc()
            .subtract(const Duration(minutes: 5))
            .toIso8601String(),
        'odometer_km': odometer,
        'quantity': '30.00',
        'unit_price': sync.context!.prices['diesel']!.toStringAsFixed(3),
        'total_amount':
            (30 * sync.context!.prices['diesel']!).toStringAsFixed(2),
        'fuel_type': 'diesel',
        'fill_type': 'full',
        'payment_method': 'fuel_card',
      }, {
        'receipt': 'test/fixtures/receipt.jpg',
        'odometer': 'test/fixtures/odometer.jpg',
      });
      await sync.syncNow();
      expect(sync.items.single.state, QueueState.pending);
      expect(sync.offline, isTrue);

      // Signal is back.
      net.offline = false;
      await sync.syncNow(force: true);
      final item = sync.items.single;
      expect(item.state, QueueState.done, reason: item.lastError);

      // On the server: exactly one record with this client_uuid, with both photos.
      final mine = await session.authorized(api.myTransactions);
      final records = mine.where((t) => t['client_uuid'] == uuid).toList();
      expect(records, hasLength(1));
      expect(records.single['attachment_count'], 2);
      expect(records.single['odometer_km'], odometer);

      // A late duplicate send (e.g. app killed before saving the reply) is harmless.
      final again = await session.authorized(
        (t) => api.createTransaction(t, {...item.payload}),
      );
      expect(again['id'], item.serverId);
      final after = await session.authorized(api.myTransactions);
      expect(after.where((t) => t['client_uuid'] == uuid), hasLength(1));
    },
    skip:
        base == null ? 'set FUELTRACK_LIVE_API to run against a server' : false,
    timeout: const Timeout(Duration(minutes: 2)),
  );
}
