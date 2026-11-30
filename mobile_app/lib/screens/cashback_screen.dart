import 'package:flutter/material.dart';

import '../icons.dart';
import '../api.dart';
import '../models.dart';
import '../state.dart';
import '../ui.dart';

/// Cashback wallet: balance, totals and history (same data as the mini app's cashback page).
class CashbackScreen extends StatefulWidget {
  const CashbackScreen({super.key});
  @override
  State<CashbackScreen> createState() => _CashbackScreenState();
}

const _typeLabels = {
  'EARN': 'Keshbek tushdi',
  'EARNED': 'Keshbek tushdi',
  'SPEND': 'Buyurtmada ishlatildi',
  'SPENT': 'Buyurtmada ishlatildi',
  'REDEEM': 'Buyurtmada ishlatildi',
  'REFUND': 'Qaytarildi',
  'REVERSAL': 'Bekor qilindi',
  'ADJUSTMENT': 'Balans o‘zgartirildi',
  'CONVERSION': 'Valyuta almashtirildi',
};

class _CashbackScreenState extends State<CashbackScreen> {
  late Future<CashbackWallet> _future;

  @override
  void initState() {
    super.initState();
    _future = AppScope.read(context).api.cashback();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Keshbek hamyoni')),
      body: FutureBuilder<CashbackWallet>(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (snap.hasError) {
            return EmptyState(
              icon: AppIcons.cashback,
              text: snap.error is ApiException ? (snap.error as ApiException).message : 'Ma’lumotni yuklab bo‘lmadi',
              action: 'Qayta urinish',
              onAction: () => setState(() => _future = AppScope.read(context).api.cashback()),
            );
          }
          final w = snap.data!;
          return RefreshIndicator(
            onRefresh: () async {
              setState(() => _future = AppScope.read(context).api.cashback());
              await _future;
            },
            child: ListView(padding: const EdgeInsets.all(16), children: [
              Container(
                padding: const EdgeInsets.all(18),
                decoration: BoxDecoration(
                  gradient: const LinearGradient(colors: [Color(0xFF16A34A), Color(0xFF15803D)]),
                  borderRadius: BorderRadius.circular(Brand.radius),
                ),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  const Text('Balans', style: TextStyle(color: Colors.white70)),
                  const SizedBox(height: 4),
                  Text(money(w.balance, w.currency),
                      style: const TextStyle(color: Colors.white, fontSize: 28, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 6),
                  Text(
                    w.active ? 'Bir buyurtmada ${money(w.limit, w.currency)} gacha ishlatish mumkin' : 'Hamyon vaqtincha faol emas',
                    style: const TextStyle(color: Colors.white, fontSize: 12.5),
                  ),
                ]),
              ),
              const SizedBox(height: 12),
              Row(children: [
                Expanded(child: _stat('Jami tushgan', money(w.earned, w.currency), Brand.green)),
                const SizedBox(width: 10),
                Expanded(child: _stat('Jami ishlatilgan', money(w.spent, w.currency), Brand.red)),
              ]),
              const SizedBox(height: 20),
              const Text('Tarix', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700, color: Brand.ink)),
              const SizedBox(height: 10),
              if (w.history.isEmpty)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 24),
                  child: Center(child: Text('Hali harakatlar yo‘q', style: TextStyle(color: Brand.muted))),
                )
              else
                Card(
                  child: Column(children: [
                    for (var i = 0; i < w.history.length; i++) ...[
                      if (i > 0) const Divider(height: 1),
                      _row(w.history[i], w.currency),
                    ],
                  ]),
                ),
            ]),
          );
        },
      ),
    );
  }

  Widget _stat(String label, String value, Color color) => Card(
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(label, style: const TextStyle(color: Brand.muted, fontSize: 12.5)),
            const SizedBox(height: 4),
            Text(value, style: TextStyle(color: color, fontWeight: FontWeight.w700, fontSize: 15)),
          ]),
        ),
      );

  Widget _row(CashbackEntry e, String currency) {
    final title = e.description.isNotEmpty ? e.description : (_typeLabels[e.type.toUpperCase()] ?? e.type);
    final sub = [
      dateTime(e.createdAt),
      if (e.orderNumber.isNotEmpty) e.orderNumber,
      if (e.percent != null && e.percent! > 0) '${pct(e.percent!)}%',
    ].join(' · ');
    return ListTile(
      leading: CircleAvatar(
        backgroundColor: (e.isIncome ? Brand.green : Brand.red).withValues(alpha: .12),
        child: Icon(e.isIncome ? AppIcons.income : AppIcons.outcome, color: e.isIncome ? Brand.green : Brand.red, size: 18),
      ),
      title: Text(title, style: const TextStyle(fontSize: 14)),
      subtitle: Text(sub, style: const TextStyle(fontSize: 12)),
      trailing: Text('${e.isIncome ? '+' : ''}${money(e.amount, currency)}',
          style: TextStyle(fontWeight: FontWeight.w600, color: e.isIncome ? Brand.green : Brand.red)),
    );
  }
}
