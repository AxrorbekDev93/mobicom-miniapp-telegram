import 'package:flutter/material.dart';

import 'icons.dart';
import 'screens/login_screen.dart';
import 'state.dart';
import 'ui.dart';

/// Guests browse freely; signing in is asked only for customer actions (cart, orders, profile).
/// Returns true when the customer is signed in (already, or after the login screen).
Future<bool> requireLogin(BuildContext context) async {
  final state = AppScope.read(context);
  if (state.loggedIn) return true;
  await Navigator.of(context).push(MaterialPageRoute(fullscreenDialog: true, builder: (_) => const LoginScreen()));
  return state.loggedIn;
}

/// Placeholder for customer-only tabs while browsing as a guest.
class GuestGate extends StatelessWidget {
  const GuestGate({super.key, required this.title, required this.icon, required this.text});
  final String title, text;
  final IconData icon;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(title)),
        body: Center(
          child: Padding(
            padding: const EdgeInsets.all(32),
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              Container(
                width: 72,
                height: 72,
                decoration: BoxDecoration(color: Brand.red.withValues(alpha: .08), shape: BoxShape.circle),
                child: Icon(icon, color: Brand.red, size: 30),
              ),
              const SizedBox(height: 18),
              Text(text,
                  textAlign: TextAlign.center,
                  style: const TextStyle(fontSize: 15, color: Brand.ink, height: 1.4)),
              const SizedBox(height: 20),
              SizedBox(
                width: 220,
                child: FilledButton.icon(
                  onPressed: () => requireLogin(context),
                  icon: const Icon(AppIcons.profile, size: 18),
                  label: const Text('Kirish'),
                ),
              ),
            ]),
          ),
        ),
      );
}
