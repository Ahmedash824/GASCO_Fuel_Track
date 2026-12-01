import 'package:flutter/material.dart';

import 'api/api_client.dart';
import 'app.dart';
import 'auth/session.dart';
import 'auth/token_store.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  final session =
      SessionController(api: ApiClient(), store: SecureTokenStore());
  runApp(FuelTrackApp(session: session));
  session.restore();
}
