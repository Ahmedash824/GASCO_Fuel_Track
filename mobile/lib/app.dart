import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'auth/session.dart';
import 'l10n/app_localizations.dart';
import 'screens/change_password_screen.dart';
import 'screens/login_screen.dart';

/// Root widget. Arabic is the default locale (drivers' primary language), so the
/// whole app renders right-to-left unless English is chosen.
class FuelTrackApp extends StatelessWidget {
  const FuelTrackApp(
      {super.key, required this.session, this.locale = const Locale('ar')});

  final SessionController session;
  final Locale locale;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      onGenerateTitle: (context) => AppLocalizations.of(context).appTitle,
      locale: locale,
      supportedLocales: AppLocalizations.supportedLocales,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      theme: ThemeData(colorSchemeSeed: Colors.teal, useMaterial3: true),
      home: ListenableBuilder(
        listenable: session,
        builder: (context, _) => switch (session.status) {
          SessionStatus.starting => const Scaffold(
              body: Center(child: CircularProgressIndicator()),
            ),
          SessionStatus.signedOut => LoginScreen(session: session),
          SessionStatus.mustChangePassword =>
            ChangePasswordScreen(session: session),
          SessionStatus.signedIn => HomeScreen(session: session),
        },
      ),
    );
  }
}

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key, required this.session});

  final SessionController session;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final user = session.user!;
    final isArabic = Localizations.localeOf(context).languageCode == 'ar';
    final name =
        isArabic ? user.fullNameAr : (user.fullNameEn ?? user.fullNameAr);
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.appTitle),
        actions: [
          IconButton(
            key: const Key('sign-out'),
            tooltip: l10n.signOut,
            icon: const Icon(Icons.logout),
            onPressed: session.logout,
          ),
        ],
      ),
      body: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              l10n.welcomeName(name),
              style: Theme.of(context).textTheme.headlineMedium,
            ),
            const SizedBox(height: 4),
            Text(user.employeeNo, textDirection: TextDirection.ltr),
            const SizedBox(height: 12),
            Text(l10n.foundationNotice),
          ],
        ),
      ),
    );
  }
}
