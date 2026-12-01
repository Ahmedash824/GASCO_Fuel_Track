import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:fueltrack_driver/app.dart';

void main() {
  testWidgets('starts in Arabic, right-to-left', (tester) async {
    await tester.pumpWidget(const FuelTrackApp());
    await tester.pumpAndSettle();

    expect(find.text('جاسكو فيول تراك'), findsOneWidget);
    final dir = Directionality.of(tester.element(find.byType(HomeScreen)));
    expect(dir, TextDirection.rtl);
  });

  testWidgets('English locale renders left-to-right', (tester) async {
    await tester.pumpWidget(const FuelTrackApp(locale: Locale('en')));
    await tester.pumpAndSettle();

    expect(find.text('GASCO FuelTrack'), findsOneWidget);
    final dir = Directionality.of(tester.element(find.byType(HomeScreen)));
    expect(dir, TextDirection.ltr);
  });
}
