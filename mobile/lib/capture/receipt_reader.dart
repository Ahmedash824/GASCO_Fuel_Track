import 'dart:async';
import 'dart:io';

import '../api/api_client.dart';
import '../auth/session.dart';

/// One value read from the receipt. [check]: the driver should look at it closely
/// (the server was not sure, or computed it from other values).
class OcrField {
  const OcrField(this.value, {required this.check});

  final String value;
  final bool check;
}

/// Reads a receipt photo into field values, or returns null. Never throws: pre-fill is a
/// convenience, and typing always works.
abstract class ReceiptReader {
  Future<Map<String, OcrField>?> read(String photoPath);
}

/// Sends the photo to the FuelTrack server (read there by the OCR worker; nothing leaves
/// GASCO) and polls until the values are ready or [timeout] passes.
class ServerReceiptReader implements ReceiptReader {
  ServerReceiptReader(
    this.session, {
    this.timeout = const Duration(seconds: 25),
    this.pollEvery = const Duration(seconds: 1),
  });

  final SessionController session;
  final Duration timeout;
  final Duration pollEvery;

  static const fields = [
    'quantity',
    'unit_price',
    'total_amount',
    'receipt_no'
  ];

  @override
  Future<Map<String, OcrField>?> read(String photoPath) async {
    if (session.isOffline) return null;
    final deadline = DateTime.now().add(timeout);
    try {
      final bytes = await File(photoPath).readAsBytes();
      var scan =
          await session.authorized((t) => session.api.startOcrScan(t, bytes));
      while (scan['status'] == 'queued' || scan['status'] == 'running') {
        if (DateTime.now().isAfter(deadline)) return null;
        await Future<void>.delayed(pollEvery);
        final id = scan['id'] as String;
        scan = await session.authorized((t) => session.api.ocrScan(t, id));
      }
      if (scan['status'] != 'done') return null;
      final raw = (scan['fields'] as Map<String, dynamic>? ?? const {});
      return {
        for (final name in fields)
          if (raw[name] is Map<String, dynamic>)
            name: OcrField(
              (raw[name] as Map<String, dynamic>)['value'] as String,
              check: (raw[name] as Map<String, dynamic>)['check'] == true,
            ),
      };
    } on ApiException {
      return null; // offline, OCR switched off (503), too many requests...
    } on FileSystemException {
      return null;
    }
  }
}
