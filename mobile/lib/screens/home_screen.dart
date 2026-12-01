import 'package:flutter/material.dart';

import '../auth/session.dart';
import '../capture/photo_capturer.dart';
import '../capture/receipt_reader.dart';
import '../data/models.dart';
import '../l10n/app_localizations.dart';
import '../sync/sync_service.dart';
import 'fill_form_screen.dart';
import 'history_screen.dart';
import 'labels.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.session,
    required this.sync,
    required this.capturer,
  });

  final SessionController session;
  final SyncService sync;
  final PhotoCapturer capturer;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  @override
  void initState() {
    super.initState();
    // Fresh vehicles/prices and anything queued, as soon as the screen opens.
    widget.sync.syncNow(force: true);
  }

  Future<void> _logout() async {
    final l10n = AppLocalizations.of(context);
    if (widget.sync.pendingCount > 0) {
      final ok = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          content: Text(l10n.logoutWithPending(widget.sync.pendingCount)),
          actions: [
            TextButton(
                onPressed: () => Navigator.pop(ctx, false),
                child: Text(l10n.cancel)),
            TextButton(
                onPressed: () => Navigator.pop(ctx, true),
                child: Text(l10n.signOut)),
          ],
        ),
      );
      if (ok != true) return;
    }
    await widget.session.logout();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final user = widget.session.user!;
    final isArabic = Localizations.localeOf(context).languageCode == 'ar';
    final name =
        isArabic ? user.fullNameAr : (user.fullNameEn ?? user.fullNameAr);

    return ListenableBuilder(
      listenable: widget.sync,
      builder: (context, _) {
        final sync = widget.sync;
        final ctx = sync.context;
        final vehicles = ctx?.vehicles ?? const <DriverVehicle>[];
        final skew = ctx?.clockSkew;
        return Scaffold(
          appBar: AppBar(
            title: Text(l10n.appTitle),
            actions: [
              _SyncBadge(sync: sync),
              IconButton(
                key: const Key('history'),
                tooltip: l10n.history,
                icon: const Icon(Icons.history),
                onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute(builder: (_) => HistoryScreen(sync: sync)),
                ),
              ),
              IconButton(
                key: const Key('sign-out'),
                tooltip: l10n.signOut,
                icon: const Icon(Icons.logout),
                onPressed: _logout,
              ),
            ],
          ),
          body: RefreshIndicator(
            onRefresh: () => sync.syncNow(force: true),
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Text(l10n.welcomeName(name),
                    style: Theme.of(context).textTheme.headlineSmall),
                Text(user.employeeNo, textDirection: TextDirection.ltr),
                const SizedBox(height: 12),
                if (sync.offline || widget.session.isOffline)
                  _Banner(
                      key: const Key('offline'),
                      icon: Icons.cloud_off,
                      color: Colors.blueGrey,
                      text: l10n.offlineBanner),
                if (skew != null && skew.abs() > const Duration(minutes: 10))
                  _Banner(
                    key: const Key('clock'),
                    icon: Icons.schedule,
                    color: Colors.orange,
                    text: l10n.hintClockWrong('${skew.inMinutes.abs()}'),
                  ),
                if (sync.failedCount > 0)
                  _Banner(
                    key: const Key('failed'),
                    icon: Icons.error,
                    color: Colors.red,
                    text: l10n.failedBanner(sync.failedCount),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(
                          builder: (_) => HistoryScreen(sync: sync)),
                    ),
                  ),
                if (ctx == null)
                  Padding(
                    padding: const EdgeInsets.all(24),
                    child: Text(l10n.noContextYet, textAlign: TextAlign.center),
                  )
                else if (vehicles.isEmpty)
                  Padding(
                    padding: const EdgeInsets.all(24),
                    child: Text(l10n.noVehicles,
                        key: const Key('no-vehicles'),
                        textAlign: TextAlign.center),
                  ),
                for (final v in vehicles)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(v.plateNo,
                              style:
                                  Theme.of(context).textTheme.headlineMedium),
                          Text(
                              '${v.make} ${v.model} · ${fuelLabel(l10n, v.fuelType)}'),
                          if (v.lastOdometerKm != null)
                            Text(l10n.lastOdometer(v.lastOdometerKm!)),
                          const SizedBox(height: 12),
                          SizedBox(
                            height: 64,
                            child: FilledButton.icon(
                              key: Key('fill-${v.id}'),
                              icon:
                                  const Icon(Icons.local_gas_station, size: 28),
                              label: Text(l10n.recordFuel,
                                  style: const TextStyle(fontSize: 20)),
                              onPressed: () => Navigator.of(context).push(
                                MaterialPageRoute(
                                  builder: (_) => FillFormScreen(
                                    sync: sync,
                                    capturer: widget.capturer,
                                    vehicle: v,
                                    reader: ServerReceiptReader(widget.session),
                                  ),
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _SyncBadge extends StatelessWidget {
  const _SyncBadge({required this.sync});

  final SyncService sync;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final pending = sync.pendingCount;
    final icon = sync.syncing
        ? const SizedBox.square(
            dimension: 20, child: CircularProgressIndicator(strokeWidth: 2))
        : Icon(pending == 0 ? Icons.cloud_done : Icons.cloud_upload);
    return IconButton(
      key: const Key('sync'),
      tooltip: pending == 0 ? l10n.allSent : l10n.pendingCount(pending),
      onPressed: () => sync.syncNow(force: true),
      icon: Badge(
          isLabelVisible: pending > 0, label: Text('$pending'), child: icon),
    );
  }
}

class _Banner extends StatelessWidget {
  const _Banner(
      {super.key,
      required this.icon,
      required this.color,
      required this.text,
      this.onTap});

  final IconData icon;
  final Color color;
  final String text;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Card(
        color: color.withValues(alpha: 0.12),
        child: ListTile(
            leading: Icon(icon, color: color), title: Text(text), onTap: onTap),
      );
}
