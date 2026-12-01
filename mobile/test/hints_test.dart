import 'package:flutter_test/flutter_test.dart';
import 'package:fueltrack_driver/capture/hints.dart';
import 'package:fueltrack_driver/data/models.dart';

import 'fakes.dart';

void main() {
  final vehicle =
      DriverContext.fromJson(contextJson(lastOdometer: 50_000)).vehicles.single;
  final now = DateTime(2026, 12, 1, 10);

  Set<String> codes({
    int? odometer = 50_400,
    double? quantity = 40,
    double? price = 15.5,
    double? total = 620,
    DateTime? fueledAt,
    Duration? skew,
  }) =>
      {
        for (final h in hintsFor(
          vehicle: vehicle,
          fuel: 'diesel',
          odometer: odometer,
          quantity: quantity,
          unitPrice: price,
          total: total,
          fueledAt: fueledAt ?? now,
          now: now,
          officialPrice: 15.5,
          clockSkew: skew,
        ))
          h.code,
      };

  test('a plausible fill has no hints', () => expect(codes(), isEmpty));

  test('odometer lower than the last reading',
      () => expect(codes(odometer: 49_900), {'odoBelowLast'}));
  test('odometer jump', () => expect(codes(odometer: 52_000), {'odoJump'}));
  test('more than the tank holds (80 L + 5 %)', () {
    expect(codes(quantity: 84, total: 1302), isEmpty);
    expect(codes(quantity: 85, total: 1317.5), {'overTank'});
  });
  test('price differs from official',
      () => expect(codes(price: 17, total: 680), {'priceDiffers'}));
  test('total not quantity x price',
      () => expect(codes(total: 700), {'totalMismatch'}));
  test('future time is an error', () {
    final hints = hintsFor(
      vehicle: vehicle,
      fuel: 'diesel',
      odometer: 50_400,
      quantity: 40,
      unitPrice: 15.5,
      total: 620,
      fueledAt: now.add(const Duration(hours: 1)),
      now: now,
    );
    expect(hints.single.code, 'futureTime');
    expect(hints.single.level, HintLevel.error);
  });
  test('wrong phone clock',
      () => expect(codes(skew: const Duration(minutes: 30)), {'clockWrong'}));
  test('empty fields give no hints', () {
    expect(codes(odometer: null, quantity: null, price: null, total: null),
        isEmpty);
  });
}
