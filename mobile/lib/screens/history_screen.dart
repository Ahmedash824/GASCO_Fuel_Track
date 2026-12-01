import 'package:flutter/material.dart';
import 'package:intl/intl.dart' as intl;

import '../api/api_client.dart';
import '../data/models.dart';
import '../l10n/app_localizations.dart';
import '../sync/sync_service.dart';
import 'labels.dart';

/// The driver's fills: first those still on the phone (waiting, or refused), then the
/// server's records with their review status and the reviewer's reason.
class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key, required this.sync});

  final SyncService sync;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  List<ServerTransaction>? _server;
  bool _offline = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final rows = await widget.sync.serverHistory();
      if (mounted) {
        setState(() {
          _server = rows;
          _offline = false;
        });
      }
    } on ApiException {
      if (mounted) setState(() => _offline = true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final fmt =
        intl.DateFormat.yMMMd(Localizations.localeOf(context).toString())
            .add_jm();
    return Scaffold(
      appBar: AppBar(title: Text(l10n.history)),
      body: ListenableBuilder(
        listenable: widget.sync,
        builder: (context, _) {
          final owner = widget.sync.session.user?.id;
          final local = widget.sync.items
              .where((i) => i.ownerId == owner && i.state != QueueState.done)
              .toList();
          final server = _server ?? const <ServerTransaction>[];
          return RefreshIndicator(
            onRefresh: () async {
              await widget.sync.syncNow(force: true);
              await _load();
            },
            child: ListView(
              padding: const EdgeInsets.all(12),
              children: [
                for (final item in local)
                  Card(
                    key: Key('local-${item.clientUuid}'),
                    child: ListTile(
                      leading: Icon(
                        item.state == QueueState.failed
                            ? Icons.error
                            : Icons.cloud_upload,
                        color: item.state == QueueState.failed
                            ? Colors.red
                            : Colors.blueGrey,
                      ),
                      title: Text(
                        '${item.payload['quantity']} · ${fmt.format(DateTime.parse(item.payload['fueled_at'] as String).toLocal())}',
                      ),
                      subtitle: Text(
                        item.state == QueueState.failed
                            ? failureText(l10n, item.lastError)
                            : l10n.waitingToSend,
                      ),
                      trailing: item.state == QueueState.failed
                          ? IconButton(
                              tooltip: l10n.remove,
                              icon: const Icon(Icons.delete_outline),
                              onPressed: () =>
                                  widget.sync.discard(item.clientUuid),
                            )
                          : null,
                    ),
                  ),
                if (_offline)
                  Padding(
                    padding: const EdgeInsets.all(12),
                    child:
                        Text(l10n.historyOffline, textAlign: TextAlign.center),
                  ),
                for (final tx in server)
                  Card(
                    key: Key('server-${tx.id}'),
                    child: ListTile(
                      leading: Icon(
                        switch (tx.status) {
                          'verified' => Icons.verified,
                          'rejected' => Icons.cancel,
                          'needs_review' => Icons.rate_review,
                          _ => Icons.cloud_done,
                        },
                        color: switch (tx.status) {
                          'verified' => Colors.teal,
                          'rejected' => Colors.red,
                          'needs_review' => Colors.orange,
                          _ => Colors.blue,
                        },
                      ),
                      title: Text(
                          '${tx.plateNo} · ${tx.quantity} ${tx.unit == 'm3' ? l10n.unitM3 : l10n.unitL}'),
                      subtitle: Text(
                        [
                          fmt.format(tx.fueledAt.toLocal()),
                          statusLabel(l10n, tx.status),
                          if (tx.rejectionReason != null) tx.rejectionReason!,
                        ].join(' · '),
                      ),
                    ),
                  ),
                if (_server != null && server.isEmpty && local.isEmpty)
                  Padding(
                    padding: const EdgeInsets.all(24),
                    child: Text(l10n.noHistory, textAlign: TextAlign.center),
                  ),
              ],
            ),
          );
        },
      ),
    );
  }
}
