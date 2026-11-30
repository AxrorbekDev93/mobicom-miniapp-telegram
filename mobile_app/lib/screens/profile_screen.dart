import 'package:flutter/material.dart';

import '../icons.dart';
import '../config.dart';
import 'cashback_screen.dart';
import '../state.dart';
import '../ui.dart';

class ProfileScreen extends StatelessWidget {
  const ProfileScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = AppScope.of(context);
    final c = state.customer;
    return Scaffold(
      appBar: AppBar(title: const Text('Profil')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(children: [
              Container(
                width: 52,
                height: 52,
                decoration: BoxDecoration(gradient: Brand.gradient, borderRadius: BorderRadius.circular(Brand.radius)),
                child: Icon(AppIcons.storeOn, color: Colors.white),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(c?.storeName ?? '—', style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: Brand.ink)),
                  const SizedBox(height: 2),
                  Text(c?.phone ?? '', style: const TextStyle(color: Brand.muted)),
                ]),
              ),
            ]),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: ListTile(
            leading: Icon(AppIcons.cashback, color: Brand.green),
            title: const Text('Keshbek hamyoni'),
            subtitle: const Text('Balans va tarix'),
            trailing: Icon(AppIcons.next),
            onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const CashbackScreen())),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: Column(children: [
            ListTile(leading: Icon(AppIcons.badge), title: const Text('SAP kod'), trailing: Text(c?.sapId ?? '—')),
            const Divider(height: 1),
            ListTile(
              leading: Icon(AppIcons.verified),
              title: const Text('Holat'),
              trailing: Text(c?.status == 'approved' ? 'Tasdiqlangan' : (c?.status ?? '—')),
            ),
          ]),
        ),
        const SizedBox(height: 12),
        Card(
          child: ListTile(
            leading: Icon(AppIcons.logout, color: Brand.red),
            title: const Text('Chiqish', style: TextStyle(color: Brand.red)),
            onTap: () async {
              final ok = await showDialog<bool>(
                context: context,
                builder: (d) => AlertDialog(
                  title: const Text('Hisobdan chiqasizmi?'),
                  actions: [
                    TextButton(onPressed: () => Navigator.pop(d, false), child: const Text('Yo‘q')),
                    TextButton(onPressed: () => Navigator.pop(d, true), child: const Text('Ha, chiqish')),
                  ],
                ),
              );
              if (ok == true) await state.logout();
            },
          ),
        ),
        const SizedBox(height: 24),
        Center(child: Text('Server: ${AppConfig.apiBase}', style: const TextStyle(color: Brand.muted, fontSize: 11.5))),
      ]),
    );
  }
}
