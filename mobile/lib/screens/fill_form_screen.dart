import 'dart:io';

import 'package:flutter/material.dart';
import 'package:intl/intl.dart' as intl;

import '../capture/hints.dart';
import '../capture/photo_capturer.dart';
import '../capture/receipt_reader.dart';
import '../data/models.dart';
import '../l10n/app_localizations.dart';
import '../sync/sync_service.dart';
import '../util/uuid.dart';
import 'labels.dart';

/// Record one fueling at the pump. Saved to the phone first, sent when possible.
class FillFormScreen extends StatefulWidget {
  const FillFormScreen({
    super.key,
    required this.sync,
    required this.capturer,
    required this.vehicle,
    this.reader,
    DateTime Function()? clock,
  }) : _clock = clock;

  final SyncService sync;
  final PhotoCapturer capturer;
  final DriverVehicle vehicle;

  /// Reads the receipt photo to pre-fill values (Phase 7). Null: no pre-fill.
  final ReceiptReader? reader;
  final DateTime Function()? _clock;

  @override
  State<FillFormScreen> createState() => _FillFormScreenState();
}

class _FillFormScreenState extends State<FillFormScreen> {
  final _odometer = TextEditingController();
  final _quantity = TextEditingController();
  final _price = TextEditingController();
  final _total = TextEditingController();
  final _receipt = TextEditingController();
  final _otherStation = TextEditingController();
  late final String _clientUuid =
      uuidV4(); // stable for this form: no double submit
  late DateTime _fueledAt = _now();
  late String _fuel = widget.vehicle.fuelType;
  String _fill = 'full';
  String _payment = 'fuel_card';
  String? _stationId;
  bool _totalEdited = false;
  bool _tried = false;
  bool _saving = false;
  final Map<String, String> _photos = {};

  // OCR pre-fill: which fields were filled from the receipt, with the value put there and
  // whether to check it. The mark disappears as soon as the driver changes the value.
  bool _reading = false;
  final Map<TextEditingController, OcrField> _fromReceipt = {};
  String _officialPriceText = '';

  DateTime _now() => (widget._clock ?? DateTime.now)().toLocal();

  @override
  void initState() {
    super.initState();
    _prefillPrice();
    for (final c in [_odometer, _quantity, _price, _total]) {
      c.addListener(() => setState(() {}));
    }
    _quantity.addListener(_autoTotal);
    _price.addListener(_autoTotal);
  }

