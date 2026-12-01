import 'dart:async';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter/material.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import 'api/api_client.dart';
import 'app.dart';
import 'auth/session.dart';
import 'auth/token_store.dart';
import 'capture/photo_capturer.dart';
import 'config.dart';
import 'data/queue_store.dart';
import 'sync/photo_files.dart';
import 'sync/sync_service.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final api = ApiClient();
  final session = SessionController(api: api, store: SecureTokenStore());
  final docs = await getApplicationDocumentsDirectory();
  final store = await SqfliteQueueStore.open(p.join(docs.path, 'fueltrack.db'));
  final sync =
      SyncService(session: session, store: store, files: PhotoFiles(docs));
  final updateRequired = ValueNotifier(false);

  runApp(
    FuelTrackApp(
      session: session,
      sync: sync,
      capturer: CameraCapturer(),
      updateRequired: updateRequired,
    ),
  );

  await sync.load();
  await session.restore();
  sync.start(connectivityChanges: Connectivity().onConnectivityChanged);
  // Back from the background (e.g. after paying at the pump): send what is waiting.
  AppLifecycleListener(onResume: () => unawaited(sync.syncNow(force: true)));
  unawaited(_checkVersion(api, updateRequired));
}

Future<void> _checkVersion(
    ApiClient api, ValueNotifier<bool> updateRequired) async {
  try {
    final v = await api.mobileVersion();
    updateRequired.value =
        compareVersions(appVersion, v['min_version'] as String) < 0;
  } on ApiException {
    // Offline: check again next start.
  }
}
