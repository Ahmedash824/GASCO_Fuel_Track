import 'package:flutter_test/flutter_test.dart';
import 'package:fueltrack_driver/capture/receipt_reader.dart';

import 'fakes.dart';

Map<String, Object?> _field(String value, {bool check = false}) => {
      'value': value,
      'confidence': check ? 0.4 : 0.95,
      'source': 'ocr',
      'check': check,
    };

Map<String, Object?> _scan(String status, [Map<String, Object?>? fields]) => {
      'id': 'scan-1',
      'status': status,
      'fields': fields ?? {},
      'error': null,
    };

void main() {
  late Harness h;
  late ServerReceiptReader reader;

  setUp(() async {
    h = Harness();
    await h.signIn();
    reader = ServerReceiptReader(
      h.session,
      timeout: const Duration(milliseconds: 300),
      pollEvery: const Duration(milliseconds: 10),
    );
  });

  test('sends the photo, polls until done, and returns the known fields',
      () async {
    var polls = 0;
    h.backend
      ..on('POST /api/v1/ocr/scans', 202, _scan('queued'))
      ..handle('GET /api/v1/ocr/scans/scan-1', (_) {
        polls++;
        return polls < 2
            ? (200, _scan('running'))
            : (
                200,
                _scan('done', {
                  'quantity': _field('40.00'),
                  'total_amount': _field('620.00', check: true),
                  'fueled_date': _field('2026-11-14'), // not pre-filled
                })
              );
      });

    final read = await reader.read(h.photo('receipt'));

    expect(read, isNotNull);
    expect(read!.keys, {'quantity', 'total_amount'});
    expect(read['quantity']!.value, '40.00');
    expect(read['quantity']!.check, isFalse);
    expect(read['total_amount']!.check, isTrue);
    final upload = h.backend.calls('POST', '/api/v1/ocr/scans').single;
    expect(upload.headers['content-type'], startsWith('image/jpeg'));
    expect(upload.bodyBytes, isNotEmpty);
    expect(upload.headers['authorization'], startsWith('Bearer '));
    expect(polls, 2);
  });

  test('gives up after the timeout (the driver types instead)', () async {
    h.backend
      ..on('POST /api/v1/ocr/scans', 202, _scan('queued'))
      ..on('GET /api/v1/ocr/scans/scan-1', 200, _scan('running'));
    expect(await reader.read(h.photo('receipt')), isNull);
  });

  test('a failed reading returns nothing', () async {
    h.backend
      ..on('POST /api/v1/ocr/scans', 202, _scan('queued'))
      ..on('GET /api/v1/ocr/scans/scan-1', 200, _scan('failed'));
    expect(await reader.read(h.photo('receipt')), isNull);
  });

  test('OCR switched off on the server returns nothing', () async {
    h.backend.on('POST /api/v1/ocr/scans', 503, {'detail': 'ocr_unavailable'});
    expect(await reader.read(h.photo('receipt')), isNull);
  });

  test('no signal returns nothing and does not throw', () async {
    h.backend.offline = true;
    expect(await reader.read(h.photo('receipt')), isNull);
  });

  test('a missing photo file returns nothing', () async {
    expect(await reader.read('${h.dir.path}/gone.jpg'), isNull);
  });
}