  @override
  void dispose() {
    for (final c in [
      _odometer,
      _quantity,
      _price,
      _total,
      _receipt,
      _otherStation
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  void _prefillPrice() {
    final official = widget.sync.context?.prices[_fuel];
    _price.text = official == null ? '' : official.toStringAsFixed(3);
    _officialPriceText = _price.text;
  }

  void _autoTotal() {
    if (_totalEdited) return;
    final q = _num(_quantity.text), p = _num(_price.text);
    final text = (q != null && p != null) ? (q * p).toStringAsFixed(2) : '';
    if (_total.text != text) _total.text = text;
  }

  static double? _num(String s) {
    // Accept Arabic-Indic digits and the Arabic decimal separator.
    const arabic = '٠١٢٣٤٥٦٧٨٩';
    var t = s.trim();
    for (var i = 0; i < 10; i++) {
      t = t.replaceAll(arabic[i], '$i');
    }
    t = t.replaceAll('٫', '.').replaceAll(',', '.');
    return double.tryParse(t);
  }

  List<Hint> get _hints => hintsFor(
        vehicle: widget.vehicle,
        fuel: _fuel,
        odometer: _num(_odometer.text)?.round(),
        quantity: _num(_quantity.text),
        unitPrice: _num(_price.text),
        total: _num(_total.text),
        fueledAt: _fueledAt,
        now: _now(),
        officialPrice: widget.sync.context?.prices[_fuel],
        clockSkew: widget.sync.context?.clockSkew,
      );

  Future<void> _pickTime() async {
    final date = await showDatePicker(
      context: context,
      initialDate: _fueledAt,
      firstDate: _now().subtract(const Duration(days: 30)),
      lastDate: _now(),
    );
    if (date == null || !mounted) return;
    final time = await showTimePicker(
        context: context, initialTime: TimeOfDay.fromDateTime(_fueledAt));
    if (time == null) return;
    setState(() => _fueledAt =
        DateTime(date.year, date.month, date.day, time.hour, time.minute));
  }

  Future<void> _takePhoto(String kind) async {
    final path = await widget.capturer.capture(context, kind);
    if (path == null) return;
    setState(() => _photos[kind] = path);
    if (kind == 'receipt' && widget.reader != null) await _readReceipt(path);
  }

  /// Pre-fill from the receipt photo, without ever overwriting what the driver typed.
  /// The driver confirms every value: OCR only saves typing.
  Future<void> _readReceipt(String path) async {
    setState(() => _reading = true);
    final read = await widget.reader!.read(path);
    if (!mounted) return;
    setState(() {
      // Photo retaken meanwhile: this reading is stale, the newer one is still running.
      if (_photos['receipt'] != path) return;
      _reading = false;
      if (read == null) return;
      bool untouched(TextEditingController c) =>
          c.text.trim().isEmpty ||
          _fromReceipt[c]?.value == c.text ||
          (c == _price && c.text == _officialPriceText) ||
          (c == _total && !_totalEdited);
      final targets = {
        'quantity': _quantity,
        'unit_price': _price,
        'total_amount': _total,
        'receipt_no': _receipt,
      };
      for (final MapEntry(key: name, value: c) in targets.entries) {
        final field = read[name];
        if (field == null || !untouched(c)) continue;
        if (c == _total) _totalEdited = true; // keep the receipt's total
        c.text = field.value;
        _fromReceipt[c] = field;
      }
    });
  }

  /// Helper line under a field filled from the receipt (null when it was not, or the
  /// driver has changed it since).
  String? _receiptNote(TextEditingController c, AppLocalizations l10n) {
    final field = _fromReceipt[c];
    if (field == null || field.value != c.text) return null;
    return field.check ? l10n.fromReceiptCheck : l10n.fromReceipt;
  }

  TextStyle? _receiptNoteStyle(TextEditingController c) =>
      _fromReceipt[c]?.check == true
          ? TextStyle(
              color: Colors.orange.shade800, fontWeight: FontWeight.w600)
          : null;

  Future<void> _save() async {
    setState(() => _tried = true);
    final l10n = AppLocalizations.of(context);
    final odometer = _num(_odometer.text)?.round();
    final quantity = _num(_quantity.text);
    final missing = odometer == null ||
        odometer <= 0 ||
        quantity == null ||
        quantity <= 0 ||
        !_photos.containsKey('receipt') ||
        !_photos.containsKey('odometer');
    if (missing || _hints.any((h) => h.level == HintLevel.error)) return;

    setState(() => _saving = true);
    final price = _num(_price.text);
    final total = _num(_total.text);
    final payload = <String, dynamic>{
      'client_uuid': _clientUuid,
      'vehicle_id': widget.vehicle.id,
      'fueled_at': _fueledAt.toUtc().toIso8601String(),
      'submitted_at': DateTime.now().toUtc().toIso8601String(),
      'odometer_km': odometer,
      'quantity': quantity.toStringAsFixed(2),
      'unit_price': price?.toStringAsFixed(3),
      'total_amount': total?.toStringAsFixed(2),
      'fuel_type': _fuel,
      'fill_type': _fill,
      'station_id': _stationId,
      'station_name_raw':
          _stationId == null && _otherStation.text.trim().isNotEmpty
              ? _otherStation.text.trim()
              : null,
      'receipt_no': _receipt.text.trim().isEmpty ? null : _receipt.text.trim(),
      'payment_method': _payment,
    };
    await widget.sync.enqueue(payload, _photos);
    if (!mounted) return;
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(l10n.savedWillSend)));
    Navigator.of(context).pop(true);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final hints = _hints;
    final stations = widget.sync.context?.stations ?? const <Station>[];
    final unit = _fuel == 'cng' ? l10n.unitM3 : l10n.unitL;
    String? required(String text) =>
        _tried && (_num(text) ?? 0) <= 0 ? l10n.required : null;
    final timeText =
        intl.DateFormat.yMMMd(Localizations.localeOf(context).toString())
            .add_jm()
            .format(_fueledAt);

    return Scaffold(
      appBar:
          AppBar(title: Text('${l10n.newFill} · ${widget.vehicle.plateNo}')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            // ---- photos first: the evidence
            Row(
              children: [
                for (final kind in const ['receipt', 'odometer']) ...[
                  Expanded(
                    child: _PhotoTile(
                      key: Key('photo-$kind'),
                      label: kind == 'receipt'
                          ? l10n.photoReceipt
                          : l10n.photoOdometer,
                      path: _photos[kind],
                      missing: _tried && !_photos.containsKey(kind),
                      onTap: () => _takePhoto(kind),
                    ),
                  ),
                  if (kind == 'receipt') const SizedBox(width: 12),
                ],
              ],
            ),
            if (_reading)
              Padding(
                key: const Key('reading-receipt'),
                padding: const EdgeInsets.only(top: 8),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const LinearProgressIndicator(),
                    const SizedBox(height: 4),
                    Text(l10n.readingReceipt,
                        style: Theme.of(context).textTheme.bodySmall),
                  ],
                ),
              ),
            const SizedBox(height: 16),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.schedule),
              title: Text(l10n.fueledAt),
              subtitle: Text(timeText),
              trailing:
                  TextButton(onPressed: _pickTime, child: Text(l10n.change)),
            ),
            TextField(
              key: const Key('odometer'),
              controller: _odometer,
              keyboardType: TextInputType.number,
              textDirection: TextDirection.ltr,
              style: const TextStyle(fontSize: 20),
              decoration: InputDecoration(
                labelText: l10n.odometerKm,
                helperText: widget.vehicle.lastOdometerKm == null
                    ? null
                    : l10n.lastOdometer(widget.vehicle.lastOdometerKm!),
                errorText: required(_odometer.text),
              ),
            ),
            const SizedBox(height: 12),
            if (widget.vehicle.fuels.length > 1) ...[
              SegmentedButton<String>(
                segments: [
                  for (final f in widget.vehicle.fuels)
                    ButtonSegment(value: f, label: Text(fuelLabel(l10n, f))),
                ],
                selected: {_fuel},
                onSelectionChanged: (s) => setState(() {
                  _fuel = s.first;
                  _prefillPrice();
                }),
              ),
              const SizedBox(height: 12),
            ],
            TextField(
              key: const Key('quantity'),
              controller: _quantity,
              keyboardType:
                  const TextInputType.numberWithOptions(decimal: true),
              textDirection: TextDirection.ltr,
              style: const TextStyle(fontSize: 20),
              decoration: InputDecoration(
                labelText: '${l10n.quantity} ($unit)',
                errorText: required(_quantity.text),
                helperText: _receiptNote(_quantity, l10n),
                helperStyle: _receiptNoteStyle(_quantity),
              ),
            ),
            const SizedBox(height: 12),
            SegmentedButton<String>(
              key: const Key('fill-type'),
              segments: [
                ButtonSegment(
                    value: 'full',
                    label: Text(l10n.fillFull),
                    icon: const Icon(Icons.local_gas_station)),
                ButtonSegment(value: 'partial', label: Text(l10n.fillPartial)),
              ],
              selected: {_fill},
              onSelectionChanged: (s) => setState(() => _fill = s.first),
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    key: const Key('price'),
                    controller: _price,
                    keyboardType:
                        const TextInputType.numberWithOptions(decimal: true),
                    textDirection: TextDirection.ltr,
                    decoration: InputDecoration(
                      labelText: l10n.unitPrice,
                      helperText: _receiptNote(_price, l10n),
                      helperStyle: _receiptNoteStyle(_price),
                      helperMaxLines: 2,
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextField(
                    key: const Key('total'),
                    controller: _total,
                    keyboardType:
                        const TextInputType.numberWithOptions(decimal: true),
                    textDirection: TextDirection.ltr,
                    onChanged: (_) => _totalEdited = true,
                    decoration: InputDecoration(
                      labelText: l10n.total,
                      helperText: _receiptNote(_total, l10n),
                      helperStyle: _receiptNoteStyle(_total),
                      helperMaxLines: 2,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String?>(
              initialValue: _stationId,
              isExpanded: true,
              decoration: InputDecoration(labelText: l10n.station),
              items: [
                DropdownMenuItem(value: null, child: Text(l10n.stationOther)),
                for (final s in stations)
                  DropdownMenuItem(value: s.id, child: Text(s.name)),
              ],
              onChanged: (v) => setState(() => _stationId = v),
            ),
            if (_stationId == null)
              TextField(
                controller: _otherStation,
                decoration: InputDecoration(labelText: l10n.stationName),
              ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('receipt-no'),
              controller: _receipt,
              textDirection: TextDirection.ltr,
              decoration: InputDecoration(
                labelText: l10n.receiptNo,
                helperText: _receiptNote(_receipt, l10n),
                helperStyle: _receiptNoteStyle(_receipt),
              ),
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              initialValue: _payment,
              decoration: InputDecoration(labelText: l10n.payment),
              items: [
                for (final p in const ['fuel_card', 'cash', 'coupon', 'other'])
                  DropdownMenuItem(
                      value: p, child: Text(paymentLabel(l10n, p))),
              ],
              onChanged: (v) => setState(() => _payment = v ?? 'fuel_card'),
            ),
            const SizedBox(height: 16),
            for (final h in hints)
              Card(
                key: Key('hint-${h.code}'),
                color: h.level == HintLevel.error
                    ? Colors.red.shade50
                    : Colors.orange.shade50,
                child: ListTile(
                  leading: Icon(
                    h.level == HintLevel.error
                        ? Icons.error
                        : Icons.warning_amber,
                    color:
                        h.level == HintLevel.error ? Colors.red : Colors.orange,
                  ),
                  title: Text(hintText(l10n, h)),
                ),
              ),
            if (_tried &&
                (!_photos.containsKey('receipt') ||
                    !_photos.containsKey('odometer')))
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  l10n.photosRequired,
                  key: const Key('photos-required'),
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ),
            const SizedBox(height: 16),
            SizedBox(
              height: 56,
              child: FilledButton.icon(
                key: const Key('save-fill'),
                onPressed: _saving ? null : _save,
                icon: const Icon(Icons.check),
                label:
                    Text(l10n.saveFill, style: const TextStyle(fontSize: 18)),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _PhotoTile extends StatelessWidget {
  const _PhotoTile({
    super.key,
    required this.label,
    required this.path,
    required this.missing,
    required this.onTap,
  });

  final String label;
  final String? path;
  final bool missing;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(12),
      child: Container(
        height: 120,
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(12),
          border: Border.all(
              color: missing ? scheme.error : scheme.outline,
              width: missing ? 2 : 1),
        ),
        clipBehavior: Clip.antiAlias,
        child: path == null
            ? Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(Icons.photo_camera,
                      size: 40, color: missing ? scheme.error : scheme.primary),
                  const SizedBox(height: 6),
                  Text(label, textAlign: TextAlign.center),
                ],
              )
            : Stack(
                fit: StackFit.expand,
                children: [
                  Image.file(File(path!),
                      fit: BoxFit.cover,
                      errorBuilder: (_, __, ___) => const Icon(Icons.image)),
                  Align(
                    alignment: Alignment.bottomCenter,
                    child: Container(
                      width: double.infinity,
                      color: Colors.black54,
                      padding: const EdgeInsets.all(4),
                      child: Text(label,
                          textAlign: TextAlign.center,
                          style: const TextStyle(color: Colors.white)),
                    ),
                  ),
                ],
              ),
      ),
    );
  }
}
