import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../icons.dart';
import '../api.dart';
import '../state.dart';
import '../ui.dart';

/// Phone number -> SMS code -> session token.
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _phone = TextEditingController(text: '+998');
  final _code = TextEditingController();
  bool _codeSent = false;
  bool _busy = false;
  String? _error;

  String get _normalizedPhone {
    final digits = _phone.text.replaceAll(RegExp(r'[^0-9]'), '');
    return '+$digits';
  }

  Future<void> _requestCode() async {
    final phone = _normalizedPhone;
    if (phone.length != 13) {
      setState(() => _error = 'Telefon raqamini +998 XX XXX XX XX ko‘rinishida kiriting');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await AppScope.read(context).api.requestCode(phone);
      setState(() => _codeSent = true);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _verify() async {
    if (_code.text.trim().length != 6) {
      setState(() => _error = '6 xonali kodni kiriting');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final state = AppScope.read(context);
    try {
      final token = await state.api.verifyCode(_normalizedPhone, _code.text.trim());
      await state.login(token);
      if (mounted && Navigator.of(context).canPop()) Navigator.of(context).pop(true);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Brand.surface,
      appBar: Navigator.of(context).canPop()
          ? AppBar(backgroundColor: Brand.surface, leading: const CloseButton())
          : null,
      body: SafeArea(
        child: ListView(
          padding: EdgeInsets.fromLTRB(24, Navigator.of(context).canPop() ? 8 : 48, 24, 24),
          children: [
            Align(
              alignment: Alignment.centerLeft,
              child: Container(
                width: 64,
                height: 64,
                decoration: BoxDecoration(gradient: Brand.gradient, borderRadius: BorderRadius.circular(16)),
                child: Icon(AppIcons.storeOn, color: Colors.white, size: 34),
              ),
            ),
            const SizedBox(height: 24),
            const Text('Mobicom', style: TextStyle(fontSize: 28, fontWeight: FontWeight.w700, color: Brand.ink)),
            const SizedBox(height: 6),
            Text(
              _codeSent ? '$_normalizedPhone raqamiga SMS kod yuborildi' : 'Kirish uchun telefon raqamingizni kiriting',
              style: const TextStyle(color: Brand.muted, fontSize: 15),
            ),
            const SizedBox(height: 28),
            if (!_codeSent)
              TextField(
                controller: _phone,
                keyboardType: TextInputType.phone,
                inputFormatters: [FilteringTextInputFormatter.allow(RegExp(r'[0-9+ ]')), LengthLimitingTextInputFormatter(17)],
                decoration: const InputDecoration(labelText: 'Telefon raqami', prefixIcon: Icon(AppIcons.phone)),
                onSubmitted: (_) => _requestCode(),
              )
            else
              TextField(
                controller: _code,
                autofocus: true,
                keyboardType: TextInputType.number,
                inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(6)],
                style: const TextStyle(fontSize: 22, letterSpacing: 8, fontWeight: FontWeight.w600),
                decoration: const InputDecoration(labelText: 'SMS kod', prefixIcon: Icon(AppIcons.lock)),
                onSubmitted: (_) => _verify(),
              ),
            if (_error != null) ...[
              const SizedBox(height: 12),
              Text(_error!, style: const TextStyle(color: Color(0xFFB91C1C), fontSize: 13.5)),
            ],
            const SizedBox(height: 20),
            FilledButton(
              onPressed: _busy ? null : (_codeSent ? _verify : _requestCode),
              child: _busy
                  ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.4, color: Colors.white))
                  : Text(_codeSent ? 'Kirish' : 'Kod olish'),
            ),
            if (_codeSent)
              TextButton(
                onPressed: _busy
                    ? null
                    : () => setState(() {
                          _codeSent = false;
                          _code.clear();
                          _error = null;
                        }),
                child: const Text('Raqamni o‘zgartirish'),
              ),
          ],
        ),
      ),
    );
  }
}
