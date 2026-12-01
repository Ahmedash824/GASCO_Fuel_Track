import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:fueltrack_driver/app.dart';
import 'package:fueltrack_driver/data/models.dart';
import 'package:fueltrack_driver/screens/fill_form_screen.dart';
import 'package:fueltrack_driver/screens/home_screen.dart';
import 'package:fueltrack_driver/screens/login_screen.dart';

import 'fakes.dart';

Future<Harness> _start(
  WidgetTester tester, {
  Locale locale = const Locale('ar'),
  ValueNotifier<bool>? updateRequired,
}) async {
  final h = Harness();
  await tester.pumpWidget(
    FuelTrackApp(
      session: h.session,
      sync: h.sync,
      capturer: FakeCapturer(h.dir),
      locale: locale,
      updateRequired: updateRequired,
    ),
  );
  await tester.runAsync(h.session.restore); // no stored token -> login screen
  await tester.pumpAndSettle();
  return h;
}

Future<void> _signIn(WidgetTester tester, Harness h,
    {String password = 'secret'}) async {
  h.backend.on('GET /api/v1/me/driver-context', 200, contextJson());
  await tester.enterText(find.byKey(const Key('employee-no')), 'D-001');
  await tester.enterText(find.byKey(const Key('password')), password);
  await tester.tap(find.byKey(const Key('sign-in')));
  await tester
      .runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
  await tester.pumpAndSettle();
}

Future<void> _openForm(WidgetTester tester) async {
  await tester
      .runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('fill-v-1')));
  await tester.pumpAndSettle();
}

