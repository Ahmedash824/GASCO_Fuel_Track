import 'dart:convert';

import 'package:fueltrack_driver/api/api_client.dart';
import 'package:fueltrack_driver/auth/session.dart';
import 'package:fueltrack_driver/auth/token_store.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

Map<String, Object?> userJson(
        {String role = 'driver', bool mustChange = false}) =>
    {
      'id': 'u-1',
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
}) =>
    {
      'access_token': 'access-1',
      'token_type': 'bearer',
      'expires_in': 900,
      'refresh_token': refresh,
      'user': userJson(role: role, mustChange: mustChange),
    };

/// A scripted backend: "POST /api/v1/auth/login" -> (status, body).
class FakeBackend {
  final Map<String, (int, Object?)> routes = {};
  final List<http.Request> requests = [];

  void on(String route, int status, [Object? body]) =>
      routes[route] = (status, body);

  http.Client get client => MockClient((request) async {
        requests.add(request);
        final key = '${request.method} ${request.url.path}';
        final route = routes[key];
        if (route == null) {
          return http.Response('{"detail":"unmocked $key"}', 599);
        }
        final (status, body) = route;
        return http.Response.bytes(
          status == 204 ? const [] : utf8.encode(jsonEncode(body ?? {})),
          status,
          headers: {'content-type': 'application/json'},
        );
      });

  Map<String, dynamic> bodyOf(String path) => jsonDecode(
        requests.lastWhere((r) => r.url.path == path).body,
      ) as Map<String, dynamic>;
}

/// No network: every request fails like a dropped connection.
http.Client offlineClient() =>
    MockClient((_) async => throw http.ClientException('Connection refused'));

SessionController sessionWith(FakeBackend backend, [MemoryTokenStore? store]) =>
    SessionController(
      api: ApiClient(httpClient: backend.client, baseUrl: 'https://api.test'),
      store: store ?? MemoryTokenStore(),
    );
