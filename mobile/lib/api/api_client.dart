import 'dart:async';
import 'dart:convert';
import 'dart:io' show SocketException;

import 'package:http/http.dart' as http;

import '../config.dart';

/// Error from the API, carrying the server's stable machine-readable code
/// (e.g. "invalid_credentials"), which the UI translates.
class ApiException implements Exception {
  ApiException(this.statusCode, this.code, [this.problems = const []]);

  final int statusCode;
  final String code;
  final List<String> problems;

  static const network = 'network';

  @override
  String toString() => 'ApiException($statusCode, $code)';
}

class Me {
  Me({
    required this.id,
    required this.employeeNo,
    required this.fullNameAr,
    required this.fullNameEn,
    required this.role,
    required this.mustChangePassword,
  });

  factory Me.fromJson(Map<String, dynamic> json) => Me(
        id: json['id'] as String,
        employeeNo: json['employee_no'] as String,
        fullNameAr: json['full_name_ar'] as String,
        fullNameEn: json['full_name_en'] as String?,
        role: json['role'] as String,
        mustChangePassword: json['must_change_password'] as bool,
      );

  final String id;
  final String employeeNo;
  final String fullNameAr;
  final String? fullNameEn;
  final String role;
  final bool mustChangePassword;

  bool get isDriver => role == 'driver';

  Map<String, Object?> toJson() => {
        'id': id,
        'employee_no': employeeNo,
        'full_name_ar': fullNameAr,
        'full_name_en': fullNameEn,
        'role': role,
        'must_change_password': mustChangePassword,
      };
}

class Tokens {
  Tokens(
      {required this.accessToken,
      required this.refreshToken,
      required this.user});

  factory Tokens.fromJson(Map<String, dynamic> json) => Tokens(
        accessToken: json['access_token'] as String,
        refreshToken: json['refresh_token'] as String,
        user: Me.fromJson(json['user'] as Map<String, dynamic>),
      );

  final String accessToken;
  final String refreshToken;
  final Me user;
}

/// Thin, stateless HTTP client for the FuelTrack API. The session controller holds the
/// tokens and refreshes them; the sync service drives the transaction calls.
class ApiClient {
  ApiClient({http.Client? httpClient, String? baseUrl})
      : _http = httpClient ?? http.Client(),
        _base = baseUrl ?? apiBaseUrl;

  final http.Client _http;
  final String _base;
  static const _timeout = Duration(seconds: 20);

  Future<Tokens> login({
    required String employeeNo,
    required String password,
    required String installId,
  }) async {
    final json = await _post('/api/v1/auth/login', {
      'employee_no': employeeNo,
      'password': password,
      'device': {
        'fingerprint': installId,
        'platform': 'android',
        'app_version': appVersion
      },
    });
    return Tokens.fromJson(json!);
  }

  Future<Tokens> refresh(String refreshToken) async => Tokens.fromJson(
      (await _post('/api/v1/auth/refresh', {'refresh_token': refreshToken}))!);

  Future<void> logout(String refreshToken) =>
      _post('/api/v1/auth/logout', {'refresh_token': refreshToken});

  Future<Tokens> changePassword({
    required String accessToken,
    required String currentPassword,
    required String newPassword,
  }) async {
    final json = await _post(
        '/api/v1/auth/change-password',
        {
          'current_password': currentPassword,
          'new_password': newPassword,
        },
        accessToken: accessToken);
    return Tokens.fromJson(json!);
  }

  // ------------------------------------------------------------------ driver app (Phase 5)

  Future<Map<String, dynamic>> driverContext(String accessToken) async =>
      (await _send('GET', '/api/v1/me/driver-context',
              accessToken: accessToken))
          .json!;

  /// Idempotent on payload['client_uuid']: a resend returns the original record.
  Future<Map<String, dynamic>> createTransaction(
    String accessToken,
    Map<String, dynamic> payload,
  ) async =>
      (await _send('POST', '/api/v1/transactions',
              json: payload, accessToken: accessToken))
          .json!;

  /// Idempotent per (transaction, file content): a resend returns the same attachment.
  Future<void> uploadPhoto(
    String accessToken,
    String transactionId,
    String kind,
    List<int> bytes,
  ) =>
      _send(
        'POST',
        '/api/v1/transactions/$transactionId/attachments',
        query: {'kind': kind},
        bytes: bytes,
        contentType: 'image/jpeg',
        accessToken: accessToken,
        timeout: const Duration(seconds: 90), // photos over a slow mobile link
      );

