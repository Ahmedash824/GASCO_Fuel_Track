import '../capture/hints.dart';
import '../l10n/app_localizations.dart';

String fuelLabel(AppLocalizations l10n, String fuel) => switch (fuel) {
      'gasoline_80' => l10n.fuelGasoline80,
      'gasoline_92' => l10n.fuelGasoline92,
      'gasoline_95' => l10n.fuelGasoline95,
      'diesel' => l10n.fuelDiesel,
      'cng' => l10n.fuelCng,
      _ => fuel,
    };

String paymentLabel(AppLocalizations l10n, String method) => switch (method) {
      'fuel_card' => l10n.payFuelCard,
      'cash' => l10n.payCash,
      'coupon' => l10n.payCoupon,
      _ => l10n.payOther,
    };

String statusLabel(AppLocalizations l10n, String status) => switch (status) {
      'submitted' => l10n.statusSubmitted,
      'needs_review' => l10n.statusNeedsReview,
      'verified' => l10n.statusVerified,
      'rejected' => l10n.statusRejected,
      _ => status,
    };

String hintText(AppLocalizations l10n, Hint h) => switch (h.code) {
      'clockWrong' => l10n.hintClockWrong(h.args['minutes'] ?? ''),
      'futureTime' => l10n.hintFutureTime,
      'odoBelowLast' => l10n.hintOdoBelowLast(h.args['last'] ?? ''),
      'odoJump' => l10n.hintOdoJump(h.args['km'] ?? ''),
      'overTank' => l10n.hintOverTank(h.args['capacity'] ?? ''),
      'priceDiffers' => l10n.hintPriceDiffers(h.args['official'] ?? ''),
      'totalMismatch' => l10n.hintTotalMismatch(h.args['expected'] ?? ''),
      _ => h.code,
    };

/// Reason a fill could not be sent (server error code, possibly with ":problems").
String failureText(AppLocalizations l10n, String? error) {
  final code = (error ?? '').split(':').first;
  return switch (code) {
    'duplicate_receipt' => l10n.failDuplicateReceipt,
    'vehicle_not_assigned' => l10n.failVehicleNotAssigned,
    'validation_failed' => l10n.failValidation,
    'unsupported_image_type' ||
    'corrupt_image' ||
    'image_too_large' =>
      l10n.failPhoto,
    'invalid_status' => l10n.failAlreadyReviewed,
    _ => l10n.failGeneric(code),
  };
}
