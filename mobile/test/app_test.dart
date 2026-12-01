import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:fueltrack_driver/app.dart';
import 'package:fueltrack_driver/auth/token_store.dart';
import 'package:fueltrack_driver/screens/login_screen.dart';

import 'fakes.dart';

Future<FakeBackend> _start(WidgetTester tester,
    {Locale locale = const Locale('ar')}) async {
  final backend = FakeBackend();
  final session = sessionWith(backend);
  await tester.pumpWidget(FuelTrackApp(session: session, locale: locale));
  await session.restore(); // no stored token -> login screen
  await tester.pumpAndSettle();
  return backend;
}

Future<void> _signIn(WidgetTester tester, String password) async {
  await tester.enterText(find.byKey(const Key('employee-no')), 'D-001');
  await tester.enterText(find.byKey(const Key('password')), password);
  await tester.tap(find.byKey(const Key('sign-in')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('starts on the Arabic, right-to-left login screen',
      (tester) async {
    await _start(tester);
    expect(find.text('دخول السائق'), findsOneWidget);
    final dir = Directionality.of(tester.element(find.byType(LoginScreen)));
    expect(dir, TextDirection.rtl);
  });

  testWidgets('English locale renders left-to-right', (tester) async {
    await _start(tester, locale: const Locale('en'));
    expect(find.text('Driver sign-in'), findsOneWidget);
    final dir = Directionality.of(tester.element(find.byType(LoginScreen)));
    expect(dir, TextDirection.ltr);
  });

  testWidgets('empty fields are flagged without calling the server',
      (tester) async {
    final backend = await _start(tester);
    await tester.tap(find.byKey(const Key('sign-in')));
    await tester.pumpAndSettle();
    expect(find.text('حقل مطلوب'), findsNWidgets(2));
    expect(backend.requests, isEmpty);
  });

  testWidgets('successful sign-in shows the driver home screen',
      (tester) async {
    final backend = await _start(tester);
    backend.on('POST /api/v1/auth/login', 200, tokensJson());
    await _signIn(tester, 'secret');
    expect(find.text('مرحباً، سائق تجريبي'), findsOneWidget);
    expect(find.byType(HomeScreen), findsOneWidget);
  });

  testWidgets('wrong password shows an Arabic error and clears the field',
      (tester) async {
    final backend = await _start(tester);
    backend
        .on('POST /api/v1/auth/login', 401, {'detail': 'invalid_credentials'});
    await _signIn(tester, 'wrong');
    expect(
        find.text('الرقم الوظيفي أو كلمة المرور غير صحيحة.'), findsOneWidget);
    final field = tester.widget<EditableText>(
      find.descendant(
          of: find.byKey(const Key('password')),
          matching: find.byType(EditableText)),
    );
    expect(field.controller.text, isEmpty);
  });

  testWidgets('revoked phone gets a clear message', (tester) async {
    final backend = await _start(tester);
    backend.on('POST /api/v1/auth/login', 403, {'detail': 'device_revoked'});
    await _signIn(tester, 'secret');
    expect(find.text('تم حظر هذا الهاتف. تواصل مع المشرف.'), findsOneWidget);
  });

  testWidgets('one-time password forces a password change', (tester) async {
    final backend = await _start(tester);
    backend.on('POST /api/v1/auth/login', 200, tokensJson(mustChange: true));
    await _signIn(tester, 'one-time');
    expect(find.text('تعيين كلمة مرور جديدة'), findsOneWidget);

    await tester.enterText(
        find.byKey(const Key('current-password')), 'one-time');
    await tester.enterText(
        find.byKey(const Key('new-password')), 'My-Own-Password-1');
    await tester.enterText(
        find.byKey(const Key('confirm-password')), 'Different-1');
    await tester.tap(find.byKey(const Key('save-password')));
    await tester.pumpAndSettle();
    expect(find.text('كلمتا المرور غير متطابقتين'), findsOneWidget);

    await tester.enterText(
        find.byKey(const Key('confirm-password')), 'My-Own-Password-1');
    backend.on('POST /api/v1/auth/change-password', 200, tokensJson());
    await tester.tap(find.byKey(const Key('save-password')));
    await tester.pumpAndSettle();
    expect(find.byType(HomeScreen), findsOneWidget);
  });

  testWidgets('sign-out returns to the login screen', (tester) async {
    final backend = await _start(tester);
    backend.on('POST /api/v1/auth/login', 200, tokensJson());
    backend.on('POST /api/v1/auth/logout', 204);
    await _signIn(tester, 'secret');
    await tester.tap(find.byKey(const Key('sign-out')));
    await tester.pumpAndSettle();
    expect(find.byType(LoginScreen), findsOneWidget);
  });

  testWidgets('restores a stored session on start-up', (tester) async {
    final backend = FakeBackend()
      ..on('POST /api/v1/auth/refresh', 200, tokensJson(refresh: 'rotated'));
    final store = MemoryTokenStore(refreshToken: 'saved');
    final session = sessionWith(backend, store);
    await tester.pumpWidget(FuelTrackApp(session: session));
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    await session.restore();
    await tester.pumpAndSettle();
    expect(find.byType(HomeScreen), findsOneWidget);
  });
}
