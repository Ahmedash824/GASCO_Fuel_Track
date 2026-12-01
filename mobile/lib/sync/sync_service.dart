import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart';

import '../api/api_client.dart';
import '../auth/session.dart';
import '../data/models.dart';
import '../data/queue_store.dart';
import 'photo_files.dart';

/// Sends captured fills to the server, surviving no signal, app restarts and lost
/// responses.
///
/// Per fill: POST /transactions (idempotent on client_uuid) -> upload each photo
/// (idempotent per file) -> delete the local copies. A network or server failure is
/// retried with exponential backoff (30 s doubling, max 30 min); a refusal a retry
/// cannot fix (e.g. duplicate receipt) marks the fill `failed` with the reason.
class SyncService extends ChangeNotifier {
  SyncService({
    required this.session,
    required this.store,
    required this.files,
    DateTime Function()? clock,
  }) : _now = clock ?? (() => DateTime.now().toUtc());

  final SessionController session;
  final QueueStore store;
  final PhotoFiles files;
  final DateTime Function() _now;

  List<QueueItem> _items = [];
  DriverContext? _context;
  bool _syncing = false;
  DateTime? _lastSuccess;
  bool _offline = false;
  Timer? _timer;
  StreamSubscription<Object?>? _connectivity;
  Future<void>? _running;

  List<QueueItem> get items => List.unmodifiable(_items);
  DriverContext? get context => _context;
  bool get syncing => _syncing;
  bool get offline => _offline;
  DateTime? get lastSuccess => _lastSuccess;

  String? get _owner => session.user?.id;

  /// Fills of the signed-in driver still to send.
  int get pendingCount =>
      _items.where((i) => i.ownerId == _owner && i.needsSync).length;

  int get failedCount => _items
      .where((i) => i.ownerId == _owner && i.state == QueueState.failed)
      .length;

  static Duration backoff(int attempts) =>
      Duration(seconds: min(30 * pow(2, max(attempts - 1, 0)).toInt(), 1800));

  Future<void> load() async {
    _items = await store.all();
    final cached = await store.loadContext();
    if (cached != null) _context = DriverContext.fromJson(cached);
    notifyListeners();
  }

  /// Start periodic and connectivity-triggered syncing (while the app is running).
  void start(
      {Stream<Object?>? connectivityChanges,
      Duration every = const Duration(minutes: 1)}) {
    _timer?.cancel();
    _timer = Timer.periodic(every, (_) => unawaited(syncNow()));
    _connectivity?.cancel();
    _connectivity =
        connectivityChanges?.listen((_) => unawaited(syncNow(force: true)));
  }

  @override
  void dispose() {
    _timer?.cancel();
    _connectivity?.cancel();
    super.dispose();
  }

  /// Fetch vehicles, stations and prices for offline use. Keeps the cached copy offline.
  Future<void> refreshContext() async {
    try {
      final json = await session.authorized(session.api.driverContext);
      final fetched = _now();
      await store
          .saveContext({...json, 'fetched_at': fetched.toIso8601String()});
      _context = DriverContext.fromJson(json, fetchedAt: fetched);
      _offline = false;
      notifyListeners();
    } on ApiException catch (e) {
      if (e.code == ApiException.network) {
        _offline = true;
        notifyListeners();
        return;
      }
      rethrow;
    }
  }

  /// Save a captured fill (and its photos) locally, then try to send it.
  Future<QueueItem> enqueue(
      Map<String, dynamic> payload, Map<String, String> photos) async {
    final owner = _owner;
    if (owner == null) throw StateError('not signed in');
    final clientUuid = payload['client_uuid'] as String;
    final kept = <QueuedPhoto>[];
    for (final entry in photos.entries) {
      kept.add(QueuedPhoto(
          kind: entry.key,
          path: await files.keep(entry.value, clientUuid, entry.key)));
    }
    final item = QueueItem(
      clientUuid: clientUuid,
      ownerId: owner,
      createdAt: _now(),
      payload: payload,
      photos: kept,
    );
    await store.put(item);
    _items = await store.all();
    notifyListeners();
    unawaited(syncNow(force: true));
    return item;
  }