/// Let real file I/O (photo copies) and the fake test clock advance in turns.
Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester
        .runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
    await tester.pump();
  }
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('starts on the Arabic, right-to-left login screen',
      (tester) async {
    await _start(tester);
    expect(find.text('دخول السائق'), findsOneWidget);
    expect(Directionality.of(tester.element(find.byType(LoginScreen))),
        TextDirection.rtl);
  });

  testWidgets('English locale renders left-to-right', (tester) async {
    await _start(tester, locale: const Locale('en'));
    expect(find.text('Driver sign-in'), findsOneWidget);
    expect(Directionality.of(tester.element(find.byType(LoginScreen))),
        TextDirection.ltr);
  });

  testWidgets('wrong password shows an Arabic error', (tester) async {
    final h = await _start(tester);
    h.backend
        .on('POST /api/v1/auth/login', 401, {'detail': 'invalid_credentials'});
    await _signIn(tester, h, password: 'wrong');
    expect(
        find.text('الرقم الوظيفي أو كلمة المرور غير صحيحة.'), findsOneWidget);
  });

  testWidgets('after sign-in the driver sees the assigned vehicle',
      (tester) async {
    final h = await _start(tester);
    h.backend.on('POST /api/v1/auth/login', 200, tokensJson());
    await _signIn(tester, h);
    await tester
        .runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
    await tester.pumpAndSettle();
    expect(find.byType(HomeScreen), findsOneWidget);
    expect(find.text('ا ب ج 1234'), findsOneWidget);
    expect(find.text('آخر قراءة مسجلة: 50000 كم'), findsOneWidget);
    expect(find.byKey(const Key('fill-v-1')), findsOneWidget);
  });

  testWidgets(
      'a fill needs both photos, shows hints, and is saved to the outbox',
      (tester) async {
    final h = await _start(tester);
    h.backend
      ..on('POST /api/v1/auth/login', 200, tokensJson())
      ..on('POST /api/v1/transactions', 503,
          {'detail': 'unavailable'}); // stays queued
    await _signIn(tester, h);
    await _openForm(tester);
    expect(find.byType(FillFormScreen), findsOneWidget);

    // Instant hints, computed on the phone.
    await tester.enterText(find.byKey(const Key('odometer')), '49000');
    await tester.enterText(find.byKey(const Key('quantity')), '90');
    await tester.pumpAndSettle();
    // Price pre-filled with the official price; total computed.
    final total = tester.widget<TextField>(find.byKey(const Key('total')));
    expect(total.controller!.text, '1395.00');
    // The hints are further down the form (built when scrolled into view).
    final form = find.byType(Scrollable).first;
    await tester.scrollUntilVisible(find.byKey(const Key('hint-overTank')), 200,
        scrollable: form);
    expect(find.byKey(const Key('hint-odoBelowLast')), findsOneWidget);
    expect(find.byKey(const Key('hint-overTank')), findsOneWidget);

    // Photos are required.
    await tester.scrollUntilVisible(find.byKey(const Key('save-fill')), 200,
        scrollable: form);
    await tester.tap(find.byKey(const Key('save-fill')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('photos-required')), findsOneWidget);

    // Back to the very top (photos sit just below the app bar).
    await tester.drag(form, const Offset(0, 3000));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('photo-receipt')));
    await tester.tap(find.byKey(const Key('photo-odometer')));
    await _settle(
        tester); // the receipt is offered to OCR (unmocked here: no pre-fill)
    await tester.enterText(find.byKey(const Key('odometer')), '50500');
    await tester.enterText(find.byKey(const Key('quantity')), '40');
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.byKey(const Key('save-fill')), 200,
        scrollable: form);
    expect(find.byKey(const Key('hint-odoBelowLast')), findsNothing);

    await tester.scrollUntilVisible(find.byKey(const Key('save-fill')), 200,
        scrollable: form);
    await tester.tap(find.byKey(const Key('save-fill')));
    await _settle(tester);
    expect(find.byType(HomeScreen), findsOneWidget);

    final items = await tester.runAsync(h.store.all);
    final item = items!.single;
    expect(item.payload['odometer_km'], 50500);
    expect(item.payload['quantity'], '40.00');
    expect(item.payload['total_amount'], '620.00');
    expect(item.payload['fill_type'], 'full');
    expect({for (final p in item.photos) p.kind}, {'receipt', 'odometer'});
    expect(item.state, QueueState.pending);
    expect(find.byKey(const Key('sync')), findsOneWidget);
  });

  testWidgets(
      'the receipt photo pre-fills empty fields, marks unsure ones, '
      'and never overwrites what the driver typed', (tester) async {
    final h = await _start(tester, locale: const Locale('en'));
    Map<String, Object?> field(String v, {bool check = false}) => {
          'value': v,
          'confidence': check ? 0.42 : 0.97,
          'source': 'ocr',
          'check': check,
        };
    h.backend
      ..on('POST /api/v1/auth/login', 200, tokensJson())
      ..on('POST /api/v1/ocr/scans', 202, {
        'id': 'scan-1',
        'status': 'done',
        'error': null,
        'fields': {
          'quantity': field('41.20'),
          'unit_price': field('15.50'),
          'total_amount': field('638.60', check: true),
          'receipt_no': field('415002'),
        },
      });
    await _signIn(tester, h);
    await _openForm(tester);

    // The driver typed the quantity before taking the photo: it is kept.
    await tester.enterText(find.byKey(const Key('quantity')), '40');
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('photo-receipt')));
    await _settle(tester);

    // The receipt number sits further down the (lazily built) form.
    await tester.scrollUntilVisible(find.byKey(const Key('receipt-no')), 200,
        scrollable: find.byType(Scrollable).first);
    TextField input(String key) =>
        tester.widget<TextField>(find.byKey(Key(key)));
    String text(String key) => input(key).controller!.text;
    String? note(String key) => input(key).decoration!.helperText;
    const confirm = 'Read from the receipt, please confirm';
    const unsure = 'Read from the receipt but unsure, compare with the receipt';
    expect(text('quantity'), '40');
    expect(note('quantity'), isNull);
    expect(text('price'), '15.50'); // replaced the official price pre-fill
    expect(note('price'), confirm);
    expect(text('total'), '638.60');
    expect(note('total'), unsure);
    expect(text('receipt-no'), '415002');
    expect(note('receipt-no'), confirm);
    expect(find.byKey(const Key('reading-receipt')), findsNothing);

    // Correcting a pre-filled value removes its mark.
    await tester.enterText(find.byKey(const Key('total')), '620.00');
    await tester.pumpAndSettle();
    expect(note('total'), isNull);
    expect(h.backend.calls('POST', '/api/v1/ocr/scans'), hasLength(1));
  });

  testWidgets('without OCR on the server the form works as before',
      (tester) async {
    final h = await _start(tester, locale: const Locale('en'));
    h.backend
      ..on('POST /api/v1/auth/login', 200, tokensJson())
      ..on('POST /api/v1/ocr/scans', 503, {'detail': 'ocr_unavailable'});
    await _signIn(tester, h);
    await _openForm(tester);
    await tester.tap(find.byKey(const Key('photo-receipt')));
    await _settle(tester);
    expect(find.byKey(const Key('reading-receipt')), findsNothing);
    expect(find.textContaining('Read from the receipt'), findsNothing);
    await tester.scrollUntilVisible(find.byKey(const Key('receipt-no')), 200,
        scrollable: find.byType(Scrollable).first);
    expect(
        tester
            .widget<TextField>(find.byKey(const Key('receipt-no')))
            .controller!
            .text,
        isEmpty);
  });

  testWidgets('a too-old app version blocks the app', (tester) async {
    await _start(tester, updateRequired: ValueNotifier(true));
    expect(find.byType(UpdateRequiredScreen), findsOneWidget);
  });

  testWidgets('offline start-up with a cached profile opens the app',
      (tester) async {
    final h = Harness();
    h.tokens
      ..refreshToken = 'saved'
      ..user = '{"id":"u-1","employee_no":"D-001","full_name_ar":"سائق تجريبي",'
          '"full_name_en":"Demo Driver","role":"driver","must_change_password":false}';
    h.backend.offline = true;
    await tester.pumpWidget(FuelTrackApp(
        session: h.session, sync: h.sync, capturer: FakeCapturer(h.dir)));
    await tester.runAsync(h.session.restore);
    await tester
        .runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
    await tester.pumpAndSettle();
    expect(find.byType(HomeScreen), findsOneWidget);
    expect(find.byKey(const Key('offline')), findsOneWidget);
  });
}
