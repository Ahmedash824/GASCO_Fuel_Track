import '../data/models.dart';

enum HintLevel { warning, error }

/// Instant feedback while filling in the form, computed on the phone (works offline).
/// Mirrors the main server rules; the server's checks remain authoritative.
class Hint {
  const Hint(this.code, this.level, [this.args = const {}]);

  final String code;
  final HintLevel level;
  final Map<String, String> args;

  @override
  String toString() => 'Hint($code)';
}

const _jumpKm = 1500;
const _tankTolerance = 1.05;
const _pricePct = 2.0;
const _clockSkew = Duration(minutes: 10);

List<Hint> hintsFor({
  required DriverVehicle? vehicle,
  required String? fuel,
  required int? odometer,
  required double? quantity,
  required double? unitPrice,
  required double? total,
  required DateTime fueledAt,
  required DateTime now,
  double? officialPrice,
  Duration? clockSkew,
}) {
  final hints = <Hint>[];
  if (clockSkew != null && clockSkew.abs() > _clockSkew) {
    hints.add(Hint('clockWrong', HintLevel.warning,
        {'minutes': '${clockSkew.inMinutes.abs()}'}));
  }
  if (fueledAt.isAfter(now.add(_clockSkew))) {
    hints.add(const Hint('futureTime', HintLevel.error));
  }
  final last = vehicle?.lastOdometerKm;
  if (odometer != null && last != null) {
    if (odometer < last) {
      hints.add(Hint('odoBelowLast', HintLevel.warning, {'last': '$last'}));
    } else if (odometer - last > _jumpKm) {
      hints.add(
          Hint('odoJump', HintLevel.warning, {'km': '${odometer - last}'}));
    }
  }
  final capacity =
      (vehicle != null && fuel != null) ? vehicle.capacityFor(fuel) : null;
  if (quantity != null &&
      capacity != null &&
      quantity > capacity * _tankTolerance) {
    hints.add(Hint('overTank', HintLevel.warning,
        {'capacity': capacity.toStringAsFixed(0)}));
  }
  if (unitPrice != null && officialPrice != null && officialPrice > 0) {
    final pct = (unitPrice - officialPrice).abs() / officialPrice * 100;
    if (pct > _pricePct) {
      hints.add(Hint('priceDiffers', HintLevel.warning,
          {'official': officialPrice.toStringAsFixed(2)}));
    }
  }
  if (quantity != null && unitPrice != null && total != null) {
    final expected = quantity * unitPrice;
    final tolerance = expected * 0.01 > 1.0 ? expected * 0.01 : 1.0;
    if ((expected - total).abs() > tolerance) {
      hints.add(Hint('totalMismatch', HintLevel.warning,
          {'expected': expected.toStringAsFixed(2)}));
    }
  }
  return hints;
}
