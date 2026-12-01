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

/// Thin client for /api/v1/auth. Stateless: the session controller holds the tokens.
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

  Future<Map<String, dynamic>?> _post(
    String path,
    Map<String, Object?> body, {
    String? accessToken,
  }) async {
    final http.Response res;
    try {
      res = await _http
          .post(
            Uri.parse('$_base$path'),
            headers: {
              'Content-Type': 'application/json',
              'Accept': 'application/json',
              if (accessToken != null) 'Authorization': 'Bearer $accessToken',
            },
            body: jsonEncode(body),
          )
          .timeout(_timeout);
    } on SocketException {
      throw ApiException(0, ApiException.network);
    } on TimeoutException {
      throw ApiException(0, ApiException.network);
    } on http.ClientException {
      throw ApiException(0, ApiException.network);
    }
    if (res.statusCode == 204) return null;
    final Object? decoded;
    try {
      decoded = jsonDecode(utf8.decode(res.bodyBytes));
    } on FormatException {
      throw ApiException(res.statusCode, 'unexpected_response');
    }
    if (res.statusCode >= 200 && res.statusCode < 300) {
      return decoded as Map<String, dynamic>;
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
