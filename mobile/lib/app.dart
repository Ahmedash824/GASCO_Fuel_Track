import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'auth/session.dart';
import 'capture/photo_capturer.dart';
import 'l10n/app_localizations.dart';
import 'screens/change_password_screen.dart';
import 'screens/home_screen.dart';
import 'screens/login_screen.dart';
import 'sync/sync_service.dart';

/// Root widget. Arabic is the default locale (drivers' primary language), so the
/// whole app renders right-to-left unless English is chosen.
class FuelTrackApp extends StatelessWidget {
  const FuelTrackApp({
    super.key,
    required this.session,
    required this.sync,
    required this.capturer,
    ValueNotifier<bool>? updateRequired,
    this.locale = const Locale('ar'),
  }) : _updateRequired = updateRequired;

  final SessionController session;
  final SyncService sync;
  final PhotoCapturer capturer;
  final ValueNotifier<bool>? _updateRequired;
  final Locale locale;

  @override
  Widget build(BuildContext context) {
    final updateRequired = _updateRequired ?? ValueNotifier(false);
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
        listenable: Listenable.merge([session, updateRequired]),
        builder: (context, _) {
          if (updateRequired.value) return const UpdateRequiredScreen();
          return switch (session.status) {
            SessionStatus.starting =>
              const Scaffold(body: Center(child: CircularProgressIndicator())),
            SessionStatus.signedOut => LoginScreen(session: session),
            SessionStatus.mustChangePassword =>
              ChangePasswordScreen(session: session),
            SessionStatus.signedIn =>
              HomeScreen(session: session, sync: sync, capturer: capturer),
          };
        },
      ),
    );
  }
}

/// Shown when the server requires a newer app version. Fills already captured stay on
/// the phone and are sent by the updated app.
class UpdateRequiredScreen extends StatelessWidget {
  const UpdateRequiredScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.system_update, size: 72),
              const SizedBox(height: 16),
              Text(l10n.updateRequired,
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.titleLarge),
            ],
          ),
        ),
      ),
    );
  }
}
