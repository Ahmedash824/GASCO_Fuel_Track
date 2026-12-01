import 'package:flutter/material.dart';

import '../auth/session.dart';
import '../l10n/app_localizations.dart';
import 'errors.dart';

/// Shown after sign-in when an administrator set the password (one-time password).
class ChangePasswordScreen extends StatefulWidget {
  const ChangePasswordScreen({super.key, required this.session});

  final SessionController session;

  @override
  State<ChangePasswordScreen> createState() => _ChangePasswordScreenState();
}

class _ChangePasswordScreenState extends State<ChangePasswordScreen> {
  final _formKey = GlobalKey<FormState>();
  final _current = TextEditingController();
  final _next = TextEditingController();
  final _confirm = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final l10n = AppLocalizations.of(context);
    try {
      await widget.session.changePassword(_current.text, _next.text);
    } catch (e) {
      if (mounted) setState(() => _error = errorText(l10n, e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    String? required(String? v) =>
        (v == null || v.isEmpty) ? l10n.required : null;

    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.forcedPasswordTitle),
        actions: [
          TextButton(
              onPressed: widget.session.logout, child: Text(l10n.signOut)),
        ],
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Form(
            key: _formKey,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(l10n.forcedPasswordIntro),
                const SizedBox(height: 16),
                if (_error != null) ...[
                  Text(
                    _error!,
                    key: const Key('password-error'),
                    style:
                        TextStyle(color: Theme.of(context).colorScheme.error),
                  ),
                  const SizedBox(height: 12),
                ],
                TextFormField(
                  key: const Key('current-password'),
                  controller: _current,
                  obscureText: true,
                  decoration: InputDecoration(labelText: l10n.currentPassword),
                  validator: required,
                ),
                const SizedBox(height: 12),
                TextFormField(
                  key: const Key('new-password'),
                  controller: _next,
                  obscureText: true,
                  decoration: InputDecoration(
                    labelText: l10n.newPassword,
                    helperText: l10n.passwordPolicy,
                    helperMaxLines: 3,
                  ),
                  validator: required,
                ),
                const SizedBox(height: 12),
                TextFormField(
                  key: const Key('confirm-password'),
                  controller: _confirm,
                  obscureText: true,
                  decoration: InputDecoration(labelText: l10n.confirmPassword),
                  validator: (v) =>
                      v == _next.text ? null : l10n.passwordMismatch,
                ),
                const SizedBox(height: 24),
                FilledButton(
                  key: const Key('save-password'),
                  onPressed: _busy ? null : _submit,
                  child: Text(l10n.savePassword),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