  /// Remove a fill the server refused (after the driver has read the reason).
  Future<void> discard(String clientUuid) async {
    await store.delete(clientUuid);
    await files.removeFor(clientUuid);
    _items = await store.all();
    notifyListeners();
  }

  /// Send everything that is due. Concurrent callers share one run.
  Future<void> syncNow({bool force = false}) =>
      _running ??= _run(force).whenComplete(() => _running = null);

  Future<void> _run(bool force) async {
    if (session.status != SessionStatus.signedIn) return;
    _syncing = true;
    notifyListeners();
    try {
      _items = await store.all();
      final now = _now();
      final due = _items
          .where((i) => i.ownerId == _owner && i.needsSync)
          .where((i) =>
              force ||
              i.nextAttemptAt == null ||
              !i.nextAttemptAt!.isAfter(now))
          .toList()
        ..sort((a, b) =>
            a.createdAt.compareTo(b.createdAt)); // oldest first: odometer order
      for (final item in due) {
        final keepGoing = await _syncOne(item);
        if (!keepGoing) break;
      }
      if (due.isNotEmpty || force) await refreshContext();
    } on ApiException catch (e) {
      if (e.code == ApiException.network) {
        _offline = true;
      }
    } finally {
      _items = await store.all();
      _syncing = false;
      notifyListeners();
    }
  }

  /// Returns false when the remaining items should wait (offline, signed out).
  Future<bool> _syncOne(QueueItem item) async {
    try {
      if (item.state == QueueState.pending) {
        final tx = await session
            .authorized((t) => session.api.createTransaction(t, item.payload));
        item
          ..serverId = tx['id'] as String
          ..serverStatus = tx['status'] as String
          ..state = QueueState.created;
        await store.put(item);
      }
      for (final photo in item.photos.where((p) => !p.uploaded)) {
        if (!await files.exists(photo.path)) {
          photo.uploaded =
              true; // lost locally (cleared storage): nothing to send
          continue;
        }
        final bytes = await files.read(photo.path);
        await session.authorized((t) =>
            session.api.uploadPhoto(t, item.serverId!, photo.kind, bytes));
        photo.uploaded = true;
        await store.put(item);
      }
      item
        ..state = QueueState.done
        ..attempts = 0
        ..nextAttemptAt = null
        ..lastError = null;
      await store.put(item);
      await files.removeFor(item.clientUuid);
      _offline = false;
      _lastSuccess = _now();
      return true;
    } on ApiException catch (e) {
      if (e.code == ApiException.network) {
        await _retryLater(item, e.code);
        _offline = true;
        return false; // no signal: the other items would fail the same way
      }
      if (e.code == 'session_expired') {
        return false; // the driver must sign in again; items stay queued
      }
      final transient =
          e.statusCode >= 500 || e.statusCode == 408 || e.statusCode == 429;
      if (transient) {
        await _retryLater(item, e.code);
        return true;
      }
      item
        ..state = QueueState.failed
        ..lastError =
            e.problems.isEmpty ? e.code : '${e.code}:${e.problems.join(",")}';
      await store.put(item);
      return true;
    }
  }

  Future<void> _retryLater(QueueItem item, String error) async {
    item
      ..attempts = item.attempts + 1
      ..nextAttemptAt = _now().add(backoff(item.attempts + 1))
      ..lastError = error;
    await store.put(item);
  }

  /// Server-side history of the driver's fills (status, reviewer's rejection reason).
  Future<List<ServerTransaction>> serverHistory() async {
    final rows = await session.authorized(session.api.myTransactions);
    return [for (final r in rows) ServerTransaction.fromJson(r)];
  }
}
