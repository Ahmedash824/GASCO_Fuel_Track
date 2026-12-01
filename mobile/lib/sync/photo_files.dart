import 'dart:io';

import 'package:path/path.dart' as p;

/// Photos waiting to be uploaded live in the app's private documents folder (not the
/// gallery), one folder per captured fill, and are deleted once uploaded.
class PhotoFiles {
  PhotoFiles(this.root);

  final Directory root;

  /// Copy a freshly captured photo into the outbox folder; returns the kept path.
  Future<String> keep(String sourcePath, String clientUuid, String kind) async {
    final dir = Directory(p.join(root.path, 'outbox', clientUuid));
    await dir.create(recursive: true);
    final target = p.join(dir.path, '$kind.jpg');
    await File(sourcePath).copy(target);
    return target;
  }

  Future<List<int>> read(String path) => File(path).readAsBytes();

  Future<bool> exists(String path) => File(path).exists();

  Future<void> removeFor(String clientUuid) async {
    final dir = Directory(p.join(root.path, 'outbox', clientUuid));
    if (await dir.exists()) await dir.delete(recursive: true);
  }
}
