import 'dart:convert';
import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:fueltrack_driver/api/api_client.dart';
import 'package:fueltrack_driver/auth/session.dart';
import 'package:fueltrack_driver/auth/token_store.dart';
import 'package:fueltrack_driver/capture/photo_capturer.dart';
import 'package:fueltrack_driver/data/queue_store.dart';
import 'package:fueltrack_driver/sync/photo_files.dart';
import 'package:fueltrack_driver/sync/sync_service.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

Map<String, Object?> userJson(
        {String role = 'driver', bool mustChange = false, String id = 'u-1'}) =>
    {
      'id': id,
      'employee_no': 'D-001',
      'full_name_ar': 'سائق تجريبي',
      'full_name_en': 'Demo Driver',
      'role': role,
      'must_change_password': mustChange,
    };

Map<String, Object?> tokensJson({
  String role = 'driver',
  bool mustChange = false,
  String refresh = 'refresh-1',
  String access = 'access-1',
  String id = 'u-1',
}) =>
    {
      'access_token': access,
      'token_type': 'bearer',
      'expires_in': 900,
      'refresh_token': refresh,
      'user': userJson(role: role, mustChange: mustChange, id: id),
    };

Map<String, Object?> contextJson(
        {int? lastOdometer = 50_000, DateTime? serverTime}) =>
    {
      'server_time': (serverTime ?? DateTime.now().toUtc()).toIso8601String(),
      'vehicles': [
        {
          'id': 'v-1',
          'plate_no': 'ا ب ج 1234',
          'fleet_no': null,
          'make': 'Toyota',
          'model': 'Hilux',
          'fuel_type': 'diesel',
          'secondary_fuel_type': null,
          'tank_capacity_l': '80.00',
          'cng_capacity_m3': null,
          'status': 'active',
          'assigned_from': '2026-01-01T00:00:00Z',
          'last_odometer_km': lastOdometer,
          'last_fueled_at': null,
        },
      ],
      'stations': [
        {'id': 's-1', 'name': 'محطة 1', 'brand': null},
      ],
      'prices': [
        {
          'fuel_type': 'diesel',
          'unit_price': '15.500',
          'effective_from': '2026-01-01'
        },
      ],
    };

/// What a route answers. A handler may throw [http.ClientException] to simulate a
/// dropped connection.
typedef Handler = (int, Object?) Function(http.Request request);

/// A scripted backend: "POST /api/v1/auth/login" -> (status, body) or a handler.
class FakeBackend {
  final Map<String, Handler> routes = {};
  final List<http.Request> requests = [];

  /// Every request fails as if there were no signal.
  bool offline = false;

  void on(String route, int status, [Object? body]) =>
      routes[route] = (_) => (status, body);

  void handle(String route, Handler handler) => routes[route] = handler;

  http.Client get client => MockClient((request) async {
        requests.add(request);
        if (offline) throw http.ClientException('Network is unreachable');
        final key = '${request.method} ${request.url.path}';
        final handler = routes[key];
        if (handler == null) {
          return http.Response('{"detail":"unmocked $key"}', 599);
        }
        final (status, body) = handler(request);
        return http.Response.bytes(
          status == 204 ? const [] : utf8.encode(jsonEncode(body ?? {})),
          status,
          headers: {'content-type': 'application/json'},
        );
      });

  List<http.Request> calls(String method, String path) =>
      requests.where((r) => r.method == method && r.url.path == path).toList();

  Map<String, dynamic> bodyOf(String path) =>
      jsonDecode(requests.lastWhere((r) => r.url.path == path).body)
          as Map<String, dynamic>;
}

/// No network: every request fails like a dropped connection.
http.Client offlineClient() =>
    MockClient((_) async => throw http.ClientException('Connection refused'));

SessionController sessionWith(FakeBackend backend, [MemoryTokenStore? store]) =>
    SessionController(
      api: ApiClient(httpClient: backend.client, baseUrl: 'https://api.test'),
      store: store ?? MemoryTokenStore(),
    );

/// A camera that "takes" a small file without hardware.
class FakeCapturer implements PhotoCapturer {
  FakeCapturer(this.dir);

  final Directory dir;
  final List<String> taken = [];

  @override
  Future<String?> capture(BuildContext context, String kind) async {
    final file = File('${dir.path}/$kind-${taken.length}.jpg')
      ..writeAsBytesSync([0xFF, 0xD8, 0xFF, 0xD9, taken.length]);
    taken.add(kind);
    return file.path;
  }
}

/// Session + sync service with in-memory storage and a temporary photo folder.
class Harness {
  Harness({FakeBackend? backend, MemoryTokenStore? tokens})
      : backend = backend ?? FakeBackend(),
        tokens = tokens ?? MemoryTokenStore(),
        dir = Directory.systemTemp.createTempSync('fueltrack_test') {
    session = sessionWith(this.backend, this.tokens);
    sync = SyncService(session: session, store: store, files: PhotoFiles(dir));
  }

  final FakeBackend backend;
  final MemoryTokenStore tokens;
  final Directory dir;
  final MemoryQueueStore store = MemoryQueueStore();
  late final SessionController session;
  late final SyncService sync;

  /// Sign in (the backend answers login and the driver context).
  Future<void> signIn({String id = 'u-1'}) async {
    backend
      ..on('POST /api/v1/auth/login', 200, tokensJson(id: id))
      ..on('POST /api/v1/auth/logout', 204)
      ..on('GET /api/v1/me/driver-context', 200, contextJson());
    await session.login('D-001', 'secret');
  }

  /// A small local file, as if taken by the camera.
  String photo(String name) {
    final file = File('${dir.path}/$name.jpg')
      ..writeAsBytesSync([0xFF, 0xD8, 0xFF, 0xD9, name.length]);
    return file.path;
  }

  Map<String, dynamic> payload(String clientUuid, {int odometer = 50_500}) => {
        'client_uuid': clientUuid,
        'vehicle_id': 'v-1',
        'fueled_at': DateTime.now().toUtc().toIso8601String(),
        'odometer_km': odometer,
        'quantity': '40.00',
        'unit_price': '15.500',
        'total_amount': '620.00',
        'fuel_type': 'diesel',
        'fill_type': 'full',
        'payment_method': 'fuel_card',
      };
}
