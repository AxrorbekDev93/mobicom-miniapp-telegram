import 'package:flutter/material.dart';

import '../icons.dart';
import '../api.dart';
import '../models.dart';
import '../state.dart';
import '../ui.dart';
import '../widgets/product_card.dart';
import '../widgets/promo_row.dart';
import 'catalog_screen.dart';
import 'products_screen.dart';

/// "Asosiy" tab for the customer: search, promo/new categories, new arrivals, recommended products.
/// Same order of blocks as the Telegram mini app home.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

/// Backend id of the virtual "Yangilik" (new arrivals) category, see mobile_api products view.
const _newArrivalsCategoryId = 1051;

class _HomeData {
  _HomeData(this.promo, this.newArrivals, this.recommended, this.recommendedTotal);
  final CategorySection? promo;
  final List<Product> newArrivals, recommended;
  final int recommendedTotal;
}

class _HomeScreenState extends State<HomeScreen> {
  late Future<_HomeData> _future;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  Future<_HomeData> _load() async {
    final api = AppScope.read(context).api;
    final results = await Future.wait([
      api.categoryLayout(),
      api.products(categoryId: _newArrivalsCategoryId, pageSize: 10),
      api.products(pageSize: 20),
    ]);
    final sections = results[0] as List<CategorySection>;
    final fresh = results[1] as ProductPage;
    final feed = results[2] as ProductPage;
    return _HomeData(
      sections.where((s) => s.categories.isNotEmpty).firstOrNull,
      fresh.items,
      feed.items,
      feed.total,
    );
  }

  void _open(Widget page) => Navigator.of(context).push(MaterialPageRoute(builder: (_) => page));

  @override
  Widget build(BuildContext context) {
    final customer = AppScope.of(context).customer;
    final columns = MediaQuery.sizeOf(context).width > 600 ? 3 : 2;
    return Scaffold(
      appBar: AppBar(
        title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Mobicom', style: TextStyle(color: Brand.red, fontWeight: FontWeight.w800, fontSize: 20)),
          if (customer != null)
            Text(customer.storeName, style: const TextStyle(fontSize: 12, color: Brand.muted, fontWeight: FontWeight.w400)),
        ]),
        // Search stays pinned under the title while the content scrolls.
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(64),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
            child: SearchBox(onTap: () => _open(const ProductsScreen(searchMode: true))),
          ),
        ),
      ),
      body: FutureBuilder<_HomeData>(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (snap.hasError) {
            return EmptyState(
              icon: AppIcons.offline,
              text: snap.error is ApiException ? (snap.error as ApiException).message : 'Ma’lumotni yuklab bo‘lmadi',
              action: 'Qayta urinish',
              onAction: () => setState(() => _future = _load()),
            );
          }
          final d = snap.data!;
          return RefreshIndicator(
            onRefresh: () async {
              setState(() => _future = _load());
              await _future;
            },
            child: CustomScrollView(slivers: [
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(16, 4, 16, 0),
                sliver: SliverList.list(children: [
                  if (d.promo != null) ...[
                    SectionTitle(d.promo!.title),
                    const SizedBox(height: 10),
                    PromoRow(items: d.promo!.categories, onTap: (c) => _open(ProductsScreen(category: c))),
                  ],
                  if (d.newArrivals.isNotEmpty) ...[
                    const SizedBox(height: 22),
                    _Header('Yangi mahsulotlar',
                        onMore: () => _open(ProductsScreen(
                            category: Category(id: _newArrivalsCategoryId, name: 'Yangi mahsulotlar', imageUrl: '', gridColumns: 2)))),
                    const SizedBox(height: 10),
                  ],
                ]),
              ),
              if (d.newArrivals.isNotEmpty)
                SliverToBoxAdapter(
                  child: SizedBox(
                    height: 280,
                    child: ListView.separated(
                      padding: const EdgeInsets.symmetric(horizontal: 16),
                      scrollDirection: Axis.horizontal,
                      itemCount: d.newArrivals.length,
                      separatorBuilder: (_, _) => const SizedBox(width: 10),
                      itemBuilder: (_, i) => SizedBox(width: 165, child: ProductCard(d.newArrivals[i])),
                    ),
                  ),
                ),
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(16, 22, 16, 10),
                sliver: SliverToBoxAdapter(
                  child: _Header('Siz uchun', onMore: () => _open(const ProductsScreen())),
                ),
              ),
              SliverPadding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                sliver: SliverGrid.builder(
                  itemCount: d.recommended.length,
                  gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                      crossAxisCount: columns, mainAxisSpacing: 10, crossAxisSpacing: 10, childAspectRatio: .62),
                  itemBuilder: (_, i) => ProductCard(d.recommended[i]),
                ),
              ),
              if (d.recommendedTotal > d.recommended.length)
                SliverPadding(
                  padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
                  sliver: SliverToBoxAdapter(
                    child: OutlinedButton(
                      onPressed: () => _open(const ProductsScreen()),
                      style: OutlinedButton.styleFrom(
                        minimumSize: const Size.fromHeight(46),
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Brand.radius)),
                      ),
                      child: Text('Barcha mahsulotlar (${d.recommendedTotal})'),
                    ),
                  ),
                )
              else
                const SliverToBoxAdapter(child: SizedBox(height: 24)),
            ]),
          );
        },
      ),
    );
  }
}

class _Header extends StatelessWidget {
  const _Header(this.title, {required this.onMore});
  final String title;
  final VoidCallback onMore;
  @override
  Widget build(BuildContext context) => Row(children: [
        Expanded(child: SectionTitle(title)),
        TextButton(onPressed: onMore, child: const Text('Barchasi')),
      ]);
}
