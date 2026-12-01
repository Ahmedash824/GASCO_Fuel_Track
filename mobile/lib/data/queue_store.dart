import 'dart:convert';

import 'package:sqflite/sqflite.dart';

import 'models.dart';

/// Local persistence: the outbox of captured fills, and cached reference data.
abstract class QueueStore {
  Future<void> put(QueueItem item);
  Future<List<QueueItem>> all();
  Future<QueueItem?> get(String clientUuid);
  Future<void> delete(String clientUuid);

  Future<void> saveContext(Map<String, dynamic> json);
  Future<Map<String, dynamic>?> loadContext();

  /// Wipe everything (sign-out of a different driver on a shared phone).
  Future<void> clear();
}

class SqfliteQueueStore implements QueueStore {
  SqfliteQueueStore(this._db);

  final Database _db;

  static Future<SqfliteQueueStore> open(String path,
      {DatabaseFactory? factory}) async {
    final f = factory ?? databaseFactory;
    final db = await f.openDatabase(
      path,
      options: OpenDatabaseOptions(
        version: 1,
        onCreate: (db, _) async {
          await db.execute('''
            CREATE TABLE outbox (
              client_uuid TEXT PRIMARY KEY,
              owner_id TEXT NOT NULL,
              created_at TEXT NOT NULL,
              payload TEXT NOT NULL,
              photos TEXT NOT NULL,
              state TEXT NOT NULL,
              server_id TEXT,
              attempts INTEGER NOT NULL DEFAULT 0,
              next_attempt_at TEXT,
              last_error TEXT,
              server_status TEXT
            )''');
          await db
              .execute('CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)');
        },
      ),
    );
    return SqfliteQueueStore(db);
  }

  @override
  Future<void> put(QueueItem item) => _db.insert('outbox', item.toRow(),
      conflictAlgorithm: ConflictAlgorithm.replace);

  @override
  Future<List<QueueItem>> all() async => [
        for (final row in await _db.query('outbox', orderBy: 'created_at DESC'))
          QueueItem.fromRow(row),
      ];

  @override
  Future<QueueItem?> get(String clientUuid) async {
    final rows = await _db
        .query('outbox', where: 'client_uuid = ?', whereArgs: [clientUuid]);
    return rows.isEmpty ? null : QueueItem.fromRow(rows.first);
  }

  @override
  Future<void> delete(String clientUuid) =>
      _db.delete('outbox', where: 'client_uuid = ?', whereArgs: [clientUuid]);

  @override
  Future<void> saveContext(Map<String, dynamic> json) => _db.insert(
        'kv',
        {'k': 'driver_context', 'v': jsonEncode(json)},
        conflictAlgorithm: ConflictAlgorithm.replace,
      );

  @override
  Future<Map<String, dynamic>?> loadContext() async {
    final rows =
        await _db.query('kv', where: 'k = ?', whereArgs: ['driver_context']);
    return rows.isEmpty
        ? null
        : jsonDecode(rows.first['v']! as String) as Map<String, dynamic>;
  }

  @override
  Future<void> clear() async {
    await _db.delete('outbox');
    await _db.delete('kv');
  }

  Future<void> close() => _db.close();
}

/// In-memory store for widget tests.
class MemoryQueueStore implements QueueStore {
  final Map<String, Map<String, Object?>> _rows = {};
  Map<String, dynamic>? _context;

  @override
  Future<void> put(QueueItem item) async =>
      _rows[item.clientUuid] = item.toRow();

  @override
  Future<List<QueueItem>> all() async {
    final items = [for (final r in _rows.values) QueueItem.fromRow(r)];
    items.sort((a, b) => b.createdAt.compareTo(a.createdAt));
    return items;
  }

  @override
  Future<QueueItem?> get(String clientUuid) async {
    final row = _rows[clientUuid];
    return row == null ? null : QueueItem.fromRow(row);
  }

  @override
  Future<void> delete(String clientUuid) async => _rows.remove(clientUuid);

  @override
  Future<void> saveContext(Map<String, dynamic> json) async => _context = json;

  @override
  Future<Map<String, dynamic>?> loadContext() async => _context;

  @override
  Future<void> clear() async {
    _rows.clear();
    _context = null;
  }
}