  Future<List<Map<String, dynamic>>> myTransactions(String accessToken) async {
    final json = (await _send(
      'GET',
      '/api/v1/transactions',
      query: {'limit': '50'},
      accessToken: accessToken,
    ))
        .json!;
    return (json['items'] as List<dynamic>).cast<Map<String, dynamic>>();
  }

  /// OCR pre-fill (Phase 7): send the receipt photo; poll [ocrScan] for the values.
  Future<Map<String, dynamic>> startOcrScan(
          String accessToken, List<int> bytes) async =>
      (await _send(
        'POST',
        '/api/v1/ocr/scans',
        bytes: bytes,
        contentType: 'image/jpeg',
        accessToken: accessToken,
        timeout: const Duration(seconds: 30),
      ))
          .json!;

  Future<Map<String, dynamic>> ocrScan(String accessToken, String id) async =>
      (await _send('GET', '/api/v1/ocr/scans/$id', accessToken: accessToken))
          .json!;

  Future<Map<String, dynamic>> mobileVersion() async =>
      (await _send('GET', '/api/v1/app/mobile-version')).json!;

  // ------------------------------------------------------------------ transport

  Future<Map<String, dynamic>?> _post(
    String path,
    Map<String, Object?> body, {
    String? accessToken,
  }) async =>
      (await _send('POST', path, json: body, accessToken: accessToken)).json;

  Future<_Reply> _send(
    String method,
    String path, {
    Map<String, Object?>? json,
    List<int>? bytes,
    String? contentType,
    Map<String, String>? query,
    String? accessToken,
    Duration timeout = _timeout,
  }) async {
    final request = http.Request(
      method,
      Uri.parse('$_base$path').replace(queryParameters: query),
    );
    request.headers['Accept'] = 'application/json';
    if (accessToken != null) {
      request.headers['Authorization'] = 'Bearer $accessToken';
    }
    if (json != null) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(json);
    } else if (bytes != null) {
      request.headers['Content-Type'] =
          contentType ?? 'application/octet-stream';
      request.bodyBytes = bytes;
    }
    final http.Response res;
    try {
      res = await http.Response.fromStream(
          await _http.send(request).timeout(timeout));
    } on SocketException {
      throw ApiException(0, ApiException.network);
    } on TimeoutException {
      throw ApiException(0, ApiException.network);
    } on http.ClientException {
      throw ApiException(0, ApiException.network);
    }
    if (res.statusCode == 204) return _Reply(res.statusCode, null);
    final Object? decoded;
    try {
      decoded = jsonDecode(utf8.decode(res.bodyBytes));
    } on FormatException {
      throw ApiException(res.statusCode, 'unexpected_response');
    }
    if (res.statusCode >= 200 && res.statusCode < 300) {
      return _Reply(res.statusCode, decoded as Map<String, dynamic>);
    }
    throw _error(res.statusCode, decoded);
  }

  ApiException _error(int status, Object? decoded) {
    final detail = decoded is Map<String, dynamic> ? decoded['detail'] : null;
    if (detail is String) return ApiException(status, detail);
    if (detail is List) return ApiException(status, 'validation_error');
    if (detail is Map<String, dynamic> && detail['code'] is String) {
      final problems =
          (detail['problems'] as List<dynamic>? ?? const []).cast<String>();
      return ApiException(status, detail['code'] as String, problems);
    }
    return ApiException(status, 'unexpected_response');
  }
}

class _Reply {
  _Reply(this.status, this.json);

  final int status;
  final Map<String, dynamic>? json;
}

/// Compare dotted versions numerically ("0.10.0" > "0.9.3").
int compareVersions(String a, String b) {
  final pa = a.split('.').map((p) => int.tryParse(p) ?? 0).toList();
  final pb = b.split('.').map((p) => int.tryParse(p) ?? 0).toList();
  for (var i = 0; i < 3; i++) {
    final x = i < pa.length ? pa[i] : 0;
    final y = i < pb.length ? pb[i] : 0;
    if (x != y) return x.compareTo(y);
  }
  return 0;
}
