import 'dart:convert';

/// A vehicle the driver is currently responsible for (from /me/driver-context).
class DriverVehicle {
  DriverVehicle({
    required this.id,
    required this.plateNo,
    required this.make,
    required this.model,
    required this.fuelType,
    required this.secondaryFuelType,
    required this.tankCapacityL,
    required this.cngCapacityM3,
    required this.lastOdometerKm,
  });

  factory DriverVehicle.fromJson(Map<String, dynamic> j) => DriverVehicle(
        id: j['id'] as String,
        plateNo: j['plate_no'] as String,
        make: j['make'] as String,
        model: j['model'] as String,
        fuelType: j['fuel_type'] as String,
        secondaryFuelType: j['secondary_fuel_type'] as String?,
        tankCapacityL: _num(j['tank_capacity_l']),
        cngCapacityM3: _num(j['cng_capacity_m3']),
        lastOdometerKm: j['last_odometer_km'] as int?,
      );

  final String id;
  final String plateNo;
  final String make;
  final String model;
  final String fuelType;
  final String? secondaryFuelType;
  final double? tankCapacityL;
  final double? cngCapacityM3;
  final int? lastOdometerKm;

  List<String> get fuels =>
      [fuelType, if (secondaryFuelType != null) secondaryFuelType!];

  double? capacityFor(String fuel) =>
      fuel == 'cng' ? cngCapacityM3 : tankCapacityL;
}

class Station {
  Station({required this.id, required this.name});

  factory Station.fromJson(Map<String, dynamic> j) =>
      Station(id: j['id'] as String, name: j['name'] as String);

  final String id;
  final String name;
}

/// Everything cached for offline use at the pump.
class DriverContext {
  DriverContext({
    required this.serverTime,
    required this.fetchedAt,
    required this.vehicles,
    required this.stations,
    required this.prices,
  });

  factory DriverContext.fromJson(Map<String, dynamic> j,
          {DateTime? fetchedAt}) =>
      DriverContext(
        serverTime: DateTime.parse(j['server_time'] as String),
        fetchedAt: fetchedAt ??
            DateTime.tryParse(j['fetched_at'] as String? ?? '') ??
            DateTime.now().toUtc(),
        vehicles: [
          for (final v in j['vehicles'] as List<dynamic>)
            DriverVehicle.fromJson(v as Map<String, dynamic>),
        ],
        stations: [
          for (final s in j['stations'] as List<dynamic>)
            Station.fromJson(s as Map<String, dynamic>),
        ],
        prices: {
          for (final p in j['prices'] as List<dynamic>)
            (p as Map<String, dynamic>)['fuel_type'] as String:
                _num(p['unit_price'])!,
        },
      );

  final DateTime serverTime;

  /// When this device fetched the context (device clock), to estimate clock skew.
  final DateTime fetchedAt;
  final List<DriverVehicle> vehicles;
  final List<Station> stations;
  final Map<String, double> prices;

  /// Phone clock minus server clock at fetch time.
  Duration get clockSkew => fetchedAt.difference(serverTime);
}

/// Sync state of one locally captured fill.
enum QueueState {
  /// Not yet accepted by the server.
  pending,

  /// Accepted (server id known); photos still uploading.
  created,

  /// Everything is on the server.
  done,

  /// The server refused it for a reason a retry cannot fix (e.g. duplicate receipt).
  failed,
}

class QueueItem {
  QueueItem({
    required this.clientUuid,
    required this.ownerId,
    required this.createdAt,
    required this.payload,
    required this.photos,
    this.state = QueueState.pending,
    this.serverId,
    this.attempts = 0,
    this.nextAttemptAt,
    this.lastError,
    this.serverStatus,
  });

  factory QueueItem.fromRow(Map<String, Object?> row) => QueueItem(
        clientUuid: row['client_uuid']! as String,
        ownerId: row['owner_id']! as String,
        createdAt: DateTime.parse(row['created_at']! as String),
        payload: jsonDecode(row['payload']! as String) as Map<String, dynamic>,
        photos: [
          for (final p in jsonDecode(row['photos']! as String) as List<dynamic>)
            QueuedPhoto.fromJson(p as Map<String, dynamic>),
        ],
        state: QueueState.values.byName(row['state']! as String),
        serverId: row['server_id'] as String?,
        attempts: row['attempts']! as int,
        nextAttemptAt: row['next_attempt_at'] == null
            ? null
            : DateTime.parse(row['next_attempt_at']! as String),
        lastError: row['last_error'] as String?,
        serverStatus: row['server_status'] as String?,
      );

  final String clientUuid;

  /// User id of the driver who captured it. Only that driver's session sends it
  /// (a shared phone must never submit one driver's fill under another account).
  final String ownerId;
  final DateTime createdAt;

  /// Body for POST /transactions (client_uuid included).
  final Map<String, dynamic> payload;
  final List<QueuedPhoto> photos;
  QueueState state;
  String? serverId;
  int attempts;
  DateTime? nextAttemptAt;
  String? lastError;
  String? serverStatus;

  bool get needsSync =>
      state == QueueState.pending || state == QueueState.created;

  Map<String, Object?> toRow() => {
        'client_uuid': clientUuid,
        'owner_id': ownerId,
        'created_at': createdAt.toIso8601String(),
        'payload': jsonEncode(payload),
        'photos': jsonEncode([for (final p in photos) p.toJson()]),
        'state': state.name,
        'server_id': serverId,
        'attempts': attempts,
        'next_attempt_at': nextAttemptAt?.toIso8601String(),
        'last_error': lastError,
        'server_status': serverStatus,
      };
}

class QueuedPhoto {
  QueuedPhoto({required this.kind, required this.path, this.uploaded = false});

  factory QueuedPhoto.fromJson(Map<String, dynamic> j) => QueuedPhoto(
        kind: j['kind'] as String,
        path: j['path'] as String,
        uploaded: j['uploaded'] as bool? ?? false,
      );

  final String kind;
  final String path;
  bool uploaded;

  Map<String, Object?> toJson() =>
      {'kind': kind, 'path': path, 'uploaded': uploaded};
}

/// A transaction as the server reports it (history screen).
class ServerTransaction {
  ServerTransaction({
    required this.id,
    required this.clientUuid,
    required this.plateNo,
    required this.fueledAt,
    required this.quantity,
    required this.unit,
    required this.status,
    required this.rejectionReason,
    required this.flagCodes,
  });

  factory ServerTransaction.fromJson(Map<String, dynamic> j) =>
      ServerTransaction(
        id: j['id'] as String,
        clientUuid: j['client_uuid'] as String,
        plateNo: j['plate_no'] as String,
        fueledAt: DateTime.parse(j['fueled_at'] as String),
        quantity: j['quantity'] as String,
        unit: j['unit'] as String,
        status: j['status'] as String,
        rejectionReason: j['rejection_reason'] as String?,
        flagCodes: [
          for (final f in j['validation_flags'] as List<dynamic>)
            if ((f as Map<String, dynamic>)['severity'] != 'info')
              f['code'] as String,
        ],
      );

  final String id;
  final String clientUuid;
  final String plateNo;
  final DateTime fueledAt;
  final String quantity;
  final String unit;
  final String status;
  final String? rejectionReason;
  final List<String> flagCodes;
}

double? _num(Object? v) => v == null ? null : double.parse(v.toString());
